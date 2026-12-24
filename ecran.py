"""RC Motion 3 : manette Xbox virtuelle, écran de contrôle et réglages.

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
import winreg
from tkinter import messagebox, ttk

from PIL import ImageTk

import cockpit as ck
import pilotes
import reglages

APP = "RC Motion 3"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"

BG, PANEL, LINE, TEXT, DIM = ck.PANEL, ck.PLATE, ck.EDGE, ck.WHITE, ck.DIM
FACE, ON, OK, BAD = ck.FACE, ck.AMBER, ck.GREEN, ck.RED
FONT = ck.FONT

AXIS_LABELS = {"Aucun": "Aucun", "LX": "Stick gauche ↔", "LY": "Stick gauche ↕",
               "RX": "Stick droit ↔", "RY": "Stick droit ↕"}
TRIGGER_LABELS = {"Aucun": "Aucun", "RT": "RT", "LT": "LT",
                  "LX+": "Stick gauche →", "LX-": "Stick gauche ←",
                  "LY+": "Stick gauche ↑", "LY-": "Stick gauche ↓",
                  "RX+": "Stick droit →", "RX-": "Stick droit ←",
                  "RY+": "Stick droit ↑", "RY-": "Stick droit ↓"}
MOVE_LABELS = {"joy_x": "Joystick gauche / droite", "joy_y": "Joystick haut / bas",
               "roulis": "Roulis (pencher)", "tangage": "Tangage (pointer)",
               "lacet": "Lacet (tourner)"}
SHORT = {"joy_x": "joystick", "joy_y": "joystick", "roulis": "roulis", "tangage": "tangage",
         "lacet": "lacet"}
# (clé, libellé, réglage de destination, mouvement, signe)
GESTURES = [("joy_x-", "Joystick gauche", "axe_joy_x"), ("joy_x+", "Joystick droite", "axe_joy_x"),
            ("joy_y+", "Joystick haut", "axe_joy_y"), ("joy_y-", "Joystick bas", "axe_joy_y"),
            ("roulis-", "Pencher à gauche", "axe_roulis"),
            ("roulis+", "Pencher à droite", "axe_roulis"),
            ("tangage+", "Pointer en haut", "axe_tangage"),
            ("tangage-", "Pointer en bas", "axe_tangage"),
            ("lacet-", "Tourner à gauche", "axe_lacet"), ("lacet+", "Tourner à droite", "axe_lacet"),
            ("tirer", "Gâchette tirée", "gachette_tiree"),
            ("pousser", "Gâchette poussée", "gachette_poussee"),
            ("photo", "Bouton photo / vidéo", "btn_photo"), ("mode", "Bouton mode", "btn_mode"),
            ("verrou", "Bouton verrouillage", "btn_verrou"),
            ("molette", "Appui molette", "btn_molette"),
            ("cran+", "Molette sens +", "molette_haut"), ("cran-", "Molette sens −", "molette_bas")]


def read_xinput(dll, index):
    """({LX, LY, RX, RY, LT, RT}, boutons) tel que Windows le voit, ou None."""
    buf = (ctypes.c_ubyte * 16)()
    if dll.XInputGetState(index, buf):
        return None
    _, mask, lt, rt, *sticks = struct.unpack("<IHBBhhhh", bytes(buf))
    axes = dict(zip(("LX", "LY", "RX", "RY"), (max(-1.0, v / 32767) for v in sticks)))
    return {**axes, "LT": lt / 255, "RT": rt / 255}, mask


def confirmed(axes, mask, st):
    """Gestes faits à fond ET reçus par Windows sur la commande réglée."""
    cfg, done = st.cfg, set()
    for name, v in st.moves().items():
        target = cfg["axe_" + name]
        wanted = -v if cfg["inv_" + name] else v
        if target != "Aucun" and abs(v) > 0.9 and axes[target] * wanted > 0.5:
            done.add(name + ("+" if v > 0 else "-"))
    for key, setting, v in (("tirer", "gachette_tiree", -st.trigger),
                            ("pousser", "gachette_poussee", st.trigger)):
        target = cfg[setting]
        if target != "Aucun" and v > 0.9:
            if axes[target[:2]] * (-1 if target.endswith("-") else 1) > 0.5:
                done.add(key)
    digital = [(name, "btn_" + name, st.buttons & bit) for name, bit in
               (("photo", 0x08), ("mode", 0x04), ("verrou", 0x02), ("molette", 0x10))]
    digital += [("cran+", "molette_haut", st.pulse > 0), ("cran-", "molette_bas", st.pulse < 0)]
    done |= {key for key, setting, active in digital
             if active and mask & reglages.BUTTONS[cfg[setting]]}
    return done


def startup_command():
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --reduit'
    pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return f'"{pythonw}" "{os.path.abspath(__file__)}" --reduit'


def startup_enabled():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            return winreg.QueryValueEx(k, APP)[0] == startup_command()
    except OSError:
        return False


def set_startup(enabled):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
        if enabled:
            winreg.SetValueEx(k, APP, 0, winreg.REG_SZ, startup_command())
        else:
            try:
                winreg.DeleteValue(k, APP)
            except OSError:
                pass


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
    """Onglet Contrôle : tableau de bord. Les éléments mobiles portent le tag "live"."""

    W, H = 980, 570
    HORIZON, COMPASS = (160, 150), (460, 150)
    LAMPS = ("A", "B", "X", "Y", "LB", "RB", "L3", "R3", "Back", "Start",
             "Haut", "Bas", "Gauche", "Droite")

    def __init__(self, parent, cfg):
        super().__init__(parent, width=self.W, height=self.H, bg=BG, highlightthickness=0)
        self.cfg, self.done = cfg, set()
        plates = [(20, 14, 300, 292), (320, 14, 600, 292), (20, 304, 600, 556),
                  (620, 14, 960, 556)]
        panel = ck.background(self.W, self.H, plates, (self.HORIZON, self.COMPASS))
        self.fixed = ImageTk.PhotoImage(panel)
        self.create_image(0, 0, image=self.fixed, anchor="nw")
        self.horizon = ck.Horizon(panel, self.HORIZON)
        self.compass = ck.Compass(panel, self.COMPASS)
        self.shown, self.photos = [None, None], []
        for center, img in ((self.HORIZON, self.horizon.render(0, 0, False)),
                            (self.COMPASS, self.compass.render(0, 35, False))):
            photo = ImageTk.PhotoImage(img)
            self.photos.append(photo)
            self.create_image(*center, image=photo)
        self.knob = ImageTk.PhotoImage(ck.knob())
        for x in (32, 312):
            self.stick_frame(x)
        for x, name in ((206, "LT"), (258, "RT")):
            self.tape_frame(x, name)

    def text(self, x, y, s, size=11, color=TEXT, anchor="w", tag="live"):
        self.create_text(x, y, text=s, fill=color, anchor=anchor, font=(FONT, size), tags=tag)

    def stick_frame(self, x):
        y, n = 338, 160
        self.create_rectangle(x, y, x + n, y + n, fill=FACE, outline=LINE)
        self.create_line(x + n / 2, y, x + n / 2, y + n, fill=LINE)
        self.create_line(x, y + n / 2, x + n, y + n / 2, fill=LINE)
        for i in range(1, 8):  # graduations tous les 25 %
            p = i * n / 8
            self.create_line(x + p, y + n / 2 - 3, x + p, y + n / 2 + 4, fill=DIM)
            self.create_line(x + n / 2 - 3, y + p, x + n / 2 + 4, y + p, fill=DIM)

    def tape_frame(self, x, name):
        self.text(x + 11, 322, name, 11, DIM, "center", "fixed")
        self.create_rectangle(x, 338, x + 22, 498, fill=FACE, outline=LINE)
        for i in range(5):
            y = 498 - i * 40
            self.create_line(x + 22, y, x + (30 if i % 2 == 0 else 27), y, fill=DIM)

    def stick(self, x0, title, x, y, axes):
        n = 160
        self.text(x0 + n / 2, 322, title, 11, DIM, "center")
        self.create_image(x0 + n / 2 + x * (n / 2 - 9), 338 + n / 2 - y * (n / 2 - 9),
                          image=self.knob, tags="live")
        self.text(x0, 512, f"X {x:+.2f}", 10)
        self.text(x0 + n, 512, f"Y {y:+.2f}", 10, anchor="e")
        for i, (axis, arrow) in enumerate(zip(axes, "↔↕")):
            src = [SHORT[m] for m in MOVE_LABELS if self.cfg["axe_" + m] == axis]
            src += [s for k, s in (("gachette_tiree", "gâch. tirée"),
                                   ("gachette_poussee", "gâch. poussée"))
                    if self.cfg[k][:2] == axis]
            self.text(x0 + n / 2, 528 + i * 14, f"{arrow} {' + '.join(src) or 'rien'}"[:30], 8,
                      DIM, "center")

    def tape(self, x, value):
        y = 497 - value * 158
        if value > 0:
            self.create_rectangle(x + 1, y, x + 22, 498, fill=OK, outline="", tags="live")
        self.create_line(x + 1, y, x + 22, y, fill=TEXT, width=2, tags="live")
        self.text(x + 11, 512, f"{value * 100:.0f}", 10, anchor="center")

    def lamp(self, x, y, on, label):
        self.create_rectangle(x, y, x + 52, y + 26, fill=OK if on else FACE,
                              outline=OK if on else LINE, tags="live")
        self.text(x + 26, y + 13, label, 10, FACE if on else DIM, "center")

    def instruments(self, st):
        """Ne redessine un instrument que si son angle a bougé visiblement."""
        roll, pitch, yaw = st.angles() if st else (0.0, 0.0, 0.0)
        active, limit = bool(st and st.imu_time), self.cfg["angle_lacet"]
        wanted = [(round(roll * 4), round(pitch * 4), active), (round(yaw * 4), limit, active)]
        if wanted[0] != self.shown[0]:
            self.photos[0].paste(self.horizon.render(roll, pitch, active))
        if wanted[1] != self.shown[1]:
            self.photos[1].paste(self.compass.render(yaw, limit, active))
        self.shown = wanted
        for (cx, _), left, right in ((self.HORIZON, ("ROULIS", roll), ("TANGAGE", pitch)),
                                     (self.COMPASS, ("LACET", yaw), None)):
            for item, x, anchor in ((left, cx - 108, "w"), (right, cx + 108, "e")):
                if item:
                    value = f"{round(item[1]):+d}°" if round(item[1]) else "0°"
                    self.text(x, 279, f"{item[0]} {value}", 9, TEXT if active else DIM, anchor)
        if st and not active:
            for cx, cy in (self.HORIZON, self.COMPASS):
                self.text(cx, cy + 46, "INCLINAISON ABSENTE", 10, BAD, "center")

    def check(self, x, st):
        if x and st:
            self.done |= confirmed(*x, st)

    def draw(self, x, st):
        self.delete("live")
        axes, mask = x or (dict.fromkeys(("LX", "LY", "RX", "RY", "LT", "RT"), 0.0), 0)
        self.instruments(st)
        self.stick(32, "STICK GAUCHE", axes["LX"], axes["LY"], ("LX", "LY"))
        self.stick(312, "STICK DROIT", axes["RX"], axes["RY"], ("RX", "RY"))
        self.tape(206, axes["LT"])
        self.tape(258, axes["RT"])
        arrows = {"Haut": "▲", "Bas": "▼", "Gauche": "◀", "Droite": "▶"}
        for i, name in enumerate(self.LAMPS):
            self.lamp(482 + i % 2 * 56, 326 + i // 2 * 31, mask & reglages.BUTTONS[name],
                      arrows.get(name, name.upper()))

        used = [g for g in GESTURES if self.cfg[g[2]] != "Aucun"]
        count = sum(g[0] in self.done for g in used)
        self.text(644, 36, "CHECKLIST", 13)
        self.text(936, 36, f"{count} / {len(used)}", 13, OK if count == len(used) else ON, "e")
        self.create_line(644, 54, 936, 54, fill=LINE, tags="live")
        for i, (key, label, setting) in enumerate(GESTURES):
            y, value = 74 + i * 26, self.cfg[setting]
            unused, ok = value == "Aucun", key in self.done
            color = LINE if unused else TEXT if ok else DIM
            self.create_rectangle(644, y - 6, 656, y + 6, fill=OK if ok and not unused else FACE,
                                  outline=OK if ok and not unused else LINE, tags="live")
            self.text(668, y, label, 11, color)
            self.text(936, y, "non utilisé" if unused else value.rstrip("+-").upper(), 10, color,
                      "e")


class Settings(tk.Frame):
    """Onglet Réglages : chaque changement est appliqué et enregistré aussitôt."""

    def __init__(self, parent, cfg, changed):
        super().__init__(parent, bg=BG)
        self.cfg, self.changed, self.refreshers = cfg, changed, []
        self.saver = None
        left, right = tk.Frame(self, bg=BG), tk.Frame(self, bg=BG)
        left.pack(side="left", fill="both", expand=True, padx=(20, 10), pady=14)
        right.pack(side="left", fill="both", expand=True, padx=(10, 20), pady=14)

        box = self.section(left, "Mouvements")
        for i, (name, label) in enumerate(MOVE_LABELS.items()):
            self.label(box, label, i)
            self.combo(box, "axe_" + name, AXIS_LABELS, i)
            self.check(box, "inv_" + name, "Inverser", i)
        box = self.section(left, "Gâchette et boutons")
        rows = [("gachette_tiree", "Gâchette tirée", TRIGGER_LABELS),
                ("gachette_poussee", "Gâchette poussée", TRIGGER_LABELS)]
        rows += [(k, label, {b: b for b in reglages.BUTTONS}) for k, label in (
            ("btn_photo", "Bouton photo / vidéo"), ("btn_mode", "Bouton mode"),
            ("btn_verrou", "Bouton verrouillage"), ("btn_molette", "Appui molette"),
            ("molette_haut", "Molette sens +"), ("molette_bas", "Molette sens −"))]
        for i, (key, label, names) in enumerate(rows):
            self.label(box, label, i)
            self.combo(box, key, names, i)

        box = self.section(right, "Sensibilité")
        for i, (key, label, unit) in enumerate((
                ("angle_roulis", "Roulis : angle pour le maximum", "°"),
                ("angle_tangage", "Tangage : angle pour le maximum", "°"),
                ("angle_lacet", "Lacet : angle pour le maximum", "°"),
                ("courbe_inclinaison", "Inclinaison : douceur au centre", " %"),
                ("courbe_joystick", "Joystick : douceur au centre", " %"),
                ("mort_inclinaison", "Inclinaison : zone morte", "°"),
                ("mort_joystick", "Joystick : zone morte", " %"),
                ("mort_gachette", "Gâchette : zone morte", " %"))):
            self.slider(box, key, label, unit, i)
        box = self.section(right, "Recentrage et prise en main")
        self.slider(box, "recentrage", "Appui molette pour recentrer", " s", 0, 0.5)
        self.slider(box, "montage", "Angle de la poignée", "°", 1)
        box = self.section(right, "Programme")
        self.startup = tk.BooleanVar(value=startup_enabled())
        self.checkbox(box, "Lancer au démarrage de Windows (réduit)", self.startup,
                      self.toggle_startup).grid(row=0, column=0, sticky="w")
        tk.Button(box, text="Réglages par défaut", command=self.reset, bg=LINE, fg=TEXT,
                  relief="flat", font=(FONT, 10), padx=10).grid(row=1, column=0, sticky="w",
                                                                pady=(6, 0))

    def section(self, parent, title):
        outer = tk.Frame(parent, bg=PANEL)
        outer.pack(fill="x", pady=(0, 12))
        tk.Label(outer, text=title, bg=PANEL, fg=TEXT, font=(FONT, 12, "bold")).pack(
            anchor="w", padx=16, pady=(8, 2))
        box = tk.Frame(outer, bg=PANEL)
        box.pack(fill="x", padx=16, pady=(0, 10))
        box.columnconfigure(0, weight=1)
        return box

    def label(self, box, text, row):
        tk.Label(box, text=text, bg=PANEL, fg=TEXT, font=(FONT, 10)).grid(
            row=row, column=0, sticky="w", pady=2)

    def checkbox(self, box, text, var, command):
        return tk.Checkbutton(box, text=text, variable=var, command=command, bg=PANEL, fg=TEXT,
                              selectcolor=FACE, activebackground=PANEL, activeforeground=TEXT,
                              font=(FONT, 10), bd=0, highlightthickness=0)

    def combo(self, box, key, names, row):
        back = {label: value for value, label in names.items()}
        w = ttk.Combobox(box, values=list(back), state="readonly", width=17, font=(FONT, 10))
        w.grid(row=row, column=1, padx=8, pady=2)
        w.bind("<<ComboboxSelected>>", lambda e: (self.set(key, back[w.get()]),
                                                  w.selection_clear()))
        w.bind("<MouseWheel>", lambda e: "break")  # evite un changement en faisant defiler
        self.refresh(lambda: w.set(names[self.cfg[key]]))

    def check(self, box, key, text, row):
        var = tk.BooleanVar()
        self.checkbox(box, text, var, lambda: self.set(key, var.get())).grid(row=row, column=2)
        self.refresh(lambda: var.set(self.cfg[key]))

    def slider(self, box, key, text, unit, row, step=1):
        self.label(box, text, row)
        value = tk.Label(box, bg=PANEL, fg=DIM, font=(FONT, 10), width=6, anchor="e")
        value.grid(row=row, column=2)
        lo, hi = reglages.RANGES[key]

        def show():
            off = key == "recentrage" and not self.cfg[key]
            value.config(text="non" if off else f"{self.cfg[key]:g}{unit}")

        def move(v):
            v = float(v)
            v = int(v) if v == int(v) else v
            if v != self.cfg[key]:
                self.set(key, v)
            show()

        w = tk.Scale(box, from_=lo, to=hi, resolution=step, orient="horizontal", showvalue=False,
                     length=140, bg=ON, troughcolor=FACE, activebackground=ON, bd=0,
                     highlightthickness=0, sliderrelief="flat", width=12, sliderlength=16)
        w.grid(row=row, column=1, padx=8, pady=3)
        self.refresh(lambda: (w.set(self.cfg[key]), show()))
        w.config(command=move)

    def refresh(self, fn):
        self.refreshers.append(fn)
        fn()

    def set(self, key, value):
        self.cfg[key] = value
        self.changed(key)
        if self.saver:
            self.after_cancel(self.saver)
        self.saver = self.after(300, self.save)  # regroupe les mouvements d'un curseur

    def save(self):
        if self.saver:
            self.after_cancel(self.saver)
            self.saver = None
            try:
                reglages.save(self.cfg)
            except OSError as e:
                messagebox.showerror(APP, f"Réglages non enregistrés :\n{e}")

    def reset(self):
        if messagebox.askyesno(APP, "Remettre tous les réglages par défaut ?"):
            for key, value in reglages.DEFAULTS.items():
                self.set(key, value)
            for fn in self.refreshers:
                fn()

    def toggle_startup(self):
        try:
            set_startup(self.startup.get())
        except OSError as e:
            messagebox.showerror(APP, f"Impossible de modifier le démarrage :\n{e}")
        self.startup.set(startup_enabled())


class App:
    def __init__(self, root, rc, pad, seconds=math.inf):
        self.root, self.rc, self.pad = root, rc, pad
        self.cfg, self.link = reglages.load(), rc.Link()
        self.xinput, self.index = ctypes.windll.xinput1_4, None
        self.frame = 0
        root.title(APP)
        root.configure(bg=BG)
        root.resizable(False, False)
        self.style()

        top = tk.Frame(root, bg=BG)
        top.pack(fill="x", padx=20, pady=(12, 6))
        self.dot = tk.Label(top, text="●", bg=BG, font=(FONT, 14))
        self.dot.pack(side="left")
        self.status = tk.Label(top, bg=BG, fg=TEXT, font=(FONT, 12, "bold"))
        self.status.pack(side="left", padx=6)
        for text, command in (("Tout décocher", lambda: self.monitor.done.clear()),
                              ("Recentrer", self.recenter)):
            tk.Button(top, text=text, command=command, bg=PANEL, fg=TEXT, relief="flat",
                      font=(FONT, 10), padx=12).pack(side="right", padx=(8, 0))
        self.driver_button = tk.Button(top, text="Installer le pilote", command=self.install,
                                       bg=ON, fg=BG, relief="flat", font=(FONT, 10, "bold"),
                                       padx=12)
        self.info = tk.Label(top, bg=BG, fg=DIM, font=(FONT, 10))
        self.info.pack(side="right", padx=8)

        self.tabs = ttk.Notebook(root)
        self.tabs.pack(fill="both", expand=True)
        self.monitor = Monitor(self.tabs, self.cfg)
        self.settings = Settings(self.tabs, self.cfg, self.setting_changed)
        self.tabs.add(self.monitor, text="Contrôle")
        self.tabs.add(self.settings, text="Réglages")

        root.protocol("WM_DELETE_WINDOW", self.close)
        self.worker = threading.Thread(target=self.work, daemon=True)
        self.worker.start()
        if seconds != math.inf:
            root.after(int(seconds * 1000), self.close)
        self.tick()

    def style(self):
        s = ttk.Style(self.root)
        s.theme_use("clam")
        s.configure("TNotebook", background=BG, borderwidth=0, tabmargins=(20, 4, 0, 0),
                    bordercolor=BG, lightcolor=BG, darkcolor=BG)
        s.configure("TNotebook.Tab", background=BG, foreground=DIM, borderwidth=0,
                    padding=(18, 7), font=(FONT, 11), bordercolor=BG, lightcolor=BG)
        s.map("TNotebook.Tab", background=[("selected", PANEL)], foreground=[("selected", TEXT)],
              padding=[("selected", (18, 7))], lightcolor=[("selected", PANEL)],
              expand=[("selected", (0, 0, 0, 0))])
        s.configure("TCombobox", fieldbackground=FACE, background=LINE, foreground=TEXT,
                    arrowcolor=TEXT, bordercolor=LINE, lightcolor=FACE, darkcolor=FACE)
        s.map("TCombobox", fieldbackground=[("readonly", FACE)], foreground=[("readonly", TEXT)],
              selectbackground=[("readonly", FACE)], selectforeground=[("readonly", TEXT)])
        for opt, color in (("background", FACE), ("foreground", TEXT),
                           ("selectBackground", ON), ("selectForeground", BG)):
            self.root.option_add(f"*TCombobox*Listbox.{opt}", color)

    def setting_changed(self, key):
        if reglages.choices(key) or key.startswith("inv_"):
            self.monitor.done.clear()  # l'affectation a change : a reverifier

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
        self.settings.save()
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
        self.monitor.check(x, st)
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
