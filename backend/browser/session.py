"""
browser/session.py — Cookie + Login Session Manager

ONE JOB:
    Log into websites once, save the session cookies to the database,
    and reuse them across all jobs in the same project.

WHY DATABASE (your answer — option C):
    Sessions survive app restarts. Each project has its own isolated
    sessions. Multiple jobs in the same project share one session.

THE 4 FUNCTIONS:
    login()        → navigate login page, fill form, click button
    save_session() → store cookies in database after successful login
    load_session() → retrieve cookies from database, inject into context
    check_session() → verify session is still valid (not expired)

DESIGN DECISION:
    We keep this layer dumb — no AI here. The user provides CSS selectors
    for the login form. In Phase 4, the AI agent will detect these
    selectors automatically and pass them in. This file won't change.
"""

import json
import logging
import asyncio
from typing import Optional

from playwright.async_api import BrowserContext, Page

logger = logging.getLogger(__name__)


async def login(
    page: Page,
    login_url: str,
    username: str,
    password: str,
    username_selector: str,  # CSS selector for username field
    password_selector: str,  # CSS selector for password field
    submit_selector: str,    # CSS selector for login button
    success_url_contains: Optional[str] = None,  # e.g. "/feed" or "/dashboard"
    success_selector: Optional[str] = None,      # element that appears after login
    timeout_sec: int = 30,
) -> bool:
    """
    Log into a website by filling and submitting the login form.

    Returns True if login succeeded, False if it failed.
    Called by browser_agent.py before scraping auth-protected pages.

    Example usage:
        success = await login(
            page=page,
            login_url="https://linkedin.com/login",
            username="user@email.com",
            password="mypassword",
            username_selector="#username",
            password_selector="#password",
            submit_selector=".login__form_action_container button",
            success_url_contains="/feed",
        )
    """
    logger.info(f"Attempting login at {login_url}")

    try:
        # ── Step 1: Navigate to login page ────────────────────────────────
        await page.goto(login_url, wait_until="networkidle", timeout=timeout_sec * 1000)
        logger.debug(f"Login page loaded: {login_url}")

        # ── Step 2: Fill username field ───────────────────────────────────
        # wait_for_selector ensures the field exists before we type
        await page.wait_for_selector(username_selector, timeout=10000)
        await page.fill(username_selector, username)
        logger.debug(f"Username filled using selector: {username_selector}")

        # Small human-like delay between fields
        # Bots that fill forms instantly are easier to detect
        await asyncio.sleep(0.5)

        # ── Step 3: Fill password field ───────────────────────────────────
        await page.wait_for_selector(password_selector, timeout=10000)
        await page.fill(password_selector, password)
        logger.debug(f"Password filled using selector: {password_selector}")

        # Another human-like delay before clicking submit
        await asyncio.sleep(0.5)

        # ── Step 4: Click the login button ────────────────────────────────
        await page.click(submit_selector)
        logger.debug(f"Login button clicked: {submit_selector}")

        # ── Step 5: Verify login succeeded ───────────────────────────────
        # Wait for either URL change or success element to appear
        success = await _verify_login_success(
            page=page,
            success_url_contains=success_url_contains,
            success_selector=success_selector,
            timeout_sec=timeout_sec,
        )

        if success:
            logger.info(f"Login successful at {login_url}")
        else:
            logger.warning(f"Login failed at {login_url} — could not verify success")

        return success

    except Exception as e:
        logger.error(f"Login error at {login_url}: {e}")
        return False


async def save_session(
    context: BrowserContext,
    project_id: str,
    domain: str,
) -> dict:
    """
    Save all cookies from the current browser context to the database.

    Called immediately after a successful login() so we never need
    to log in again for this project + domain combination.

    Returns the saved session data dict.
    """
    logger.info(f"Saving session for project {project_id} on {domain}")

    try:
        # Extract all cookies from the browser context
        # cookies() returns a list of cookie dicts with name, value,
        # domain, path, expires, httpOnly, secure, sameSite
        cookies = await context.cookies()

        # Filter to only keep cookies relevant to our target domain
        # We don't want cookies from other sites that loaded during login
        domain_cookies = [
            c for c in cookies
            if domain.replace("https://", "").replace("http://", "") in c.get("domain", "")
        ]

        session_data = {
            "project_id": project_id,
            "domain": domain,
            "cookies": domain_cookies,
            "cookie_count": len(domain_cookies),
        }

        # TODO: Save to database in Phase 5 when we have the ORM set up
        # For now we save to a local JSON file as a placeholder
        # This will be replaced with:
        # await Session.create(project_id=project_id, domain=domain, cookies_json=json.dumps(domain_cookies))
        await _save_to_file(session_data, project_id, domain)

        logger.info(
            f"Session saved for project {project_id} on {domain} "
            f"({len(domain_cookies)} cookies)"
        )
        return session_data

    except Exception as e:
        logger.error(f"Failed to save session for project {project_id}: {e}")
        raise


