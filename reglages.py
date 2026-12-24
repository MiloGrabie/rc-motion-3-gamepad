"""Reglages de la manette, enregistres dans reglages.json a cote du programme."""
import json
import os
import sys

# Sorties Xbox. Un axe se choisit par direction : "LX-" = stick gauche vers la gauche.
AXES = ["LX-", "LX+", "LY-", "LY+", "RX-", "RX+", "RY-", "RY+", "LT", "RT"]
BUTTONS = {"A": 0x1000, "B": 0x2000, "X": 0x4000, "Y": 0x8000,
           "LB": 0x0100, "RB": 0x0200, "L3": 0x0040, "R3": 0x0080,
           "Start": 0x0010, "Back": 0x0020, "Guide": 0x0400,
           "Haut": 0x0001, "Bas": 0x0002, "Gauche": 0x0004, "Droite": 0x0008}
NONE = "Aucun"
TARGETS = [NONE, *AXES, *BUTTONS]

# Entree de la RC Motion 3 -> sortie par defaut. Plusieurs entrees peuvent viser la meme sortie.
SOURCES = {
    "joy_x-": "LX-", "joy_x+": "LX+", "joy_y-": "LY-", "joy_y+": "LY+",
    "roulis-": "RX-", "roulis+": "RX+", "tangage-": "RY-", "tangage+": "RY+",
    "lacet-": "LX-", "lacet+": "LX+", "tirer": "RT", "pousser": "LT",
    "photo": "A", "mode": "B", "verrou": "X", "molette": "Y", "cran+": "Haut", "cran-": "Bas",
}
# Entrees qui peuvent recentrer l'inclinaison : toutes sauf l'inclinaison elle-meme
RECENTER = [NONE, *(k for k in SOURCES if not k.startswith(("roulis", "tangage", "lacet")))]
DEFAULTS = {
    **SOURCES,
    "recentrer": "molette",
    # degres pour la pleine echelle, reglables separement dans chaque sens
    "max_roulis-": 35, "max_roulis+": 35, "max_tangage-": 35, "max_tangage+": 35,
    "max_lacet-": 35, "max_lacet+": 35,
    "mort_inclinaison": 3,                                         # degres
    "mort_joystick": 5, "mort_gachette": 5,                        # %
    "seuil_bouton": 50,     # % de course a partir duquel une entree analogique presse un bouton
    "courbe_inclinaison": 0, "courbe_joystick": 0,                 # % (0 = lineaire)
    "montage": 40,          # angle entre le capteur et l'axe de rotation du poignet, degres
    "recentrage": 1.0,      # secondes d'appui pour recentrer, 0 = immediat
}
RANGES = {
    "max_roulis-": (10, 90), "max_roulis+": (10, 90), "max_tangage-": (10, 60),
    "max_tangage+": (10, 60), "max_lacet-": (10, 120), "max_lacet+": (10, 120),
    "mort_inclinaison": (0, 9), "mort_joystick": (0, 40), "mort_gachette": (0, 40),
    "seuil_bouton": (20, 90), "courbe_inclinaison": (0, 100), "courbe_joystick": (0, 100),
    "montage": (0, 60), "recentrage": (0, 3),
}


def valid(key, value):
    if key in SOURCES:
        return value in TARGETS
    if key == "recentrer":
        return value in RECENTER
    lo, hi = RANGES[key]
    return isinstance(value, (int, float)) and not isinstance(value, bool) and lo <= value <= hi


def migrate(saved):
    """Convertit un fichier d'une version precedente."""
    if "recentrer" not in saved and saved.get("recentrage") == 0:   # 0 voulait dire desactive
        saved = {**saved, "recentrer": NONE, "recentrage": DEFAULTS["recentrage"]}
    for name in ("roulis", "tangage", "lacet"):     # un seul angle pour les deux sens
        if "angle_" + name in saved:
            both = {f"max_{name}{sign}": saved["angle_" + name] for sign in "-+"}
            saved = {**both, **saved}
    return migrate_axes(saved)


def migrate_axes(saved):
    """Convertit un fichier des versions 0.9.0 et 0.9.1 (un axe entier + inversion par mouvement)."""
    axes = {"joy_x": "LX", "joy_y": "LY", "roulis": "RX", "tangage": "RY", "lacet": "LX"}
    if any(k in saved for k in SOURCES):
        return saved
    new = dict(saved)
    for name, default in axes.items():
        target, signs = saved.get("axe_" + name, default), "-+"
        if saved.get("inv_" + name) is True:
            signs = "+-"
        for source, sign in zip("-+", signs):
            new[name + source] = target if target == NONE else f"{target}{sign}"
    for old, key in (("gachette_tiree", "tirer"), ("gachette_poussee", "pousser"),
                     ("btn_photo", "photo"), ("btn_mode", "mode"), ("btn_verrou", "verrou"),
                     ("btn_molette", "molette"), ("molette_haut", "cran+"),
                     ("molette_bas", "cran-")):
        if old in saved:
            new[key] = saved[old]
    return new


def path():
    base = sys.executable if getattr(sys, "frozen", False) else __file__
    return os.path.join(os.path.dirname(os.path.abspath(base)), "reglages.json")


def load(file=None):
    """Reglages enregistres ; toute valeur absente ou invalide reprend sa valeur par defaut."""
    cfg = dict(DEFAULTS)
    try:
        with open(file or path(), encoding="utf-8") as fh:
            saved = json.load(fh)
    except (OSError, ValueError):
        return cfg
    if isinstance(saved, dict):
        cfg.update({k: v for k, v in migrate(saved).items() if k in DEFAULTS and valid(k, v)})
    return cfg


def save(cfg, file=None):
    file = file or path()
    with open(file + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, indent=2, ensure_ascii=False)
    os.replace(file + ".tmp", file)
