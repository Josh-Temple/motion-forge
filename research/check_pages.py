"""Run public-path checks against the exact local tree to be uploaded to Pages."""

import argparse
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright

from .check_flow import check
from .check_viewer import ready, serve
from .handoff import verify_archive
from .pages import BLEND, BUNDLE, REEL, inspect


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
    for path in (BLEND, REEL, BUNDLE):
        with page.expect_download() as saved:
            page.click(f'#files a[href="{path}"]')
        target = tmp / Path(path).name
        assert saved.value.suggested_filename == target.name
        saved.value.save_as(target)
        assert target.read_bytes() == (root / path).read_bytes()
        if path == BUNDLE:
            verify_archive(target)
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
            print("Pages path, downloads, review, both sequences and multiped links OK")


if __name__ == "__main__":
    main()
