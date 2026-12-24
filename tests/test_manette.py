"""Tests sans manette : python tests/test_manette.py (rejoue deux vraies captures)."""
import json
import os
import struct
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import duml  # noqa: E402
import ecran  # noqa: E402
import manettes  # noqa: E402
import reglages  # noqa: E402
from rc_motion_gamepad import (DEFAULT_CAL as C, GET_BUTTONS, State, WheelPulses, curve,  # noqa: E402
                               heading, mount, normalize, outputs, parse_calibration)


def cfg(**changes):
    assert all(reglages.valid(k, v) for k, v in changes.items())
    return {**reglages.DEFAULTS, **changes}


def reply(set_, id_, data):
    return duml.Frame(6, 10, 0, 0x80, set_, id_, data, b"")


def buttons(bits, wheel):
    return reply(6, GET_BUTTONS, bytes([0, bits, 0]) + struct.pack("<H", wheel) + b"\0\x30\0\0")


# lecture brute, calibration, trames
assert normalize(1670, C[0]) == 0 and normalize(1648, C[0]) == 0 and normalize(1690, C[0]) == 0
assert normalize(475, C[0]) == -1 and normalize(2217, C[0]) == 1
assert parse_calibration(bytes.fromhex("0037028606a908b1024506000a0b039806280a")) == C
assert parse_calibration(b"") is None
frame, p = duml.build(6, 6, 0x38, b"abc"), duml.Parser()
assert [f.data for part in (b"\x55\x01", frame[:5], frame[5:]) for f in p.feed(part)] == [b"abc"]

# molette : passage par zero du compteur, puis impulsions
s = State(cfg())
for w in (0x000, 0xFF0, 0xFD0):
    s.feed(buttons(0, w), 0)
assert s.notches == -3
wp = WheelPulses()
assert [wp.step(s, i * 0.05) for i in range(7)] == [-1, 0, -1, 0, -1, 0, 0]
# recentrage : entree au choix, appui long, puis reprise apres le relachement


def tilted(**changes):
    st = State(cfg(**changes))
    st.roll, st.pitch, st.yaw, st.yaw0, st.imu_time = 20, 60, 30, 0, 0.0
    return st


for key, bit in (("molette", 0x10), ("photo", 0x08)):
    s = tilted(recentrer=key)
    for t, bits, centered in ((0.0, 0x1A & ~bit, False), (0.9, 0x1A & ~bit, False),
                              (1.0, bit, False), (1.5, bit, False), (2.1, bit, True)):
        s.feed(buttons(bits, 0), t)
        s.check_recenter(t)
        assert (s.angles() == (0, 0, 0)) is centered, (key, t)
    s.roll += 3                             # la main bouge en relachant
    s.feed(buttons(0, 0), 2.5)
    s.check_recenter(2.5)
    assert s.angles()[0] == 3
    s.check_recenter(2.9)
    assert s.angles() == (0, 0, 0)
    s.roll += 3                             # ensuite, plus rien ne recentre
    s.check_recenter(5.0)
    assert s.angles()[0] == 3
for changes, field, value, centered in (
        ({"recentrer": "Aucun"}, "buttons", 0x1E, False),
        ({"recentrer": "photo", "recentrage": 0}, "buttons", 0x08, True),
        ({"recentrer": "pousser", "recentrage": 0}, "trigger", 0.9, True),
        ({"recentrer": "cran+"}, "pulse", 1, True), ({"recentrer": "cran+"}, "pulse", -1, False)):
    s = tilted(**changes)
    setattr(s, field, value)
    s.check_recenter(0.0)
    s.check_recenter(9.0)
    assert (s.angles() == (0, 0, 0)) is centered, changes
s = tilted(recentrage=0)                    # affecter une entree deja pressee ne recentre pas
s.buttons, s.cfg["recentrer"] = 0x08, "photo"
s.check_recenter(0.0)
assert s.angles() != (0, 0, 0)
assert not s.feed(duml.Frame(6, 10, 0, 0, 3, 0x2B, struct.pack("<4f", *[float("nan")] * 4), b""), 3)

# reglages : affectations, inversions, addition, courbe
s = State(cfg())
s.x, s.trigger, s.buttons, s.pulse = 0.5, -1.0, 0x08 | 0x02, 1
out, mask = outputs(s)
assert out["RX"] == out["RY"] == 0  # inclinaison pas encore recue
assert out["LX"] == 0.5 and out["RT"] == 1 and out["LT"] == 0 and mask == 0x1000 | 0x4000 | 0x0001
s.cfg = cfg(**{"joy_x+": "RY-", "tirer": "LY-", "photo": "Start", "verrou": "Aucun",
               "cran+": "RB"})
