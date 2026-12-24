"""Reglages de la manette, enregistres dans reglages.json a cote du programme."""
import json
import os
import sys

AXES = ["Aucun", "LX", "LY", "RX", "RY"]
TRIGGERS = ["Aucun", "RT", "LT", "LX+", "LX-", "LY+", "LY-", "RX+", "RX-", "RY+", "RY-"]
BUTTONS = {"Aucun": 0, "A": 0x1000, "B": 0x2000, "X": 0x4000, "Y": 0x8000,
           "LB": 0x0100, "RB": 0x0200, "L3": 0x0040, "R3": 0x0080,
           "Start": 0x0010, "Back": 0x0020,
           "Haut": 0x0001, "Bas": 0x0002, "Gauche": 0x0004, "Droite": 0x0008}

DEFAULTS = {
    # destination de chaque mouvement ; plusieurs mouvements sur un meme axe s'additionnent
    "axe_joy_x": "LX", "axe_joy_y": "LY", "axe_roulis": "RX", "axe_tangage": "RY",
    "axe_lacet": "LX",
    "inv_joy_x": False, "inv_joy_y": False, "inv_roulis": False, "inv_tangage": False,
    "inv_lacet": False,
    "gachette_tiree": "RT", "gachette_poussee": "LT",
    "btn_photo": "A", "btn_mode": "B", "btn_verrou": "X", "btn_molette": "Y",
    "molette_haut": "Haut", "molette_bas": "Bas",
    "angle_roulis": 35, "angle_tangage": 35, "angle_lacet": 35,    # degres pour la pleine echelle
    "mort_inclinaison": 3,                                         # degres
    "mort_joystick": 5, "mort_gachette": 5,                        # %
    "courbe_inclinaison": 0, "courbe_joystick": 0,                 # % (0 = lineaire)
    "montage": 40,          # angle entre le capteur et l'axe de rotation du poignet, degres
    "recentrage": 1.0,      # secondes d'appui sur la molette, 0 = desactive
}
RANGES = {
    "angle_roulis": (10, 90), "angle_tangage": (10, 60), "angle_lacet": (10, 120),
    "mort_inclinaison": (0, 9), "mort_joystick": (0, 40), "mort_gachette": (0, 40),
    "courbe_inclinaison": (0, 100), "courbe_joystick": (0, 100),
    "montage": (0, 60), "recentrage": (0, 3),
}


def choices(key):
    if key.startswith("axe_"):
        return AXES
    if key.startswith("gachette_"):
        return TRIGGERS
    if key.startswith(("btn_", "molette_")):
        return list(BUTTONS)
    return None


def valid(key, value):
    default = DEFAULTS[key]
    if isinstance(default, bool):
        return isinstance(value, bool)
    if key in RANGES:
        lo, hi = RANGES[key]
        return isinstance(value, (int, float)) and not isinstance(value, bool) and lo <= value <= hi
    return value in choices(key)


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
        cfg.update({k: v for k, v in saved.items() if k in DEFAULTS and valid(k, v)})
    return cfg


def save(cfg, file=None):
    file = file or path()
    with open(file + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, indent=2, ensure_ascii=False)
    os.replace(file + ".tmp", file)
