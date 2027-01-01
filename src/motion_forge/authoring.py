"""Original task-space scores for the small Phase 01 mannequin.

Time is seconds. Degrees and anatomical left (+X) are convenient for authors.
No file or dataset is consulted by this module.
"""

from dataclasses import asdict, dataclass

import numpy as np
from scipy.interpolate import CubicHermiteSpline, PchipInterpolator
from scipy.ndimage import gaussian_filter1d

from .kinematics import Limb, solve_two_bone
from .model import Clip, Rig
from .rotation import axis_angle, inv, mix, mul, rotate
from .support import Support
from .timeline import sample, smooth

ACTIONS = {
    "walk_stop": (2.8, "歩く・止まる"),
    "run_brake": (2.2, "走る・減速する"),
    "jump_land": (3.0, "跳ぶ・着地する"),
    "notice_turn": (1.8, "気づいて振り向く"),
    "sit_rise": (3.2, "座る・立ち上がる"),
    "pickup": (3.2, "しゃがんで拾う"),
    "carry": (3.2, "持ち運ぶ"),
    "sidestep": (3.6, "横移動・方向転換"),
    "stumble": (2.1, "つまずき・立て直し"),
    "weary": (4.0, "疲れた歩行"),
}
SIDES = {1: "Left", -1: "Right"}
ANKLE = 0.09
HIP = 0.095


SUPPORTS = tuple(
    Support(
        Limb(s + "UpLeg", s + "Leg", s + "Foot"),
        s + "ToeBase",
        (s + "Heel", s + "ToeBase__end"),
    )
    for s in SIDES.values()
)


def mannequin():
    """A freely authored 1.76 m humanoid. Joint centres, no skin or mesh."""
    names, parents, offsets, ends = [], [], [], []

    def joint(name, parent, offset, end=False):
        parents.append(names.index(parent) if parent else -1)
        names.append(name)
        offsets.append(offset)
        if end:
            ends.append(name)

    joint("Hips", None, [0, 0, 0])
    for sign, side in SIDES.items():
        joint(side + "UpLeg", "Hips", [sign * HIP, -0.07, 0])
        joint(side + "Leg", side + "UpLeg", [0, -0.455, 0])
        joint(side + "Foot", side + "Leg", [0, -0.435, 0])
        joint(side + "ToeBase", side + "Foot", [0, -ANKLE, 0.155])
        joint(side + "ToeBase__end", side + "ToeBase", [0, 0, 0.055], True)
        joint(side + "Heel", side + "Foot", [0, -ANKLE, -0.065])
    joint("Spine", "Hips", [0, 0.145, 0])
    joint("Chest", "Spine", [0, 0.16, 0])
    joint("Neck", "Chest", [0, 0.165, 0])
    joint("Head", "Neck", [0, 0.105, 0])
    joint("Head__end", "Head", [0, 0.16, 0], True)
    for sign, side in SIDES.items():
        joint(side + "Arm", "Chest", [sign * 0.194, 0.128, 0])
        joint(side + "ForeArm", side + "Arm", [0, -0.31, 0])
        joint(side + "Hand", side + "ForeArm", [0, -0.27, 0])
        joint(side + "Hand__end", side + "Hand", [0, -0.104, 0], True)
    return Rig(names, parents, offsets, ends=ends)


def orientation(yaw=0, pitch=0, roll=0):
    return mul(
        mul(axis_angle([0, 1, 0], np.deg2rad(yaw)), axis_angle([1, 0, 0], np.deg2rad(pitch))),
        axis_angle([0, 0, 1], np.deg2rad(roll)),
    )


def xyz(x, y, z):
    return np.stack(np.broadcast_arrays(x, y, z), axis=-1)


def curve(t, *knots):
    """Shape-preserving interpolation, with constant padding."""
    x, y = zip(*knots, strict=True)
    return PchipInterpolator(x, y)(np.clip(t, x[0], x[-1]))


def pulse(t, centre, width):
    return np.exp(-0.5 * ((t - centre) / width) ** 2)


