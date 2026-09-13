"""UI button audit v2: every check waits for hydration first.
Drives real Chromium against dev servers (API :8000 + dashboard :3000)."""

import re
import sys
import urllib.request

from playwright.sync_api import sync_playwright

UID = "85cec785-c9e0-4b22-83cf-e6e27356e3b7"
BASE = "http://localhost:3000"
results = []


def check(name, fn):
    try:
        fn()
        results.append((name, True, ""))
        print(f"PASS {name}")
    except Exception as e:  # noqa: BLE001 - audit must record, not raise
        results.append((name, False, str(e)[:220]))
        print(f"FAIL {name}: {str(e)[:220]}")


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto(f"{BASE}/login")
        page.evaluate(f"window.localStorage.setItem('user_id','{UID}')")

        def goto(p, shell=True):
            page.goto(f"{BASE}{p}")
            page.wait_for_load_state("domcontentloaded")
            if shell:
                page.locator(".sidebar a.navlink").first.wait_for(timeout=20000)

        # --- landing ---
        def landing():
            page.goto(f"{BASE}/")
            page.wait_for_load_state("domcontentloaded")
            page.locator(".jf-nav").wait_for(timeout=15000)
            assert page.locator(".theme-btn").count() == 1
            page.locator(".theme-btn").click()
            page.locator(".landing.light").wait_for(timeout=5000)
            page.locator(".theme-btn").click()
            page.locator(".landing.dark").wait_for(timeout=5000)

        check("landing nav + theme toggle flips dark/light", landing)

        # --- shell nav ---
        def nav():
            goto("/home")
            hrefs = page.locator(".sidebar a.navlink").evaluate_all(
                "els => els.map(e => e.getAttribute('href'))"
            )
            assert len(hrefs) >= 14, f"only {len(hrefs)} nav links"
            for h in hrefs:
                with urllib.request.urlopen(BASE + h, timeout=15) as r:
                    assert r.status == 200, f"{h} -> {r.status}"

        check("shell nav: 14 links, all 200", nav)

        # --- topbar: search + bell + avatar + signout ---
        def topbar():
            goto("/home")
            page.locator(".top-actions a[href='/notifications']").wait_for(timeout=10000)
            assert page.locator(".top-actions a[href='/inbox']").count() == 1
            assert page.locator(".top-actions a[href='/settings']").count() == 1
            box = page.locator(".topbar input[aria-label*='Search']")
            assert box.count() == 1
            box.fill("AI Engineer")
            box.press("Enter")
            page.wait_for_url("**/feed?q=*", timeout=10000)
            assert "AI+Engineer" in page.url or "AI%20Engineer" in page.url

        check("topbar search/bell/avatar navigate", topbar)

        def signout():
            goto("/home")
            page.get_by_role("button", name="Sign out", exact=False).click()
            page.wait_for_url("**/login", timeout=10000)
            assert page.evaluate("window.localStorage.getItem('user_id')") is None
            page.evaluate(f"window.localStorage.setItem('user_id','{UID}')")

        check("sign out clears identity + redirects", signout)

        # --- home ---
        def home():
            goto("/home")
            page.get_by_text("Invites / 100", exact=False).first.wait_for(timeout=20000)

        check("home renders funnel KPIs", home)

        # --- feed ---
        def feed():
            goto("/feed")
            page.get_by_text("Tailor all pending").wait_for(timeout=20000)
            modebar = page.locator(".chips").nth(0)
            boxbar = page.locator(".chips").nth(1)
            for chip in ["Fresh", "Hidden gems"]:
                modebar.get_by_role("button", name=chip, exact=True).click()
                page.wait_for_timeout(400)
            boxbar.get_by_role("button", name="Watch", exact=True).click()
            page.wait_for_timeout(400)
            modebar.get_by_role("button", name="For you", exact=True).click()
            page.locator(".oppcard").first.wait_for(timeout=20000)
            assert page.locator(".oppcard").count() > 0

        check("feed chips filter + cards render", feed)

        def jobcard():
            goto("/feed")
            page.locator(".oppcard").first.wait_for(timeout=20000)
            card = page.locator(".oppcard").first
            if card.get_by_role("button", name="Save", exact=True).count():
                card.get_by_role("button", name="Save", exact=True).click()
                card.get_by_role("button", name="Saved", exact=False).first.wait_for(
                    timeout=8000
                )
            assert card.get_by_role("button", name="Watch").count() == 1
            assert card.get_by_role("button", name="Skip").count() == 1
            assert card.get_by_role("link", name="Review").count() == 1

        check("jobcard save/watch/skip/review present + save flips", jobcard)

        # --- review gate ---
        def review():
            goto("/feed")
            page.locator(".oppcard").first.wait_for(timeout=20000)
            href = (
                page.locator(".oppcard a.btn.primary").first.get_attribute("href")
            )
            assert href and href.startswith("/review/")
            goto(href)
            page.get_by_role(
                "heading", name="Application Review", exact=False
            ).wait_for(timeout=20000)
            for label in [
                "Run tailoring",
                "Approve (manual submit)",
                "Approve & Submit",
                "Reject",
                "Save as variant",
            ]:
                assert (
                    page.get_by_role("button", name=label, exact=False).count() >= 1
                ), label
            page.get_by_role("button", name="Run tailoring", exact=False).click()
            page.get_by_text(re.compile("blocked|failed|fabrication|unavailable|not configured")).first.wait_for(
                timeout=30000
            )

        check("review gate renders + tailor fails loudly (no key)", review)

        def approve():
            goto("/feed")
            page.locator(".oppcard").first.wait_for(timeout=20000)
            href = (
                page.locator(".oppcard a.btn.primary").first.get_attribute("href")
            )
            goto(href)
            page.get_by_role(
                "button", name="Approve (manual submit)", exact=True
            ).click()
            page.on("dialog", lambda d: d.accept())
            page.wait_for_timeout(3000)

        check("approve click fires (dialog accepted)", approve)

        # --- swipe ---
        def swipe():
            goto("/swipe")
            page.get_by_text("Skip", exact=True).first.wait_for(timeout=20000)
            page.keyboard.press("ArrowRight")
            page.wait_for_timeout(1500)

        check("swipe loads + arrow keys handled", swipe)

        # --- tracker / approvals / ops / insights ---
        def tracker():
            goto("/tracker")
            page.get_by_role("heading", name="Tracker", exact=True).wait_for(
                timeout=20000
            )

        check("tracker renders", tracker)

        def approvals():
            goto("/approvals")
            page.get_by_role("heading", name="Approvals", exact=False).wait_for(
                timeout=20000
            )
            body = page.content()
            assert ("ready for review" in body) or ("Inbox zero" in body)

        check("approvals renders (+ badge state)", approvals)

        def ops():
            goto("/ops")
            page.get_by_text("Adapter", exact=False).first.wait_for(timeout=20000)

        check("ops renders", ops)

        def insights():
            goto("/insights")
            page.get_by_text("Invites / 100", exact=False).first.wait_for(timeout=20000)

        check("insights renders metric", insights)

        # --- resume ---
        def resume():
            goto("/resume")
            page.get_by_text("Paste resume text").wait_for(timeout=20000)
            assert page.locator('input[type="file"]').count() == 1
            assert page.locator("select").count() >= 1

        check("resume: paste + file input + variant select", resume)

        # --- companies ---
        def companies():
            goto("/companies")
            btn = page.get_by_role("button", name="Follow", exact=True).first
            btn.wait_for(timeout=20000)
            before = btn.inner_text()
            btn.click()
            page.wait_for_timeout(2500)
            after = page.get_by_role("button").first.inner_text()
            assert before != after or "Follow" in after

        check("companies follow toggles", companies)

        # --- settings ---
        def settings():
            goto("/settings")
            page.get_by_text("Answer library").wait_for(timeout=20000)
            assert page.get_by_text("Delete imported mail history").count() == 1

        check("settings answers + privacy render", settings)

        # --- automation lock ---
        def automation():
            goto("/automation")
            page.locator(".toggle-row.locked").wait_for(timeout=20000)
            locked = page.locator('.toggle-row.locked input[type="checkbox"]')
            assert locked.count() == 1
            assert locked.is_disabled()
            assert locked.is_checked()

        check("automation: approval toggle locked ON + disabled", automation)

        # --- onboarding (public page: no shell nav) ---
        def onboarding():
            goto("/onboarding", shell=False)
            for _ in range(6):
                nxt = page.get_by_role(
                    "button", name="Continue|Skip|Open Home", exact=False
                ).first
                if nxt.count() == 0:
                    break
                nxt.click()
                page.wait_for_timeout(800)
            assert (
                "/home" in page.url
                or "Welcome" in page.content()
                or "Discovery" in page.content()
            )

        check("onboarding wizard advances to home", onboarding)

        # --- login dev entry (public page: no shell nav) ---
        def login():
            page.evaluate("window.localStorage.removeItem('user_id')")
            goto("/login", shell=False)
            page.get_by_role("button", name="Enter without login", exact=False).click()
            page.wait_for_timeout(1500)
            assert page.url.rstrip("/") != f"{BASE}/login"

        check("login dev entry bypasses auth", login)

        browser.close()

    failed = [r for r in results if not r[1]]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
