"""Check turn previews, shared edits, both exports and protected contacts through Chromium."""

import argparse
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit

import numpy as np
from playwright.sync_api import sync_playwright

from motion_forge import load
from motion_forge.authoring import generate
from motion_forge.posture import rotate_window
from motion_forge.rigging import mirror

from .check_diagnostics import verify
from .check_exchange import match
from .check_pairs import download, joined
from .check_studio import local_file, wait
from .check_viewer import serve
from .posture import apply
from .viewer import package


def link(page, fragment):
    prev = page.evaluate("clip && clip.joints.length")
    assert prev
    page.evaluate("s=>{ window.previousLoad=loader; location.hash=s; }", fragment)
    page.wait_for_function("loader!==window.previousLoad && !el('workspace').inert")


def compare(page, original, edited):
    page.wait_for_function("duo?.turns && el('scope').open")
    assert page.evaluate("""() => {
        const p=el('peer'),d=el('scope');
        return p.width===pose.width && p.height===pose.height && p.width>110 &&
          p.height>100 && d.scrollWidth<=d.clientWidth && d.scrollHeight<=d.clientHeight &&
          duo.speed===edits.speed && duo.reverse===edits.reverse &&
          duo.first===edits.first && duo.last===edits.last &&
          el('play').getBoundingClientRect().bottom<=innerHeight;
    }""")
    both = page.evaluate("duo.shots.map(s=>s.map(r=>Array.from(r)))")
    for points, c in zip(both, (original, edited), strict=True):
        xyz = c.fk()[0]
        np.testing.assert_allclose(np.array(points).reshape(xyz.shape), xyz, atol=1e-9, rtol=0)
    page.click("#peak-auto")
    assert page.evaluate("frame===duo.at && pose.toDataURL()!==el('peer').toDataURL()")
    page.click("#play")
    page.wait_for_function("player!==null && frame!==duo.at")
    page.keyboard.press("Escape")
    assert page.evaluate(
        "!duo && !home && player===null && document.activeElement===el('turn-compare')"
    )