@dataclass(frozen=True)
class Tuning:
    """Style controls for the final mannequin score only. Degrees, metres, seconds."""

    walk_swing: float = 14
    weary_swing: float = 10
    run_lift: float = 0.48
    run_elbow_delta: float = 0
    run_elbow_lag: float = 0
    turn_delay: float = 0.12
    landing_depth: float = 0.17
    trip_pitch: float = 60

    def __post_init__(self):
        if not (
            0 <= self.walk_swing <= 40
            and 0 <= self.weary_swing <= 40
            and 0.3 <= self.run_lift <= 1.0
            and 0 <= self.run_elbow_delta <= 45
            and 0 <= self.run_elbow_lag <= 0.14
            and 0 <= self.turn_delay <= 0.26
            and 0.13 <= self.landing_depth <= 0.26
            and 38 <= self.trip_pitch <= 83
        ):
            raise ValueError("style control outside mannequin design range")


@dataclass
class Foot:
    position: np.ndarray
    yaw: np.ndarray
    pitch: np.ndarray
    contact: np.ndarray


class Score:
    """Sparse step plan plus overlapping whole-body layers."""

    def __init__(self, action, t, detailed, tuning):
        self.tuning = tuning
        self.action = action
        self.t = t
        self.detailed = detailed
        self.x, self.y, self.z = 0.0, 1.032, 0.0
        self.yaw, self.twist, self.roll, self.pitch = 0.0, 0.0, 0.0, 3.0
        self.head_yaw, self.nod = 0.0, 0.0
        self.feet = {}
        self.arm = {}
        self.hands = {}

    def step(self, sign, start, moves):
        """Each move is (lift time, plant time, x, z, heading, clearance)."""
        t = self.t
        x, z, heading = start
        height = np.zeros_like(t)
        angle = np.zeros_like(t)
        touching = np.ones(len(t), bool)
        last = -np.inf
        for a, b, nx, nz, yaw, h in moves:
            if not last <= a < b:
                raise ValueError("overlapping swing intervals")
            phase = np.clip((t - a) / (b - a), 0, 1)
            w = smooth(phase)
            arc = np.sin(np.pi * phase) ** 2
            if self.detailed and self.action == "run_brake" and h > 0.14:
                # Fold the heel early, then extend the shank ahead for braking.
                arc = self.tuning.run_lift * np.sin(np.pi * phase**0.87) ** 2
                w = smooth((phase - 0.03) / 0.97)
            if self.detailed and self.action in ("weary", "carry", "walk_stop"):
                # Let the toes clear before most of the travel.
                u = smooth(phase)
                w = 0.3 * u + 0.7 * smooth(u)
                if self.action == "weary":
                    arc *= 1.2
            x = x + (nx - x) * w
            z = z + (nz - z) * w
            heading = heading + (yaw - heading) * w
            height += h * arc
            if self.detailed:
                angle += min(26, h * 144) * arc * (1 - smooth((phase - 0.34) / 0.55))
                if (
                    self.action in ("walk_stop", "run_brake", "carry", "weary", "stumble")
                    and h > 0.045
                ):
                    preload = min(0.14, a - last)
                    if preload > 0:
                        angle += (
                            min(31, h * 174)
                            * smooth((t - a + preload) / preload)
                            * (1 - smooth(phase / 0.47))
                        )
            touching &= (t <= a) | (t >= b)
            last = b
        self.feet[sign] = Foot(
            xyz(x, ANKLE + height, z), np.broadcast_to(heading, t.shape), angle, touching
        )

    def gait(self):
        t = self.t
        run = self.action == "run_brake"
        tired = self.action == "weary"
        carry = self.action == "carry"
        if self.action == "walk_stop":
            self.z = curve(
                t,
                (0, 0),
                (0.45, 0.52),
                (0.95, 1.08),
                (1.46, 1.61),
                (1.94, 1.97),
                (2.26, 2.09),
                (2.52, 2.062),
                (2.8, 2.067),
            )
            self.step(
                1,
                (HIP, 0.24, 0),
                [(0.54, 0.95, HIP, 1.37, 2, 0.092), (1.56, 1.94, 0.105, 2.08, 5, 0.074)],
            )
            self.step(
                -1,
                (-HIP, -0.29, 0),
                [
                    (0.025, 0.45, -HIP, 0.8, -3, 0.094),
                    (1.045, 1.46, -HIP, 1.84, -2, 0.092),
                    (2.025, 2.34, -0.105, 2.04, -6, 0.053),
                ],
            )
            self.pitch = curve(t, (0, 5), (1.2, 5), (1.95, -2), (2.35, 4), (2.8, 2))
        elif run:
            self.z = curve(
                t,
                (0, 0),
                (0.26, 0.84),
                (0.58, 1.68),
                (0.90, 2.34),
                (1.26, 2.73),
                (1.61, 2.94),
                (1.88, 2.97),
                (2.2, 2.955),
            )
            self.step(
                1,
                (0.078, 0.274, 0),
                [
                    (0.175, 0.58, 0.078, 1.93, 0, 0.34),
                    (0.82, 1.26, HIP, 2.84, 4, 0.22),
                    (1.68, 1.96, 0.11, 2.96, 5, 0.055),
                ],
            )
            self.step(
                -1,
                (-0.078, -0.6, 0),
                [
                    (-0.17, 0.26, -0.078, 1.13, 0, 0.365),
                    (0.48, 0.9, -0.082, 2.52, -3, 0.302),
                    (1.31, 1.62, -0.11, 2.96, -6, 0.11),
                ],
            )
            self.pitch = curve(t, (0, 11), (0.28, 7), (0.73, -6), (1.23, -3), (1.73, 6), (2.2, 2))
        else:
            period = 0.66 if tired else 0.555
            length = 0.38 if tired else 0.434
            self.z = length * t / period
            for sign in SIDES:
                first = 2 if sign == 1 else 1
                x = sign * (0.10 if tired else 0.093)
                moves = []
                for i in range(first, 10, 2):
                    h = (0.055 if sign == 1 else 0.048) if tired else 0.084
                    moves.append(
                        ((i - 0.79) * period, i * period, x, (i + 0.5) * length, 3 * sign, h)
                    )
                self.step(sign, (x, sign * 0.5 * length, 3 * sign), moves)
            self.pitch = 13 + 2 * np.sin(4 * t) if tired else 4
        left, right = self.feet[1], self.feet[-1]
        reach = right.position[:, 2] - left.position[:, 2]
        phase = np.clip(reach / (0.81 if run else 0.55), -1, 1)
        follow = phase
        if self.detailed:
            rate = 1 / (t[1] - t[0])
            phase = gaussian_filter1d(phase, max(0.5, 0.042 * rate), mode="nearest")
            lag = 0.042 if run else 0.074
            follow = np.interp(t - lag, t, phase)
        # Transfer weight toward the leg opposite the swinging heel.
        shift = right.position[:, 1] - left.position[:, 1]
        if run:
            self.y = curve(
                t,
                (0, 0.99),
                (0.095, 0.918),
                (0.22, 1.05),
                (0.38, 0.911),
                (0.535, 1.04),
                (0.712, 0.93),
                (0.87, 1.01),
                (1.04, 0.944),
                (1.25, 1.002),
                (1.45, 0.967),
                (1.73, 1.02),
                (2.0, 1.029),
                (2.2, 1.026),
            )
        else:
            self.y = 1.023 - 0.037 * phase**2 - (0.026 if tired else 0)
        if self.detailed:
            self.x = (0.02 if run else 0.043) * np.tanh(shift / (0.18 if run else 0.065))
            if tired:
                self.y += 0.009 * np.sin(t * 2 * np.pi / 0.66 - 0.8)
            self.yaw = phase * (5 if carry else 7)
            self.twist = -follow * (7 if carry else 15)
            self.roll = -self.x * 66
            self.head_yaw = -0.72 * (self.yaw + self.twist)
            self.nod = 18 + 4 * np.sin(2.9 * t) if tired else (5 if carry else -self.pitch * 0.5)
            if carry:
                self.pitch = 9 + 1.5 * np.sin(5.66 * t)
                self.nod = 6 + 1.8 * np.sin(4 * t)
            if tired:
                self.roll += 2.1 * np.sin(4.76 * t + 0.4)
        for sign in SIDES:
            if run:
                fast = 1 - smooth((t - 0.55) / 1.3)
                drive = phase * (15 + 34 * fast)
                if self.detailed:
                    fast = 1 - smooth((t - 0.68) / 1.34)
                    drive = 34 * follow + 9 * np.cos(9.2 * t - 2.7) * pulse(t, 1.58, 0.34)
                elbow = 17 + 62 * fast
                if self.detailed and self.tuning.run_elbow_delta:
                    # Experimental phase-relative bend, fading back to the common stop pose.
                    bend_phase = np.interp(t - self.tuning.run_elbow_lag, t, follow)
                    elbow += self.tuning.run_elbow_delta * fast * (0.25 + 0.75 * sign * bend_phase)
                self.arm[sign] = (
                    -10 - 22 * fast + sign * drive,
                    9 + 3 * fast,
                    elbow,
                )
            elif carry:
                self.arm[sign] = (-7, 12, 91)
                dy = 0.008 * np.sin(11 * t - 0.45) if self.detailed else 0.0
                if self.detailed:
                    # Keep a nearly level forearm and a common grip frame despite roll.
                    self.hands[sign] = xyz(
                        0.66 * self.x + sign * 0.216, self.y + 0.143 + dy, self.z + 0.4
                    )
                else:
                    self.hands[sign] = xyz(
                        self.x + sign * 0.193, self.y + 0.072 + dy, self.z + 0.402
                    )
            elif tired:
                drive = (
                    (follow * self.tuning.weary_swing + 1.5 * np.sin(t * 4.7))
                    if self.detailed
                    else phase * 7
                )
                self.arm[sign] = (-5 + sign * drive, 6, 11 + sign * 2 * phase)
            else:
                drive = phase * 25
                if self.detailed:
                    drive = (
                        follow * self.tuning.walk_swing
                        + 6 * pulse(t, 2.37, 0.112)
                        - 3 * pulse(t, 2.61, 0.10)
                    )
                self.arm[sign] = (-9 + sign * drive, 7, 18 + 6 * sign * phase)

    def stationary(self):
        t = self.t
        for sign in SIDES:
            x = 0.138 if self.action == "pickup" else 0.114
            self.step(sign, (sign * x, 0, 7 * sign), [])
        if self.action == "jump_land":
            self.jump()
        elif self.action == "sit_rise":
            depth = curve(
                t,
                (0, 0),
                (0.42, 0.02),
                (0.64, 0.15),
                (1.13, 0.96),
                (1.32, 1),
                (2.13, 1),
                (2.4, 0.93),
                (2.99, 0),
                (3.2, 0.018),
            )
            lean = curve(
                t,
                (0, 3),
                (0.36, 10),
                (0.77, 38),
                (1.16, 24),
                (1.55, 9),
                (1.96, 8),
                (2.43, 42),
                (2.78, 24),
                (3.13, 2),
                (3.2, 3),
            )
            self.y = 1.03 - 0.389 * depth
            self.z = curve(
                t,
                (0, 0),
                (0.45, 0.025),
                (0.72, -0.094),
                (1.28, -0.375),
                (2.04, -0.375),
                (2.42, -0.258),
                (2.79, -0.058),
                (3.03, 0.02),
                (3.2, 0),
            )
            self.pitch = lean if self.detailed else 4 + 20 * depth
            self.nod = -0.64 * self.pitch if self.detailed else 0.0
            reach = curve(
                t, (0, -9), (0.75, 32), (1.47, 8), (2, 7), (2.5, 39), (3.13, -10), (3.2, -9)
            )
            for sign in SIDES:
                self.arm[sign] = (reach, 8, 17 + 39 * depth)
        else:
            depth = curve(
                t,
                (0, 0),
                (0.28, 0.02),
                (0.64, 0.34),
                (1.075, 1),
                (1.26, 0.98),
                (1.95, 0.03),
                (2.26, 0),
                (2.48, 0.018),
                (3.2, 0.01),
            )
            self.y = 1.035 - (0.583 if self.detailed else 0.562) * depth
            self.z = -0.174 * depth
            self.pitch = curve(
                t, (0, 3), (0.37, 16), (0.94, 62), (1.24, 60), (1.95, 10), (2.2, 2), (3.2, 4)
            )
            self.nod = (
                curve(t, (0, 1), (0.33, 26), (1.08, 11), (1.63, -5), (2.35, 14), (3.2, 8))
                if self.detailed
                else 0
            )
            grip = smooth((t - 0.3) / 0.68)
            for sign in SIDES:
                self.arm[sign] = (12, 7, 14)
                self.hands[sign] = xyz(
                    sign * (0.24 - (0.024 if self.detailed else 0.046) * grip),
                    curve(
                        t,
                        (0, 0.91),
                        (0.31, 0.89),
                        (0.74, 0.54),
                        (1.053, 0.246 if self.detailed else 0.275),
                        (1.26, 0.246 if self.detailed else 0.275),
                        (1.66, 0.716 if self.detailed else 0.609),
                        (2.07, 1.104),
                        (2.31, 1.156),
                        (2.57, 1.112),
                        (3.2, 1.115),
                    ),
                    curve(
                        t,
                        (0, 0.064),
                        (0.45, 0.274),
                        (1.09, 0.327),
                        (1.4, 0.327),
                        (2.4, 0.397),
                        (3.2, 0.395),
                    ),
                )

    def jump(self):
        t = self.t
        start, end = 1.37, 1.83
        v = 9.81 * (end - start) / 2
        apex_base = 1.054 if self.detailed else 1.08
        depth = self.tuning.landing_depth if self.detailed else 0.25
        # Keep the ratio of compression distance to braking time near constant.
        bottom = end + 0.205 * depth / 0.224 if self.detailed else 2.035
        # Match position and velocity across toe-off and landing.
        self.y = CubicHermiteSpline(
            [0, 0.63, 0.85, 1.14, start, end, bottom, 2.55, 2.77, 3.0],
            [
                1.032,
                1.032,
                1.038,
                0.81,
                apex_base,
                apex_base,
                apex_base - depth,
                1.035,
                1.024,
                1.03,
            ],
            [0, 0, 0, 0, v, -v, 0, 0, 0, 0],
        )(t)
        self.pitch = curve(
            t, (0, 3), (0.8, 1), (1.128, 36), (1.393, -4), (1.8, 6), (2.07, 32), (2.61, 2), (3, 3)
        )
        self.nod = -0.6 * self.pitch if self.detailed else 0.0
        phase = np.clip((t - start) / (end - start), 0, 1)
        fold = np.sin(np.pi * phase) ** 2
        roll = curve(t, (0, 0), (1.25, 0), (start, 24), (1.54, 30), (end, 22), (1.952, 0), (3, 0))
        if self.detailed:
            roll = curve(
                t,
                (0, 0),
                (1.239, 0),
                (start, 24),
                (1.536, 32),
                (1.74, 34),
                (end, 28),
                (1.962, 0),
                (3, 0),
            )
        for sign, foot in self.feet.items():
            foot.contact = (t <= start) | (t >= end)
            foot.pitch = roll
            foot.position[:, 1] += np.where(foot.contact, 0.0, self.y - apex_base + 0.076 * fold)
            foot.position[:, 2] -= 0.133 * fold
            swing = curve(
                t,
                (0, -9),
                (0.77, 8),
                (1.09, -51),
                (1.38, 125),
                (1.55, 139),
                (1.84, 47),
                (2.05, 15),
                (2.44, -27),
                (2.81, -5),
                (3, -9),
            )
            if self.detailed:
                swing = curve(
                    t,
                    (0, -9),
                    (0.7, 7),
                    (1.058, -47),
                    (1.419, 118),
                    (1.6, 134),
                    (1.9, 80),
                    (2.07, 51),
                    (2.49, -23),
                    (2.826, -5),
                    (3, -9),
                )
            self.arm[sign] = (
                swing,
                (11 + 12 * fold) * np.cos(np.deg2rad(swing)) if self.detailed else 11 + 12 * fold,
                17 + 11 * fold,
            )

    def turn(self):
        t = self.t
        self.step(
            1, (0.107, 0, 5), [(0.56, 0.91, -0.022 if self.detailed else 0.034, -0.119, 89, 0.066)]
        )
        self.step(
            -1, (-0.107, 0, -5), [(0.97, 1.27, 0.099 if self.detailed else 0.045, 0.118, 98, 0.071)]
        )
        self.yaw = curve(t, (0, 0), (0.46, 2), (0.79, 37), (1.1, 83), (1.38, 97), (1.8, 94))
        self.x = curve(t, (0, 0), (0.62, -0.05), (0.96, 0.033), (1.41, 0.061), (1.8, 0.041))
        self.y = 1.03 - 0.051 * pulse(t, 0.68, 0.16) - 0.04 * pulse(t, 1.055, 0.13)
        self.z = curve(t, (0, 0), (0.55, 0.015), (0.98, -0.061), (1.4, 0.007), (1.8, 0))
        if self.detailed:
            chest = curve(
                t, (0, 0), (0.34, -3), (0.7, 42), (0.99, 94), (1.21, 111), (1.61, 99), (1.8, 100)
            )
            self.twist = chest - self.yaw
            self.head_yaw = (
                curve(
                    t,
                    (0, 0),
                    (0.23 + self.tuning.turn_delay, -5),
                    (0.54 + self.tuning.turn_delay, 72),
                    (0.91 + self.tuning.turn_delay, 128),
                    (1.28, 118),
                    (1.8, 115),
                )
                - chest
            )
            self.nod = curve(t, (0, 11), (0.27, 8), (0.53, -6), (1.06, 0), (1.8, -3))
            self.pitch += 6 * pulse(t, 0.587, 0.18) + 8 * pulse(t, 1.45, 0.225)
            self.roll = 3 * np.sin(t * 7) * pulse(t, 0.855, 0.44)
        for sign in SIDES:
            self.arm[sign] = (
                -10 + sign * 19 * pulse(t, 0.79, 0.24),
                7 + 9 * pulse(t, 0.82, 0.21),
                19,
            )

    def side(self):
        t = self.t
        self.step(
            1,
            (HIP, 0, 3),
            [
                (0.16, 0.54, 0.48, 0, 8, 0.091),
                (1.16, 1.53, 0.85, 0, 28, 0.086),
                (2.1, 2.46, 1.22, -0.094, 79, 0.098),
                (3.11, 3.49, 1.73, -0.08, 91, 0.069),
            ],
        )
        self.step(
            -1,
            (-HIP, 0, -3),
            [
                (0.665, 1.05, 0.286, 0, 0, 0.074),
                (1.64, 2.01, 0.747, 0.107, 48, 0.083),
                (2.58, 3.0, 1.494, 0.099, 89, 0.084),
            ],
        )
        self.x = curve(
            t,
            (0, 0),
            (0.16, -0.014),
            (0.51, 0.18),
            (0.83, 0.356),
            (1.13, 0.39),
            (1.54, 0.626),
            (1.84, 0.79),
            (2.05, 0.828),
            (2.46, 1.055),
            (2.96, 1.342),
            (3.6, 1.647),
        )
        self.y = 1.011 - 0.032 * np.cos((t - 0.05) * np.pi * 4)
        self.z = 0.03 * np.sin(2 * np.pi * t)
        self.yaw = curve(t, (0, 0), (1, 3), (1.6, 21), (2.43, 83), (2.97, 94), (3.6, 90))
        if self.detailed:
            self.head_yaw = (
                curve(t, (0, 5), (0.61, 28), (1.1, 26), (1.81, 91), (3.6, 90)) - self.yaw
            )
            self.yaw = curve(t, (0, 0), (1, 2), (1.68, 13), (2.37, 83), (2.95, 93), (3.6, 90))
            self.twist = curve(t, (0, 0), (1.14, 4), (1.57, 31), (2.23, 88), (3.6, 90)) - self.yaw
            self.head_yaw = (
                curve(t, (0, 3), (0.68, 21), (1.22, 19), (1.75, 91), (3.6, 90))
                - self.yaw
                - self.twist
            )
            self.roll = -5 * np.sin(2 * np.pi * t)
        for sign in SIDES:
            self.arm[sign] = (
                -10 + sign * 16 * np.cos(2 * np.pi * t),
                14 + 6 * np.sin(np.pi * t),
                23,
            )

    def trip(self):
        t = self.t
        self.step(
            1,
            (HIP, 0, 2),
            [
                (0.19, 0.57, 0.095, 0.465, 2, 0.105),
                (1.025, 1.284, 0.195, 1.493, 6, 0.182),
                (1.794, 2.156, 0.112, 2.246, 4, 0.101),
            ],
        )
        self.step(
            -1,
            (-HIP, -0.113, -4),
            [
                (0.602, 0.821, -0.087, 0.506 if self.detailed else 0.594, -6, 0.062),
                (0.88, 1.025, -0.104, 0.826, -9, 0.031),
                (1.31, 1.733, -0.069, 1.883, -5, 0.153),
            ],
        )
        self.z = curve(
            t,
            (0, 0),
            (0.35, 0.123),
            (0.576, 0.331),
            (0.86, 0.664),
            (1.05, 0.926),
            (1.38, 1.467),
            (1.73, 1.783),
            (2.1, 2.085),
        )
        self.y = curve(
            t,
            (0, 1.027),
            (0.27, 1.004),
            (0.54, 0.983),
            (0.72, 1.011),
            (0.89, 0.951),
            (1.09, 0.839),
            (1.302, 0.949),
            (1.411, 0.886),
            (1.672, 1.014),
            (2.1, 0.991),
        )
        self.x = curve(
            t,
            (0, 0),
            (0.32, -0.03),
            (0.74, 0.05),
            (0.997, -0.016),
            (1.45, 0.139),
            (1.83, 0.013),
            (2.1, 0.02),
        )
        self.pitch = curve(
            t,
            (0, 5),
            (0.772, 7),
            (0.953, 32),
            (1.16, self.tuning.trip_pitch if self.detailed else 53),
            (1.392, 32),
            (1.707, -9),
            (2.1, 6),
        )
        if self.detailed:
            self.roll = curve(t, (0, 1), (0.846, 0), (1.04, -13), (1.43, 15), (1.83, -4), (2.1, 1))
            self.nod = curve(t, (0, 1), (0.86, 5), (1.02, 9), (1.281, -36), (1.728, 3), (2.1, -1))
            self.yaw = curve(t, (0, 0), (0.62, -7), (0.975, 14), (1.37, -12), (1.805, 8), (2.1, -5))
            self.twist = -2 * self.yaw
        for sign in SIDES:
            delay = 0.067 * sign if self.detailed else 0
            self.arm[sign] = (
                curve(
                    t + delay,
                    (0, -9),
                    (0.55, -9 - 15 * sign),
                    (0.84, -3),
                    (1.18, 73 + sign * 24),
                    (1.54, 57 - sign * 34),
                    (1.835, -32),
                    (2.1, -7),
                ),
                8 + (48 - sign * 15) * pulse(t + delay, 1.273, 0.283),
                19 + 19 * pulse(t, 1.185, 0.19),
            )

    def plan(self):
        if self.action in ("walk_stop", "run_brake", "carry", "weary"):
            self.gait()
        elif self.action == "sidestep":
            self.side()
        elif self.action == "stumble":
            self.trip()
        elif self.action == "notice_turn":
            self.turn()
        else:
            self.stationary()

    def pose(self, fps):
        self.plan()
        rig = mannequin()
        c = Clip.still(rig, len(self.t), fps)
        c.translations[:, 0] = xyz(self.x, self.y, self.z)
        # Compose pelvis, spine, thorax and gaze from absolute target attitudes.
        hip_share = (
            0.49 if self.detailed and self.action in ("pickup", "sit_rise", "stumble") else 0.26
        )
        pelvis = orientation(self.yaw, hip_share * self.pitch, -0.5 * self.roll)
        chest = orientation(self.yaw + self.twist, self.pitch, self.roll)
        spine = orientation(
            self.yaw + 0.42 * self.twist, (0.5 + 0.5 * hip_share) * self.pitch, 0.32 * self.roll
        )
        neck = orientation(
            self.yaw + self.twist + 0.44 * self.head_yaw,
            self.pitch + 0.46 * self.nod,
            0.72 * self.roll,
        )
        head = orientation(
            self.yaw + self.twist + self.head_yaw, self.pitch + self.nod, 0.42 * self.roll
        )
        c.local[:, 0] = pelvis
        for name, parent, child in (
            ("Spine", pelvis, spine),
            ("Chest", spine, chest),
            ("Neck", chest, neck),
            ("Head", neck, head),
        ):
            c.local[:, rig.index(name)] = mul(inv(parent), child)
        for sign, side in SIDES.items():
            swing, spread, flex = self.arm[sign]
            shoulder = mul(
                orientation(self.yaw + self.twist, 0, sign * spread), orientation(0, -swing)
            )
            c.local[:, rig.index(side + "Arm")] = mul(inv(chest), shoulder)
            c.local[:, rig.index(side + "ForeArm")] = orientation(0, -flex)
        self.legs(c, fps, pelvis)
        for sign, side in SIDES.items():
            foot = self.feet[sign]
            limb = Limb(side + "UpLeg", side + "Leg", side + "Foot")
            pole = rotate(orientation(0.65 * foot.yaw + 0.35 * self.yaw), [0, 0, 1])
            ik = solve_two_bone(
                c, limb, foot.position, pole=pole, tip_world=orientation(foot.yaw, foot.pitch)
            )
            c.local = ik.local
            c.local[:, rig.index(side + "ToeBase")] = orientation(0, -np.maximum(foot.pitch, 0))
            c.contacts[side + "ToeBase"] = foot.contact
            if self.detailed and self.action == "sit_rise":
                # Briefly rest the hands on the thighs. Blend out before rising.
                target = c.fk()[0][:, rig.index(side + "Leg")] + [sign * 0.028, 0.065, -0.127]
                arm = Limb(side + "Arm", side + "ForeArm", side + "Hand")
                rest = solve_two_bone(
                    c, arm, target, pole=[sign * 0.45, -0.6, -1], tip_world=orientation(0, -90)
                )
                weight = smooth((self.t - 1.05) / 0.409) * (1 - smooth((self.t - 1.947) / 0.338))
                c.local = mix(c.local, rest.local, weight[:, None])
            if sign in self.hands:
                arm = Limb(side + "Arm", side + "ForeArm", side + "Hand")
                shoulder = c.fk()[0][:, rig.index(arm.base)]
                desired = self.hands[sign] - shoulder
                length = np.linalg.norm(desired, axis=-1, keepdims=True)
                # Soft reach over the last few cm instead of snapping a straight elbow.
                distance = length - 0.014 * np.logaddexp(0, (length - 0.566) / 0.014)
                goal = shoulder + desired * (distance / length)
                ik = solve_two_bone(
                    c,
                    arm,
                    goal,
                    pole=[0.48 * sign, -1, -0.67],
                    tip_world=orientation(0, -90),
                )
                c.local = ik.local
        return c

    def legs(self, c, fps, pelvis):
        """Limit pelvis height to the common two-leg reach envelope.

        Tilt about the distal end during toe-off. A smooth conservative ceiling
        avoids switching directly between a bent and perfectly straight knee.
        """
        cap = c.root[:, 1].copy()
        for sign, foot in self.feet.items():
            # Keep even the toe end above ground. A pitch arc on swings is relative
            # to the rotating toe/heel support, so the heel can rise before toe-off.
            pivot = xyz(0, -ANKLE, np.where(foot.pitch > 0, 0.155, -0.065))
            base = orientation(foot.yaw)
            q = orientation(foot.yaw, foot.pitch)
            foot.position += rotate(base, pivot) - rotate(q, pivot)
            h = rotate(pelvis, [sign * HIP, -0.07, 0])
            v = c.root + h - foot.position
            radial = v[:, 0] ** 2 + v[:, 2] ** 2
            reach = np.sqrt(np.maximum(0.885**2 - radial, 0))
            cap = np.minimum(cap, foot.position[:, 1] + reach - h[..., 1])
        # Smooth downward corrections only, preserving the original arc where feasible.
        if self.action == "jump_land":
            c.translations[:, 0, 1] = cap
            return
        # For each violating sample, lower a neighbourhood with a Gaussian bell.
        # The centre is corrected exactly and no other sample is raised.
        radius = 0.052 if self.action == "run_brake" else 0.063
        y = gaussian_filter1d(cap, max(0.5, radius * fps), mode="nearest")
        for j in np.argsort(cap - y):
            if y[j] > cap[j]:
                y -= (y[j] - cap[j]) * pulse(self.t, self.t[j], radius)
        c.translations[:, 0, 1] = y


