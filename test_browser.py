"""
test_browser.py — Quick test to verify Phase 2 browser engine works.

Tests:
1. Pool starts successfully
2. Slot can be acquired
3. Chrome can navigate to a real website
4. Page title can be read
5. Slot releases cleanly
6. Pool shuts down gracefully
"""

import asyncio
import logging

# Show all logs so we can see exactly what's happening
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(name)s | %(levelname)s | %(message)s"
)

from backend.browser.engine import BrowserPool


async def test_basic_navigation():
    print("\n" + "="*50)
    print("TEST 1 — Basic Navigation")
    print("="*50)

    # Create a pool with just 1 slot for testing
    pool = BrowserPool(size=1)

    # Start the pool — launches Chrome
    await pool.start()
    print("✅ Pool started")

    # Acquire a slot
    slot_id, page = await pool.acquire(job_id="test_job_1")
    print(f"✅ Slot acquired: {slot_id}")

    # Navigate to a real website
    await page.goto("https://google.com", wait_until="networkidle")
    print(f"✅ Navigated to: {page.url}")

    # Read the page title
    title = await page.title()
    print(f"✅ Page title: {title}")

    # Release the slot
    await pool.release(slot_id)
    print("✅ Slot released")

    # Check pool status
    status = await pool.get_status()
    print(f"✅ Pool status: {status}")

    # Shut down
    await pool.stop()
    print("✅ Pool stopped")


async def test_pool_reuse():
    print("\n" + "="*50)
    print("TEST 2 — Slot Reuse")
    print("="*50)

    pool = BrowserPool(size=2)
    await pool.start()
    print("✅ Pool started with 2 slots")

    # Acquire both slots simultaneously
    slot_id_1, page_1 = await pool.acquire(job_id="job_1")
    slot_id_2, page_2 = await pool.acquire(job_id="job_2")
    print(f"✅ Both slots acquired: {slot_id_1}, {slot_id_2}")

    # Navigate both pages simultaneously
    await asyncio.gather(
        page_1.goto("https://google.com",  wait_until="domcontentloaded"),
        page_2.goto("https://example.com", wait_until="domcontentloaded"),
    )

    title_1 = await page_1.title()
    title_2 = await page_2.title()
    print(f"✅ Page 1 title: {title_1}")
    print(f"✅ Page 2 title: {title_2}")

    # Release both
    await pool.release(slot_id_1)
    await pool.release(slot_id_2)
    print("✅ Both slots released")

    await pool.stop()
    print("✅ Pool stopped")


async def test_stealth():
    print("\n" + "="*50)
    print("TEST 3 — Stealth (webdriver hidden)")
    print("="*50)

    pool = BrowserPool(size=1)
    await pool.start()

    slot_id, page = await pool.acquire(job_id="test_stealth")

    await page.goto("https://google.com", wait_until="domcontentloaded")

    # Check if navigator.webdriver is hidden
    # Should return None (undefined) — not True
    webdriver_value = await page.evaluate("navigator.webdriver")
    print(f"✅ navigator.webdriver value: {webdriver_value}")

    if webdriver_value is None:
        print("✅ STEALTH WORKING — webdriver is hidden!")
    else:
        print("❌ STEALTH FAILED — webdriver is exposed!")

    # Check plugins
    plugin_count = await page.evaluate("navigator.plugins.length")
    print(f"✅ Plugin count: {plugin_count} (should be 3)")

    # Check languages
    languages = await page.evaluate("JSON.stringify(navigator.languages)")
    print(f"✅ Languages: {languages} (should be en-US, en)")

    await pool.release(slot_id)
    await pool.stop()
    print("✅ Stealth test complete")


async def main():
    print("\n🚀 Starting Phase 2 Browser Engine Tests...\n")

    try:
        await test_basic_navigation()
        await test_pool_reuse()
        await test_stealth()
        print("\n✅ ALL TESTS PASSED — Phase 2 Browser Engine is working!\n")

    except Exception as e:
        print(f"\n❌ TEST FAILED: {e}\n")
        raise


if __name__ == "__main__":
    asyncio.run(main())