"""Build and check a static GitHub Pages tree locally. Never push or change site settings."""

import argparse
import re
import shutil
import subprocess
from html.parser import HTMLParser
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from motion_forge.authoring import ACTIONS

from . import handoff, library, posture_kit, reel
from .viewer import ASSETS, EXTRA_VIDEOS

PAGES = ("index.html", "studio.html", "review.html")
STATIC = (
    "site.css",
    "player.css",
    "studio.css",
    "data.js",
    "player.js",
    "bvh.js",
    "exchange.js",
    "diagnostics.js",
    "support.js",
    "stitch.js",
    "turns.js",
    "studio.js",
    "share.js",
    "review.js",
)
REEL = "downloads/motion-forge-comparison.mp4"
BLEND = "downloads/motion-forge-swing.blend"
BUNDLE = "downloads/motion-forge-assets.zip"
POSTURE = "downloads/motion-forge-posture.zip"
REPO = "https://github.com/Josh-Temple/motion-forge/blob/"
VIDEOS = tuple(f"media/{name}.mp4" for name in (*ACTIONS, *EXTRA_VIDEOS))
PAIRS = tuple(f"pairs/{name}.json" for name in ACTIONS)
MOTIONS = tuple(f"assets/{name}.bvh" for name in ASSETS)
ALLOW = frozenset(
    (
        *PAGES,
        *STATIC,
        *VIDEOS,
        *PAIRS,
        *MOTIONS,
        REEL,
        BLEND,
        BUNDLE,
        POSTURE,
        ".nojekyll",
        "assets/README.md",
        "media/README.md",
    )
)


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.paths = set()

    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if key not in ("src", "href") or not value:
                continue
            url = urlsplit(value)
            if url.scheme == "https" and tag == "a":
                continue
            if url.scheme or url.netloc or url.path.startswith("/"):
                raise ValueError(f"unexpected request outside the project: {value}")
            if url.path:
                self.paths.add(url.path)


def inspect(root):
    files = {f.relative_to(root).as_posix() for f in root.rglob("*") if not f.is_dir()}
    if files != ALLOW:
        raise ValueError(f"unexpected or missing files: {sorted(files ^ ALLOW)}")
    for f in root.rglob("*"):
        if f.is_symlink() or (f.is_file() and f.name != ".nojekyll" and not f.stat().st_size):
            raise ValueError(f"empty file or symlink: {f.name}")
    links = Links()
    for name in PAGES:
        html = (root / name).read_text("utf-8")
        if "../assets/" in html or "data-published" not in html:
            raise ValueError("source paths remained in the site")
        links.feed(html)
    links.close()
    if links.paths - files:
        raise ValueError(f"broken project links: {sorted(links.paths - files)}")
    if set((*STATIC, *PAGES, REEL, BLEND, BUNDLE, POSTURE)) - links.paths:
        raise ValueError("missing navigation or download")
    for name in ("media/README.md", "assets/README.md"):
        if "](../" in (root / name).read_text("utf-8"):
            raise ValueError(f"unresolved path in {name}")
    return sum((root / rel).stat().st_size for rel in files)


def assemble(root, revision):
    """Use only the named public assets. Never traverse raw data or research output."""
    if not re.fullmatch("[0-9a-f]{40}", revision):
        raise ValueError("expected a complete Git source revision")
    root.mkdir(parents=True, exist_ok=False)
    (root / ".nojekyll").touch()
    for f in (*STATIC, *VIDEOS, *PAIRS, *MOTIONS):
        src = Path(f) if f in MOTIONS else Path("viewer", f)
        dest = root / f
        dest.parent.mkdir(exist_ok=True)
        if src.is_symlink() or not src.is_file():
            raise ValueError(f"expected a regular input file: {src}")
        shutil.copyfile(src, dest)
    for name in PAGES:
        html = Path("viewer", name).read_text("utf-8")
        html = html.replace("<body", '<body data-published data-revision="' + revision + '"', 1)
        html = html.replace('data-assets="../assets/"', 'data-assets="assets/"')
        html = html.replace("/phase01/motion-research", "/" + revision)
        for f in STATIC:
            html = html.replace('="' + f + '"', '="' + f + "?v=" + revision[:12] + '"')
        (root / name).write_text(html, "utf-8")
    for name, src, prefix in (
        ("media/README.md", Path("viewer/media/README.md"), "../../"),
        ("assets/README.md", Path("assets/README.md"), "../"),
    ):
        text = src.read_text("utf-8").replace("](" + prefix, "](" + REPO + revision + "/")
        (root / name).write_text(text, "utf-8")
    # Derive each download independently from reviewed sources and check its contents.
    reel.package(root / REEL, root / "media")
    library.library(root / BLEND, report=None, swing=True)
    handoff.package(root / BUNDLE)
    posture_kit.package(root / POSTURE)
    return inspect(root)


def build(output, revision):
    output = output.resolve()
    if output.exists() or output.is_relative_to(Path.cwd().resolve()):
        raise ValueError("choose a new directory outside the checkout")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as folder:
        stage = Path(folder) / "site"
        size = assemble(stage, revision)
        stage.rename(output)
        return size


def source_revision():
    """Fail if the inputs for the Pages copy differ from the linked Git snapshot."""
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    required = [
        *(f"viewer/{name}" for name in (*PAGES, *STATIC, *VIDEOS, *PAIRS, "media/README.md")),
        *MOTIONS,
        "assets/README.md",
        *(str(path) for path in handoff.REFERENCES.values()),
        *(str(path) for path in posture_kit.INPUTS.values()),
    ]
    subprocess.run(
        ["git", "ls-files", "--error-unmatch", "--", *required],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    changed = subprocess.check_output(
        ["git", "diff", "--name-only", revision, "--", *required, "examples", "src", "research"],
        text=True,
    )
    if changed:
        raise ValueError(f"commit changes to the site or build inputs before packaging: {changed}")
    return revision


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    revision = source_revision()
    size = build(args.output, revision)
    print(f"{len(ALLOW)} public files from {revision[:12]}, {size:,} bytes")
