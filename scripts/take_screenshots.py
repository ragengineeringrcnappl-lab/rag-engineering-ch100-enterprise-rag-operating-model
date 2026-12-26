"""Captures screenshots of the running UI into docs/screenshots/ for the README.

Usage (stack running, UI on http://localhost:8209):
  pip install playwright && python -m playwright install chromium
  python scripts/take_screenshots.py
"""

from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://localhost:8209"
OUT = Path(__file__).resolve().parents[1] / "docs" / "screenshots"


def sign_in(page, user_id: str) -> None:
    page.select_option("select[aria-label='synthetic identity']", user_id)
    page.wait_for_selector(".signin .chip:not(.warn)", timeout=10000)
    page.wait_for_timeout(500)


def nav(page, label: str) -> None:
    page.locator(".nav-item", has_text=label).first.click()
    page.wait_for_timeout(800)


def shot(page, name: str) -> None:
    # The sidebar is sticky at 100vh, so grow the viewport to the page height before a full-page capture.
    page.wait_for_timeout(900)
    height = page.evaluate("document.documentElement.scrollHeight")
    page.set_viewport_size({"width": 1440, "height": max(900, height)})
    page.wait_for_timeout(300)
    page.screenshot(path=str(OUT / name), full_page=True)
    page.set_viewport_size({"width": 1440, "height": 900})
    print("saved", name)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.goto(BASE)
        sign_in(page, "store-lee")

        # Ask: an allowed, grounded question in the store operations product.
        nav(page, "Ask across domains")
        page.get_by_role("button", name="Ask", exact=True).click()
        page.wait_for_timeout(2500)
        shot(page, "01-ask-allowed.png")

        # Cross-domain probe: the same store manager asks the HR product.
        page.select_option("select[aria-label='probe target']", "hr")
        page.get_by_role("button", name="Send probe").click()
        page.wait_for_timeout(2500)
        shot(page, "02-ask-cross-domain-denied.png")

        sign_in(page, "plat-kim")
        nav(page, "Domains & lifecycle")
        shot(page, "03-domains-lifecycle.png")

        nav(page, "Sources & owners")
        shot(page, "04-sources-owners.png")

        nav(page, "Release gates")
        shot(page, "05-release-gates.png")

        nav(page, "SLOs & cost")
        shot(page, "06-slos-cost.png")

        nav(page, "Retirement")
        shot(page, "07-retirement.png")

        nav(page, "Governance & RACI")
        shot(page, "08-governance-raci.png")

        nav(page, "Audit trail")
        shot(page, "09-audit-trail.png")

        nav(page, "API reference")
        shot(page, "10-api-reference.png")

        nav(page, "About this Project")
        shot(page, "11-kb-about.png")

        nav(page, "Term Glossary")
        shot(page, "12-kb-glossary.png")

        nav(page, "Tools & Frameworks")
        shot(page, "13-kb-tools.png")

        nav(page, "Explain the Code")
        shot(page, "14-kb-code.png")

        nav(page, "Check My Understanding")
        shot(page, "15-check-understanding.png")
        browser.close()
        if errors:
            raise SystemExit(f"page errors: {errors}")


if __name__ == "__main__":
    main()
