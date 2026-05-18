"""
browser/recorder.py — Browser Action Recorder

WHAT THIS FILE DOES:
    Records every action the browser performs (clicks, typing, navigation,
    scrolling) and saves them as a replayable sequence of steps.

WHY THIS EXISTS:
    Imagine you manually walk through a complex website — log in, navigate
    to a specific page, click a dropdown, select a filter, scroll down.
    That's 10+ steps. Without a recorder, you'd have to hardcode all of
    that for every website, every time.

    With a recorder:
    1. You perform the actions ONCE (manually or via agent)
    2. Recorder captures every step automatically
    3. Those steps are saved to the database as a Workflow
    4. Any future job can replay those exact steps instantly

    This is how tools like Selenium IDE, Playwright codegen, and
    UiPath work — record once, replay forever.

HOW IT FITS INTO THE SYSTEM:
    browser_agent.py → uses recorder to capture steps during a job
    workflows/        → saved recordings become reusable workflows
    WorkflowCanvas    → frontend displays recorded steps visually

RECORDED ACTIONS:
    - navigate   → went to a URL
    - click      → clicked an element
    - fill       → typed text into a field
    - scroll     → scrolled the page
    - wait       → waited for an element or time
    - screenshot → took a screenshot
    - select     → selected a dropdown option

DATA STRUCTURE:
    Each recorded action is a simple dict:
    {
        "action":    "click",
        "selector":  "#submit-button",
        "timestamp": 1234567890.123,
        "metadata":  { "x": 450, "y": 230, "text": "Submit" }
    }

    A full recording is a list of these dicts — saved as JSON in the
    workflows table (steps_json column).
"""

import asyncio
import json
import logging
import time
import uuid
from typing import Any, Optional

from playwright.async_api import Page

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────────────────
# ACTION TYPE CONSTANTS
# Using constants instead of raw strings prevents typos and makes
# the code self-documenting — if you see ActionTypes.CLICK you know
# exactly what it means without reading any documentation.
# ─────────────────────────────────────────────────────────────────────────────

class ActionTypes:
    NAVIGATE   = "navigate"    # browser went to a URL
    CLICK      = "click"       # clicked an element
    FILL       = "fill"        # typed text into a field
    SCROLL     = "scroll"      # scrolled the page
    WAIT       = "wait"        # waited for element or time
    SCREENSHOT = "screenshot"  # took a screenshot
    SELECT     = "select"      # selected a dropdown option
    HOVER      = "hover"       # hovered over an element
    KEY_PRESS  = "key_press"   # pressed a keyboard key


# ─────────────────────────────────────────────────────────────────────────────
# THE RECORDER CLASS
# ─────────────────────────────────────────────────────────────────────────────