out, mask = outputs(s)
assert (out["LX"], out["RY"], out["LY"], out["RT"], mask) == (0, -0.5, -1, 0, 0x0010 | 0x0200)
s.cfg, s.yaw0, s.yaw, s.imu_time = cfg(), 0, 90, 0.0
assert outputs(s)[0]["LX"] == 1  # joystick + lacet, borne a 1
assert curve(1, 100) == 1 and curve(-0.5, 100) == -0.125 and curve(0.5, 0) == 0.5
# n'importe quelle entree vers n'importe quelle sortie
assert set(ecran.TARGET_LABELS) == set(reglages.TARGETS)
assert len(set(ecran.TARGET_LABELS.values())) == len(reglages.TARGETS)
assert {k for k, _ in ecran.GESTURES} == set(reglages.SOURCES)
FULL = {"joy_x": ("x", 1), "joy_y": ("y", 1), "roulis": ("roll", 90), "tangage": ("pitch", 80),
        "lacet": ("yaw", 90)}
for source in reglages.SOURCES:
    for target in reglages.TARGETS:
        s = State(cfg(**{**dict.fromkeys(reglages.SOURCES, "Aucun"), source: target}))
        s.imu_time, s.roll0, s.pitch0, s.yaw0 = 0.0, 0, 0, 0
        sign = -1 if source.endswith("-") else 1
        if source[:-1] in FULL:
            name, size = FULL[source[:-1]]
            setattr(s, name, sign * size)
        elif source in ("tirer", "pousser"):
            s.trigger = 1 if source == "pousser" else -1
        elif source.startswith("cran"):
            s.pulse = sign
        else:
            s.buttons = {"photo": 8, "mode": 4, "verrou": 2, "molette": 16}[source]
        axes, mask = outputs(s)
        active = [k for k, v in axes.items() if v] + [b for b, m in reglages.BUTTONS.items()
                                                      if mask & m]
        assert active == ([] if target == "Aucun" else
                          [target if target in reglages.BUTTONS else target[:2]])
# un angle maximal par sens
for name, field in (("roulis", "roll"), ("tangage", "pitch"), ("lacet", "yaw")):
    s = State(cfg(mort_inclinaison=0, **{f"max_{name}-": 20, f"max_{name}+": 40}))
    s.imu_time, s.roll0, s.pitch0, s.yaw0 = 0.0, 0, 0, 0
    for angle, value in ((-20, -1), (-10, -0.5), (20, 0.5), (40, 1)):
        setattr(s, field, angle)
        assert abs(s.moves()[name] - value) < 1e-9
# mouvement regle sur un bouton : seuil, puis relachement un peu plus bas
s = State(cfg(**{"joy_x+": "A"}))
states = []
for s.x in (0.45, 0.55, 0.45, 0.35, 0.45):
    states.append(outputs(s)[1])
assert states == [0, 0x1000, 0x1000, 0, 0]

# dessins : chaque sortie Xbox est cliquable, et une seule fois
xbox = manettes.Xbox(456, 372)
assert xbox.hit(1, 1) is None
for target in reglages.TARGETS[1:]:
    assert xbox.hit(*xbox.center(target)) == target
idle = dict.fromkeys(("LX", "LY", "RX", "RY", "LT", "RT"), 0.0)
rest = xbox.render(idle, 0).tobytes()
for name in idle:                       # chaque sortie change le dessin
    assert xbox.render({**idle, name: 1.0}, 0).tobytes() != rest
for bit in reglages.BUTTONS.values():
    assert xbox.render(idle, bit).tobytes() != rest
# RC Motion 3 en 3D : sens des rotations (x avant, y droite, z bas)
turn = manettes.attitude
assert turn(0, 0, 90)[1][0] > 0.99      # lacet + : l'avant va a droite
assert turn(0, 90, 0)[2][0] < -0.99     # tangage + : l'avant monte
assert turn(90, 0, 0)[1][2] < -0.99     # roulis + : le haut (-z) va a droite
dji, pose = manettes.Dji(200, 200, 12), dict.fromkeys(("x", "y", "trigger", "wheel"), 0.0)
rest = dji.render((0, 0, 0), pose).tobytes()
for part in dji.parts:                  # au repos, coque et joystick sont centres et droits
    if part.color == manettes.BODY or part.name == "stick":
        xs = [dji.project((x - dji.middle[0], y, dji.middle[1] - z))[0]
              for x, y, z in manettes.rest_pose(part.verts)]
        assert abs(min(xs) + max(xs) - dji.size[0]) < 1
