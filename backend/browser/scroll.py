"""
browser/scroll.py — Infinite Scroll + Lazy Load Handler

ONE JOB:
    Scroll down a page gradually, wait for new content to load,
    and stop when nothing new appears — or when we hit our limits.

THE LOGIC (what you designed):
    1. Scroll down one screen height
    2. Check every 500ms if page height grew (new content loaded)
    3. If height grew → scroll more
    4. If height didn't grow after max_wait → stop
    5. Safety net → stop after max_scrolls OR max_time, whichever hits first

WHY PAGE HEIGHT:
    Infinite scroll works by adding new HTML to the bottom of the page.
    More content = taller page. No new height = nothing new loaded.
"""

import asyncio
import logging
import time

from playwright.async_api import Page

logger = logging.getLogger(__name__)


async def scroll_to_bottom(
    page: Page,
    max_scrolls: int = 10,       # safety net A — stop after N scrolls
    max_time_sec: int = 30,      # safety net B — stop after N seconds
    wait_between_sec: float = 2.0,  # how long to wait for content after each scroll
    check_interval_sec: float = 0.5,  # how often to check if height changed
) -> dict:
    """
    Scroll a page to load all infinite scroll content.

    Returns a summary dict so the agent knows what happened:
    {
        "scrolls_performed": 7,
        "stopped_reason": "no_new_content" | "max_scrolls" | "max_time",
        "final_height": 15420,
        "time_taken_sec": 12.3,
    }

    Called by browser_agent.py after initial page load.
    """
    logger.info(
        f"Starting scroll — max_scrolls={max_scrolls}, "
        f"max_time={max_time_sec}s"
    )

    start_time = time.time()
    scrolls_performed = 0
    stopped_reason = "no_new_content"  # default — most common stop reason

    while True:

        # ── Safety net B — check time first ──────────────────────────────
        elapsed = time.time() - start_time
        if elapsed >= max_time_sec:
            stopped_reason = "max_time"
            logger.info(f"Scroll stopped — hit time limit ({max_time_sec}s)")
            break

        # ── Safety net A — check scroll count ────────────────────────────
        if scrolls_performed >= max_scrolls:
            stopped_reason = "max_scrolls"
            logger.info(f"Scroll stopped — hit scroll limit ({max_scrolls})")
            break

        # ── Measure height BEFORE scrolling ──────────────────────────────
        height_before = await _get_page_height(page)

        # ── Scroll down one full viewport height ─────────────────────────
        # window.scrollBy(0, window.innerHeight) = scroll down one screen
        await page.evaluate("window.scrollBy(0, window.innerHeight)")
        scrolls_performed += 1
        logger.debug(
            f"Scroll {scrolls_performed} — height before: {height_before}px"
        )

        # ── Wait and check repeatedly (your option B) ────────────────────
        # Check every 500ms until content appears or we give up
        new_content_found = await _wait_for_new_content(
            page=page,
            height_before=height_before,
            max_wait_sec=wait_between_sec,
            check_interval_sec=check_interval_sec,
        )

        if not new_content_found:
            # Height didn't change — nothing new loaded — we're at the bottom
            stopped_reason = "no_new_content"
            logger.info(
                f"Scroll stopped — no new content after scroll {scrolls_performed}"
            )
            break

        # New content loaded — log and continue scrolling
        height_after = await _get_page_height(page)
        logger.info(
            f"Scroll {scrolls_performed} — new content loaded "
            f"(height {height_before}px → {height_after}px)"
        )

    # ── Build summary for the agent ───────────────────────────────────────
    final_height = await _get_page_height(page)
    time_taken = round(time.time() - start_time, 2)

    summary = {
        "scrolls_performed": scrolls_performed,
        "stopped_reason": stopped_reason,
        "final_height": final_height,
        "time_taken_sec": time_taken,
    }

    logger.info(f"Scroll complete — {summary}")
    return summary


async def scroll_to_element(page: Page, selector: str) -> bool:
    """
    Scroll until a specific element is visible on screen.
    Useful when we know exactly what we're looking for —
    e.g. a 'Load More' button or a specific section.

    Returns True if element found, False if not found.
    Called by browser_agent.py for targeted navigation.
    """
    logger.info(f"Scrolling to element: {selector}")

    try:
        # Wait for element to exist in DOM first
        element = await page.wait_for_selector(selector, timeout=5000)

        if not element:
            logger.warning(f"Element not found in DOM: {selector}")
            return False

        # Scroll the element into view smoothly
        await element.scroll_into_view_if_needed()
        logger.info(f"Successfully scrolled to element: {selector}")
        return True

    except Exception as e:
        logger.warning(f"Could not scroll to element {selector}: {e}")
        return False


async def handle_load_more_button(
    page: Page,
    button_selector: str,
    max_clicks: int = 5,
) -> int:
    """
    Some sites use a 'Load More' button instead of infinite scroll.
    This clicks it repeatedly until it disappears or we hit max_clicks.

    Returns the number of times the button was clicked.
    Called by pattern_agent.py when it detects a load more pattern.
    """
    logger.info(f"Handling 'Load More' button: {button_selector}")
    clicks = 0

    while clicks < max_clicks:
        try:
            # Check if button still exists and is visible
            button = await page.query_selector(button_selector)

            if not button:
                logger.info("Load More button disappeared — all content loaded")
                break

            is_visible = await button.is_visible()
            if not is_visible:
                logger.info("Load More button is hidden — stopping")
                break

            # Click the button
            await button.click()
            clicks += 1
            logger.info(f"Clicked Load More ({clicks}/{max_clicks})")

            # Wait for new content to load after click
            await asyncio.sleep(2)

        except Exception as e:
            logger.warning(f"Error clicking Load More button: {e}")
            break

    logger.info(f"Load More handler done — clicked {clicks} times")
    return clicks


# ─────────────────────────────────────────────
# PRIVATE HELPERS
# ─────────────────────────────────────────────

async def _get_page_height(page: Page) -> int:
    """
    Get the current total height of the page in pixels.
    This is our measurement tool — if height grows, new content loaded.
    """
    height = await page.evaluate("document.body.scrollHeight")
    return int(height)


async def _wait_for_new_content(
    page: Page,
    height_before: int,
    max_wait_sec: float,
    check_interval_sec: float,
) -> bool:
    """
    Wait and repeatedly check if page height grew after a scroll.

    This is option B you chose — don't wait a fixed time, instead
    check in small intervals and return as soon as content appears.
    Fast sites return immediately, slow sites get the full wait time.

    Returns True if new content appeared, False if nothing loaded.
    """
    waited = 0.0

    while waited < max_wait_sec:
        await asyncio.sleep(check_interval_sec)
        waited += check_interval_sec

        current_height = await _get_page_height(page)

        if current_height > height_before:
            # New content appeared — return immediately, don't waste time
            logger.debug(
                f"New content detected after {waited:.1f}s "
                f"(height grew by {current_height - height_before}px)"
            )
            return True

    # Waited the full time — nothing new loaded
    logger.debug(f"No new content after waiting {max_wait_sec}s")
    return False