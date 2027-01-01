"""No network, browser or 3D application is required for tree and packaging checks."""

from pathlib import Path

import pytest

from research import pages
from research.viewer import ASSETS, package


def test_public_tree_allowlist_and_project_prefix(tmp_path, monkeypatch):
    def reel(movie, media):
        assert media.name == "media" and len(list(media.glob("*.mp4"))) == 16
        movie.parent.mkdir()
        movie.write_bytes(b"placeholder")

    def library(output, report, *, swing):
        assert swing and report is None
        output.write_bytes(b"placeholder")

    monkeypatch.setattr(pages.reel, "package", reel)
    monkeypatch.setattr(pages.library, "library", library)
    monkeypatch.setattr(pages.handoff, "package", lambda p: p.write_bytes(b"bundle"))
    monkeypatch.setattr(pages.posture_kit, "package", lambda p: p.write_bytes(b"posture"))
    site = tmp_path / "motion-forge"
    rev = "a" * 40
    assert pages.build(site, rev) == pages.inspect(site)
    assert len(pages.ALLOW) == 64
    assert "exchange.js?v=aaaaaaaaaaaa" in (site / "studio.html").read_text("utf-8")
    for key in ASSETS:
        assert (site / "assets" / (key + ".bvh")).read_bytes() == Path(
            f"assets/{key}.bvh"
        ).read_bytes()
    for name in pages.PAGES:
        text = (site / name).read_text("utf-8")
        assert f'data-revision="{rev}"' in text
        assert "data.js?v=aaaaaaaaaaaa" in text
        assert "/phase01/motion-research" not in text
    with pytest.raises(ValueError, match="new directory"):
        pages.build(site, rev)
    stray = site / "review-answers.json"
    stray.touch()
    with pytest.raises(ValueError, match="unexpected"):
        pages.inspect(site)
    stray.unlink()
    html = site / "studio.html"
    html.write_text(html.read_text("utf-8") + '<script src="/wrong-path.js"></script>', "utf-8")
    with pytest.raises(ValueError, match="outside"):
        pages.inspect(site)


@pytest.mark.parametrize("kind", ("studio", "review", "player"))
def test_standalone_has_no_external_page_loads(kind, tmp_path):
    out = tmp_path / (kind + ".html")
    package(out, review=kind == "review", studio=kind == "studio")
    text = out.read_text("utf-8")
    assert '<script src="' not in text and 'rel="stylesheet"' not in text
    assert "data-published data-revision" not in text
    if kind == "studio":
        assert "const Forge =" in text
        assert "window.libraryBVH=" in text and "data:video" not in text
        assert "window.pairData=" in text and text.count('"patch":[') == 151
        assert text.count("HIERARCHY\\nROOT Hips") == 12
        assert text.count("HIERARCHY\\nROOT Body") == 2
    else:
        assert "const Forge =" not in text
        assert "window.pairData=" not in text
        assert text.count("data:video/mp4;base64,") == (10 if kind == "review" else 16)
        assert "window.libraryBVH=" not in text
    with pytest.raises(ValueError):
        package(out, review=True, studio=True)


def test_public_contact_tracks_match_the_exact_distributed_skeletons():
    import json

    from motion_forge.composition import compose
    from research.showcase import PLAN, material, support_data

    clip, _ = compose(json.loads(PLAN.read_text("utf-8")))
    expected = support_data(material(clip))
    source = Path("viewer/support.js").read_text("utf-8")
    data = json.loads(source.removeprefix("const planned=").removesuffix(";\n"))
    assert data == expected and tuple(data) == ASSETS
    assert [len(data[key]["tracks"]) for key in ASSETS] == [2] * 12 + [4, 6]


def test_public_packaging_requires_reviewed_inputs_and_ignores_unrelated_files(
    monkeypatch, tmp_path
):
    import subprocess

    changed = ""
    monkeypatch.chdir(tmp_path)

    def check_output(cmd, *, text):
        assert text
        if cmd[1] == "diff":
            assert "viewer/support.js" in cmd and "assets/tripod.bvh" in cmd
            return changed
        assert cmd == ["git", "rev-parse", "HEAD"]
        return "b" * 40 + "\n"

    monkeypatch.setattr(subprocess, "check_output", check_output)
    monkeypatch.setattr(subprocess, "run", lambda *_, **kwargs: None)
    assert pages.source_revision() == "b" * 40
    changed = "viewer/support.js\n"
    with pytest.raises(ValueError, match="viewer/support.js"):
        pages.source_revision()