def generate(action, *, fps=60.0, stage="final", tuning=None):
    """Generate independent key poses, contact-resolved or layered motion."""
    if action not in ACTIONS or stage not in ("block", "pin", "final") or not 1 <= fps <= 480:
        raise ValueError("unknown action, stage or unsupported generation fps (1..480)")
    duration = ACTIONS[action][0]
    t = np.arange(round(fps * duration) + 1) / fps
    if tuning is not None and (stage != "final" or not isinstance(tuning, Tuning)):
        raise ValueError("a Tuning object is valid only for the final stage")
    tuning = tuning or Tuning()
    c = Score(action, t, stage == "final", tuning).pose(fps)
    if stage == "block":
        # Conventional blocking: sample sparse local poses, interpolate without IK.
        keys = np.unique(np.r_[np.arange(0, len(c), max(1, round(fps / 5))), len(c) - 1])
        blocked = Clip(c.rig, 1.0, c.local[keys], c.translations[keys])
        blocked = sample(blocked, np.interp(np.arange(len(c)), keys, np.arange(len(keys))), fps)
        c.local, c.translations = blocked.local, blocked.translations
    c.sources = [{"id": f"motion-forge/1/{action}/{stage}", "kind": "procedural"}]
    c.meta = {
        "action": action,
        "stage": stage,
        "contacts": "planned ToeBase support",
        "tuning": asdict(tuning) if stage == "final" else {},
        "history": ["generated from authored score"],
    }
    return c
