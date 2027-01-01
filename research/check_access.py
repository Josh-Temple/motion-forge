"""Local keyboard and accessibility checks. Pass a local axe.min.js to add rule checks."""

import argparse
import shutil
from collections import Counter
from pathlib import Path

from playwright.sync_api import sync_playwright

from .check_pairs import fit, joined
from .check_studio import wait
from .check_viewer import ready, serve


def inspect(page, base, axe):
    skipped = Counter()
    problems = []
    checks = []

    def inspect_state(name):
        checks.append(name)
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), name
        if not page.locator("dialog[open]").count():
            assert page.get_by_role("heading", level=1).count() == 1, name
        if not axe:
            return
        if not page.evaluate("!!window.axe"):
            page.add_script_tag(path=axe)
        result = page.evaluate("""async()=>{
            const result = await axe.run(document,{resultTypes:['violations','incomplete']});
            return {
                violations:result.violations.map(v=>[v.id,v.nodes.map(n=>n.target)]),
                manual:result.incomplete.map(v=>v.id)
            };
        }""")
        skipped.update(result["manual"])
        if result["violations"]:
            problems.append((name, result["violations"]))

    page.goto(base)
    ready(page)
    inspect_state("player")
    assert page.evaluate("""() => {
        const box = el('stitch').getBoundingClientRect();
        return box.top>=0 && box.bottom<=innerHeight && box.right<=innerWidth &&
               el("play").getBoundingClientRect().bottom<=innerHeight;
    }""")
    page.locator("#files summary").press("Enter")
    page.locator("#tracks button").last.press("Space")
    assert page.is_visible("#duo")
    assert page.get_attribute("#duo", "aria-describedby") == "notes"
    inspect_state("AB")
    page.locator("#mask").press("Space")
    assert page.get_attribute("#duo", "aria-describedby") is None
    assert page.locator("#frame video").get_attribute("aria-describedby") is None
    assert page.is_hidden("#stitch")
    inspect_state("masked")
    page.locator("#mask").press("Space")
    page.locator("#stitch").press("Enter")
    joined(page, "walk_stop", "run_brake")
    inspect_state("pair")
    assert page.locator("nav a[aria-current=page]").get_attribute("id") == "combine"
    if page.viewport_size["height"] > 500:
        assert page.evaluate("el('play').getBoundingClientRect().bottom<=innerHeight")
    page.locator("#duet").press("Enter")
    fit(page)
    assert page.evaluate("document.activeElement===el('stage')")
    page.keyboard.press("ArrowRight")
    assert page.evaluate("frame===duo.first+1")
    assert "右かかと" in page.inner_text("#peak-fixed")
    assert "左足指先" in page.inner_text("#peak-auto")
    page.locator("#peak-auto").press("Space")
    assert page.evaluate("frame===pair.data.at")
    inspect_state("duet")
    page.keyboard.press("Escape")
    assert page.evaluate("document.activeElement===el('duet')")
    page.locator("#join-analysis summary").press("Enter")
    inspect_state("analysis")
    page.locator("#individual").press("Enter")
    page.wait_for_function("!pair && !el('workspace').inert")
    wait(page, "walk_stop")
    assert page.locator("nav a[aria-current=page]").get_attribute("id") == "individual"
    inspect_state("single")
    page.locator("#audit summary").press("Enter")
    peak = page.locator("#check-angle_step_max_deg")
    peak.wait_for()
    inspect_state("diagnostics")
    peak.press("Enter")
    assert page.evaluate("document.activeElement===el('stage') && !el('marked').hidden")
    inspect_state("marked")
    page.locator("#return-check").press("Enter")
    assert peak.evaluate("el=>el===document.activeElement")
    page.locator("#share").press("Enter")
    inspect_state("share")
    page.keyboard.press("Escape")
    page.locator("#turns > summary").press("Enter")
    page.wait_for_selector("#turn-add")
    page.select_option("#turn-joint", "Hips")
    page.wait_for_selector("#turn-error")
    assert page.is_disabled("#turn-add")
    inspect_state("blocked turn")
    page.select_option("#turn-joint", "Head")
    page.locator("#turn-degrees").press("ArrowRight")
    assert page.input_value("#turn-value") == "16"
    inspect_state("turn draft")
    page.locator("#turn-add").press("Enter")
    assert page.evaluate("document.activeElement===el('turn-compare')")
    page.keyboard.press("Enter")
    page.wait_for_function("duo?.turns && el('scope').open")
    inspect_state("turn comparison")
    page.keyboard.press("Escape")
    assert page.evaluate("document.activeElement===el('turn-compare')")
    page.locator("#turn-list summary").press("Enter")
    inspect_state("turn list")
    page.goto(base + "review.html")
    inspect_state("intro")
    page.locator("#begin").press("Enter")
    page.wait_for_function("source.readyState>=2 && !byId('watch').disabled")
    inspect_state("watch")
    page.locator("#watch").press("Space")
    page.wait_for_function("source.ended && !form.hidden")
    page.locator("#answer-link").press("Space")
    assert page.evaluate("document.activeElement===byId('description')")
    inspect_state("form")
    assert not problems, problems
    return len(checks), skipped


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chromium", default=shutil.which("chromium"))
    parser.add_argument("--axe", type=Path, help="optional local axe-core JavaScript bundle")
    args = parser.parse_args()
    with serve(".") as base, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=args.chromium)
        for width, height in [(320, 568), (844, 390), (1366, 800)]:
            page = browser.new_page(
                viewport=dict(width=width, height=height),
                has_touch=width < 900,
                is_mobile=width < 900,
            )
            errors, external = [], []
            page.on("pageerror", lambda err, errors=errors: errors.append(str(err)))
            page.on(
                "request",
                lambda r, ext=external: (
                    ext.append(r.url)
                    if r.url.startswith("http") and not r.url.startswith(base)
                    else None
                ),
            )
            page.set_default_timeout(10000)
            total, manual = inspect(page, base + "viewer/", args.axe)
            assert not errors and not external, (errors, external)
            print(
                width,
                total,
                "states, keyboard OK",
                "manual checks " + str(dict(manual)) if args.axe else "axe skipped",
                flush=True,
            )
            page.close()
        browser.close()


if __name__ == "__main__":
    main()
