"""Check the actual JSON/BVH downloads, local imports, editing and failure recovery."""

import argparse
import hashlib
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import numpy as np
from playwright.sync_api import sync_playwright

from motion_forge import Clip, bvh, load
from motion_forge.composition import compose
from motion_forge.rigging import mirror

from .check_diagnostics import verify
from .check_pairs import download
from .check_studio import local_file, positions, wait
from .check_viewer import serve
from .showcase import PLAN, material
from .viewer import package


def match(edited, source, seq, *, bvh_names=False, tol=1e-8):
    names = list(source.rig.names)
    if bvh_names:
        for tip in source.rig.ends:
            i = source.rig.index(tip)
            names[i] = source.rig.names[source.rig.parents[i]] + "__end"
    indices = [names.index(name) for name in edited.rig.names]
    assert len(names) == len(indices)
    x, q = source.fk()
    p, r = edited.fk()
    x = x[seq][:, indices]
    q = q[seq][:, indices]
    r = np.where((r * q).sum(-1, keepdims=True) < 0, -r, r)
    np.testing.assert_allclose(x, p, atol=tol, rtol=0)
    np.testing.assert_allclose(q, r, atol=tol, rtol=0)
    if not bvh_names:
        assert edited.sources == source.sources
        assert edited.contacts.keys() == source.contacts.keys()
        for key in source.contacts:
            np.testing.assert_array_equal(edited.contacts[key], source.contacts[key][seq])
    return float(abs(x - p).max())


def asset(page, folder, key, reference, original):
    page.evaluate(
        """key=>location.hash="motion="+key+"&first=3&last=99&mirror=1&reverse=1&speed=80&audit=1" """,
        key,
    )
    page.wait_for_function("key=>id===key && edits.mirror && !el('workspace').inert", arg=key)
    wait(page, key)
    assert page.input_value("#speed") == "80"
    take = download(page, "#save-json", folder)
    assert take.name == key + "-3-99-edit.json"
    clip = load(take)
    assert clip.fps == 48
    summary = verify(download(page, "#save-report", folder), clip, 0)
    peak = summary["peaks"]["angle_step_max_deg"]
    page.click("#check-angle_step_max_deg")
    assert page.input_value("#seek") == str(peak["source_frame"] + 1)
    assert page.is_visible("#marked")
    assert page.evaluate("marked.index") == clip.rig.index(peak["joint"])
    page.click("#return-check")
    assert page.evaluate("document.activeElement.id==='check-angle_step_max_deg'")
    pairs = [(x, "Right" + x[4:]) for x in reference.rig.names if x.startswith("Left")]
    error = match(clip, mirror(reference, pairs), slice(98, 1, -1))
    (tag,) = clip.meta["history"][-1]["assets"]
    assert tag["path"] == "assets/" + key + ".bvh"
    assert tag["sha256"] == hashlib.sha256(Path(tag["path"]).read_bytes()).hexdigest()

    # Reopen the actual download, then edit a second time from its new timebase.
    page.set_input_files("#file", take)
    wait(page, "")
    positions(page, clip)
    assert page.locator(".band").count() == len(clip.contacts)
    assert not any(page.is_visible(s) for s in ("#share", "#compare", "#units"))
    assert page.evaluate("""Object.keys(clip.doc.contacts).every(k=>bands.some(b=>
         b.name===k && b.mask.every((v,i)=>v===clip.doc.contacts[k][i])))""")
    page.check("#reverse")
    page.locator("#speed").press("ArrowRight")
    saved = load(download(page, "#save-json", folder))
    verify(download(page, "#save-report", folder), saved, None)
    page.fill("#floor", "0.025")
    verify(download(page, "#save-report", folder), saved, 0.025)
    assert abs(saved.fps - 50.4) < 1e-12 and saved.meta["history"][:-1] == clip.meta["history"]
    match(saved, clip, slice(None, None, -1), tol=1e-11)
    converted = load(download(page, "#save", folder))
    assert abs(converted.fps - saved.fps) < 1e-10
    match(converted, saved, slice(None), bvh_names=True, tol=1e-11)

    # Independently authored JSON, including rest rotations and inherited metadata.
    local_file(page, key + ".JSON", original)
    wait(page, "")
    assert page.input_value("#floor") == ""
    positions(page, reference)
    restored = load(download(page, "#save-json", folder))
    assert restored.meta["history"][:-1] == reference.meta["history"]
    for field, value in reference.meta.items():
        if field != "history":
            assert restored.meta[field] == value
    match(restored, reference, slice(None), tol=1e-11)
    return error