class BrowserRecorder:
    """
    Records browser actions into a replayable sequence.

    LIFECYCLE:
        recorder = BrowserRecorder()
        recorder.start()                          # begin recording
        await recorder.record_navigate(page, url) # record each action
        await recorder.record_click(page, sel)    # as they happen
        recording = recorder.stop()               # get the full recording
        await recorder.replay(page, recording)    # replay it anytime

    USED BY:
        browser_agent.py wraps every browser action with a record_*() call
        when recording mode is active. When recording is off, these calls
        are no-ops (do nothing) so there's zero performance cost.
    """

    def __init__(self):
        # Unique ID for this recording session
        self.recording_id: str = str(uuid.uuid4())[:8]

        # The list of recorded actions — grows as actions are performed
        self._actions: list[dict] = []

        # Is recording currently active?
        # When False, all record_*() calls do nothing
        self._is_recording: bool = False

        # When did recording start? Used to calculate relative timestamps
        # Relative timestamps are more useful than absolute — they show
        # "this action happened 3.2 seconds after the previous one"
        self._start_time: float = 0.0

        logger.debug(f"BrowserRecorder initialized (id={self.recording_id})")

    # ─────────────────────────────────────────
    # RECORDING CONTROL
    # ─────────────────────────────────────────

    def start(self) -> None:
        """
        Begin recording. After this call, every record_*() method
        will capture that action into the actions list.

        Called by browser_agent.py at the start of a recordable job.
        """
        self._actions = []  # clear any previous recording
        self._is_recording = True
        self._start_time = time.time()
        logger.info(f"Recording started (id={self.recording_id})")

    def stop(self) -> dict:
        """
        Stop recording and return the complete recording as a dict.

        The returned dict is what gets saved to the workflows table
        in the database (steps_json column).

        Returns:
        {
            "recording_id": "a1b2c3d4",
            "total_actions": 12,
            "duration_sec": 45.3,
            "actions": [ ...list of action dicts... ]
        }
        """
        self._is_recording = False
        duration = round(time.time() - self._start_time, 2)

        recording = {
            "recording_id": self.recording_id,
            "total_actions": len(self._actions),
            "duration_sec": duration,
            "actions": self._actions,
        }

        logger.info(
            f"Recording stopped (id={self.recording_id}) — "
            f"{len(self._actions)} actions in {duration}s"
        )
        return recording

    def is_recording(self) -> bool:
        """Check if recording is currently active."""
        return self._is_recording

    def get_actions(self) -> list[dict]:
        """Get the current list of recorded actions (for inspection mid-recording)."""
        return self._actions.copy()

    # ─────────────────────────────────────────
    # ACTION RECORDERS
    # Each method does TWO things:
    # 1. Performs the actual browser action
    # 2. Records it to self._actions (if recording is active)
    #
    # This means browser_agent.py only calls recorder methods —
    # it doesn't need separate "do action" + "record action" calls.
    # ─────────────────────────────────────────

    async def record_navigate(
        self,
        page: Page,
        url: str,
        wait_until: str = "networkidle",
    ) -> None:
        """
        Navigate to a URL and record the action.

        wait_until options:
            "networkidle" → wait until no network requests for 500ms (safest)
            "domcontentloaded" → wait until HTML is parsed (faster)
            "load" → wait until all resources loaded (slowest)
        """
        logger.info(f"Navigating to: {url}")

        # Perform the actual browser action
        await page.goto(url, wait_until=wait_until)

        # Record it (only if recording is active)
        self._record_action(
            action_type=ActionTypes.NAVIGATE,
            metadata={
                "url": url,
                "wait_until": wait_until,
                "final_url": page.url,  # may differ from url due to redirects
            }
        )

    async def record_click(
        self,
        page: Page,
        selector: str,
        wait_after_ms: int = 500,
    ) -> None:
        """
        Click an element and record the action.

        wait_after_ms: how long to wait after clicking before continuing.
        Some clicks trigger animations or page changes that need time to settle.
        Default 500ms is a safe human-like delay.
        """
        logger.debug(f"Clicking element: {selector}")

        # Wait for element to be visible before clicking
        # If element doesn't appear in 10s, raise an error
        await page.wait_for_selector(selector, state="visible", timeout=10000)

        # Get element info for metadata BEFORE clicking
        # (element might disappear after click)
        element_text = ""
        try:
            element = await page.query_selector(selector)
            if element:
                element_text = await element.inner_text() or ""
                element_text = element_text.strip()[:100]  # cap at 100 chars
        except Exception:
            pass  # metadata is optional — don't let it break the click

        # Perform the actual click
        await page.click(selector)

        # Human-like delay after clicking
        await asyncio.sleep(wait_after_ms / 1000)

        self._record_action(
            action_type=ActionTypes.CLICK,
            selector=selector,
            metadata={
                "element_text": element_text,
                "wait_after_ms": wait_after_ms,
            }
        )

    async def record_fill(
        self,
        page: Page,
        selector: str,
        value: str,
        is_sensitive: bool = False,
    ) -> None:
        """
        Fill a text field and record the action.

        is_sensitive: if True (for passwords), we record the field selector
        but NOT the actual value — we store "[REDACTED]" instead.
        We never want passwords stored in workflow recordings.
        """
        logger.debug(f"Filling field: {selector}")

        await page.wait_for_selector(selector, state="visible", timeout=10000)
        await page.fill(selector, value)

        # Human-like delay after typing
        await asyncio.sleep(0.3)

        self._record_action(
            action_type=ActionTypes.FILL,
            selector=selector,
            metadata={
                # SECURITY: never store passwords in recordings
                "value": "[REDACTED]" if is_sensitive else value,
                "is_sensitive": is_sensitive,
            }
        )

    async def record_scroll(
        self,
        page: Page,
        scroll_y: int = 0,
        scroll_x: int = 0,
        selector: Optional[str] = None,
    ) -> None:
        """
        Scroll the page and record the action.

        Two modes:
        - scroll_y/scroll_x: scroll by pixel amount (e.g. scroll down 500px)
        - selector: scroll a specific element into view

        These map to the two scroll functions in scroll.py —
        recorder captures WHAT was scrolled, scroll.py handles HOW.
        """
        if selector:
            logger.debug(f"Scrolling element into view: {selector}")
            element = await page.query_selector(selector)
            if element:
                await element.scroll_into_view_if_needed()

            self._record_action(
                action_type=ActionTypes.SCROLL,
                selector=selector,
                metadata={"mode": "element", "selector": selector}
            )
        else:
            logger.debug(f"Scrolling page by ({scroll_x}, {scroll_y})px")
            await page.evaluate(
                f"window.scrollBy({scroll_x}, {scroll_y})"
            )

            self._record_action(
                action_type=ActionTypes.SCROLL,
                metadata={
                    "mode": "pixel",
                    "scroll_x": scroll_x,
                    "scroll_y": scroll_y,
                }
            )

    async def record_wait(
        self,
        page: Page,
        selector: Optional[str] = None,
        timeout_ms: int = 2000,
    ) -> None:
        """
        Wait for an element or a fixed time, and record it.

        Two modes:
        - selector: wait until this element appears on the page
        - timeout_ms: wait a fixed number of milliseconds

        Waiting is a real action that needs to be replayed —
        if we skip waits during replay, actions fail because
        the page hasn't finished loading yet.
        """
        if selector:
            logger.debug(f"Waiting for element: {selector}")
            await page.wait_for_selector(selector, timeout=timeout_ms)

            self._record_action(
                action_type=ActionTypes.WAIT,
                selector=selector,
                metadata={"mode": "element", "timeout_ms": timeout_ms}
            )
        else:
            logger.debug(f"Waiting {timeout_ms}ms")
            await asyncio.sleep(timeout_ms / 1000)

            self._record_action(
                action_type=ActionTypes.WAIT,
                metadata={"mode": "time", "timeout_ms": timeout_ms}
            )

    async def record_screenshot(
        self,
        page: Page,
        save_path: str,
        full_page: bool = True,
    ) -> str:
        """
        Take a screenshot and record the action.

        full_page=True captures the entire page including parts
        below the visible viewport — useful for long pages.

        Returns the path where the screenshot was saved.
        """
        logger.debug(f"Taking screenshot: {save_path}")

        await page.screenshot(path=save_path, full_page=full_page)

        self._record_action(
            action_type=ActionTypes.SCREENSHOT,
            metadata={
                "save_path": save_path,
                "full_page": full_page,
            }
        )

        logger.info(f"Screenshot saved: {save_path}")
        return save_path

    async def record_select(
        self,
        page: Page,
        selector: str,
        value: str,
    ) -> None:
        """
        Select an option from a dropdown and record the action.

        value can be:
        - The option's value attribute: "us" for <option value="us">USA</option>
        - The option's visible text: "United States"
        """
        logger.debug(f"Selecting '{value}' from: {selector}")

        await page.wait_for_selector(selector, state="visible", timeout=10000)
        await page.select_option(selector, label=value)

        self._record_action(
            action_type=ActionTypes.SELECT,
            selector=selector,
            metadata={"value": value}
        )

    async def record_key_press(
        self,
        page: Page,
        key: str,
        selector: Optional[str] = None,
    ) -> None:
        """
        Press a keyboard key and record it.

        key examples: "Enter", "Tab", "Escape", "ArrowDown"

        selector: if provided, focus that element first before pressing.
        Useful for pressing Enter inside a search box.
        """
        logger.debug(f"Pressing key: {key} (selector={selector})")

        if selector:
            await page.focus(selector)

        await page.keyboard.press(key)

        self._record_action(
            action_type=ActionTypes.KEY_PRESS,
            selector=selector,
            metadata={"key": key}
        )

    # ─────────────────────────────────────────
    # REPLAY
    # Takes a saved recording and re-executes every action
    # in the exact same order on a fresh page.
    # ─────────────────────────────────────────

    async def replay(
        self,
        page: Page,
        recording: dict,
        speed_multiplier: float = 1.0,
    ) -> dict:
        """
        Replay a saved recording on a page.

        speed_multiplier:
            1.0 = same speed as original
            2.0 = twice as fast (shorter waits)
            0.5 = half speed (longer waits, more reliable on slow sites)

        Returns a replay summary:
        {
            "total_actions": 12,
            "successful": 11,
            "failed": 1,
            "errors": ["Action 8 failed: selector not found"],
        }

        Called by workflow workers in Phase 5 when running saved workflows.
        """
        actions = recording.get("actions", [])
        logger.info(
            f"Replaying recording {recording.get('recording_id')} — "
            f"{len(actions)} actions at {speed_multiplier}x speed"
        )

        successful = 0
        failed = 0
        errors = []

        for i, action in enumerate(actions):
            action_type = action.get("action")
            selector = action.get("selector")
            metadata = action.get("metadata", {})

            logger.debug(f"Replaying action {i+1}/{len(actions)}: {action_type}")

            try:
                await self._replay_single_action(
                    page=page,
                    action_type=action_type,
                    selector=selector,
                    metadata=metadata,
                    speed_multiplier=speed_multiplier,
                )
                successful += 1

            except Exception as e:
                error_msg = f"Action {i+1} ({action_type}) failed: {e}"
                logger.warning(error_msg)
                errors.append(error_msg)
                failed += 1

                # Don't stop on failure — try to complete as many
                # actions as possible and report what failed
                continue

        summary = {
            "total_actions": len(actions),
            "successful": successful,
            "failed": failed,
            "errors": errors,
        }

        logger.info(f"Replay complete — {summary}")
        return summary

    # ─────────────────────────────────────────
    # SERIALIZATION
    # Save and load recordings as JSON strings
    # for storage in the database workflows table
    # ─────────────────────────────────────────

    def to_json(self, recording: dict) -> str:
        """
        Convert a recording dict to a JSON string for database storage.
        This is what gets saved to workflows.steps_json column.
        """
        return json.dumps(recording, indent=2)

    def from_json(self, json_str: str) -> dict:
        """
        Load a recording from a JSON string retrieved from the database.
        """
        return json.loads(json_str)

    # ─────────────────────────────────────────
    # PRIVATE HELPERS
    # ─────────────────────────────────────────

    def _record_action(
        self,
        action_type: str,
        selector: Optional[str] = None,
        metadata: Optional[dict[str, Any]] = None,
    ) -> None:
        """
        Append one action to the recording.

        Only does anything if recording is active (_is_recording = True).
        When recording is off this is a no-op — zero performance cost.

        We store:
        - action:    what type of action (click, fill, navigate, etc.)
        - selector:  which element was targeted (None for page-level actions)
        - timestamp: seconds since recording started (for replay timing)
        - metadata:  extra context specific to each action type
        """
        if not self._is_recording:
            return  # recording is off — do nothing

        action_dict = {
            "action":    action_type,
            "selector":  selector,
            # Relative timestamp — how many seconds since recording started
            # More useful than absolute timestamps for replay
            "timestamp": round(time.time() - self._start_time, 3),
            "metadata":  metadata or {},
        }

        self._actions.append(action_dict)
        logger.debug(
            f"Action recorded: {action_type} "
            f"(selector={selector}, total={len(self._actions)})"
        )

    async def _replay_single_action(
        self,
        page: Page,
        action_type: str,
        selector: Optional[str],
        metadata: dict,
        speed_multiplier: float,
    ) -> None:
        """
        Execute a single recorded action during replay.

        speed_multiplier adjusts all wait times proportionally —
        faster replays spend less time on waits.
        """

        if action_type == ActionTypes.NAVIGATE:
            await page.goto(
                metadata["url"],
                wait_until=metadata.get("wait_until", "networkidle")
            )

        elif action_type == ActionTypes.CLICK:
            wait_ms = metadata.get("wait_after_ms", 500)
            await page.wait_for_selector(selector, state="visible", timeout=10000)
            await page.click(selector)
            await asyncio.sleep((wait_ms / 1000) / speed_multiplier)

        elif action_type == ActionTypes.FILL:
            # Skip sensitive fields during replay — we can't store passwords
            # The workflow will need to be configured with credentials separately
            if metadata.get("is_sensitive"):
                logger.warning(
                    f"Skipping sensitive field replay for selector: {selector}. "
                    f"Configure credentials separately in the workflow settings."
                )
                return
            await page.wait_for_selector(selector, state="visible", timeout=10000)
            await page.fill(selector, metadata.get("value", ""))

        elif action_type == ActionTypes.SCROLL:
            mode = metadata.get("mode", "pixel")
            if mode == "element" and selector:
                element = await page.query_selector(selector)
                if element:
                    await element.scroll_into_view_if_needed()
            else:
                scroll_x = metadata.get("scroll_x", 0)
                scroll_y = metadata.get("scroll_y", 0)
                await page.evaluate(f"window.scrollBy({scroll_x}, {scroll_y})")

        elif action_type == ActionTypes.WAIT:
            mode = metadata.get("mode", "time")
            timeout_ms = metadata.get("timeout_ms", 2000)
            if mode == "element" and selector:
                await page.wait_for_selector(selector, timeout=timeout_ms)
            else:
                await asyncio.sleep((timeout_ms / 1000) / speed_multiplier)

        elif action_type == ActionTypes.SCREENSHOT:
            save_path = metadata.get("save_path", f"/tmp/replay_{time.time()}.png")
            full_page = metadata.get("full_page", True)
            await page.screenshot(path=save_path, full_page=full_page)

        elif action_type == ActionTypes.SELECT:
            await page.wait_for_selector(selector, state="visible", timeout=10000)
            await page.select_option(selector, label=metadata.get("value", ""))

        elif action_type == ActionTypes.KEY_PRESS:
            if selector:
                await page.focus(selector)
            await page.keyboard.press(metadata.get("key", "Enter"))

        else:
            logger.warning(f"Unknown action type during replay: {action_type}")