def check(page, folder):
    plans = json.loads(Path("examples/posture.json").read_text())
    deltas = []
    for action, keys in plans.items():
        expected = apply(generate(action), keys, "quintic")
        original = generate(action)
        seq = slice(None)
        k = 147 if action == "sit_rise" else 56
        link(page, f"motion={action}&pose=1&frame={k}&view=side&compare=1&audit=1")
        wait(page, action)
        assert page.input_value("#seek") == str(k)
        compare(page, original, expected)
        for selector in ("#save-json", "#save"):
            saved = load(download(page, selector, folder))
            deltas.append(match(saved, expected, seq, bvh_names=selector == "#save"))
            if selector == "#save-json":
                verify(download(page, "#save-report", folder), saved, 0)
                assert len(saved.meta["history"][-1]["rotations_before_edits"]) == len(keys)
        page.click("#turn-list summary")
        page.locator("#turn-rows button").first.click()
        page.fill("#turn-value", "0")
        assert page.is_disabled("#turn-add")
        page.fill("#turn-value", "17")
        page.click("#turn-add")
        assert page.evaluate("edits.rotations[0].degrees===17")
        page.click("#undo")
        assert page.evaluate("edits.rotations[0].degrees") == keys[0][2]
        page.click("#redo")
        assert page.evaluate("edits.rotations[0].degrees===17")
        page.click("#turn-clear")
        assert page.evaluate("!edits.rotations.length")
        page.click("#turn-example")
        compare(page, original, expected)
        page.click("#undo")
        assert page.evaluate("!edits.rotations.length")

    link(
        page,
        "motion=walk_stop&turns=1&frame=64&first=24&last=110&reverse=1&mirror=1&speed=80&audit=1",
    )
    wait(page, "walk_stop")
    page.wait_for_selector("#turn-start")
    page.select_option("#turn-joint", "Hips")
    assert "支持中" in page.inner_text("#turn-error") and page.is_disabled("#turn-add")
    page.select_option("#turn-joint", "LeftArm")
    page.select_option("#turn-axis", "Z")
    page.fill("#turn-value", "-22")
    page.fill("#turn-start", "30")
    page.fill("#turn-peak", "55")
    page.fill("#turn-end", "100")
    page.click("#turn-add")
    assert page.evaluate("frame===54 && edits.rotations.length===1")
    page.click("#turn-form summary")
    page.select_option("#turn-joint", "LeftArm")
    page.select_option("#turn-axis", "X")
    page.fill("#turn-value", "30")
    page.fill("#turn-start", "34")
    page.fill("#turn-peak", "59")
    page.fill("#turn-end", "90")
    page.click("#turn-add")
    page.click("#share")
    fragment = urlsplit(page.input_value("#address")).fragment
    assert parse_qs(fragment)["rot"] == ["LeftArm.Z.-22.30.55.100", "LeftArm.X.30.34.59.90"], (
        fragment
    )
    page.keyboard.press("Escape")
    state = page.evaluate("edits")
    link(page, fragment)
    wait(page, "walk_stop")
    assert page.evaluate("edits") == state
    c = generate("walk_stop")
    expected = rotate_window(
        rotate_window(c, "LeftArm", "Z", -22, 29, 54, 100), "LeftArm", "X", 30, 33, 58, 90
    )
    pairs = [(n, "Right" + n[4:]) for n in c.rig.names if n.startswith("Left")]
    expected = mirror(expected, pairs)
    page.click("#turn-compare")
    compare(page, mirror(c, pairs), expected)
    saved = load(download(page, "#save-json", folder))
    assert saved.fps == 48
    deltas.append(match(saved, expected, slice(109, 22, -1)))
    verify(download(page, "#save-report", folder), saved, 0)
    deltas.append(
        match(load(download(page, "#save", folder)), expected, slice(109, 22, -1), bvh_names=True)
    )
    page.click("#turn-list summary")
    page.locator("#turn-rows button").last.click()
    assert page.evaluate("edits.rotations.length===1")
    page.click("#undo")
    assert page.evaluate("edits") == state

    local_file(page, "private.json", json.dumps(c.to_dict()))
    wait(page, "")
    assert page.is_hidden("#share")
    page.click("#turns > summary")
    page.select_option("#turn-joint", "Hips")
    assert page.is_disabled("#turn-add")
    page.select_option("#turn-joint", "Head")
    page.click("#turn-add")
    local = load(download(page, "#save-json", folder))
    assert len(local.meta["history"][-1]["rotations_before_edits"]) == 1
    assert "private" not in json.dumps(local.to_dict())
    sample = Path("tests/fixtures/branch.bvh").read_text("utf8")
    local_file(page, "private.bvh", sample)
    page.click("#turns > summary")
    assert page.is_hidden("#turn-form") and page.is_hidden("#share")
    link(page, "motion=tripod&turns=1")
    wait(page, "tripod")
    page.select_option("#turn-joint", "Body")
    assert page.is_disabled("#turn-add") and "支持中" in page.inner_text("#turn-error")
    for bad in ("pose=1", "rot=Hips.X.4.1.20.55", "rot=bad", "rot=Head.Y.90.1.2.3&rot=???"):
        link(page, "motion=walk_stop&" + bad)
        assert page.is_visible("#error") and page.evaluate("!edits.rotations.length")
    link(page, "motion=walk_stop&next=run_brake&rot=Head.Y.20.110.150.191")
    joined(page, "walk_stop", "run_brake")
    assert page.evaluate("edits.rotations.length===1")
    page.click("#turn-compare")
    page.wait_for_function("duo?.turns && el('scope').open")
    page.click("#shrink")
    assert page.is_visible("#join-area")
    page.click("#duet")
    assert page.evaluate("!duo.turns && duo.speed===1")
    page.click("#shrink")
    assert page.evaluate("edits.rotations.length===1")
    return max(deltas)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--chromium", default=shutil.which("chromium"))
    p.add_argument("--site", type=Path)
    args = p.parse_args()
    with (
        TemporaryDirectory() as temp,
        sync_playwright() as pw,
        serve(args.site.parent if args.site else ".") as base,
    ):
        folder = Path(temp)
        path = folder / "studio.html"
        package(path, studio=True)
        browser = pw.chromium.launch(executable_path=args.chromium)
        for w, h, portable in [(320, 568, True), (390, 844, False), (1366, 800, False)]:
            page = browser.new_page(
                viewport=dict(width=w, height=h), is_mobile=w < 800, has_touch=w < 800
            )
            errors = []
            page.on("pageerror", lambda e, errors=errors: errors.append(str(e)))
            page.set_default_timeout(10000)
            if portable:
                page.context.set_offline(True)
                page.set_content(path.read_text("utf8"))
            else:
                page.goto(base + (args.site.name if args.site else "viewer") + "/studio.html")
            wait(page, "walk_stop")
            result = check(page, folder)
            assert not errors, errors
            print(
                w,
                "offline" if portable else "served",
                "poses, comparisons and exports OK",
                result,
                flush=True,
            )
            page.close()
        browser.close()


if __name__ == "__main__":
    main()