def local_inputs(page, folder, ref):
    requests = []
    page.on("request", lambda r: requests.append(r.url))
    data = ref.to_dict()
    name = "<b>untrusted</b>"
    data["rig"]["names"] = list(data["rig"]["names"])
    data["rig"]["names"][0] = name
    data["contacts"] = {name: [True] * len(ref), "LeftToeBase": data["contacts"]["LeftToeBase"]}
    data["sources"] = [{"id": "https://invalid.invalid/unused", "comment": "keep me"}]
    local_file(page, "private-file.json", json.dumps(data))
    wait(page, "")
    assert not page.locator("#bands b,#joint b").count()
    assert name in page.inner_text("#bands")
    page.check("#mirror")
    assert page.evaluate("bands.some(b=>b.name==='RightToeBase') && bands.length===2")
    current = download(page, "#save-json", folder)
    assert "private-file" not in current.read_text()
    assert set(load(current).contacts) == {"RightToeBase", name}
    for bad in ("", "{", '{"version":"motion-forge-plan/1"}', json.dumps({**data, "fps": 0})):
        local_file(page, "bad.json", bad)
        assert page.is_visible("#error")
        assert page.is_checked("#mirror") and page.is_enabled("#save-json")
        assert page.evaluate("!!clip.doc && local.name==='private-file.json'")
    sample = Path("tests/fixtures/branch.bvh").read_text()
    local_file(page, "private.bvh", sample)
    wait(page, "")
    assert page.is_disabled("#save-json") and not page.is_visible("#support")
    assert not page.is_visible("#save-report")
    assert "素材単位" in page.inner_text("#value")
    page.select_option("#unit", "0.01")
    assert "素材単位" not in page.inner_text("#value")
    scaled = download(page, "#save-json", folder)
    assert "private.bvh" not in scaled.read_text()
    measured = load(scaled)
    assert not measured.contacts
    verify(download(page, "#save-report", folder), measured, None)
    match(measured, bvh.loads(sample, scale=0.01), slice(None), bvh_names=True, tol=1e-11)
    assert load(download(page, "#save", folder)).root[0, 1] == bvh.loads(sample).root[0, 1]
    local_file(page, "another.bvh", sample)
    assert page.is_disabled("#save-json") and not page.input_value("#unit")
    assert not [url for url in requests if not url.startswith("blob:")]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chromium", default=shutil.which("chromium"))
    parser.add_argument("--zip", type=Path, help="also test the distributed JSONs directly")
    args = parser.parse_args()
    if args.zip:
        with ZipFile(args.zip) as z:
            source = {
                Path(f).stem: z.read(f).decode()
                for f in z.namelist()
                if f.startswith("json/") and f.endswith(".json")
            }
        refs = {k: Clip.from_dict(json.loads(v)) for k, v in source.items()}
    else:
        turn, _ = compose(json.loads(PLAN.read_text()))
        refs = material(turn)
        source = {k: json.dumps(v.to_dict()) for k, v in refs.items()}
    assert len(refs) == 14
    with TemporaryDirectory() as tmp, sync_playwright() as pw, serve(".") as url:
        folder = Path(tmp)
        path = folder / "studio.html"
        package(path, studio=True)
        browser = pw.chromium.launch(executable_path=args.chromium)
        for w, h in ((320, 568), (1366, 800)):
            mobile = w == 320
            page = browser.new_page(
                viewport=dict(width=w, height=h), is_mobile=mobile, has_touch=mobile
            )
            errors, requests = [], []
            page.on("pageerror", lambda e, errors=errors: errors.append(str(e)))
            page.on("request", lambda r, requests=requests: requests.append(r.url))
            page.set_default_timeout(10000)
            if mobile:
                page.context.set_offline(True)
                page.set_content(path.read_text())
            else:
                page.goto(url + "viewer/studio.html")
            wait(page, "walk_stop")
            delta = max(asset(page, folder, key, ref, source[key]) for key, ref in refs.items())
            local_inputs(page, folder, refs["walk_stop"])
            if mobile:
                assert not requests
            assert not errors, errors
            print(w, "px, 14 JSON / BVH round trips and recovery OK, max delta", delta, flush=True)
            page.close()
        browser.close()


if __name__ == "__main__":
    main()
