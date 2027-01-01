"""Run public-path checks against the exact local tree to be uploaded to Pages."""

import argparse
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright

from .check_flow import check
from .check_pairs import both, download, joined
from .check_viewer import ready, serve
from .handoff import verify_archive
from .pages import BLEND, BUNDLE, POSTURE, REEL, inspect
from .posture_kit import verify as verify_kit


def downloads(page, root, url, tmp):
    errors = []
    requests = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("request", lambda r: requests.append(r.url))
    page.goto(url)
    ready(page)
    assert not any("/downloads/" in address for address in requests)
    page.click("#files summary")
    assert not any("/downloads/" in address for address in requests)
    for path in (BLEND, REEL, BUNDLE, POSTURE):
        with page.expect_download() as saved:
            page.click(f'#files a[href="{path}"]')
        target = tmp / Path(path).name
        assert saved.value.suggested_filename == target.name
        saved.value.save_as(target)
        assert target.read_bytes() == (root / path).read_bytes()
        if path == BUNDLE:
            verify_archive(target)
        elif path == POSTURE:
            verify_kit(target)
    page.click('.top a[href="review.html"]')
    page.click("#begin")
    page.wait_for_function("source.readyState>=2")
    page.click("#watch")
    page.wait_for_function("source.ended && !form.hidden")
    page.once("dialog", lambda dialog: dialog.accept())
    page.click("#end")
    page.click('.top a[href="index.html"]')
    ready(page)
    page.click("#sequence summary")
    page.click("#edit-sequence")
    page.wait_for_function("id==='sequence' && !!clip")
    page.click("#compare")
    page.wait_for_function("el('sequence').open && el('sample').readyState>=1")
    for key, section, count in (
        ("tripod", "tripod", 6),
        ("quadruped", "tripod", 4),
        ("turn_run", "turn_run", 2),
    ):
        if not page.locator("#" + section).evaluate("node=>node.open"):
            page.click(f"#{section} summary")
        page.click(f'#{section} a[href*="studio.html#motion={key}"]')
        page.wait_for_function("key=>id===key && !!clip && !el('workspace').inert", arg=key)
        assert page.locator("#bands .band").count() == count
        assert page.is_checked("#follow")
        if count == 2:
            assert page.input_value("#seek") == "314"
        else:
            assert page.is_disabled("#yaw")
        page.click("#compare")
        page.wait_for_function(
            "section=>el(section).open && el(section).querySelector('video').readyState>=1",
            arg=section,
        )
    assert not any("/pairs/" in address for address in requests)
    page.click("#stitch")
    joined(page, "walk_stop", "run_brake")
    version = page.get_attribute("body", "data-revision")[:12]
    assert [r for r in requests if "/pairs/" in r] == [url + "pairs/walk_stop.json?v=" + version]
    page.tap("#duet")
    both(page)
    page.tap("#peak-auto")
    page.tap("#shrink")
    page.tap("#fixed-join")
    joined(page, "walk_stop", "run_brake", "fixed")
    page.tap("#join-analysis summary")
    plan = json.loads(download(page, "#save-plan", tmp).read_text("utf-8"))
    assert plan["overlap_s"] == 0.3 and plan["steps"] == [
        {"action": "walk_stop"},
        {"action": "run_brake"},
    ]
    sample = json.loads(download(page, "#save-json", tmp).read_text("utf-8"))
    record = sample["meta"]["history"][-1]
    assert record["join_before_edits"]["plan"] == plan
    assert sample["version"] == "motion-forge/1" and len(sample["contacts"]) == 2
    assert [a["revision"] for a in record["assets"]] == [
        page.get_attribute("body", "data-revision")
    ] * 2
    page.click("#compare")
    ready(page)
    page.click("#metrics summary")
    page.click("#audit-link")
    page.wait_for_selector("#check-angle_step_max_deg")
    page.fill("#floor", "-0.012")
    page.click("#share")
    share = page.input_value("#address")
    assert "audit=1&floor=-0.012" in share
    page.keyboard.press("Escape")
    page.goto(share)
    page.reload()
    page.wait_for_function(
        "typeof checkResult!=='undefined' && checkResult?.floor_m===-0.012 && !el('workspace').inert"
    )
    report = json.loads(download(page, "#save-report", tmp).read_text("utf-8"))
    assert report["floor_m"] == -0.012 and report["version"] == "motion-forge-check/1"
    page.click("#compare")
    ready(page)
    page.check("#mask")
    assert not page.is_visible("#stitch") and page.get_attribute("#stitch", "href") == "studio.html"
    assert (
        not page.is_visible("#audit-link")
        and page.get_attribute("#audit-link", "href") == "studio.html"
    )
    page.uncheck("#mask")
    if not page.evaluate("el('metrics').open"):
        page.click("#metrics summary")
    page.click('#metrics a[href*="sit_rise"]')
    page.wait_for_function("typeof duo!=='undefined' && duo?.turns && frame===146")
    assert page.evaluate("edits.rotations.length===10 && yaw===90 && id==='sit_rise'")
    page.tap("#shrink")
    page.tap("#share")
    share = page.input_value("#address")
    assert share.startswith(url + "studio.html#") and "pose=1" in share
    page.keyboard.press("Escape")
    page.goto(share)
    page.reload()
    page.wait_for_function("typeof edits!=='undefined' && edits?.rotations.length===10")
    assert page.evaluate("frame===146 && !el('scope').open")
    sample = json.loads(download(page, "#save-json", tmp).read_text("utf-8"))
    assert len(sample["meta"]["history"][-1]["rotations_before_edits"]) == 10
    assert not [r for r in requests if r.startswith("http") and not r.startswith(url)]
    assert not errors, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--chromium", default=shutil.which("chromium"))
    args = parser.parse_args()
    root = args.root.resolve()
    print(inspect(root), "bytes", flush=True)
    with TemporaryDirectory() as temp, sync_playwright() as pw:
        tmp = Path(temp)
        # Serve the project prefix only. An accidental absolute URL cannot find files at /.
        (tmp / "motion-forge").symlink_to(root, target_is_directory=True)
        with serve(tmp) as base:
            url = base + "motion-forge/"
            browser = pw.chromium.launch(executable_path=args.chromium)
            check(browser, url, tmp, complete=True)
            page = browser.new_page(
                viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True
            )
            page.set_default_timeout(10000)
            downloads(page, root, url, tmp)
            browser.close()
            print("Pages path, four downloads, review, joins, multipeds and posture links OK")


if __name__ == "__main__":
    main()
