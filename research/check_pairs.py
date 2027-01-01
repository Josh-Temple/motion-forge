"""Verify every reviewed join through real browser downloads, plus touch and recovery paths."""

import argparse
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

import numpy as np
from playwright.sync_api import sync_playwright

from motion_forge import load
from motion_forge.authoring import ACTIONS, generate
from motion_forge.composition import compose

from .check_diagnostics import verify
from .check_studio import wait
from .check_viewer import serve
from .pair_bank import chosen_rows, replay
from .viewer import package


def joined(page, first, second, method="auto"):
    page.wait_for_function(
        """([a,b,m])=>typeof pair!=='undefined' && pair &&
           pair.first===a && pair.second===b && pair.method===m &&
           !el('workspace').inert && !el('assembly').hidden""",
        arg=[first, second, method],
    )
    assert not page.is_visible("#error")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")


def download(page, selector, folder):
    with page.expect_download() as pending:
        page.click(selector)
    file = pending.value
    dest = folder / file.suggested_filename
    file.save_as(dest)
    return dest


def compare(actual, expected):
    indices = [expected.rig.index(name) for name in actual.rig.names]
    assert len(actual) == len(expected) and abs(actual.fps - 60) < 1e-8
    coords, q = actual.fk()
    xyz, rotation = expected.fk()
    wanted = xyz[:, indices]
    ref = rotation[:, indices]
    q = np.where((q * ref).sum(axis=-1, keepdims=True) < 0, -q, q)
    np.testing.assert_allclose(q, ref, atol=1e-8, rtol=0)
    np.testing.assert_allclose(coords, wanted, atol=5e-8, rtol=0)
    return float(abs(coords - wanted).max())


def fit(page):
    assert page.evaluate("""() => {
        const {clientWidth:w,clientHeight:h,scrollWidth:sw,scrollHeight:sh} = el('scope');
        return sw<=w && sh<=h && ['play','seek','shrink','back','forward','pose'].every(id=>{
            const r=el(id).getBoundingClientRect();
            return r.top>=0 && r.left>=0 && r.right<=innerWidth && r.bottom<=innerHeight;
        });
    }""")
    if page.is_visible("#peer"):
        assert page.evaluate("""() => {
            const peer=el("peer");
            return peer.width===pose.width && peer.height===pose.height &&
                peer.width>120 && peer.height>120 && duo.speed===1 && !duo.reverse;
        }""")


def both(page):
    # The two inspector panes always use fixed then auto and the same absolute clock.
    fit(page)
    assert page.evaluate("""() => {
        const fixed=pair.method==='fixed' ? points : otherPoints;
        const auto=pair.method==='auto' ? points : otherPoints;
        return duo.markers.every((j,i)=>j>=0 && clip.joints[j].name===pair.variants[i].joint) &&
          pair.variants.every(v=>v.at>=duo.first && v.at<=duo.last) &&
          [fixed,auto].every((src,i)=>src.slice(duo.first,duo.last+1).every((row,t)=>
            row.every((x,j)=>x===duo.shots[i][duo.first+t][j])));
    }""")


