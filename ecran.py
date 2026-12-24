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

import pilotes
import reglages

APP = "RC Motion 3"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"

BG, PANEL, LINE, TEXT, DIM = "#14171c", "#1e232b", "#3a424f", "#e8ebf0", "#8f99a8"
ON, OK, BAD = "#3ea6ff", "#3ecf7a", "#ff6b5e"
FONT = "Segoe UI"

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
    """Onglet Contrôle."""

    W, H = 980, 570

    def __init__(self, parent, cfg):
        super().__init__(parent, width=self.W, height=self.H, bg=BG, highlightthickness=0)
        self.cfg, self.done = cfg, set()

    def text(self, x, y, s, size=11, color=TEXT, anchor="w", bold=False):
        self.create_text(x, y, text=s, fill=color, anchor=anchor,
                         font=(FONT, size, "bold" if bold else "normal"))

    def panel(self, x0, y0, x1, y1, title):
        self.create_rectangle(x0, y0, x1, y1, fill=PANEL, outline="")
        self.text(x0 + 16, y0 + 20, title, 12, bold=True)

    def stick(self, x0, title, x, y, axes):
        self.panel(x0, 14, x0 + 280, 286, title)
        cx, cy, r = x0 + 140, 136, 78
        self.create_oval(cx - r, cy - r, cx + r, cy + r, outline=LINE, width=2)
        self.create_line(cx - r, cy, cx + r, cy, fill=LINE)
        self.create_line(cx, cy - r, cx, cy + r, fill=LINE)
        px, py = cx + x * r * 0.85, cy - y * r * 0.85
        self.create_line(cx, cy, px, py, fill=ON, width=2)
        self.create_oval(px - 12, py - 12, px + 12, py + 12, fill=ON, outline="")
        self.text(cx, 234, f"X {x:+.2f}   Y {y:+.2f}", 11, DIM, "center")
        parts = []
        for axis, arrow in zip(axes, "↔↕"):
            src = [SHORT[n] for n in MOVE_LABELS if self.cfg["axe_" + n] == axis]
            src += [s for k, s in (("gachette_tiree", "gâch. tirée"),
                                   ("gachette_poussee", "gâch. poussée"))
                    if self.cfg[k][:2] == axis]
            parts.append(f"{arrow} {' + '.join(src) or 'rien'}")
        for i, s in enumerate(parts):
            self.text(cx, 254 + i * 18, s, 9, DIM, "center")

    def bar(self, x, y, w, value, label):
        self.text(x, y, label, 11)
        self.text(x + w, y, f"{value:.0%}", 11, DIM, "e")
        self.create_rectangle(x, y + 13, x + w, y + 25, fill=BG, outline=LINE)
        if value > 0:
            self.create_rectangle(x, y + 13, x + w * value, y + 25, fill=ON, outline="")

    def gauge(self, x, y, w, angle, value, label):
        self.text(x, y, label, 11)
        self.text(x + w, y, f"{round(angle):+d}°" if round(angle) else "0°", 11, DIM, "e")
        mid = x + w / 2
        self.create_rectangle(x, y + 14, x + w, y + 30, fill=BG, outline=LINE)
        self.create_rectangle(mid, y + 14, mid + value * w / 2, y + 30, fill=ON, outline="")
        self.create_line(mid, y + 10, mid, y + 34, fill=DIM)

    def lamp(self, cx, cy, on, label, wide=False):
        w, r = (22 if wide else 15), 15
        self.create_oval(cx - w, cy - r, cx + w, cy + r, fill=ON if on else BG,
                         outline=ON if on else LINE, width=2)
        self.text(cx, cy, label, 9 if wide else 12, BG if on else TEXT, "center", True)

    def draw(self, x, st):
        if x and st:
            self.done |= confirmed(*x, st)
        self.delete("all")
        axes, mask = x or (dict.fromkeys(("LX", "LY", "RX", "RY", "LT", "RT"), 0.0), 0)
        self.stick(20, "Stick gauche", axes["LX"], axes["LY"], ("LX", "LY"))
        self.stick(320, "Stick droit", axes["RX"], axes["RY"], ("RX", "RY"))

        self.panel(20, 302, 300, 556, "Mouvements mesurés")
        if st and not st.imu_time:
            self.text(284, 322, "absents", 11, BAD, "e")
        angles = st.angles() if st else (0.0,) * 3
        moves = st.moves() if st else dict.fromkeys(MOVE_LABELS, 0.0)
        for i, (name, label) in enumerate((("roulis", "Roulis"), ("tangage", "Tangage"),
                                           ("lacet", "Lacet"))):
            self.gauge(40, 362 + i * 62, 240, angles[i], moves[name], label)

        self.panel(320, 302, 600, 556, "Gâchettes et boutons")
        self.bar(340, 350, 110, axes["LT"], "LT")
        self.bar(470, 350, 110, axes["RT"], "RT")
        b = reglages.BUTTONS
        for i, n in enumerate("ABXY"):
            self.lamp(362 + i * 40, 410, mask & b[n], n)
        for i, n in enumerate(("LB", "RB", "L3", "R3")):
            self.lamp(368 + i * 54, 452, mask & b[n], n, True)
        for i, n in enumerate(("Back", "Start")):
            self.lamp(368 + i * 54, 494, mask & b[n], n, True)
        for i, (n, arrow) in enumerate((("Haut", "▲"), ("Bas", "▼"), ("Gauche", "◀"),
                                        ("Droite", "▶"))):
            self.lamp(362 + i * 40, 534, mask & b[n], arrow)

        used = [g for g in GESTURES if self.cfg[g[2]] != "Aucun"]
        count = sum(g[0] in self.done for g in used)
        self.panel(620, 14, 960, 556, f"À vérifier : {count} / {len(used)}")
        for i, (key, label, setting) in enumerate(GESTURES):
            y, value = 62 + i * 27, self.cfg[setting]
            unused, ok = value == "Aucun", key in self.done
            color = LINE if unused else TEXT if ok else DIM
            self.text(640, y, "–" if unused else "✔" if ok else "○", 13, OK if ok else color)
            self.text(668, y, label, 11, color)
            short = value.replace("+", "").replace("-", "")
            self.text(944, y, "non utilisé" if unused else short, 10, color, "e")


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
                              selectcolor=BG, activebackground=PANEL, activeforeground=TEXT,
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
                     length=140, bg=ON, troughcolor=BG, activebackground=ON, bd=0,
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
        s.configure("TCombobox", fieldbackground=BG, background=LINE, foreground=TEXT,
                    arrowcolor=TEXT, bordercolor=LINE, lightcolor=BG, darkcolor=BG)
        s.map("TCombobox", fieldbackground=[("readonly", BG)], foreground=[("readonly", TEXT)],
              selectbackground=[("readonly", BG)], selectforeground=[("readonly", TEXT)])
        for opt, color in (("background", BG), ("foreground", TEXT),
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
        if self.root.state() == "normal":
            self.monitor.draw(x, st)
        self.next_tick = self.root.after(16, self.tick)


def main():
    if pilotes.ELEVATED_FLAG in sys.argv:
        sys.exit(pilotes.elevated_main())
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--reduit", action="store_true")
    ap.add_argument("--secondes", type=float, default=math.inf)
    args = ap.parse_args()
    root = tk.Tk()
    root.withdraw()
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
