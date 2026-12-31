"""Exercise browser BVH editing, compare every position to Python and re-read the download."""

import argparse
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from playwright.sync_api import sync_playwright

from motion_forge import bvh
from motion_forge.multiped import example
from motion_forge.rigging import mirror

from .check_viewer import serve
from .viewer import ASSETS, package


def wait(page, key):
    page.wait_for_function(
        "key => id===key && clip && !el('workspace').inert && !el('workspace').hidden",
        arg=key,
    )
    assert not page.is_visible("#error")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")


def positions(page, original):
    expected = original.fk()[0]
    values = page.evaluate("points.map(row=>Array.from(row))")
    actual = np.array(values).reshape(expected.shape)
    np.testing.assert_allclose(actual, expected, rtol=0, atol=1e-10)
    return float(np.abs(actual - expected).max())


def inspect_download(page, tmp, name):
    original = bvh.loads(Path(f"assets/{name}.bvh").read_text("utf-8"))
    max_diff = positions(page, original)
    stop = len(original) - 3
    page.fill("#first", "4")
    page.locator("#first").press("Tab")
    page.fill("#last", str(stop))
    page.locator("#last").press("Tab")
    for _ in range(5):
        page.locator("#speed").press("ArrowRight")
    page.check("#mirror")
    page.check("#reverse")
    assert page.evaluate("[edits.first,edits.last,edits.speed,edits.mirror,edits.reverse]") == [
        3,
        stop - 1,
        1.25,
        True,
        True,
    ]
    pairs = [(x, x.replace("Left", "Right")) for x in original.rig.names if x.startswith("Left")]
    flipped = mirror(original, pairs)
    max_diff = max(max_diff, positions(page, flipped))
    with page.expect_download() as download:
        page.click("#save")
    assert download.value.suggested_filename == f"{name}-4-{stop}-edit.bvh"
    path = tmp / download.value.suggested_filename
    download.value.save_as(path)
    edited = bvh.loads(path.read_text("utf-8"))
    assert abs(edited.fps - 75) < 1e-8
    assert edited.rig.names == original.rig.names
    for actual, source in zip(edited.fk(), flipped.fk(), strict=True):
        expected = source[3:stop][::-1]
        if actual.shape[-1] == 4:
            # q and -q represent the same orientation.
            actual = np.where((actual * expected).sum(axis=-1, keepdims=True) < 0, -actual, actual)
        np.testing.assert_allclose(actual, expected, atol=1e-10, rtol=0)
    return max_diff


def local_file(page, name, text):
    page.set_input_files("#file", {"name": name, "mimeType": "text/plain", "buffer": text.encode()})
    page.wait_for_function("!el('workspace').inert")


def check_files(page):
    # External names and numbers do not participate in URL resolution or HTML markup.
    network = []
    page.on("request", lambda req: network.append(req.url))
    sample = Path("tests/fixtures/branch.bvh").read_text("utf-8")
    local_file(page, "branch.bvh", sample)
    wait(page, "")
    assert page.is_disabled("#mirror")
    positions(page, bvh.loads(sample))
    for invalid in (
        "",
        "bad",
        sample.replace("0 -45", "0 NaN"),
        sample.replace("Frames: 2", "Frames: 1"),
        sample.replace("A:joint", "B"),
        sample.replace("Zrotation", "Xrotation"),
        "0" * (4 * 1024 * 1024 + 1),
    ):
        local_file(page, "bad.bvh", invalid)
        assert page.is_visible("#error")
        positions(page, bvh.loads(sample))
    local_file(page, "<b>unsafe</b>.bvh", sample.replace("A:joint", "<b>unsafe</b>"))
    assert page.locator("#source b, #joint b").count() == 0
    assert "<b>unsafe</b>" in page.inner_text("#source")
    for legs in (2, 3):
        serialized = bvh.dumps(example(pairs=legs))
        local_file(page, "robot.bvh", serialized)
        wait(page, "")
        positions(page, bvh.loads(serialized))
    assert not network, network


def controls(page):
    page.click("#views button:nth-child(4)")
    assert page.is_disabled("#yaw")
    page.click("#views button:nth-child(2)")
    assert page.input_value("#yaw") == "90"
    page.check("#follow")
    page.select_option("#metric", "speed")
    page.select_option("#joint", "0")
    assert "m/s" in page.inner_text("#value")
    page.locator("#chart").click()
    assert abs(page.evaluate("frame-(clip.rows.length-1)/2")) < 2
    page.click("#in")
    page.locator("#seek").press("ArrowRight")
    page.click("#out")
    assert page.evaluate("edits.last-edits.first") == 1
    page.click("#undo")
    assert page.evaluate("edits.last===clip.rows.length-1")
    page.click("#redo")
    assert page.evaluate("edits.last-edits.first") == 1
    page.click("#reset")
    page.locator("#seek").press("Home")
    page.click("#play")
    page.wait_for_function("frame>3")
    page.click("#play")
    assert page.evaluate("player===null")
    page.click("#pose")
    page.keyboard.press("ArrowRight")
    page.uncheck("#repeat")
    page.check("#reverse")
    page.wait_for_function("player===null")
    page.click("#play")
    page.wait_for_function("player===null && frame===0")
    page.click("#reset")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chromium", default=shutil.which("chromium"))
    args = parser.parse_args()
    with TemporaryDirectory() as temp, sync_playwright() as pw, serve(".") as url:
        folder = Path(temp)
        path = folder / "studio.html"
        package(path, studio=True)
        browser = pw.chromium.launch(executable_path=args.chromium)
        for width, height in ((390, 844), (1366, 800), (320, 640), (844, 390)):
            portable = width in {320, 390}
            mobile = width <= 900
            page = browser.new_page(
                viewport=dict(width=width, height=height), is_mobile=mobile, has_touch=mobile
            )
            page.set_default_timeout(8000)
            errors = []
            page.on("pageerror", lambda e, errors=errors: errors.append(str(e)))
            if portable:
                page.context.set_offline(True)
                page.set_content(path.read_text("utf-8"))
                wait(page, "walk_stop")
            else:
                page.goto(url + "viewer/studio.html#motion=jump_land&frame=63&view=side")
                wait(page, "jump_land")
                assert page.input_value("#yaw") == "90" and page.input_value("#seek") == "63"
            controls(page)
            max_diff = 0.0
            for name in ASSETS if width in (390, 1366) else ["stumble"]:
                page.select_option("#motion", name)
                wait(page, name)
                max_diff = max(max_diff, inspect_download(page, folder, name))
            check_files(page)
            assert not errors, errors
            print(
                "portable" if portable else "directory",
                width,
                "OK, max FK delta",
                max_diff,
                flush=True,
            )
            page.close()
        browser.close()


if __name__ == "__main__":
    main()
