"""Play the actual pair test with synthetic responses. No ratings are collected."""

import argparse
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright

from motion_forge.authoring import ACTIONS

from .check_viewer import serve
from .ratings import summarize
from .viewer import package


def inspect(page, folder, desktop, keep=None):
    page.set_default_timeout(10000)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    if keep:
        page.screenshot(path=keep / "intro.png", full_page=True)

    def check_hidden():
        visible = page.inner_text("body")
        assert all(
            key not in visible and label not in visible for key, (_, label) in ACTIONS.items()
        )
        assert all(word not in visible for word in ("初期案", "改善案", "CMU", "実測"))
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

    check_hidden()
    page.click("#begin")
    page.wait_for_function("source.readyState>=2")
    page.click("#end")
    assert page.is_visible("#trial")
    page.once("dialog", lambda dialog: dialog.accept())
    page.click("#end")
    assert page.is_visible("#intro") and page.evaluate("answers===null")
    if desktop:
        page.check("#remember")
    page.click("#begin")
    original_order = page.evaluate("trials.map(t=>[t.item.id,t.pair])")
    for i in range(12):
        page.wait_for_function("source.readyState>=2")
        check_hidden()
        assert not page.is_visible("#answer")
        page.locator("#angle button").nth(i % 3).click()
        page.click("#watch")
        page.wait_for_function("!source.paused && source.currentTime>0.05")
        assert page.evaluate(
            "source.playbackRate===1 && source.videoWidth===1200 && source.videoHeight===900"
        )
        assert page.locator("#angle button").first.is_disabled()
        page.wait_for_function("source.ended && !form.hidden")
        assert page.is_hidden("#issue")
        if keep and i == 0:
            page.screenshot(path=keep / ("wide.png" if desktop else "phone.png"), full_page=True)
        if not i:
            page.click("#answer-link")
            assert page.evaluate("document.activeElement===byId('description')")
            page.click("#unknown")
            assert page.input_value("#description") == "不明"
            page.locator("#angle button").nth(2).click()
            page.click("#watch")
            page.wait_for_function("source.ended && watched.length===2")
        check_hidden()
        a, b = [canvas.bounding_box() for canvas in page.locator("canvas").all()]
        assert a["x"] < b["x"] if desktop else a["y"] < b["y"]
        # A control must render the exact same pixels. A pair can share the last pose.
        n1, n2, same, control = page.evaluate("""() => {
          const [a,b] = panels.map(c=>c.getImageData(0,0,400,300).data);
          const ink=p=>p.filter((v,i)=> i%4===0 && v<160).length;
          return [ink(a), ink(b), a.every((v,i)=>v===b[i]),trial.pair[0]===trial.pair[1]];
        }""")
        assert min(n1, n2) > 150 and (not control or same)
        # Text must be rendered literally even if it looks like HTML.
        sample = f"test <b>{i}</b>"
        page.fill("#description", sample)
        page.locator("input[name=preference]").nth(i % 3).check()
        page.locator("input[name=confidence]").nth(1).check()
        page.click("#submit")
        if desktop and i == 4:
            assert page.evaluate("JSON.parse(sessionStorage.getItem(key)).answers.length") == 5
            page.reload()
            check_hidden()
            assert not page.is_visible("#begin") and page.is_visible("#resume")
            assert "test <b>" not in page.inner_text("body")
            page.click("#resume")
            assert page.evaluate("trials.map(t=>[t.item.id,t.pair])") == original_order
            assert page.evaluate("answers.length") == 5
    if desktop:
        assert page.evaluate("sessionStorage.getItem(key)===null")
    assert page.is_visible("#finish") and page.locator("#reveal b").count() == 0
    with page.expect_download() as d:
        page.click("#export")
    path = folder / "synthetic.json"
    d.value.save_as(path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["protocol"] == "motion-forge-review/1"
    rows = payload["answers"]
    totals = summarize([payload])
    text = page.text_content("#totals")
    by_choice = totals["preferences_by_action"].values()
    for key, label in (("A", "A"), ("B", "B"), ("unsure", "差は不明")):
        assert f"{label} {sum(counts[key] for counts in by_choice)}" in text
    assert totals["sessions"] == 1 and "test <b>" not in json.dumps(totals)
    assert len(rows) == 12
    assert {r["action"] for r in rows if r["pair"] in ("AB", "BA")} == set(ACTIONS)
    assert all(x["action"] != y["action"] for x, y in zip(rows[:-1], rows[1:], strict=True))
    for pair, count in {"AB": 5, "BA": 5, "AA": 1, "BB": 1}.items():
        assert sum(r["pair"] == pair for r in rows) == count
    for i, row in enumerate(rows):
        assert row["description"] == f"test <b>{i}</b>" and row["confidence"] == "medium"
        assert row["preference"] == ["1", "unsure", "2"][i % 3]
        assert row["views"] == (
            ["front", "oblique"] if not i else [["front"], ["side"], ["oblique"]][i % 3]
        )
    assert not errors, errors


def interrupted(page, url):
    page.set_default_timeout(8000)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(url)
    assert not page.is_checked("#remember")
    page.evaluate("sessionStorage.setItem(key,JSON.stringify({order:[[]]}))")
    page.reload()
    assert page.is_visible("#private") and page.is_visible("#begin")
    assert page.evaluate("sessionStorage.getItem(key)===null")
    pattern = "**/media/*.mp4"
    page.route(pattern, lambda route: route.abort())
    page.click("#begin")
    page.wait_for_selector("#retry")
    page.unroute(pattern)
    page.click("#retry")
    page.wait_for_function("source.readyState>=2 && byId('issue').hidden")
    page.click("#watch")
    page.wait_for_function("source.currentTime>.2")
    page.click("#watch")
    assert page.evaluate("source.paused && form.hidden")
    page.locator("#angle button").first.click()
    assert page.evaluate("source.currentTime===0 && watched.length===0")
    page.click("#watch")
    page.wait_for_function("source.ended && !form.hidden")
    page.fill("#description", "   ")
    page.locator("input[name=preference]").nth(1).check()
    page.locator("input[name=confidence]").first.check()
    page.click("#submit")
    assert page.evaluate("answers.length===0")
    page.click("#unknown")
    page.click("#submit")
    assert page.evaluate("answers.length===1 && sessionStorage.getItem(key)===null")
    page.reload()
    assert page.is_hidden("#resume")
    page.check("#remember")
    page.click("#begin")
    page.click("#watch")
    page.wait_for_function("source.ended && !form.hidden")
    page.click("#unknown")
    page.locator("input[name=preference]").nth(1).check()
    page.locator("input[name=confidence]").first.check()
    page.click("#submit")
    assert page.evaluate("sessionStorage.getItem(key)!==null")
    page.once("dialog", lambda d: d.accept())
    page.click("#end")
    assert page.evaluate("sessionStorage.getItem(key)===null")
    assert not errors, errors


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--chromium", default=shutil.which("chromium"))
    p.add_argument("--screenshots", type=Path)
    args = p.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as tmp, sync_playwright() as pw, serve() as url:
        folder = Path(tmp)
        path = folder / "test.html"
        package(path, review=True)
        browser = pw.chromium.launch(executable_path=args.chromium)
        for width, height in ((390, 844), (1366, 800)):
            page = browser.new_page(viewport=dict(width=width, height=height))
            if width < 600:
                page.set_content(path.read_text(encoding="utf-8"))
            else:
                page.goto(url + "review.html")
            inspect(page, folder, width > 625, args.screenshots)
            print(width, "12 synthetic entries and 13 normal-speed playbacks checked", flush=True)
            page.close()
        page = browser.new_page(
            viewport=dict(width=320, height=640), has_touch=True, is_mobile=True
        )
        interrupted(page, url + "review.html")
        print("320 retry, pause, validation, memory only and session cancellation OK")
        page.close()
        browser.close()


if __name__ == "__main__":
    main()