for _, circle, arc, _ in dji.rings(0, 0, 0, ((35, 35),) * 3):     # cercles dans l'axe aussi
    xs = [p[0] for p in circle]
    assert abs(min(xs) + max(xs) - dji.size[0]) < 1 and abs(arc[-1][0] - dji.size[0] / 2) < 1
for change in ({"x": 1.0}, {"y": 1.0}, {"trigger": -1.0}, {"wheel": 8.0}):
    assert dji.render((0, 0, 0), {**pose, **change}).tobytes() != rest
for name in ("photo", "mode", "verrou", "molette"):
    assert dji.render((0, 0, 0), pose, {name}).tobytes() != rest
# detection : une entree deja a fond au depart ne compte pas avant d'etre revenue au repos
det = ecran.Detector()
assert det.feed({"tirer": 1.0, "photo": 0.0}) is None
assert det.feed({"tirer": 1.0, "photo": 0.0}) is None
assert det.feed({"tirer": 1.0, "photo": 1.0}) == "photo"
assert det.feed({"tirer": 0.1, "photo": 0.0}) is None
assert det.feed({"tirer": 0.95, "photo": 0.0}) == "tirer"

# fichier : aller-retour, valeurs invalides et fichier abime ignores
with tempfile.TemporaryDirectory() as d:
    f = os.path.join(d, "r.json")
    reglages.save(cfg(**{"max_lacet-": 50}, photo="Guide"), f)
    assert reglages.load(f) == cfg(**{"max_lacet-": 50}, photo="Guide")
    with open(f, "w") as fh:
        json.dump({"max_lacet+": 5000, "photo": "??", "mode": 1, "x": 1,
                   "montage": 20}, fh)
    assert reglages.load(f) == cfg(montage=20)
    with open(f, "w") as fh:
        fh.write("{")
    assert reglages.load(f) == cfg() == reglages.load(f + "absent")
    with open(f, "w") as fh:  # fichier de la version 0.9.1
        json.dump({"axe_joy_y": "RY", "inv_joy_y": True, "axe_lacet": "Aucun",
                   "gachette_tiree": "LY+", "btn_mode": "Aucun", "molette_bas": "LB"}, fh)
    assert reglages.load(f) == cfg(**{"joy_y-": "RY+", "joy_y+": "RY-", "lacet-": "Aucun",
                                      "lacet+": "Aucun", "tirer": "LY+", "mode": "Aucun",
                                      "cran-": "LB"})
    for old, new in (({"recentrage": 0}, cfg(recentrer="Aucun")),      # 0 voulait dire desactive
                     ({"recentrage": 0, "recentrer": "mode"}, cfg(recentrage=0, recentrer="mode")),
                     ({"angle_lacet": 60, "max_lacet+": 80},
                      cfg(**{"max_lacet-": 60, "max_lacet+": 80})),
                     ({"recentrer": "roulis+"}, cfg())):
        with open(f, "w") as fh:
            json.dump(old, fh)
        assert reglages.load(f) == new
assert all(reglages.valid(k, v) for k, v in reglages.DEFAULTS.items())


def replay(name, center_last=False):
    with open(os.path.join(HERE, name)) as fh:
        j = json.load(fh)
    st, out = State(cfg()), [[] for _ in j["steps"]]
    if center_last:  # cap de reference : la pose normale finale
        q = [r for r in j["log"] if r[-2] == 0x2B][-1]
        st.yaw0 = heading(*mount(*struct.unpack_from("<4f", bytes.fromhex(q[-1]))))
    for r in j["log"]:
        st.feed(reply(r[-3], r[-2], bytes.fromhex(r[-1])), r[1])
        out[r[0]].append((tuple(st.moves().values())[2:], st.buttons))
    return out


NORMAL, LEFT, RIGHT, UP, DOWN, TURN_L, TURN_R, NORMAL2 = (o[-1][0] for o in
                                                         replay("capture_inclinaison.json", True))
assert LEFT[0] == -1 and RIGHT[0] == 1 and UP[1] == 1 and DOWN[1] == -1
assert TURN_L[2] == -1 and TURN_R[2] == 1
assert max(map(abs, NORMAL)) < 0.3 and max(map(abs, NORMAL2)) < 0.1  # pose a main levee
for pose, axis in ((LEFT, 0), (RIGHT, 0), (UP, 1), (DOWN, 1), (TURN_L, 2), (TURN_R, 2)):
    assert all(abs(v) < 0.3 for i, v in enumerate(pose) if i != axis), pose  # axes independants
seen = [{b for _, b in o} for o in replay("capture_boutons.json")]
assert 8 in seen[1] and 4 in seen[2] and 2 in seen[3] | seen[4] and 16 in seen[5]
print("tests OK")