def all_pairs(page, folder):
    clips = {k: generate(k) for k in ACTIONS}
    page.click("#audit summary")
    page.wait_for_selector("#save-report")
    total, split, worst = 0, 0, 0.0
    for i, ((first, second), base, chosen, _) in enumerate(chosen_rows(), 1):
        page.evaluate("([a,b])=>choosePair(a,b)", [first, second])
        joined(page, first, second)
        assert page.is_disabled("#fixed-join") == (base == chosen)
        assert page.is_visible("#duet") == (base != chosen)
        if base != chosen:
            page.click("#duet")
            both(page)
            page.click("#shrink")
            split += 1
        previous = page.evaluate("({frame,camera})")
        for row in [chosen] if base == chosen else [chosen, base]:
            if row is not chosen:
                page.click("#fixed-join")
                joined(page, first, second, "fixed")
                assert page.evaluate("({frame,camera})") == previous
            expected = replay(row, clips)
            actual = load(download(page, "#save", folder))
            worst = max(worst, compare(actual, expected))
            common = load(download(page, "#save-json", folder))
            verify(download(page, "#save-report", folder), common, 0)
            worst = max(worst, compare(common, expected))
            assert common.sources == expected.sources
            assert common.contacts.keys() == expected.contacts.keys()
            for key in expected.contacts:
                np.testing.assert_array_equal(common.contacts[key], expected.contacts[key])
            info = common.meta["history"][-1]["join_before_edits"]
            assert info["overlap_frames"] == int(row["overlap"])
            assert info["plan"]["steps"] == [{"action": first}, {"action": second}]
            assert info["plan"]["overlap_s"] == ("auto" if row is chosen else 0.3)
            assert info["warnings"] == page.evaluate("pair.data.warnings")
            # Compare the displayed joint positions with the actual BVH written by the browser.
            samples = page.evaluate("""() => [0,pair.start,pair.data.at,pair.stop-1,points.length-1]
                .map(i=>[i,Array.from(points[i])])""")
            coords = actual.fk()[0]
            for n, flat in samples:
                np.testing.assert_allclose(flat, coords[n].ravel(), rtol=0, atol=1e-10)
            total += 1
        if i % 18 == 0:
            print(i, "pairs,", total, "BVH + JSON, worst position delta", worst, flush=True)
    assert total == 151 and split == 61


def controls(page, folder, *, mobile):
    def press(selector):
        if mobile:
            page.tap(selector)
        else:
            page.click(selector)

    wait(page, "walk_stop")
    press("#expand")
    fit(page)
    page.keyboard.press("ArrowRight")
    assert page.input_value("#seek") == "2"
    page.keyboard.press("Escape")
    assert page.evaluate("!home && !el('scope').open && document.activeElement===el('expand')")
    press("#combine")
    joined(page, "walk_stop", "run_brake")
    assert page.input_value("#seek") == "134"
    assert page.is_visible("#join-area") and "1.09" in page.inner_text("#difference")
    press("#duet")
    both(page)
    # Capture the original shots to check isolation from the selected take's edits.
    page.evaluate("window.preEdit = JSON.stringify(duo.shots)")
    assert page.evaluate("frame===duo.first && frame===pair.start-30")
    press("#play")
    page.wait_for_function("player!==null && frame>=duo.first+3")
    press("#peak-fixed")
    assert page.evaluate("player===null && frame===pair.variants[0].at")
    assert page.locator("#peak-fixed").get_attribute("aria-current") == "true"
    assert page.evaluate("pose.toDataURL()!==el('peer').toDataURL()")
    press("#peak-auto")
    assert page.evaluate("frame===pair.variants[1].at")
    page.locator("#seek").press("End")
    assert page.evaluate("frame===duo.last && frame===pair.stop+29")
    press("#forward")
    assert page.evaluate("frame===duo.last")
    press("#back")
    assert page.evaluate("frame===duo.last-1")
    press("#shrink")
    assert page.evaluate("!duo && !home && frame===pair.stop+28 && +el('seek').min===1")
    press("#join-analysis summary")
    press("#join-peak")
    assert page.evaluate(
        "frame===pair.data.at && clip.joints[el('joint').value].name===pair.data.joint"
    )
    press("#to-join")
    assert page.evaluate("frame===pair.start")
    press("#fixed-join")
    joined(page, "walk_stop", "run_brake", "fixed")
    assert "急変" in page.inner_text("#caution")
    assert page.input_value("#seek") == "134"
    page.check("#mirror")
    page.check("#reverse")
    press("#in")
    page.locator("#speed").press("ArrowRight")
    before = page.evaluate("JSON.stringify(edits)")
    press("#duet")
    fit(page)
    assert page.evaluate("JSON.stringify(duo.shots)===window.preEdit && duo.speed===1")
    page.keyboard.press("Escape")
    assert page.evaluate("JSON.stringify(edits)") == before
    press("#reset")
    press("#auto-join")
    joined(page, "walk_stop", "run_brake")
    press("#swap")
    joined(page, "run_brake", "walk_stop")
    page.select_option("#left-motion", "pickup")
    joined(page, "pickup", "walk_stop")
    page.select_option("#right-motion", "carry")
    joined(page, "pickup", "carry")
    assert "持ち物" in page.inner_text("#caution")
    path = download(page, "#save-plan", folder)
    expected, audit = compose(json.loads(path.read_text("utf-8")))
    assert "no_prop_constraint_across_actions" in audit["warnings"]
    compare(load(download(page, "#save", folder)), expected)
    press("#join-analysis summary")
    page.check("#mirror")
    press("#in")
    page.locator("#speed").press("ArrowRight")
    before = page.evaluate("({edits,frame})")
    press("#share")
    share = page.input_value("#address")
    assert "motion=pickup" in share and "next=carry" in share and "method=auto" in share
    page.keyboard.press("Escape")
    press("#unpair")
    page.wait_for_function("!pair && id==='pickup' && !el('workspace').inert")
    page.evaluate("hash=>location.hash=hash", urlsplit(share).fragment)
    joined(page, "pickup", "carry")
    assert page.evaluate("({edits,frame})") == before
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    press("#unpair")
    page.wait_for_function("!pair && id==='pickup' && !el('workspace').inert")
    page.select_option("#motion", "walk_stop")
    wait(page, "walk_stop")
    press("#combine")
    joined(page, "walk_stop", "run_brake")
    page.select_option("#right-motion", "jump_land")
    joined(page, "walk_stop", "jump_land")
    assert page.is_disabled("#fixed-join")
    assert not page.is_visible("#duet")
    press("#expand")
    page.evaluate("hash=>location.hash=hash", "motion=notice_turn&next=../../outside")
    page.wait_for_function("id==='notice_turn' && !pair && !el('workspace').inert")
    assert page.evaluate("!home && !el('scope').open && el('workspace').contains(el('stage'))")


