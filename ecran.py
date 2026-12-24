"""RC Motion 3 : manette Xbox virtuelle, écran de contrôle et affectation des entrées.

Options : --reduit (démarre dans la barre des tâches), --secondes N (arrêt automatique).
"""
import argparse
import ctypes
import math
import os
import struct
import sys
import threading
import tkinter as tk
from tkinter import messagebox

from PIL import ImageTk

import cockpit as ck
import manettes
import pilotes
import reglages

APP = "RC Motion 3"

BG, PANEL, LINE, TEXT, DIM = ck.PANEL, ck.PLATE, ck.EDGE, ck.WHITE, ck.DIM
FACE, ON, OK, BAD = ck.FACE, ck.AMBER, ck.GREEN, ck.RED
FONT = ck.FONT

TARGET_LABELS = {"Aucun": "Aucune", "LX-": "Stick gauche ←", "LX+": "Stick gauche →",
                 "LY-": "Stick gauche ↓", "LY+": "Stick gauche ↑",
                 "RX-": "Stick droit ←", "RX+": "Stick droit →",
                 "RY-": "Stick droit ↓", "RY+": "Stick droit ↑",
                 "LT": "Gâchette LT", "RT": "Gâchette RT",
                 **{b: f"Bouton {b}" for b in reglages.BUTTONS},
                 "Haut": "Croix ↑", "Bas": "Croix ↓", "Gauche": "Croix ←", "Droite": "Croix →"}
DIGITAL = [("photo", "Bouton photo / vidéo"), ("mode", "Bouton mode"),
           ("verrou", "Bouton verrouillage"), ("molette", "Appui molette"),
           ("cran+", "Molette sens +"), ("cran-", "Molette sens −")]
GESTURES = [("joy_x-", "Joystick gauche"), ("joy_x+", "Joystick droite"),
            ("joy_y+", "Joystick haut"), ("joy_y-", "Joystick bas"),
            ("roulis-", "Pencher à gauche"), ("roulis+", "Pencher à droite"),
            ("tangage+", "Pointer en haut"), ("tangage-", "Pointer en bas"),
            ("lacet-", "Tourner à gauche"), ("lacet+", "Tourner à droite"),
            ("tirer", "Gâchette tirée"), ("pousser", "Gâchette poussée"), *DIGITAL]


class Detector:
    """Reconnaît l'entrée que l'on actionne : elle doit partir du repos, puis aller à fond."""

    def __init__(self):
        self.ready = set()

    def feed(self, sources):
        best = max((k for k in sources if k in self.ready), key=sources.get, default=None)
        self.ready |= {k for k, v in sources.items() if v < 0.3}
        return best if best and sources[best] > 0.9 else None

RECENTER = "Recentrer"      # commande affectable comme une sortie Xbox


def read_xinput(dll, index):
    """({LX, LY, RX, RY, LT, RT}, boutons) tel que Windows le voit, ou None."""
    buf = (ctypes.c_ubyte * 20)()
    if dll[100](index, buf):  # XInputGetStateEx : comme XInputGetState, avec le bouton Guide
        return None
    _, mask, lt, rt, *sticks = struct.unpack("<IHBBhhhh", bytes(buf[:16]))
    axes = dict(zip(("LX", "LY", "RX", "RY"), (max(-1.0, v / 32767) for v in sticks)))
    return {**axes, "LT": lt / 255, "RT": rt / 255}, mask


def install_drivers(names):
    """Propose puis lance l'installation ; vrai si tout est pret."""
    if not messagebox.askokcancel(APP, "À installer pour utiliser la manette :\n\n"
                                  + "\n".join("•  " + n for n in names)
                                  + "\n\nWindows va demander l'autorisation administrateur."):
        return False
    result = pilotes.run_elevated()
    if result == pilotes.REBOOT:
        messagebox.showinfo(APP, "Installation terminée. Redémarre l'ordinateur.")
    elif result != pilotes.OK:
        messagebox.showwarning(APP, "Les pilotes n'ont pas été installés.")
    return result == pilotes.OK


