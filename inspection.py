"""Independent Chromium acceptance checks for each candidate and the combined tree."""

from playwright.sync_api import sync_playwright


def inspect(folder, features, evidence):
    evidence.mkdir(parents=True)
    failures = []
    captures = []

    def check(condition, label):
        if not condition:
            failures.append(f"{width}px {label}")

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for width in (1280, 390):
            page = browser.new_page(viewport={"width": width, "height": 900})
            page.set_default_timeout(3000)
            page.on("pageerror", lambda err: failures.append(str(err)))
            page.on("console", lambda msg: failures.append(msg.text) if msg.type == "error" else None)
            page.goto((folder / "index.html").as_uri())
            cards = page.locator(".paper")
            total = cards.count()
            check(total >= 6, "baseline catalog")
            search = page.locator("#search")
            toggle = page.locator("#theme")
            check(search.count() == int("search" in features), "search scope")
            check(toggle.count() == int("theme" in features), "theme scope")

            def capture(label):
                check(page.evaluate("document.documentElement.scrollWidth <= innerWidth"),
                      f"{label} overflow")
                path = evidence / f"{width}-{label}.png"
                page.screenshot(path=path, full_page=True)
                captures.append(path.name)

            def focus():
                check(search.evaluate("""e => document.activeElement === e &&
                      getComputedStyle(e).outlineStyle !== 'none' &&
                      parseFloat(getComputedStyle(e).outlineWidth) >= 2"""), "focus")

            def matches(n):
                return cards.count() == n and page.locator("#count").inner_text().strip() == str(n)

            def background():
                return page.evaluate("getComputedStyle(document.body).backgroundColor")

            if "search" in features:
                page.keyboard.press("Tab")
                focus()
                search.fill(" dAo ")
                check(matches(3) and any("Mamba" in s for s in cards.all_text_contents()), "byline")
                page.locator("#grid").click()
                check(matches(3), "grid results")
                page.locator("#list").click()
                check(matches(3), "list results")
                search.fill("fLaShAtTeNtIoN")
                check(matches(2), "title")
                search.fill("no-such-paper-184")
                check(matches(0) and page.locator("#empty").is_visible(), "empty result")
                search.fill("")
                check(matches(total) and not page.locator("#empty").is_visible(), "clear")
                search.fill("dao")
                search.focus()
            capture("light")
            if "theme" in features:
                before = background()
                check(toggle.inner_text() == "Dark mode", "initial light")
                toggle.click()
                check(toggle.inner_text() == "Light mode" and background() != before,
                      "contrast and toggle")
                if "search" in features:
                    check(matches(3), "theme retained query")
                    page.keyboard.press("Shift+Tab")
                    focus()
                capture("dark")
                page.reload()
                check(toggle.inner_text() == "Light mode" and background() != before, "persist")
                toggle.click()
                check(background() == before, "restore light")
            page.close()
        browser.close()
    return dict(failures=failures, screenshots=captures)
