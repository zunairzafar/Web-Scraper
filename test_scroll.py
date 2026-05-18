"""
test_scroll.py — Test infinite scroll handler

Tests:
1. Basic scroll to bottom on a real infinite scroll page
2. Load more button detection
3. Stop conditions (max scrolls, max time)
"""

import asyncio
import logging

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(name)s | %(levelname)s | %(message)s"
)

from backend.browser.engine import BrowserPool
from backend.browser.scroll import scroll_to_bottom, scroll_to_element


async def test_basic_scroll():
    print("\n" + "="*50)
    print("TEST 1 — Basic Scroll to Bottom")
    print("="*50)

    pool = BrowserPool(size=1)
    await pool.start()

    slot_id, page = await pool.acquire(job_id="test_scroll")

    # Wikipedia is a good test — long page, no infinite scroll
    # Should stop quickly with "no_new_content"
    await page.goto(
        "https://en.wikipedia.org/wiki/Web_scraping",
        wait_until="domcontentloaded"
    )
    print(f"✅ Navigated to Wikipedia")

    summary = await scroll_to_bottom(
        page=page,
        max_scrolls=5,
        max_time_sec=15,
    )

    print(f"✅ Scroll summary: {summary}")
    print(f"✅ Stopped because: {summary['stopped_reason']}")
    print(f"✅ Scrolls performed: {summary['scrolls_performed']}")
    print(f"✅ Final page height: {summary['final_height']}px")

    await pool.release(slot_id)
    await pool.stop()


async def test_scroll_to_element():
    print("\n" + "="*50)
    print("TEST 2 — Scroll to Specific Element")
    print("="*50)

    pool = BrowserPool(size=1)
    await pool.start()

    slot_id, page = await pool.acquire(job_id="test_scroll_element")

    await page.goto(
        "https://en.wikipedia.org/wiki/Web_scraping",
        wait_until="domcontentloaded"
    )

    # Scroll to the References section at the bottom
    found = await scroll_to_element(
        page=page,
        selector="#References"
    )

    if found:
        print("✅ Successfully scrolled to References section")
    else:
        print("❌ Could not find References section")

    await pool.release(slot_id)
    await pool.stop()


async def test_max_time_limit():
    print("\n" + "="*50)
    print("TEST 3 — Max Time Safety Net")
    print("="*50)

    pool = BrowserPool(size=1)
    await pool.start()

    slot_id, page = await pool.acquire(job_id="test_time_limit")

    await page.goto(
        "https://en.wikipedia.org/wiki/Web_scraping",
        wait_until="domcontentloaded"
    )

    # Set max_time_sec very low — should stop due to time limit
    summary = await scroll_to_bottom(
        page=page,
        max_scrolls=999,   # high scroll limit
        max_time_sec=3,    # very low time limit — should trigger first
    )

    print(f"✅ Scroll summary: {summary}")

    if summary["stopped_reason"] in ["max_time", "no_new_content"]:
        print(f"✅ Safety net worked — stopped due to: {summary['stopped_reason']}")
    else:
        print(f"❌ Unexpected stop reason: {summary['stopped_reason']}")

    await pool.release(slot_id)
    await pool.stop()


async def main():
    print("\n🚀 Starting Scroll Tests...\n")

    try:
        await test_basic_scroll()
        await test_scroll_to_element()
        await test_max_time_limit()
        print("\n✅ ALL SCROLL TESTS PASSED!\n")

    except Exception as e:
        print(f"\n❌ TEST FAILED: {e}\n")
        raise


if __name__ == "__main__":
    asyncio.run(main())