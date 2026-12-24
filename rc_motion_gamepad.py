"""DJI RC Motion 3 -> manette Xbox 360 virtuelle (ViGEmBus), sans fenetre.

Les reglages (reglages.json) se modifient dans l'ecran de controle : ecran.py.
"""
import argparse
import ctypes
import math
import struct
import time

import vgamepad

import dji_usb
import duml
import reglages

RC, CMD_RC = 0x06, 0x06
GET_CALIBRATION, GET_AXES, GET_BUTTONS = 0x38, 0xF5, 0x7B
IMU_SWITCH, IMU_ON, IMU_OFF = 0xB1, b"\x0c", b"\x0d"
IMU_PUSH = (0x03, 0x2B)
# (min, centre, max) si la manette ne donne pas sa calibration : gachette, joystick X, joystick Y
DEFAULT_CAL = [(567, 1670, 2217), (689, 1605, 2560), (779, 1688, 2600)]
OUTER = 0.96            # pleine echelle atteinte un peu avant la butee
GRIP_PITCH = -14.0      # tangage du capteur dans la prise en main naturelle, en degres
SETTLE = 0.3            # delai apres le relachement avant de reprendre le centre, en secondes
PULSE = 0.04            # duree d'un appui de croix par cran de molette

PHOTO, MODE, LOCK, WHEEL_PRESS = 0x08, 0x04, 0x02, 0x10
BUTTONS = {"photo": PHOTO, "mode": MODE, "verrou": LOCK, "molette": WHEEL_PRESS}
MOVES = ("joy_x", "joy_y", "roulis", "tangage", "lacet")


def normalize(raw, cal, deadzone=0.05):
    """Valeur brute -> [-1, 1] avec zone morte au centre."""
    lo, mid, hi = cal
    v = (raw - mid) / ((hi - mid) if raw >= mid else (mid - lo))
    mag = min(max((abs(v) - deadzone) / (OUTER - deadzone), 0.0), 1.0)
    return -mag if v < 0 and mag else mag


def parse_calibration(data):
    if len(data) < 19 or data[0] != 0:
        return None
    v = struct.unpack_from("<9H", data, 1)
    cal = [v[0:3], v[3:6], v[6:9]]
    return cal if all(0 < a < b < c < 4096 for a, b, c in cal) else None


def mount(w, x, y, z, angle=40.0):
    """Tourne le repere du capteur pour que pencher ne cree ni lacet ni tangage parasites."""
    c, s = math.cos(math.radians(angle / 2)), math.sin(math.radians(angle / 2))
    return w * c - y * s, x * c - z * s, y * c + w * s, z * c + x * s


def tilt_angles(w, x, y, z):
    """Quaternion (corps x avant, y droite, z bas) -> roulis (+droite), tangage (+haut) en degres."""
    dx, dy, dz = 2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)
    return math.degrees(math.atan2(dy, dz)), math.degrees(math.asin(max(-1.0, min(1.0, -dx))))


def heading(w, x, y, z):
    """Lacet en degres, + vers la droite."""
    return math.degrees(math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z)))


def wrap180(a):
    return (a + 180.0) % 360.0 - 180.0


def tilt_axis(angle, full, deadzone):
    mag = min(max((abs(angle) - deadzone) / (full - deadzone), 0.0), 1.0)
    return -mag if angle < 0 and mag else mag


def curve(v, percent):
    """Adoucit le centre : melange de v et v^3."""
    k = percent / 100
    return v * (1 - k) + v ** 3 * k


