import asyncio
import random
import time
import requests
from playwright.async_api import async_playwright

NTFY_TOPIC = "prateek-bms-dec21-tickets"

# Run continuously for 5 hours 40 minutes (340 mins) before handing off to the next GitHub job
MAX_RUNTIME_SECONDS = 340 * 60

TARGETS = [
    {
        "movie": "Avengers: Doomsday (English)",
        "venue": "PVR: Superplex Mall Of India, Noida",
        "format_tag": "PXL",
        "url": "https://in.bookmyshow.com/movies/national-capital-region-ncr/avengers-doomsday/buytickets/ET00526366/20261221?etCodes=*&language=english&refEventCode=ET00526366",
        "found": False
    },
    {
        "movie": "Dune: Part Three (English)",
        "venue": "PVR IMAX with Laser, Priya: Delhi",
        "format_tag": "IMAX",
        "url": "https://in.bookmyshow.com/movies/national-capital-region-ncr/dune-part-three/buytickets/ET00526290/20261221?etCodes=ET00526290&language=english&refEventCode=ET00526290",
        "found": False
    }
]

def send_ntfy(target, times):
    title = f"TICKETS LIVE: {target['movie']}"
    body = (
        f"{target['venue']} ({target['format_tag']}) is LIVE for Mon, 21 Dec!\n"
        f"Shows: {', '.join(times)}\n"
        f"Tap to book: {target['url']}"
    )
    resp = requests.post(
        f"https://ntfy.sh/{NTFY_TOPIC}",
        data=body.encode("utf-8"),
        headers={
            "Title": title,
            "Priority": "urgent",
            "Tags": "ticket,rotating_light",
            "Click": target["url"]
        },
        timeout=15
    )
    print(f"📲 Alert sent! Status: {resp.status_code}", flush=True)

async def main():
    start_time = time.time()
    print("🚀 Starting real-time BookMyShow monitor (checking every ~50s)...", flush=True)

    async with async_playwright() as p:
        while (time.time() - start_time) < MAX_RUNTIME_SECONDS:
            browser = None
            try:
                browser = await p.chromium.launch(
                    headless=True,
                    args=["--no-sandbox", "--disable-blink-features=AutomationControlled"]
                )
                context = await browser.new_context(
                    user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
                    viewport={"width": 1440, "height": 900},
                    locale="en-IN",
                    timezone_id="Asia/Kolkata"
                )
                page = await context.new_page()

                for target in TARGETS:
                    if target["found"]:
                        continue

                    print(f"Checking {target['movie']} -> {target['venue']} [{target['format_tag']}]...", flush=True)
                    await page.goto(target["url"], wait_until="domcontentloaded", timeout=35000)
                    await page.wait_for_timeout(4500)

                    current_url = page.url
                    body_text = await page.inner_text("body")

                    if "just a moment" in body_text.lower() or "verify you are human" in body_text.lower():
                        print(f"⚠️ Cloudflare challenge hit on {target['movie']}. Will retry.", flush=True)
                        continue

                    if "20261221" not in current_url:
                        print(f"Dec 21 not active yet for {target['movie']}", flush=True)
                        continue

                    result = await page.evaluate(
                        """([venueName, formatTag]) => {
                            const elements = Array.from(document.querySelectorAll('li, div'));
                            for (const el of elements) {
                                const txt = el.innerText || '';
                                if (txt.includes(venueName) && txt.length < 1500) {
                                    if (txt.toUpperCase().includes(formatTag.toUpperCase())) {
                                        const times = txt.match(/\\b\\d{2}:\\d{2}\\s?(?:AM|PM)\\b/gi) || [];
                                        if (times.length > 0) {
                                            return { matched: true, times: [...new Set(times)] };
                                        }
                                    }
                                }
                            }
                            return { matched: false, times: [] };
                        }""",
                        [target["venue"], target["format_tag"]]
                    )

                    if result["matched"]:
                        target["found"] = True
                        print(f"🚨 MATCH FOUND! {target['venue']} ({target['format_tag']}): {result['times']}", flush=True)
                        send_ntfy(target, result["times"])
                    else:
                        print(f"Dec 21 open, waiting for {target['venue']} ({target['format_tag']})...", flush=True)

            except Exception as e:
                print(f"Cycle error: {e}", flush=True)
            finally:
                if browser:
                    try:
                        await browser.close()
                    except Exception:
                        pass

            if all(t["found"] for t in TARGETS):
                print("✅ Both tickets found! Exiting real-time loop.", flush=True)
                break

            sleep_sec = random.randint(45, 65)
            print(f"Sleeping {sleep_sec}s...", flush=True)
            await asyncio.sleep(sleep_sec)

    print("⏱️ Session window reached — handing off to next runner.", flush=True)

if __name__ == "__main__":
    asyncio.run(main())