def recover(page, url):
    pattern = "**/pairs/walk_stop.json*"
    page.route(pattern, lambda route: route.abort())
    page.goto(url + "studio.html")
    wait(page, "walk_stop")
    page.click("#combine")
    page.wait_for_selector("#error", state="visible")
    assert page.evaluate("!pair && !el('workspace').inert && clip.rows.length===169")
    page.unroute(pattern)
    page.click("#retry")
    joined(page, "walk_stop", "run_brake")
    page.evaluate("""() => {choosePair('carry','weary'); choosePair('sit_rise','pickup');
        choosePair('walk_stop','notice_turn')}""")
    joined(page, "walk_stop", "notice_turn")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chromium", default=shutil.which("chromium"))
    parser.add_argument("--all", action="store_true", help="download all 151 takes in both formats")
    args = parser.parse_args()
    with TemporaryDirectory() as tmp, sync_playwright() as pw, serve(".") as base:
        folder = Path(tmp)
        url = base + "viewer/"
        portable = folder / "studio.html"
        package(portable, studio=True)
        browser = pw.chromium.launch(executable_path=args.chromium)
        for w, h in ((390, 844), (320, 568), (568, 320), (844, 390), (1366, 800)):
            is_mobile = w <= 900
            offline = w in (320, 844)
            page = browser.new_page(
                viewport=dict(width=w, height=h), is_mobile=is_mobile, has_touch=is_mobile
            )
            page.set_default_timeout(9000)
            errors, network = [], []
            page.on("pageerror", lambda e, errors=errors: errors.append(str(e)))
            page.on("request", lambda req, network=network: network.append(req.url))
            if offline:
                page.context.set_offline(True)
                page.set_content(portable.read_text("utf-8"))
            else:
                page.goto(url + "studio.html")
            wait(page, "walk_stop")
            assert not [s for s in network if "/pairs/" in s]
            if w == 1366 and args.all:
                all_pairs(page, folder)
                assert len([s for s in network if "/pairs/" in s]) == 10
                page.reload()
            controls(page, folder, mobile=is_mobile)
            if offline:
                assert not network, network
            else:
                assert all(s.startswith(base) for s in network if s.startswith("http"))
                recover(page, url)
            assert not errors, errors
            print(w, "offline" if offline else "server", "OK", flush=True)
            page.close()
        browser.close()


if __name__ == "__main__":
    main()