class State:
    """Etat des commandes, mis a jour trame par trame."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.cal = DEFAULT_CAL
        self.trigger = self.x = self.y = 0.0
        self.roll = self.pitch = self.yaw = 0.0
        self.mount = cfg["montage"]
        self.yaw0 = None            # cap de reference : la premiere mesure
        self.roll0, self.pitch0 = 0.0, GRIP_PITCH + self.mount
        self.buttons = 0
        self.wheel = None
        self.notches = 0            # crans de molette en attente (+/-)
        self.pulse = 0              # cran en cours d'envoi
        self.press_since = None     # appui en cours sur l'entree qui recentre
        self.recenter_key = cfg["recentrer"]
        self.recentered, self.settle = False, None
        self.pressed = set()        # entrees analogiques qui pressent un bouton
        self.imu_time = None

    def feed(self, f, now):
        """Renvoie True si la trame a ete utilisee."""
        d = f.data
        if (f.set, f.id) == IMU_PUSH and len(d) >= 16:
            q = struct.unpack_from("<4f", d)
            if not 0.98 < math.sqrt(sum(v * v for v in q)) < 1.02:  # rejette aussi NaN
                return False
            angle = self.cfg["montage"]
            q = mount(*q, angle)
            self.roll, self.pitch = tilt_angles(*q)
            self.yaw = heading(*q)
            if self.yaw0 is None:
                self.yaw0 = self.yaw
            if angle != self.mount:  # le centre dependait de l'ancien angle
                self.mount = angle
                self.recenter()
            self.imu_time = now
            return True
        if not f.type & 0x80 or f.set != CMD_RC or not d or d[0] != 0:
            return False
        if f.id == GET_CALIBRATION:
            self.cal = parse_calibration(d) or self.cal
        elif f.id == GET_AXES and len(d) >= 7:
            raw, stick = struct.unpack_from("<3H", d, 1), self.cfg["mort_joystick"] / 100
            self.trigger = normalize(raw[0], self.cal[0], self.cfg["mort_gachette"] / 100)
            self.x = normalize(raw[1], self.cal[1], stick)
            self.y = 0.0 - normalize(raw[2], self.cal[2], stick)  # brut bas = joystick vers le haut
        elif f.id == GET_BUTTONS and len(d) >= 5:
            self._buttons(d[1], struct.unpack_from("<H", d, 3)[0] & 0xFFF, now)
        else:
            return False
        return True

    def _buttons(self, bits, wheel, now):
        if self.wheel is not None:
            delta = ((wheel - self.wheel + 0x800) & 0xFFF) - 0x800  # compteur 12 bits, 16 par cran
            self.notches = max(-10, min(10, self.notches + round(delta / 16)))
        self.wheel = wheel
        self.buttons = bits

    def check_recenter(self, now):
        """Recentre quand l'entree choisie est maintenue, puis encore juste apres le relachement :
        la main bouge un peu en relachant."""
        key = self.cfg["recentrer"]
        if key != self.recenter_key:        # nouvelle affectation : attendre un nouvel appui
            self.recenter_key, self.press_since, self.settle = key, math.inf, None
        if self.settle is not None and now >= self.settle:
            self.settle = None
            self.recenter()
        level = 0.0 if key == reglages.NONE else self.sources()[key]
        if level < self.cfg["seuil_bouton"] / 100 - (0.1 if self.press_since is not None else 0.0):
            if self.recentered:
                self.settle = now + SETTLE
            self.press_since, self.recentered = None, False
            return
        if self.press_since is None:
            self.press_since = now
        # un cran de molette est trop bref pour etre maintenu
        hold = 0 if key.startswith("cran") else self.cfg["recentrage"]
        if now - self.press_since >= hold:
            self.recenter()
            self.press_since, self.recentered = math.inf, True  # une seule fois par appui

    def recenter(self):
        self.roll0, self.pitch0, self.yaw0 = self.roll, self.pitch, self.yaw

    def angles(self):
        """Roulis, tangage, lacet en degres par rapport au centre."""
        if self.imu_time is None:  # rien recu : ne pas inventer une inclinaison
            return 0.0, 0.0, 0.0
        return (wrap180(self.roll - self.roll0), self.pitch - self.pitch0,
                wrap180(self.yaw - self.yaw0))

    def moves(self):
        """Chaque mouvement physique dans [-1, 1], avant courbe."""
        dead = self.cfg["mort_inclinaison"]
        tilts = (tilt_axis(a, self.cfg[f"max_{n}{'-' if a < 0 else '+'}"], dead)
                 for a, n in zip(self.angles(), MOVES[2:]))
        return dict(zip(MOVES, (self.x, self.y, *tilts)))

    def sources(self, curved=False):
        """Chaque entree reglable (cles de reglages.SOURCES), de 0 a 1."""
        out = {}
        for name, v in self.moves().items():
            if curved:
                kind = "joystick" if name.startswith("joy") else "inclinaison"
                v = curve(v, self.cfg["courbe_" + kind])
            out[name + "-"], out[name + "+"] = max(0.0, -v), max(0.0, v)
        out["tirer"], out["pousser"] = max(0.0, -self.trigger), max(0.0, self.trigger)
        out.update({key: float(bool(self.buttons & bit)) for key, bit in BUTTONS.items()})
        out["cran+"], out["cran-"] = float(self.pulse > 0), float(self.pulse < 0)
        return out


def outputs(st):
    """Etat Xbox a envoyer : ({LX, LY, RX, RY, LT, RT}, masque des boutons)."""
    out, mask = dict.fromkeys(("LX", "LY", "RX", "RY", "LT", "RT"), 0.0), 0
    threshold = st.cfg["seuil_bouton"] / 100
    for key, v in st.sources(curved=True).items():
        target = st.cfg[key]
        if target in reglages.BUTTONS:
            # relachement un peu plus bas que l'appui, pour ne pas trembler au seuil
            if v >= threshold - (0.1 if key in st.pressed else 0.0):
                st.pressed.add(key)
                mask |= reglages.BUTTONS[target]
            else:
                st.pressed.discard(key)
        elif target != reglages.NONE:
            out[target[:2]] += -v if target.endswith("-") else v
    return {k: max(-1.0, min(1.0, v)) for k, v in out.items()}, mask


class WheelPulses:
    """Transforme les crans de molette en appuis brefs sur la croix."""

    def __init__(self):
        self.current, self.until = 0, 0.0

    def step(self, state, now):
        if now >= self.until:
            if self.current:             # relachement entre deux appuis
                self.current, self.until = 0, now + PULSE
            elif state.notches:
                self.current = 1 if state.notches > 0 else -1
                state.notches -= self.current
                self.until = now + PULSE
        return self.current


def apply(pad, st):
    out, mask = outputs(st)
    pad.left_joystick_float(out["LX"], out["LY"])
    pad.right_joystick_float(out["RX"], out["RY"])
    pad.left_trigger_float(out["LT"])
    pad.right_trigger_float(out["RT"])
    pad.report.wButtons = mask
    pad.update()
    return out, mask


def new_pad():
    try:
        pad = vgamepad.VX360Gamepad()
    except RuntimeError:  # Windows installe le pilote Xbox la premiere fois
        time.sleep(3)
        pad = vgamepad.VX360Gamepad()
    # Sans un vrai changement d'etat, Windows garde une position initiale parasite.
    time.sleep(1)
    pad.left_joystick(1, 1)
    pad.update()
    time.sleep(0.1)
    pad.reset()
    pad.update()
    return pad


class Link:
    """Etat partage avec l'ecran de controle."""

    def __init__(self):
        self.stop = False
        self.state = None       # State de la session en cours, None si deconnectee
        self.status = "Demarrage..."
        self.hz = 0.0
        self.driver_missing = False
        self.recenter = False   # demande de recentrage venant de la fenetre


