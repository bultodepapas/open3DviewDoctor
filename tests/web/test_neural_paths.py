"""Run the archived synthetic Neural 21 comparison without a server or study."""

from pathlib import Path

DEMO = Path(__file__).resolve().parents[2] / (
    "experiments/spine-lab/variational/support-results/explorer.html"
)


def test_paired_samples_and_guide_controls(chrome):
    page = chrome.new_page(offline=True, has_touch=True)
    errors = []
    page.on("pageerror", lambda error: errors.append(error.message))
    try:
        page.goto(DEMO.as_uri())
        page.locator("#review").wait_for(timeout=15000)
        assert "Synthetic" in page.locator("#notice").inner_text()
        page.select_option("#path", "merged")
        page.click("#isolate")
        assert page.locator("#opacity").is_disabled()
        model = page.locator("#model")
        first = model.screenshot()
        page.check("#truth")
        assert model.screenshot() != first
        page.click("#points")
        assert page.locator("#truth").is_hidden()
        assert page.locator("#points").get_attribute("aria-pressed") == "true"
        images = page.locator("figure img")
        old = images.evaluate_all("imgs => imgs.map(i => i.src)")
        before = model.screenshot()
        page.click("#next")
        updated = images.evaluate_all("imgs => imgs.map(i => i.src)")
        assert len(updated) == 2 and all(a != b for a, b in zip(old, updated, strict=True))
        assert model.screenshot() != before
        page.locator("#pair").press("End")
        assert page.locator("#next").is_disabled()
        page.uncheck("#marks")
        assert page.locator("figure i:visible").count() == 0
        page.click("#reset")
        assert page.locator("#opacity").is_enabled()
        for lang in ("en", "es"):
            assert page.locator("html").get_attribute("lang") == lang
            for width in (320, 390, 768, 1440):
                page.set_viewport_size({"width": width, "height": 850})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                assert page.evaluate("""() => Array.from(document.querySelectorAll(
                    'button, select, label, input[type=range]'
                )).every(el => !el.offsetHeight || el.getBoundingClientRect().height >= 44)""")
            page.click("#language")
        assert not errors
    finally:
        page.close()
