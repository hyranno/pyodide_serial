"""Step 9: run the phase 1 checks on the main thread with PyScript, in headless browsers.

Usage, from the repository root:

    uv run python prototype/browser/run_pyscript.py                 # Chromium and Firefox
    uv run python prototype/browser/run_pyscript.py chromium --no-build
    uv run python prototype/browser/run_pyscript.py moz-firefox   # a released Firefox

Builds the prototype's wheel, serves prototype/ on localhost in this process and opens
prototype/pyscript/index.html (main.py run asynchronously, PyScript's default) and
sync.html (async="false"). Clicks the button of step 3 and then the buttons that run the checks from
event handlers. The page gets the same fake navigator.serial as run.py; Python uses the mock port.

Some steps check that run_sync fails where it is expected to (sync event handlers, async="false"):
they pass when it fails as expected.
Exits with 1 if a check fails in Chromium; Firefox is recorded only.
"""

import argparse
import shutil
import subprocess
import sys
import tempfile
import time

from playwright.sync_api import sync_playwright
from run import FAKE_SERIAL_JS, PROTOTYPE, launch, log, serve, summarize

DONE = "BROWSER CHECKS DONE"
HANDLERS = {
    "py-click": "#py-click-check",
    "@when": "#when-check",
    "py-click async def": "#py-click-async-check",
    "@when async def": "#when-async-check",
}


def build():
    subprocess.run(["uv", "build", "--wheel", "-o", "dist", "."], cwd=PROTOTYPE, check=True)


def run_page(browser, name, url, timeout):
    context = browser.new_context()
    context.add_init_script(FAKE_SERIAL_JS)
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    console = []
    page.on(
        "console", lambda m: console.append(f"{m.type}: {m.text}") if m.type == "error" else None
    )
    clicks = 0
    log(f"[{name}] opening {url}")
    page.goto(url)
    deadline = time.monotonic() + timeout
    last = None
    pending = dict(HANDLERS)
    while time.monotonic() < deadline:
        button = page.locator("button[data-id^='webserial-proto-']:enabled")
        if button.count():
            log(f"[{name}] clicking the button of step 3")
            button.first.click()
            clicks += 1
        text = page.locator("#log").inner_text()
        lines = text.strip().splitlines()
        if lines and lines[-1] != last:
            last = lines[-1]
            log(f"[{name}] {last[:120]}")
        if DONE in text:
            how = next(iter(pending), None)
            if how is None:
                break
            if f"HANDLER DONE {how}" in text:
                pending.pop(how)
            elif page.locator(f"{HANDLERS[how]}:enabled").count() and f"clicked {how}" not in (
                page.evaluate("window.runnerClicked ?? ''")
            ):
                log(f"[{name}] clicking the {how} button")
                page.locator(HANDLERS[how]).click()
                page.evaluate(
                    f"window.runnerClicked = (window.runnerClicked ?? '') + 'clicked {how};'"
                )
        page.wait_for_timeout(500)
    else:
        log(f"[{name}] timed out after {timeout:.0f} s")
    text = page.locator("#log").inner_text()
    context.close()
    return [text], errors + console, clicks


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("browsers", nargs="*", default=["chromium", "firefox"])
    parser.add_argument("--no-build", action="store_true", help="use the built wheel")
    parser.add_argument("--timeout", type=float, default=300, help="seconds per page")
    parser.add_argument("--executable", help="the browser's executable (one browser only)")
    args = parser.parse_args()
    if args.executable and len(args.browsers) != 1:
        parser.error("--executable needs exactly one browser")

    if not args.no_build:
        build()
    server, base_url = serve(PROTOTYPE)
    results = {}
    with sync_playwright() as playwright:
        for name in args.browsers:
            home = tempfile.mkdtemp(prefix="run-browser-home-")
            env = {"HOME": home} if "firefox" in name else None
            try:
                browser = launch(playwright, name, args.executable, env)
                for mode, query in [("async", "index.html"), ("sync", "sync.html")]:
                    label = f"{name} {mode}"
                    url = f"{base_url}/pyscript/{query}"
                    try:
                        outputs, errors, clicks = run_page(browser, label, url, args.timeout)
                        results[label] = summarize(label, browser.version, outputs, errors, clicks)
                    except Exception as e:
                        print(f"\n===== {label}: could not run: {type(e).__name__}: {e}")
                        results[label] = False
                browser.close()
            except Exception as e:  # e.g. a browser that is not installed
                print(f"\n===== {name}: could not run: {type(e).__name__}: {e}")
                results[name] = False
            finally:
                shutil.rmtree(home, ignore_errors=True)
    server.shutdown()

    print("\n===== result =====")
    for label, ok in results.items():
        required = label.startswith("chromium")
        print(f"  {label}: {'PASS' if ok else 'FAIL'}{'' if required else ' (recorded only)'}")
    failed = [label for label, ok in results.items() if label.startswith("chromium") and not ok]
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
