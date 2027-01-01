"""Build a minimal JS index, optionally package one portable HTML outside the repository."""

import argparse
import base64
import csv
import json
from pathlib import Path

from motion_forge.authoring import ACTIONS

NOTES = {
    "walk_stop": (
        "最後の一歩と腕の収まり",
        "支持脚へ腰を寄せる演出を加え、停止後も腕を小さく振り戻す。",
    ),
    "run_brake": (
        "速い足運びから短い制動歩へ",
        "初期の踵の跳ね上がりを抑え、足の減速から少し遅れて肘を伸ばす。",
    ),
    "jump_land": (
        "沈み込み・滞空・着地",
        "足先を支点にして踵を上げる。下降中も腕を前に残し、接地後に膝で沈む。",
    ),
    "notice_turn": (
        "頭、肩、骨盤の順序",
        "頭を先に向け、足を二度置き直す。実測は探索の一部で、気づきの瞬間は不明。",
    ),
    "sit_rise": (
        "着座の間と、立つ前の前傾",
        "手を腿に近づけ、上体が前に移ると同時に手を離す。座面は描画しない。",
    ),
    "pickup": (
        "手首の最低点と、膝を伸ばす時刻",
        "深くしゃがみ、仮の把持位置で両手をそろえる。床上の小物を指でつまむ動作は含まない。",
    ),
    "carry": (
        "肩の揺れと両手の間隔",
        "歩行中も前腕が水平に近くなるように手の目標を置く。荷物の形や重さは未設定。",
    ),
    "sidestep": (
        "横への踏み出しと進行方向の変化",
        "顔と胸の向きに時間差をつけた。向き直りの軸足には判別しにくい区間が残る。",
    ),
    "stumble": (
        "上体が先に出る瞬間と回復の一歩",
        "足の送りを一時止め、腕を非対称に出す。後ろ足が残りすぎないよう離地を早めた。",
    ),
    "weary": (
        "肩の落ち方と小さな腕振り",
        "揺れを残して頭の向きを下げる。実測は悲しげな演技で、実際の疲労は不明。",
    ),
}


def read(name):
    with Path(f"reports/{name}.csv").open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def event_info(row):
    if not row["frame"]:
        return None
    names = {
        "UpLeg": "股関節",
        "Leg": "膝",
        "Foot": "足首",
        "ToeBase": "足先",
        "Arm": "肩",
        "ForeArm": "肘",
        "Hand": "手首",
        "Head": "頭",
        "Hips": "腰",
        "Neck": "首",
    }
    joint = row["joint"]
    side = "左" if joint.startswith("Left") else "右" if joint.startswith("Right") else ""
    name = names[joint.removeprefix("Left").removeprefix("Right")]
    return dict(
        joint=side + name,
        seconds=round(int(row["frame"]) / float(row["fps"]), 5),
        frame=int(row["video_frame"]),
        value=round(float(row["value"]), 5),
    )


def build():
    references = {r["action"]: r for r in read("measured") if r["role"] == "reference"}
    authored = {(r["action"], r["stage"]): r for r in read("authored")}
    peaks = {(r["action"], r["role"], r["event"]): event_info(r) for r in read("peaks")}
    knee = {
        x["action"]: x
        for x in json.loads(Path("reports/knee_detail.json").read_text(encoding="utf-8"))
    }
    data = []
    for key, (duration, label) in ACTIONS.items():
        ref = references[key]
        comparison = [ref, authored[key, "block"], authored[key, "final"]]
        stats = [
            [
                round(float(r[m]), 5)
                for m in (
                    "root_planar_path_m",
                    "root_y_range_m",
                    "knee_max_deg",
                    "body_world_peak_deg_s",
                    "inferred_slide_m_s" if "inferred_slide_m_s" in r else "slide_mean_m_s",
                )
            ]
            for r in comparison
        ]
        data.append(
            dict(
                id=key,
                name=label,
                seconds=duration,
                take=ref["take"],
                first=int(ref["first"]),
                last=int(ref["last"]),
                stats=stats,
                notes=list(NOTES[key]),
                swing=knee.get(key),
                events=[
                    [peaks[key, role, event] for role in ("reference", "block", "final")]
                    for event in ("rotation", "slide")
                ],
            )
        )
    return data


PUBLIC_SITE = "https://josh-temple.github.io/motion-forge/"
EXTRA_VIDEOS = ("sequence", "elbows", "tripod", "joins", "swing", "turn_run")
ASSETS = (*ACTIONS, "sequence", "turn_run", "quadruped", "tripod")


def inline_files(html, root, template):
    """Bundle only the scripts and styles referenced by the selected page."""
    for name in ("site.css", "studio.css", "player.css"):
        tag = f'<link rel="stylesheet" href="{name}">'
        if tag in html:
            html = html.replace(tag, "<style>" + (root / name).read_text("utf-8") + "</style>")
    for name in (
        "bvh.js",
        "exchange.js",
        "diagnostics.js",
        "support.js",
        "share.js",
        "stitch.js",
        "turns.js",
        "studio.js",
        "review.js",
        "player.js",
    ):
        tag = f'<script src="{name}"></script>'
        if tag in html:
            html = html.replace(tag, "<script>" + (root / name).read_text("utf-8") + "</script>")
    # Standalone editions are independently named. Only a deliberate click on a link
    # navigates to another page. No external requests are needed to use this page.
    for name in ("index.html", "review.html", "studio.html"):
        target = "#" if name == template else PUBLIC_SITE + name
        html = html.replace(f'href="{name}"', f'href="{target}"')
        html = html.replace(f'href="{name}#', f'href="{target}#')
    return html


def package(path=None, *, review=False, studio=False):
    if review and studio:
        raise ValueError("choose one edition per file")
    data = build()
    script = "const studies=" + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n"
    out = Path("viewer")
    (out / "data.js").write_text(script, encoding="utf-8")
    if not path:
        return
    if path.resolve().is_relative_to(Path.cwd().resolve()):
        raise ValueError("choose an output outside the checkout")
    if studio:
        template = "studio.html"
        library = {key: Path(f"assets/{key}.bvh").read_text("utf-8") for key in ASSETS}
        script += "window.libraryBVH=" + json.dumps(library).replace("<", "\\u003c") + ";"
        pairs = {k: json.loads((out / "pairs" / (k + ".json")).read_text("utf-8")) for k in ACTIONS}
        script += (
            "window.pairData="
            + json.dumps(pairs, separators=(",", ":")).replace("<", "\\u003c")
            + ";"
        )
    else:
        template = "review.html" if review else "index.html"
        media = {
            key: "data:video/mp4;base64,"
            + base64.b64encode((out / "media" / (key + ".mp4")).read_bytes()).decode("ascii")
            for key in (ACTIONS if review else (*ACTIONS, *EXTRA_VIDEOS))
        }
        script += "window.clips=" + json.dumps(media) + ";"
    html = inline_files((out / template).read_text(encoding="utf-8"), out, template)
    html = html.replace(
        '<script src="data.js"></script>',
        "<script>" + script + "</script>",
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(html, encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--portable", type=Path)
    parser.add_argument("--review", type=Path, help="standalone unlabelled video test")
    parser.add_argument("--studio", type=Path, help="standalone editor with 14 authored BVHs")
    args = parser.parse_args()
    outputs = [p.resolve() for p in (args.portable, args.review, args.studio) if p]
    if len(set(outputs)) != len(outputs):
        parser.error("choose distinct destinations")
    package(args.portable)
    if args.review:
        package(args.review, review=True)
    if args.studio:
        package(args.studio, studio=True)
