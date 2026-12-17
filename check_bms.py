import asyncio
import requests
from playwright.async_api import async_playwright

NTFY_TOPIC = "prateek-bms-dec21-tickets"

TARGETS = [
    {
        "movie": "Avengers: Doomsday (English)",
        "venue": "PVR: Superplex Mall Of India, Noida",
        "format_tag": "PXL",
        "url": "https://in.bookmyshow.com/movies/national-capital-region-ncr/avengers-doomsday/buytickets/ET00526366/20261221?etCodes=*&language=english&refEventCode=ET00526366"
    },
    {
        "movie": "Dune: Part Three (English)",
        "venue": "PVR IMAX with Laser, Priya: Delhi",
        "format_tag": "IMAX",
        "url": "https://in.bookmyshow.com/movies/national-capital-region-ncr/dune-part-three/buytickets/ET00526290/20261221?etCodes=ET00526290&language=english&refEventCode=ET00526290"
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
    print(f"📲 Alert sent! Status: {resp.status_code}")

async def main():
    async with async_playwright() as p:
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
            print(f"Checking {target['movie']} -> {target['venue']} [{target['format_tag']}]...")
            try:
                await page.goto(target["url"], wait_until="domcontentloaded", timeout=35000)
                await page.wait_for_timeout(5000)

                current_url = page.url
                body_text = await page.inner_text("body")

                if "just a moment" in body_text.lower() or "verify you are human" in body_text.lower():
                    print(f"⚠️ Cloudflare challenge hit on {target['movie']}.")
                    continue

                if "20261221" not in current_url:
                    print(f"Dec 21 not active yet for {target['movie']} (redirected to {current_url.split('?')[0]})")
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
                    print(f"🚨 MATCH FOUND! {target['venue']} ({target['format_tag']}): {result['times']}")
                    send_ntfy(target, result["times"])
                else:
                    print(f"Dec 21 open, waiting for {target['venue']} ({target['format_tag']})...")

            except Exception as e:
                print(f"Error checking {target['movie']}: {e}")

        await browser.close()

if __name__ == "__main__":
    asyncio.run(main())
