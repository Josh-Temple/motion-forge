"""No network, browser or 3D application is required for tree and packaging checks."""

from pathlib import Path

import pytest

from research import pages
from research.viewer import ASSETS, package


def test_public_tree_allowlist_and_project_prefix(tmp_path, monkeypatch):
    def reel(movie, media):
        assert media.name == "media" and len(list(media.glob("*.mp4"))) == 15
        movie.parent.mkdir()
        movie.write_bytes(b"placeholder")

    def library(output, report, *, swing):
        assert swing and report is None
        output.write_bytes(b"placeholder")

    monkeypatch.setattr(pages.reel, "package", reel)
    monkeypatch.setattr(pages.library, "library", library)
    site = tmp_path / "motion-forge"
    rev = "a" * 40
    assert pages.build(site, rev) == pages.inspect(site)
    assert len(pages.ALLOW) == 42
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
        assert "window.libraryBVH=" in text and "data:video" not in text
        assert text.count("HIERARCHY\\nROOT Hips") == 11
    else:
        assert text.count("data:video/mp4;base64,") == (10 if kind == "review" else 15)
        assert "window.libraryBVH=" not in text
    with pytest.raises(ValueError):
        package(out, review=True, studio=True)
