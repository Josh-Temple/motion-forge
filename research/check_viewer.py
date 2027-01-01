"""Exercise actual video controls and CSS crops in Chromium, without external requests."""

import argparse
import shutil
from contextlib import contextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import sync_playwright

from .viewer import build, package


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def copyfile(self, source, outputfile):
        try:
            super().copyfile(source, outputfile)
        except (ConnectionResetError, BrokenPipeError):
            # Switching sources deliberately aborts the outstanding response.
            self.close_connection = True


@contextmanager
def serve(directory="viewer"):
    host = "127.0.0.1"
    with ThreadingHTTPServer((host, 0), partial(Quiet, directory=directory)) as server:
        t = Thread(target=server.serve_forever, daemon=True)
        t.start()
        try:
            yield f"http://{host}:{server.server_port}/"
        finally:
            server.shutdown()
            t.join()


def crop(page, view=0, track=0, *, single=False, grid=False):
    frame = page.locator("#frame").bounding_box()
    video = page.locator("#frame video").bounding_box()
    assert abs(video["width"] - frame["width"] * (3 if single else 1)) < 0.15
    assert abs(video["height"] - frame["height"] * (1 if grid else 3)) < 0.15
    assert abs(video["x"] - frame["x"] + frame["width"] * track) < 0.15
    assert abs(video["y"] - frame["y"] + frame["height"] * view) < 0.15


def ready(page):
    page.wait_for_function("!el('seek').disabled && movie.readyState>=2 && !movie.seeking")
    assert page.locator("#error").is_hidden()
    assert page.evaluate("[movie.videoWidth, movie.videoHeight]") == [1200, 900]


