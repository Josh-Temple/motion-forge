"""Follow a shared video moment through the player, studio, and export on localhost."""

import argparse
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

from .check_viewer import ready, serve
from .viewer import ASSETS


def no_overflow(page, *, controls=True):
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    if controls:
        for key in ("play", "seek", "back", "forward", "rate", "repeat"):
            rect = page.locator("#" + key).bounding_box()
            assert rect["y"] >= 0 and rect["y"] + rect["height"] <= page.viewport_size["height"], (
                key,
                rect,
                page.viewport_size,
            )


def pair_pixels(page):
    # Compare both panels with a new, direct crop of this precise frame and view.
    assert page.evaluate("""() => canvases.every((ctx,i)=>{
        const other = document.createElement('canvas');
        other.width=400; other.height=300;
        const ref=other.getContext('2d');
        ref.drawImage(movie,400*(1+i),view*300,400,300,0,0,400,300);
        const data=ctx.getImageData(0,0,400,300).data;
        const target=ref.getImageData(0,0,400,300).data;
        return data.some((v,k)=>k%4===0 && v<140) && data.every((v,k)=>v===target[k]);
    })""")


def sharing(page, url, tmp):
    requested = []
    page.on("request", lambda req: requested.append(req.url))
    page.goto(url + "#motion=run_brake&frame=17&view=side&track=ab&rate=0.5")
    ready(page)
    no_overflow(page)
    assert page.evaluate("[index,view,track,movie.paused,movie.playbackRate]") == [
        1,
        1,
        4,
        True,
        0.5,
    ]
    assert page.input_value("#seek") == "16"
    assert "motion=run_brake&next=walk_stop" in page.get_attribute("#stitch", "href")
    assert [s for s in requested if s.endswith(".mp4")] == [url + "media/run_brake.mp4"]
    assert not any(s.endswith((".bvh", ".blend")) for s in requested)
    pair_pixels(page)
    a, b = [c.bounding_box() for c in page.locator("#duo canvas").all()]
    if page.viewport_size["width"] <= 400:
        assert a["y"] < b["y"] and a["width"] > 180
    else:
        assert a["x"] < b["x"]
    page.click("#frame")
    page.wait_for_function("!movie.paused && movie.currentTime>.65")
    page.click("#frame")
    page.click("#forward")
    ready(page)
    pair_pixels(page)
    before = page.input_value("#seek")
    page.click("#share")
    saved = page.input_value("#address")
    assert saved.startswith(url + "#motion=run_brake&")
    page.keyboard.press("Escape")
    page.click("#grid")
    page.goto(saved)
    page.wait_for_function("!grid && !movie.seeking && !el('seek').disabled")
    assert page.input_value("#seek") == before
    pair_pixels(page)
    page.click("#edit")
    page.wait_for_function("!document.getElementById('workspace').hidden")
    assert page.input_value("#seek") == str(1 + int(before) * 2)
    assert page.input_value("#motion") == "run_brake"
    assert page.input_value("#yaw") == "90"
    page.click("#compare")
    ready(page)
    assert page.input_value("#seek") == before
    assert page.evaluate("[index,view,track]") == [1, 1, 2]
    page.check("#mask")
    assert not urlsplit(page.url).fragment
    for selector in ("#edit", "#share", "#files", "#metrics", "#source-label"):
        assert not page.is_visible(selector)
    assert "run_brake" not in page.locator(".top nav a").nth(1).get_attribute("href")
    page.uncheck("#mask")
    page.click("#files summary")
    with page.expect_download() as saved:
        page.click("#bvh")
    path = tmp / "bvh"
    saved.value.save_as(path)
    assert path.read_bytes() == Path("assets/run_brake.bvh").read_bytes()
    assert not [
        s
        for s in requested
        if s.startswith("http") and not s.startswith(url.rsplit("/", 2)[0] + "/")
    ]


def playlist(page, url, complete):
    start = 0 if complete else 8
    page.goto(url + "index.html#motion=" + ASSETS[start])
    ready(page)
    page.check("#playlist")
    for i in range(start, 10):
        page.wait_for_function(
            "i=>index===i && !movie.paused && !movie.loop && movie.currentTime>0.05", arg=i
        )
        assert page.evaluate("movie.playbackRate") == 1
    page.wait_for_function("movie.ended && !el('playlist').checked")
    page.click("#repeat")
    assert page.evaluate("movie.loop")
    page.keyboard.press("Shift+ArrowRight")
    page.wait_for_function("index===0 && !el('seek').disabled")
    page.keyboard.press("5")
    page.keyboard.press("ArrowRight")
    ready(page)
    assert page.evaluate("track===4 && movie.paused && el('seek').value==='1'")
    pair_pixels(page)


def recover(page, url):
    pattern = "**/media/jump_land.mp4"
    page.route(pattern, lambda route: route.abort())
    page.goto(url + "index.html#motion=jump_land&frame=20000")
    page.wait_for_selector("#retry", state="visible")
    page.unroute(pattern)
    page.click("#retry")
    ready(page)
    assert page.evaluate("index===2 && movie.paused")
    page.evaluate("select(1);select(8);select(3);select(6)")
    ready(page)
    assert page.evaluate("index===6 && Math.abs(movie.duration-3.2)<0.001")
    page.goto(url + "#motion=../../test&view=bad&track=no&frame=-1&rate=100")
    ready(page)
    assert page.evaluate(
        "index===0 && view===2 && el('seek').value==='0' && movie.playbackRate===1"
    )


def check(browser, url, folder, complete=False):
    for width, height in ((320, 640), (390, 844), (568, 320), (844, 390), (1366, 800)):
        mobile = width < 1000
        page = browser.new_page(
            viewport={"width": width, "height": height}, is_mobile=mobile, has_touch=mobile
        )
        errors = []
        page.set_default_timeout(8000)
        page.on("pageerror", lambda e, errors=errors: errors.append(str(e)))
        sharing(page, url, folder)
        if width == 390:
            playlist(page, url, complete)
            recover(page, url)
        assert not errors, errors
        page.close()
        print("flow", width, "OK", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chromium", default=shutil.which("chromium"))
    parser.add_argument("--all", action="store_true", help="play all 10 videos at normal speed")
    args = parser.parse_args()
    with TemporaryDirectory() as temp, sync_playwright() as pw, serve(".") as url:
        browser = pw.chromium.launch(executable_path=args.chromium)
        check(browser, url + "viewer/", Path(temp), args.all)
        browser.close()


if __name__ == "__main__":
    main()
