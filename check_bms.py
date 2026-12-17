import asyncio
import json
import random
import subprocess
import time
from datetime import datetime, timezone, timedelta
import requests
from playwright.async_api import async_playwright

NTFY_TOPIC = "prateek-bms-dec21-tickets"
MAX_RUNTIME_SECONDS = 340 * 60
IST = timezone(timedelta(hours=5, minutes=30))

TARGETS = [
    {
        "movie": "Avengers: Doomsday (English)",
        "venue": "PVR: Superplex Mall Of India, Noida",
        "format_tag": "PXL",
        "url": "https://in.bookmyshow.com/movies/national-capital-region-ncr/avengers-doomsday/buytickets/ET00526366/20261221?etCodes=*&language=english&refEventCode=ET00526366",
        "found": False,
        "status": "Initializing...",
        "last_checked": "--:--:--"
    },
    {
        "movie": "Dune: Part Three (English)",
        "venue": "PVR IMAX with Laser, Priya: Delhi",
        "format_tag": "IMAX",
        "url": "https://in.bookmyshow.com/movies/national-capital-region-ncr/dune-part-three/buytickets/ET00526290/20261221?etCodes=ET00526290&language=english&refEventCode=ET00526290",
        "found": False,
        "status": "Initializing...",
        "last_checked": "--:--:--"
    }
]

LOGS = []

def log(msg):
    now_str = datetime.now(IST).strftime("%I:%M:%S %p")
    line = f"[{now_str}] {msg}"
    print(line, flush=True)
    LOGS.insert(0, line)
    del LOGS[30:]

def push_dashboard_status():
    try:
        payload = {
            "updated_at": datetime.now(IST).strftime("%I:%M:%S %p"),
            "targets": TARGETS,
            "logs": LOGS
        }
        with open("status.json", "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
        subprocess.run(["git", "config", "user.name", "BMS Cloud Bot"], check=False)
        subprocess.run(["git", "config", "user.email", "bot@users.noreply.github.com"], check=False)
        subprocess.run(["git", "add", "status.json"], check=False)
        subprocess.run(["git", "commit", "-m", "chore: update tracker status [skip ci]"], check=False)
        subprocess.run(["git", "pull", "--rebase", "origin", "main"], check=False)
        subprocess.run(["git", "push", "origin", "main"], check=False)
    except Exception as e:
        print(f"Dashboard sync error: {e}", flush=True)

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
    log(f"📲 Alert sent! Status: {resp.status_code}")

async def main():
    start_time = time.time()
    log("🚀 Starting real-time BookMyShow monitor (checking every ~55s)...")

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

                    log(f"Checking {target['movie']} -> {target['venue']} [{target['format_tag']}]...")
                    await page.goto(target["url"], wait_until="domcontentloaded", timeout=35000)
                    await page.wait_for_timeout(4500)

                    now_str = datetime.now(IST).strftime("%I:%M:%S %p")
                    target["last_checked"] = now_str
                    current_url = page.url
                    body_text = await page.inner_text("body")

                    if "just a moment" in body_text.lower() or "verify you are human" in body_text.lower():
                        target["status"] = "Cloudflare challenge hit — retrying next cycle"
                        log(f"⚠️ Cloudflare challenge hit on {target['movie']}.")
                        continue

                    if "20261221" not in current_url:
                        target["status"] = f"Dec 21 not active yet for {target['movie']}"
                        log(target["status"])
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
                        target["status"] = f"LIVE! Shows: {', '.join(result['times'])}"
                        log(f"🚨 MATCH FOUND! {target['venue']} ({target['format_tag']}): {result['times']}")
                        send_ntfy(target, result["times"])
                    else:
                        target["status"] = f"Dec 21 page open, waiting for {target['venue']} ({target['format_tag']})"
                        log(target["status"])

            except Exception as e:
                log(f"Cycle error: {e}")
            finally:
                if browser:
                    try:
                        await browser.close()
                    except Exception:
                        pass

            push_dashboard_status()

            if all(t["found"] for t in TARGETS):
                log("✅ Both tickets found! Exiting real-time loop.")
                break

            sleep_sec = random.randint(45, 65)
            log(f"Sleeping {sleep_sec}s before next check...")
            await asyncio.sleep(sleep_sec)

if __name__ == "__main__":
    asyncio.run(main())