def inspect(page, width, data):
    ready(page)
    mobile = width <= 900
    single = width <= 650
    crop(page, 2, 2 if single else 0, single=single)
    page.click("#grid")
    crop(page, grid=True)
    page.click("#grid")
    for i, item in enumerate(data):
        if mobile:
            page.select_option("#current", str(i))
        else:
            page.locator("#list button").nth(i).click()
        ready(page)
        assert page.locator("#title").text_content() == item["name"]
        assert abs(page.evaluate("movie.duration") - item["seconds"]) < 0.001
        assert page.locator("#values td").count() == 15
        assert page.locator("#movie").get_attribute("download") == item["id"] + ".mp4"
        page.locator("#angles button").nth(i % 3).click()
        page.locator("#tracks button").nth(i % 4).click()
        crop(page, i % 3, i % 4 if i % 4 < 3 else 0, single=i % 4 < 3)
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    if mobile:
        page.click("#next")
        assert page.locator("#current").input_value() == "0"
        page.click("#previous")
        assert page.locator("#current").input_value() == "9"
        ready(page)
    page.click("#observations summary")
    page.check("#mask")
    assert page.locator("#observations").is_hidden() and page.locator("#movie").is_hidden()
    assert all(item["name"] not in page.inner_text("body") for item in data)
    page.uncheck("#mask")
    page.click("#metrics summary")
    assert page.locator("#values").is_visible()
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    jump = data[-1]["events"][1][2]
    assert jump["frame"] == 86 and jump["joint"] == "右足先"
    page.locator("#events tr").nth(1).locator("button").last.click()
    ready(page)
    assert page.evaluate("movie.paused") and int(page.input_value("#seek")) == 86
    assert abs(page.evaluate("movie.currentTime") - 86 / 30) < 0.001
    assert page.evaluate("track") == 2
    page.locator("#seek").press("Home")
    ready(page)
    page.click("#forward")
    ready(page)
    assert abs(page.evaluate("movie.currentTime") - 1 / 30) < 0.001
    page.click("#back")
    ready(page)
    assert page.evaluate("movie.currentTime") < 0.001
    page.locator("#seek").press("End")
    ready(page)
    assert abs(page.evaluate("movie.duration-movie.currentTime") - 1 / 30) < 0.001
    page.locator("#seek").press("Home")
    ready(page)
    page.select_option("#rate", ".5")
    page.click("#repeat")
    assert page.evaluate("!movie.loop && movie.playbackRate===0.5")
    page.click("#play")
    page.wait_for_function("!movie.paused && movie.currentTime>0.05")
    page.click("#play")
    assert page.evaluate("movie.paused && movie.currentTime>0.05")
    page.click("#sequence summary")
    page.wait_for_function("el('sample').hasAttribute('src')")
    page.evaluate("el('sample').play()")
    page.wait_for_function("el('sample').currentTime>0.05")
    assert abs(page.evaluate("el('sample').duration") - 256 / 30) < 0.001
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.click("#sequence summary")
    page.wait_for_function("el('sample').paused")
    page.click("#joins summary")
    page.wait_for_function("el('stitched').hasAttribute('src')")
    page.evaluate("el('stitched').play()")
    page.wait_for_function("el('stitched').currentTime>0.05")
    assert abs(page.evaluate("el('stitched').duration") - 4.0) < 0.001
    assert page.locator("#download-stitched").get_attribute("href")
    page.click("#elbows summary")
    page.wait_for_function("el('arms').hasAttribute('src')")
    page.evaluate("el('arms').play()")
    page.wait_for_function("el('arms').currentTime>0.05 && el('stitched').paused")
    assert abs(page.evaluate("el('arms').duration") - 66 / 30) < 0.001
    assert page.locator("#download-arms").get_attribute("download") == "elbows.mp4"
    assert page.locator("#download-arms").get_attribute("href")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.click("#swing summary")
    page.wait_for_function("!peaks[0].disabled")
    assert page.locator("#download-knees").get_attribute("download") == "swing.mp4"
    assert page.get_attribute("#download-knees", "href")
    assert page.evaluate("[knees.videoWidth,knees.videoHeight,knees.duration]") == [1200, 1020, 2]
    for i, mm in enumerate(("3.59", "7.59", "10.79")):
        page.locator("#peaks button").nth(i).click()
        page.wait_for_function("knees.paused && !knees.seeking && knees.readyState>=2")
        assert abs(page.evaluate("knees.currentTime*60") - (20 + i * 40)) < 0.001
        assert mm in page.locator("#knee-offset").inner_text()
        assert page.is_visible("#closeup")
        assert page.locator("#closeup svg").first.locator("circle").get_attribute("cx") == "0"
        assert page.locator("#closeup svg").last.locator("circle").get_attribute("cx") != "0"
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.locator("#knee-seek").press("ArrowLeft")
    page.wait_for_function("!knees.seeking && el('closeup').hidden && knees.currentTime*60<99.01")
    page.click("#knee-play")
    page.wait_for_function("!knees.paused && el('arms').paused")
    page.click("#tripod summary")
    page.wait_for_function("el('legs').hasAttribute('src')")
    page.evaluate("el('legs').play()")
    page.wait_for_function("el('legs').currentTime>0.05 && knees.paused")
    assert abs(page.evaluate("el('legs').duration") - 72 / 30) < 0.001
    assert page.evaluate("[el('legs').videoWidth, el('legs').videoHeight]") == [1200, 800]
    assert page.locator("#download-legs").get_attribute("href")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.click("#turn_run summary")
    page.wait_for_function("el('run-start').hasAttribute('src')")
    page.evaluate("el('run-start').play()")
    page.wait_for_function("el('run-start').currentTime>0.05 && el('legs').paused")
    assert page.evaluate("['videoWidth','videoHeight','duration'].map(k=>el('run-start')[k])") == [
        960,
        900,
        2,
    ]
    assert page.get_attribute("#download-run-start", "href")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.check("#mask")
    page.wait_for_function("el('run-start').paused")
    for hidden in (
        "#metrics",
        "#stamp",
        "#elbows",
        "#sequence",
        "#tripod",
        "#joins",
        "#swing",
        "#turn_run",
    ):
        assert page.is_hidden(hidden)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chromium", default=shutil.which("chromium"))
    args = parser.parse_args()
    data = build()
    with TemporaryDirectory() as temp, sync_playwright() as p, serve() as url:
        portable = Path(temp) / "portable.html"
        package(portable)
        browser = p.chromium.launch(executable_path=args.chromium)
        print("Chromium", browser.version, flush=True)
        for kind in ("directory", "portable"):
            for width, height in [(320, 640), (390, 844), (768, 1024), (1366, 800)]:
                page = browser.new_page(viewport={"width": width, "height": height})
                errors = []
                page.set_default_timeout(7000)
                page.on("pageerror", lambda e, errors=errors: errors.append(str(e)))
                if kind == "directory":
                    page.goto(url)
                else:
                    page.set_content(portable.read_text(encoding="utf-8"))
                inspect(page, width, data)
                assert not errors, errors
                print(kind, width, "OK", flush=True)
                page.close()
        browser.close()


if __name__ == "__main__":
    main()