def session(pad, st, deadline, link):
    dev = dji_usb.Device(timeout_ms=10)
    parser, wheel, seq = duml.Parser(), WheelPulses(), 0

    def send(cmd_id, data=b""):
        nonlocal seq
        seq = (seq + 1) & 0xFFFF
        dev.write(duml.build(RC, CMD_RC, cmd_id, data, seq=seq))

    try:
        send(GET_CALIBRATION)
        print("RC Motion 3 connecte.")
        link.status = "Connexion..."
        last_reply = shown = time.perf_counter()
        next_poll = next_imu = 0.0
        count = 0
        while (now := time.perf_counter()) < deadline and not link.stop:
            if now >= next_imu:
                # (re)demande l'inclinaison si elle n'arrive pas ou s'est arretee
                if st.imu_time is None or now - st.imu_time > 0.5:
                    send(IMU_SWITCH, IMU_ON)
                next_imu = now + 1.0
            if now >= next_poll:
                send(GET_AXES)
                send(GET_BUTTONS)
                next_poll = now + 0.015
            for f in parser.feed(dev.read()):
                if f.type == 0x40 and f.set == 0 and f.id in (0x81, 0x82):
                    # accuse de reception, sinon la manette repete ce message sans cesse
                    dev.write(duml.build(f.src, 0, f.id, b"\0", seq=f.seq, cmd_type=0x80))
                elif st.feed(f, now) and f.set == CMD_RC:
                    last_reply = now
                    link.state, link.status, link.driver_missing = st, "Connecté", False
                    count += f.id == GET_AXES
            if now - last_reply > 1.5:
                raise OSError("la manette ne repond plus")
            if link.recenter:
                link.recenter = False
                st.recenter()
            st.pulse = wheel.step(st, now)
            st.check_recenter(now)
            v, mask = apply(pad, st)
            if now - shown >= 0.25:
                link.hz = count / (now - shown)
                tilt = "ok" if st.imu_time and now - st.imu_time < 0.5 else "ABSENTE"
                print("\r" + "  ".join(f"{k} {n:+.2f}" for k, n in v.items())
                      + f"  boutons {mask:04x}  inclinaison {tilt}  {link.hz:3.0f} Hz  ",
                      end="", flush=True)
                count, shown = 0, now
    finally:
        link.state, link.hz = None, 0.0
        try:
            send(IMU_SWITCH, IMU_OFF)
        except OSError:
            pass
        dev.close()


def run(pad, cfg, link, seconds=math.inf):
    """Boucle principale : se reconnecte jusqu'a l'arret. cfg peut changer en cours de route."""
    deadline = time.perf_counter() + seconds
    center = None
    while time.perf_counter() < deadline and not link.stop:
        st = State(cfg)
        if center and center[2] == st.mount:
            st.roll0, st.pitch0 = center[:2]  # garde le recentrage apres une reconnexion
        try:
            session(pad, st, deadline, link)
        except OSError as e:
            pad.reset()
            pad.update()
            link.driver_missing = isinstance(e, dji_usb.DriverMissing)
            status = f"En attente de la manette : {e}"
            if status != link.status:
                print("\n" + status)
            link.status = status
            time.sleep(1)
        center = st.roll0, st.pitch0, st.mount


def already_running():
    """Vrai si une autre fenetre ou console du pont tourne (une seule peut lire la manette)."""
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW(None, False, "RCMotion3Gamepad")  # libere a la fin du processus
    return ctypes.get_last_error() == 183


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--secondes", type=float, default=math.inf, help="arret automatique")
    args = ap.parse_args()
    if already_running():
        raise SystemExit("Le pont tourne deja dans une autre fenetre.")
    pad = new_pad()
    print("Manette Xbox 360 virtuelle creee. Ctrl+C pour arreter.")
    try:
        run(pad, reglages.load(), Link(), args.secondes)
    except KeyboardInterrupt:
        pass
    print("\nArret.")


if __name__ == "__main__":
    main()