class Monitor(tk.Canvas):
    """RC Motion 3 en 3D, manette Xbox cliquable, angles maximaux et entrées à affecter.

    Les éléments mobiles portent le tag "live"."""

    W, H = 980, 690
    VIEW = (456, 372)                       # taille des deux dessins
    DJI, XBOX = (22, 40), (502, 40)
    CHIPS, CHIP = (34, 560), (150, 35)      # premier coin, taille
    COLUMNS = 6
    DETECT = (846, 528, 948, 552)
    CENTER = (28, 360, 150, 398)            # commande « Recentrer »
    # angles maximaux : nom, libellé, noms des deux sens, couleur, milieu de la barre
    BARS = (("roulis", "ROULIS", "gauche", "droite", manettes.ROLL, 176),
            ("tangage", "TANGAGE", "bas", "haut", manettes.PITCH, 490),
            ("lacet", "LACET", "gauche", "droite", manettes.YAW, 804))
    BAR_Y, HALF, STEP = 488, 128, 5         # STEP : pas de réglage en degrés
    NONE = dict.fromkeys(("LX", "LY", "RX", "RY", "LT", "RT"), 0.0)

    def __init__(self, parent, cfg, assign):
        super().__init__(parent, width=self.W, height=self.H, bg=BG, highlightthickness=0)
        self.cfg, self.assign = cfg, assign
        self.hover = self.selected = self.detector = self.drag = None
        self.fixed = ImageTk.PhotoImage(ck.background(self.W, self.H, [
            (14, 10, 486, 428), (494, 10, 966, 428), (14, 436, 966, 510),
            (14, 518, 966, 682)]))
        self.create_image(0, 0, image=self.fixed, anchor="nw")
        self.text(250, 26, "RC MOTION 3", 11, DIM, "center", "fixed")
        self.text(730, 26, "MANETTE XBOX", 11, DIM, "center", "fixed")
        self.dji, self.xbox = manettes.Dji(*self.VIEW), manettes.Xbox(*self.VIEW)
        self.shown, self.photos = [None, None], []
        for corner in (self.DJI, self.XBOX):
            photo = ImageTk.PhotoImage("RGB", self.VIEW)
            self.photos.append(photo)
            self.create_image(*corner, image=photo, anchor="nw")
        self.bind("<Motion>", self.move)
        self.bind("<Leave>", lambda e: self.point(None))
        self.bind("<Button-1>", self.click)
        self.bind("<B1-Motion>", self.slide)
        self.bind("<ButtonRelease-1>", lambda e: setattr(self, "drag", None))
        self.bind("<MouseWheel>", self.scroll)
        self.bind("<Escape>", lambda e: self.select(None))

    def text(self, x, y, s, size=11, color=TEXT, anchor="w", tag="live"):
        self.create_text(x, y, text=s, fill=color, anchor=anchor, font=(FONT, size), tags=tag)

    def used(self):
        return {self.cfg[k] for k in reglages.SOURCES} - {reglages.NONE}

    def sources_of(self, target):
        """Entrées qui commandent une sortie Xbox ou le recentrage."""
        if target == RECENTER:
            return {self.cfg["recentrer"]} - {reglages.NONE}
        return {k for k in reglages.SOURCES if self.cfg[k] == target}

    def allowed(self, key):
        return self.selected != RECENTER or key in reglages.RECENTER

    def bind_input(self, key, remove=False):
        """Associe une entrée à la sortie choisie, ou l'en retire."""
        if self.selected == RECENTER:
            self.assign("recentrer", reglages.NONE if remove else key)
        else:
            self.assign(key, reglages.NONE if remove else self.selected)

    # souris

    def chip_box(self, i):
        x = self.CHIPS[0] + i % self.COLUMNS * (self.CHIP[0] + 3)
        y = self.CHIPS[1] + i // self.COLUMNS * (self.CHIP[1] + 4)
        return x, y, x + self.CHIP[0], y + self.CHIP[1]

    def chip_at(self, x, y):
        for i, (key, _) in enumerate(GESTURES):
            x0, y0, x1, y1 = self.chip_box(i)
            if x0 <= x <= x1 and y0 <= y <= y1:
                return key
        return None

    def on_detect(self, x, y):
        x0, y0, x1, y1 = self.DETECT
        return bool(self.selected) and x0 <= x <= x1 and y0 <= y <= y1

    def target_at(self, x, y):
        x0, y0, x1, y1 = self.CENTER
        if x0 <= x <= x1 and y0 <= y <= y1:
            return RECENTER
        x, y = x - self.XBOX[0], y - self.XBOX[1]
        return self.xbox.hit(x, y) if 0 <= x < self.VIEW[0] and 0 <= y < self.VIEW[1] else None

    def bar_x(self, key, degrees):
        """Abscisse d'un angle sur la barre du réglage `key`."""
        center = next(b[5] for b in self.BARS if key.startswith("max_" + b[0]))
        return center + degrees * self.HALF / reglages.RANGES[key][1]

    def limit_at(self, x, y):
        """Réglage d'angle maximal sous le pointeur : une moitié de barre par sens."""
        if abs(y - self.BAR_Y) <= 14:
            for name, *_, center in self.BARS:
                if abs(x - center) <= self.HALF + 10:
                    return f"max_{name}{'-' if x < center else '+'}"
        return None

    def set_limit(self, key, degrees):
        lo, hi = reglages.RANGES[key]
        degrees = max(lo, min(hi, round(degrees / self.STEP) * self.STEP))
        if degrees != self.cfg[key]:
            self.assign(key, degrees)

    def slide(self, e):
        if self.drag:
            zero = self.bar_x(self.drag, 0)
            sign = -1 if self.drag.endswith("-") else 1
            self.set_limit(self.drag, sign * (e.x - zero) * reglages.RANGES[self.drag][1]
                           / self.HALF)

    def scroll(self, e):
        key = self.limit_at(e.x, e.y)
        if key:
            self.set_limit(key, self.cfg[key] + (self.STEP if e.delta > 0 else -self.STEP))

    def point(self, target, hand=False):
        self.hover = target
        self.config(cursor="hand2" if target or hand else "")

    def move(self, e):
        self.point(self.target_at(e.x, e.y), self.chip_at(e.x, e.y) or self.on_detect(e.x, e.y)
                   or self.limit_at(e.x, e.y))

    def select(self, target):
        self.selected, self.detector = target, None

    def click(self, e):
        self.focus_set()                    # pour recevoir la touche Échap
        self.drag = self.limit_at(e.x, e.y)
        if self.drag:
            self.slide(e)
            return
        key = self.chip_at(e.x, e.y)
        if self.on_detect(e.x, e.y):
            self.detector = None if self.detector else Detector()
        elif key and self.selected:         # associe ou dissocie l'entrée
            if self.allowed(key):
                self.bind_input(key, remove=key in self.sources_of(self.selected))
        elif key:                           # montre la sortie que commande cette entrée
            self.select(None if self.cfg[key] == reglages.NONE else self.cfg[key])
        else:
            target = self.target_at(e.x, e.y)
            self.select(None if target == self.selected else target)

    # affichage

    def check(self, st):
        """Appelé à chaque lecture : détection en cours."""
        if self.detector and st:
            key = self.detector.feed({k: v for k, v in st.sources().items() if self.allowed(k)})
            if key:
                self.detector = None
                self.bind_input(key)

    def draw(self, x, st):
        self.delete("live")
        self.draw_dji(st)
        self.draw_xbox(*(x or (self.NONE, 0)))
        self.draw_limits(st)
        self.draw_inputs(st)

    def draw_limits(self, st):
        """Une barre par axe : un curseur par sens, et l'angle actuel en blanc."""
        angles, y = st.angles() if st else (0.0, 0.0, 0.0), self.BAR_Y
        for (name, title, low, high, color, center), angle in zip(self.BARS, angles):
            neg, pos = f"max_{name}-", f"max_{name}+"
            left, right = self.bar_x(neg, -self.cfg[neg]), self.bar_x(pos, self.cfg[pos])
            self.text(center - self.HALF, 458, f"{low} {self.cfg[neg]:g}°", 10)
            self.text(center + self.HALF, 458, f"{high} {self.cfg[pos]:g}°", 10, anchor="e")
            self.text(center, 458, f"{title} MAX", 10, color, "center")
            self.create_rectangle(center - self.HALF, y - 3, center + self.HALF, y + 3, fill=FACE,
                                  outline=LINE, tags="live")
            self.create_rectangle(left, y - 2, right, y + 2, outline="", tags="live",
                                  fill="#%02x%02x%02x" % manettes.mix(FACE, color, 0.45))
            self.create_line(center, y - 7, center, y + 7, fill=DIM, tags="live")
            for x in (left, right):
                self.create_rectangle(x - 5, y - 10, x + 5, y + 10, fill=color, outline=PANEL,
                                      tags="live")
            now = max(center - self.HALF, min(center + self.HALF, self.bar_x(pos, angle)))
            self.create_oval(now - 4, y - 4, now + 4, y + 4, fill=TEXT, outline=PANEL, tags="live")

    def draw_dji(self, st):
        angles = st.angles() if st else (0.0, 0.0, 0.0)
        tilt = bool(st and st.imu_time is not None)
        pose = {"x": st.x, "y": st.y, "trigger": st.trigger,
                "wheel": (st.wheel or 0) * 360 / 320} if st else dict.fromkeys(
                    ("x", "y", "trigger", "wheel"), 0.0)
        lit = {k for k, v in st.sources().items() if v and k in dict(DIGITAL)} if st else set()
        limits = tuple((self.cfg[f"max_{b[0]}-"], self.cfg[f"max_{b[0]}+"]) for b in self.BARS)
        # ne redessine que si quelque chose a bougé visiblement
        wanted = ([round(a * 3) for a in angles], [round(v * 40) for v in pose.values()], lit,
                  limits, bool(st))
        if wanted != self.shown[0]:
            self.shown[0] = wanted
            self.photos[0].paste(self.dji.render(angles, pose, lit, limits, bool(st)))
        for px, name, value, color in ((100, "ROULIS", angles[0], manettes.ROLL),
                                       (250, "TANGAGE", angles[1], manettes.PITCH),
                                       (400, "LACET", angles[2], manettes.YAW)):
            degrees = f"{round(value):+d}°" if round(value) else "0°"
            self.text(px, 414, f"●  {name}  {degrees}", 11, color if tilt else DIM, "center")
        x0, y0, x1, y1 = self.CENTER
        chosen = self.selected == RECENTER
        self.create_rectangle(x0, y0, x1, y1, fill=FACE, width=2 if chosen else 1, tags="live",
                              outline=ON if chosen else TEXT if self.hover == RECENTER else LINE)
        self.text(x0 + 7, y0 + 12, RECENTER, 10, ON if chosen else TEXT)
        name = dict(GESTURES).get(self.cfg["recentrer"], "aucune entrée")
        self.text(x0 + 7, y0 + 27, name, 8, DIM)
        if not st:
            self.text(250, 50, "Manette non connectée", 11, BAD, "center")
        elif not tilt:
            self.text(250, 50, "INCLINAISON ABSENTE", 11, BAD, "center")

    def draw_xbox(self, axes, mask):
        used = self.used()
        wanted = ({k: round(v * 60) for k, v in axes.items()}, mask, used, self.hover,
                  self.selected)
        if wanted != self.shown[1]:
            self.shown[1] = wanted
            self.photos[1].paste(self.xbox.render(axes, mask, used, self.hover, self.selected))
        target = self.hover or self.selected
        if target:
            keys = self.sources_of(target)
            names = [label for key, label in GESTURES if key in keys]
            self.text(730, 414, f"{TARGET_LABELS.get(target, target)}  :  "
                      f"{' + '.join(names) or 'aucune entrée'}"[:62], 10, TEXT, "center")
        else:
            self.text(730, 414, "Clique sur un bouton, une gâchette ou une direction de stick",
                      10, DIM, "center")

    def draw_inputs(self, st):
        if self.detector:
            title, color = (f"Actionne à fond la commande de la RC Motion 3 pour : "
                            f"{TARGET_LABELS.get(self.selected, self.selected)}", ON)
        elif self.selected == RECENTER:
            title, color = ("Recentrer : choisis l'entrée à maintenir, ou « Détecter » puis "
                            "actionne-la", TEXT)
        elif self.selected:
            title, color = (f"{TARGET_LABELS[self.selected]} : choisis les entrées qui le "
                            "commandent, ou « Détecter » puis fais le geste", TEXT)
        else:
            title, color = "Entrées de la RC Motion 3", TEXT
        self.text(34, 540, title, 11, color)
        if self.selected:
            x0, y0, x1, y1 = self.DETECT
            self.create_rectangle(x0, y0, x1, y1, fill=FACE if self.detector else ON,
                                  outline=ON, tags="live")
            self.text((x0 + x1) / 2, (y0 + y1) / 2, "Annuler" if self.detector else "Détecter",
                      10, ON if self.detector else FACE, "center")
        values = st.sources() if st else {}
        chosen = self.sources_of(self.selected) if self.selected else ()
        for i, (key, label) in enumerate(GESTURES):
            x0, y0, x1, y1 = self.chip_box(i)
            target, v = self.cfg[key], values.get(key, 0.0)
            mine = key in chosen
            self.create_rectangle(x0, y0, x1, y1, fill=FACE, outline="", tags="live")
            if v > 0.01:                    # course de l'entrée
                self.create_rectangle(x0, y1 - 4, x0 + (x1 - x0) * min(v, 1), y1, fill=OK,
                                      outline="", tags="live")
            self.create_rectangle(x0, y0, x1, y1, outline=ON if mine else LINE,
                                  width=2 if mine else 1, tags="live")
            unused, centers = target == reglages.NONE, key == self.cfg["recentrer"]
            uses = ([] if unused else [TARGET_LABELS[target]]) + ([RECENTER] if centers else [])
            self.text(x0 + 7, y0 + 10, label, 9,
                      LINE if not self.allowed(key) else TEXT if uses else DIM)
            self.text(x0 + 7, y0 + 23, "→ " + " + ".join(uses) if uses else "non utilisé",
                      8, ON if mine else DIM if self.allowed(key) else LINE)


