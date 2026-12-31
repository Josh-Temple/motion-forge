"""Run public-path checks against the exact local tree to be uploaded to Pages."""

import argparse
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright

from .check_flow import check
from .check_viewer import ready, serve
from .pages import BLEND, REEL, inspect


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
    for path in (BLEND, REEL):
        with page.expect_download() as saved:
            page.click(f'#files a[href="{path}"]')
        target = tmp / Path(path).name
        assert saved.value.suggested_filename == target.name
        saved.value.save_as(target)
        assert target.read_bytes() == (root / path).read_bytes()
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
            print("Pages project path, on-demand downloads, review and sequence OK")


if __name__ == "__main__":
    main()
