"""Couleurs, police et plaques de l'ecran (dessin en double resolution, puis reduit)."""
from PIL import Image, ImageDraw, ImageFont

PANEL, PLATE, FACE, EDGE = "#2b2f34", "#1e2124", "#0c0d0f", "#43484e"
WHITE, DIM = "#ebe9e3", "#92979d"
AMBER, GREEN, RED = "#f0a93c", "#5cc48a", "#e4604f"
FONT = "Bahnschrift"  # police type DIN fournie avec Windows 10 et 11

S = 2               # surechantillonnage


def font(size):
    for name in ("bahnschrift.ttf", "segoeui.ttf"):
        try:
            return ImageFont.truetype(name, size * S)
        except OSError:
            pass
    return ImageFont.load_default(size * S)


def screw(d, x, y):
    r = 4 * S
    d.ellipse((x - r, y - r, x + r, y + r), fill="#34383d", outline="#15171a", width=S)
    d.line((x - 2.2 * S, y + 2.2 * S, x + 2.2 * S, y - 2.2 * S), fill="#15171a", width=S)


def background(width, height, plates):
    """Fond fixe : plaques (x0, y0, x1, y1)."""
    img = Image.new("RGB", (width * S, height * S), PANEL)
    d = ImageDraw.Draw(img)
    for x0, y0, x1, y1 in plates:
        d.rounded_rectangle((x0 * S, y0 * S, x1 * S, y1 * S), 8 * S, fill=PLATE, outline=EDGE,
                            width=S)
        for x in (x0 + 11, x1 - 11):
            for y in (y0 + 11, y1 - 11):
                screw(d, x * S, y * S)
    return img.reduce(S)
