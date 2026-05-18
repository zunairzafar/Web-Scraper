"""
browser/engine.py — Playwright Browser Pool Manager

CONCEPT:
    Think of this as a taxi stand.
    - BrowserSlot = one taxi
    - BrowserPool = the stand managing all taxis
    - acquire()   = passenger takes a taxi
    - release()   = passenger returns the taxi
    - start()     = stand opens in the morning
    - stop()      = stand closes at night
"""

import asyncio
import logging
import uuid
from dataclasses import dataclass, field
from typing import Optional

from playwright.async_api import (
    async_playwright,
    Browser,
    BrowserContext,
    Page,
    Playwright,
)

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────
# THE TAXI
# ─────────────────────────────────────────────

@dataclass
class BrowserSlot:
    """One browser context slot — one taxi in the stand."""

    slot_id: str = field(default_factory=lambda: str(uuid.uuid4())[:8])
    context: Optional[BrowserContext] = None
    page: Optional[Page] = None
    in_use: bool = False
    job_id: Optional[str] = None
    pages_visited: int = 0

    # After 50 pages, recycle this context to prevent memory buildup
    # Think of it as retiring a taxi after too many trips
    MAX_PAGES_BEFORE_RECYCLE: int = 50


# ─────────────────────────────────────────────
# THE TAXI STAND
# ─────────────────────────────────────────────

