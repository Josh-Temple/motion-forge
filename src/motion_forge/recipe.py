"""A deliberately small Japanese command vocabulary and a strict motion plan.

Only the built-in mannequin scores can be referenced. Neither text nor the
structured plan names external files, code, or network resources.
"""

import math
import re
import unicodedata

from .authoring import ACTIONS, Tuning

VERSION = "motion-forge-plan/1"
ALIASES = {
    "walk_stop": ("歩いて止まる", "歩く", "歩いて停止", "歩行停止"),
    "run_brake": ("走って減速する", "走って止まる", "走る", "走行停止", "走って減速"),
    "jump_land": ("跳んで着地する", "ジャンプして着地", "ジャンプ", "跳ぶ", "跳んで着地"),
    "notice_turn": ("振り向く", "振り返る", "気づいて振り返る"),
    "sit_rise": ("座って立つ", "座って立ち上がる", "座る・立つ"),
    "pickup": ("しゃがんで物を拾う", "拾う", "物を拾う"),
    "carry": ("運ぶ", "物を運ぶ", "持って歩く", "物を持ち運ぶ"),
    "sidestep": ("横移動", "横に移動して向きを変える", "横に踏み出す"),
    "stumble": ("つまずいて立て直す", "つまずく", "つまずいて姿勢を立て直す"),
    "weary": ("疲れて歩く", "疲れた歩き方", "疲れた様子で歩く"),
}
NAMES = {token: key for key, (_, label) in ACTIONS.items() for token in (key, label, *ALIASES[key])}
TUNING = {
    "walk_stop": ("walk_swing",),
    "run_brake": ("run_lift", "run_elbow_delta", "run_elbow_lag"),
    "notice_turn": ("turn_delay",),
    "jump_land": ("landing_depth",),
    "stumble": ("trip_pitch",),
    "weary": ("weary_swing",),
}
NUMBER = r"(\d+(?:\.\d+)?)"


def _value(x, name, lower, upper):
    if type(x) not in (int, float) or not lower <= x <= upper:
        raise ValueError(f"{name} must be a number in [{lower}, {upper}]")
    return float(x)


def _step(step, i, fps):
    at = f"step {i}"
    allowed = {"action", "speed", "stride", "mirror", "hold_s", "tuning"}
    if not isinstance(step, dict) or step.keys() - allowed:
        raise ValueError(f"{at}: expected only {sorted(allowed)}")
    name = step.get("action")
    if not isinstance(name, str) or name not in ACTIONS:
        raise ValueError(f"{at}: choose an authored action from {list(ACTIONS)}")
    speed = _value(step.get("speed", 1), f"{at} speed", 0.25, 2)
    stride = _value(step.get("stride", 1), f"{at} stride", 0.5, 1.5)
    hold = _value(step.get("hold_s", 0), f"{at} hold_s", 0, 20)
    if hold and not round(fps * hold):
        raise ValueError(f"{at}: hold_s rounds to zero frames")
    mirror = step.get("mirror", False)
    if type(mirror) is not bool:
        raise ValueError(f"{at}: mirror must be boolean")
    tuning = step.get("tuning", {})
    if not isinstance(tuning, dict) or tuning.keys() - set(TUNING.get(name, ())):
        raise ValueError(f"{at}: invalid tuning for {name}")
    if any(type(v) not in (int, float) or not -1000 < v < 1000 for v in tuning.values()):
        raise ValueError(f"{at}: expected numeric style controls")
    if tuning.get("run_elbow_lag") and not tuning.get("run_elbow_delta"):
        raise ValueError(f"{at}: elbow lag needs a nonzero elbow adjustment")
    Tuning(**tuning)
    return dict(
        action=name, speed=speed, stride=stride, mirror=mirror, hold_s=hold, tuning=dict(tuning)
    )


def validate(plan):
    """Normalize the defaults in a new JSON-compatible plan. Never mutate input."""
    if (
        not isinstance(plan, dict)
        or plan.get("version") != VERSION
        or plan.keys() - {"version", "fps", "overlap_s", "steps"}
    ):
        raise ValueError(f"expected {VERSION} with fps, overlap_s and steps")
    fps = plan.get("fps", 60)
    if type(fps) is not int or not 24 <= fps <= 120:
        raise ValueError("plan fps must be an integer in [24, 120]")
    overlap = plan.get("overlap_s", "auto")
    if overlap != "auto":
        overlap = _value(overlap, "overlap_s", 0, 2)
        if round(fps * overlap) < 3:
            raise ValueError("overlap_s must cover at least 3 frames")
    items = plan.get("steps")
    if not isinstance(items, list) or not 1 <= len(items) <= 12:
        raise ValueError("expected 1–12 authored steps")
    steps = [_step(step, i, fps) for i, step in enumerate(items, 1)]
    return dict(version=VERSION, fps=fps, overlap_s=overlap, steps=steps)


def _action(text, i):
    settings = {}
    while text:
        if match := re.match(r"^左右反転(?:して|で)?", text):
            key, value = "mirror", True
        elif match := re.match(r"^(ゆっくり|速く)", text):
            key, value = "speed", 0.8 if match[1] == "ゆっくり" else 1.2
        elif match := re.match("^" + NUMBER + "倍(?:速)?(?:で)?", text):
            key, value = "speed", float(match[1])
        elif match := re.match("^歩幅" + NUMBER + "倍(?:で)?", text):
            key, value = "stride", float(match[1])
        else:
            break
        if key in settings:
            raise ValueError(f"指示 {i} の {key} が重複しています")
        settings[key] = value
        text = text[match.end() :]
    name = NAMES.get(text)
    if name is None:
        raise ValueError(
            f"指示 {i}「{text[:80]}」を解釈できません。動作名か ID を → で区切ってください"
        )
    return dict(action=name, **settings)


def parse(text, *, fps=60, overlap_s="auto"):
    """Interpret explicit ordered clauses. Refuse any unconsumed word."""
    if not isinstance(text, str) or len(text) > 2048:
        raise ValueError("expected a short motion instruction")
    text = unicodedata.normalize("NFKC", text).strip()
    text = re.sub(r"[ \t　]+", "", text).lower()
    text = re.sub(r"[。.]$", "", text)
    steps = []
    for i, clause in enumerate(
        re.split(r"(?:(?:->|→|、|,|。|\r?\n)(?:次に|それから|そして)?|次に|それから|そして)", text),
        1,
    ):
        if match := re.fullmatch(NUMBER + r"秒(?:間)?(?:静止|待つ)", clause):
            hold = float(match[1])
            if not steps or "hold_s" in steps[-1] or not math.isfinite(hold) or hold <= 0:
                raise ValueError(f"指示 {i} の静止は動作の直後に一度だけ指定してください")
            steps[-1]["hold_s"] = hold
        else:
            steps.append(_action(clause, i))
    return validate(dict(version=VERSION, fps=fps, overlap_s=overlap_s, steps=steps))