class App:
    def __init__(self, root, rc, pad, seconds=math.inf):
        self.root, self.rc, self.pad = root, rc, pad
        self.cfg, self.link = reglages.load(), rc.Link()
        self.xinput, self.index = ctypes.windll.xinput1_4, None
        self.frame, self.saver = 0, None
        root.title(APP)
        root.configure(bg=BG)
        root.resizable(False, False)

        top = tk.Frame(root, bg=BG)
        top.pack(fill="x", padx=20, pady=(12, 6))
        self.dot = tk.Label(top, text="●", bg=BG, font=(FONT, 14))
        self.dot.pack(side="left")
        self.status = tk.Label(top, bg=BG, fg=TEXT, font=(FONT, 12, "bold"))
        self.status.pack(side="left", padx=6)
        tk.Button(top, text="Recentrer", command=self.recenter, bg=PANEL, fg=TEXT, relief="flat",
                  font=(FONT, 10), padx=12).pack(side="right", padx=(8, 0))
        self.driver_button = tk.Button(top, text="Installer le pilote", command=self.install,
                                       bg=ON, fg=BG, relief="flat", font=(FONT, 10, "bold"),
                                       padx=12)
        self.info = tk.Label(top, bg=BG, fg=DIM, font=(FONT, 10))
        self.info.pack(side="right", padx=8)

        self.monitor = Monitor(root, self.cfg, self.assign)
        self.monitor.pack()

        root.protocol("WM_DELETE_WINDOW", self.close)
        self.worker = threading.Thread(target=self.work, daemon=True)
        self.worker.start()
        if seconds != math.inf:
            root.after(int(seconds * 1000), self.close)
        self.tick()

    def assign(self, key, value):
        """Réglage changé à l'écran : appliqué aussitôt, enregistré dans la foulée."""
        self.cfg[key] = value
        if self.saver:
            self.root.after_cancel(self.saver)
        self.saver = self.root.after(300, self.save)  # regroupe les mouvements d'un curseur

    def save(self):
        if self.saver:
            self.root.after_cancel(self.saver)
            self.saver = None
            try:
                reglages.save(self.cfg)
            except OSError as e:
                messagebox.showerror(APP, f"Réglages non enregistrés :\n{e}")

    def install(self):
        names = pilotes.missing()
        if names:
            install_drivers(names)

    def recenter(self):
        self.link.recenter = True

    def work(self):
        try:
            self.rc.run(self.pad, self.cfg, self.link)
        except Exception as e:  # visible dans la fenetre plutot que perdu
            self.link.state, self.link.status = None, f"Erreur : {e!r}"
            raise

    def close(self):
        self.save()
        self.root.after_cancel(self.next_tick)
        self.link.stop = True
        self.worker.join(3)
        self.root.destroy()

    def user_index(self):
        """Numéro XInput de notre manette (une autre manette peut être branchée)."""
        import vgamepad.win.vigem_client as vcli
        n = ctypes.c_ulong()
        err = vcli.vigem_target_x360_get_user_index(self.pad._busp, self.pad._devicep,
                                                    ctypes.byref(n))
        return n.value if err == 0x20000000 else None

    def tick(self):
        if self.index is None:
            self.index = self.user_index()
        x = read_xinput(self.xinput, self.index) if self.index is not None else None
        st = self.link.state
        good = bool(x and st)
        self.dot.config(fg=OK if good else BAD)
        self.status.config(text=self.link.status[:80] if x else
                           "Windows ne voit pas encore la manette virtuelle")
        self.info.config(text=f"Manette Xbox n° {self.index + 1}  |  {self.link.hz:.0f} Hz"
                         if good else "")
        if self.link.driver_missing != bool(self.driver_button.winfo_manager()):
            if self.link.driver_missing:
                self.driver_button.pack(side="right", padx=(8, 0))
            else:
                self.driver_button.pack_forget()
        self.monitor.check(st)
        self.frame ^= 1  # lecture a 60 Hz, dessin a 30
        if self.frame and self.root.state() == "normal":
            self.monitor.draw(x, st)
        self.next_tick = self.root.after(16, self.tick)