class BrowserPool:
    """
    Manages a pool of Playwright browser contexts.

    Usage:
        pool = BrowserPool(size=3)
        await pool.start()

        slot_id, page = await pool.acquire(job_id="job_123")
        # ... do browser work ...
        await pool.release(slot_id)

        await pool.stop()
    """

    def __init__(self, size: int = 3):
        # Your 3 plain English points translated to code:
        self.size = size                          # total taxis allowed
        self._slots: list[BrowserSlot] = []       # list of all taxis
        self._slot_available = asyncio.Event()    # waiting list signal
        self._slot_available.set()

        self._playwright: Optional[Playwright] = None
        self._browser: Optional[Browser] = None
        self._started = False

    # ─────────────────────────────────────────
    # OPEN FOR BUSINESS
    # ─────────────────────────────────────────

    async def start(self) -> None:
        """
        Launch Playwright and warm up all browser slots.
        Called ONCE at FastAPI startup.
        """
        if self._started:
            logger.warning("BrowserPool already started — ignoring")
            return

        logger.info(f"Opening browser pool with {self.size} slots...")

        # Start the Playwright engine
        self._playwright = await async_playwright().start()

        # Launch one shared Chromium process
        # All contexts share this process but stay isolated
        self._browser = await self._playwright.chromium.launch(
            executable_path="/usr/bin/google-chrome",
            headless=True,
            args=[
                "--no-sandbox",
                "--disable-dev-shm-usage",  # important inside Docker/Linux
                "--disable-blink-features=AutomationControlled",  # hide automation
            ],
        )
        logger.info("Chromium launched successfully")

        # Create all slots and park them at the stand
        for i in range(self.size):
            slot = BrowserSlot()
            slot.context, slot.page = await self._create_context_and_page()
            self._slots.append(slot)
            logger.info(f"Slot {slot.slot_id} ready (index {i})")

        self._started = True
        logger.info("Browser pool is open and ready")

    # ─────────────────────────────────────────
    # PASSENGER TAKES A TAXI
    # ─────────────────────────────────────────

    async def acquire(self, job_id: str, timeout: int = 30) -> tuple[str, Page]:
        """
        Borrow a free browser slot.
        If none are free, wait patiently (your answer: option B).
        If wait exceeds timeout, raise an error.

        Returns (slot_id, page) — caller uses page to navigate,
        passes slot_id back to release() when done.
        """
        logger.info(f"Job {job_id} requesting a browser slot...")

        deadline = asyncio.get_event_loop().time() + timeout

        while True:
            # Scan all slots for a free one
            for slot in self._slots:

                # Skip busy taxis
                if slot.in_use:
                    continue

                # Found a free slot — mark it as taken
                slot.in_use = True
                slot.job_id = job_id

                # If this taxi has done too many trips, send it for a refresh
                # before giving it to the next passenger
                if slot.pages_visited >= slot.MAX_PAGES_BEFORE_RECYCLE:
                    logger.info(
                        f"Slot {slot.slot_id} hit recycle limit "
                        f"({slot.pages_visited} pages) — refreshing..."
                    )
                    await self._recycle_slot(slot)

                logger.info(
                    f"Slot {slot.slot_id} acquired by job {job_id} "
                    f"(pages_visited={slot.pages_visited})"
                )
                return slot.slot_id, slot.page  # type: ignore

            # All taxis busy — wait for one to return (your option B)
            remaining = deadline - asyncio.get_event_loop().time()
            if remaining <= 0:
                raise TimeoutError(
                    f"No browser slot available after {timeout}s. "
                    f"All {self.size} slots are busy."
                )

            logger.debug(
                f"Job {job_id} waiting for a free slot "
                f"({remaining:.1f}s remaining)..."
            )

            # Park here until a release() call wakes us up
            self._slot_available.clear()
            try:
                await asyncio.wait_for(
                    self._slot_available.wait(),
                    timeout=remaining
                )
            except asyncio.TimeoutError:
                raise TimeoutError(
                    f"No browser slot available after {timeout}s. "
                    f"All {self.size} slots are busy."
                )

    # ─────────────────────────────────────────
    # PASSENGER RETURNS THE TAXI
    # ─────────────────────────────────────────

    async def release(self, slot_id: str) -> None:
        """
        Return a browser slot to the pool.

        We DON'T close the context — we just wipe the current page
        by navigating to about:blank. Much faster than destroying
        and recreating a full context.

        If the page is broken (crash, hang), we recycle the slot instead.
        """
        for slot in self._slots:
            if slot.slot_id != slot_id:
                continue

            job_id = slot.job_id

            try:
                # Wipe the page — like cleaning the taxi between passengers
                if slot.page and not slot.page.is_closed():
                    await slot.page.goto("about:blank", timeout=5000)
                    logger.info(f"Slot {slot_id} wiped clean (job {job_id} done)")

            except Exception as e:
                # Page is broken — recycle the entire context (your option B)
                logger.warning(
                    f"Slot {slot_id} page is broken after job {job_id}: {e}. "
                    f"Recycling context..."
                )
                await self._recycle_slot(slot)

            finally:
                # Always mark as free, even if something went wrong
                slot.in_use = False
                slot.job_id = None
                slot.pages_visited += 1

            # Wake up any jobs waiting for a free slot
            self._slot_available.set()
            logger.info(f"Slot {slot_id} returned to pool and ready")
            return

        logger.error(f"release() called with unknown slot_id: {slot_id}")

    # ─────────────────────────────────────────
    # CLOSE FOR THE NIGHT
    # ─────────────────────────────────────────

    async def stop(self) -> None:
        """
        Close all contexts and shut down Playwright.
        Called at FastAPI shutdown.
        """
        logger.info("Closing browser pool...")

        for slot in self._slots:
            try:
                if slot.page and not slot.page.is_closed():
                    await slot.page.close()
                if slot.context:
                    await slot.context.close()
                logger.info(f"Slot {slot.slot_id} closed")
            except Exception as e:
                logger.warning(f"Error closing slot {slot.slot_id}: {e}")

        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()

        self._started = False
        logger.info("Browser pool shut down completely")

    # ─────────────────────────────────────────
    # HEALTH CHECK
    # ─────────────────────────────────────────

    async def get_status(self) -> list[dict]:
        """
        Return current pool status.
        Used by the dashboard health endpoint.
        """
        return [
            {
                "slot_id": slot.slot_id,
                "in_use": slot.in_use,
                "job_id": slot.job_id,
                "pages_visited": slot.pages_visited,
            }
            for slot in self._slots
        ]

    # ─────────────────────────────────────────
    # PRIVATE HELPERS
    # ─────────────────────────────────────────

    async def _create_context_and_page(self) -> tuple[BrowserContext, Page]:
        """
        Create a fresh browser context with a realistic fingerprint.
        Block heavy assets we don't need (images, fonts, media)
        to speed up page loads by 60-80%.
        """
        context = await self._browser.new_context(  # type: ignore
            viewport={"width": 1920, "height": 1080},
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
            locale="en-US",
            timezone_id="America/New_York",
        )

        page = await context.new_page()

        # Block images, fonts, and media — we only need text and HTML
        # This is like telling the taxi to take highways only, no detours
        await page.route(
            "**/*.{png,jpg,jpeg,gif,webp,svg,ico,woff,woff2,ttf,mp4,mp3}",
            lambda route: route.abort(),
        )

        logger.debug("New context and page created with resource blocking")
        return context, page

    async def _recycle_slot(self, slot: BrowserSlot) -> None:
        """
        Destroy a broken/old context and create a fresh one.
        This is option B you chose — repair before reuse.
        """
        try:
            if slot.context:
                await slot.context.close()
        except Exception as e:
            logger.warning(f"Error closing old context for slot {slot.slot_id}: {e}")

        slot.context, slot.page = await self._create_context_and_page()
        slot.pages_visited = 0
        logger.info(f"Slot {slot.slot_id} recycled with a fresh context")


# ─────────────────────────────────────────────
# SINGLETON — imported by agents and workers
# ─────────────────────────────────────────────

# One pool for the entire app — 3 slots is safe for a local machine
browser_pool = BrowserPool(size=3)