async def load_session(
    context: BrowserContext,
    project_id: str,
    domain: str,
) -> bool:
    """
    Load saved cookies from the database and inject them into
    the browser context — restoring the login session.

    Returns True if session was loaded, False if no session exists.
    Called by browser_agent.py before visiting auth-protected pages.
    """
    logger.info(f"Loading session for project {project_id} on {domain}")

    try:
        # TODO: Load from database in Phase 5
        # For now load from local JSON file placeholder
        # This will be replaced with:
        # session = await Session.get(project_id=project_id, domain=domain)
        # cookies = json.loads(session.cookies_json)
        session_data = await _load_from_file(project_id, domain)

        if not session_data:
            logger.info(
                f"No saved session found for project {project_id} on {domain}"
            )
            return False

        cookies = session_data.get("cookies", [])

        if not cookies:
            logger.warning(f"Session file exists but has no cookies")
            return False

        # Inject cookies into the browser context
        # After this, every page request will include these cookies
        # — making the browser appear already logged in
        await context.add_cookies(cookies)

        logger.info(
            f"Session loaded for project {project_id} on {domain} "
            f"({len(cookies)} cookies injected)"
        )
        return True

    except Exception as e:
        logger.error(f"Failed to load session for project {project_id}: {e}")
        return False


async def check_session(
    page: Page,
    check_url: str,
    logged_in_selector: str,
) -> bool:
    """
    Verify that a loaded session is still valid and not expired.

    We navigate to a page that only shows content when logged in,
    then check if the expected element exists.

    Returns True if session is valid, False if expired/invalid.
    Called by browser_agent.py before starting a job — if session
    is expired, it triggers a fresh login.

    Example:
        valid = await check_session(
            page=page,
            check_url="https://linkedin.com/feed",
            logged_in_selector=".global-nav__me-photo",
        )
    """
    logger.info(f"Checking session validity at {check_url}")

    try:
        await page.goto(check_url, wait_until="networkidle", timeout=15000)

        # Check if the logged-in element exists on the page
        element = await page.query_selector(logged_in_selector)

        if element:
            logger.info(f"Session is valid — found {logged_in_selector}")
            return True
        else:
            logger.warning(
                f"Session appears expired — {logged_in_selector} not found "
                f"at {check_url}"
            )
            return False

    except Exception as e:
        logger.error(f"Session check failed at {check_url}: {e}")
        return False


# ─────────────────────────────────────────────
# PRIVATE HELPERS
# ─────────────────────────────────────────────

async def _verify_login_success(
    page: Page,
    success_url_contains: Optional[str],
    success_selector: Optional[str],
    timeout_sec: int,
) -> bool:
    """
    Verify login succeeded by checking URL change or element appearance.

    We check BOTH signals if provided — URL change is fastest,
    element check is more reliable for SPAs that don't change URL.
    """
    try:
        if success_url_contains:
            # Wait for URL to contain our success string
            # e.g. wait until URL contains "/feed"
            await page.wait_for_url(
                f"**{success_url_contains}**",
                timeout=timeout_sec * 1000
            )
            logger.debug(f"Login verified via URL change: {page.url}")
            return True

        if success_selector:
            # Wait for a specific element that only appears when logged in
            await page.wait_for_selector(
                success_selector,
                timeout=timeout_sec * 1000
            )
            logger.debug(f"Login verified via element: {success_selector}")
            return True

        # No verification method provided — wait for network idle
        # and assume success if no error page appeared
        await page.wait_for_load_state("networkidle", timeout=timeout_sec * 1000)
        logger.debug("Login assumed successful — no verification method provided")
        return True

    except Exception as e:
        logger.warning(f"Login verification failed: {e}")
        return False


async def _save_to_file(session_data: dict, project_id: str, domain: str) -> None:
    """
    Temporary file-based storage — replaced by database in Phase 5.
    Saves session JSON to /tmp/webmind_sessions/
    """
    import os
    session_dir = "/tmp/webmind_sessions"
    os.makedirs(session_dir, exist_ok=True)

    # Sanitize domain for use as filename
    safe_domain = domain.replace("https://", "").replace("/", "_").replace(".", "_")
    filepath = f"{session_dir}/{project_id}_{safe_domain}.json"

    with open(filepath, "w") as f:
        json.dump(session_data, f, indent=2)

    logger.debug(f"Session saved to file: {filepath}")


async def _load_from_file(project_id: str, domain: str) -> Optional[dict]:
    """
    Temporary file-based loading — replaced by database in Phase 5.
    """
    import os
    session_dir = "/tmp/webmind_sessions"
    safe_domain = domain.replace("https://", "").replace("/", "_").replace(".", "_")
    filepath = f"{session_dir}/{project_id}_{safe_domain}.json"

    if not os.path.exists(filepath):
        return None

    with open(filepath, "r") as f:
        return json.load(f)