def main():
    if pilotes.ELEVATED_FLAG in sys.argv:
        sys.exit(pilotes.elevated_main())
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--reduit", action="store_true")
    ap.add_argument("--secondes", type=float, default=math.inf)
    args = ap.parse_args()
    # icone propre dans la barre des taches, meme lance par python.exe
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("MiloGrabie.RCMotion3")
    root = tk.Tk()
    root.withdraw()
    folder = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    root.iconbitmap(default=os.path.join(folder, "icone.ico"))
    root.tk.call("tk", "scaling", 96 / 72)  # meme mise en page quel que soit l'affichage
    # vgamepad echoue des l'import sans ViGEmBus : l'installer d'abord
    names = pilotes.missing()
    if names and not install_drivers(names) and not pilotes.vigem_installed():
        return
    try:
        import rc_motion_gamepad as rc
        if rc.already_running():
            messagebox.showinfo(APP, "Le programme est déjà lancé.")
            return
        pad = rc.new_pad()
    except Exception as e:
        messagebox.showerror(APP, f"Impossible de créer la manette virtuelle :\n\n{e}\n\n"
                             "Redémarre l'ordinateur si ViGEmBus vient d'être installé.")
        return
    App(root, rc, pad, args.secondes)
    if args.reduit:
        root.iconify()
    else:
        root.deiconify()
    root.mainloop()


if __name__ == "__main__":
    main()
