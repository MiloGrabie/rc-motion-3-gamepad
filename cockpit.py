"""Instruments de bord dessines avec Pillow (en double resolution, puis reduits : bords lisses)."""
import math

from PIL import Image, ImageDraw, ImageFont

PANEL, PLATE, FACE, EDGE = "#2b2f34", "#1e2124", "#0c0d0f", "#43484e"
WHITE, DIM = "#ebe9e3", "#92979d"
AMBER, GREEN, RED = "#f0a93c", "#5cc48a", "#e4604f"
SKY, GROUND = "#3d78a6", "#6b4c31"
FONT = "Bahnschrift"  # police type DIN fournie avec Windows 10 et 11

S = 2               # surechantillonnage
R = 112             # rayon visible des instruments ronds
PITCH_PX = 2.6      # pixels par degre de tangage


def font(size):
    for name in ("bahnschrift.ttf", "segoeui.ttf"):
        try:
            return ImageFont.truetype(name, size * S)
        except OSError:
            pass
    return ImageFont.load_default(size * S)


def polar(cx, cy, r, degrees):
    """Point a `degrees` dans le sens horaire depuis le haut."""
    a = math.radians(degrees)
    return cx + r * math.sin(a), cy - r * math.cos(a)


def screw(d, x, y):
    r = 4 * S
    d.ellipse((x - r, y - r, x + r, y + r), fill="#34383d", outline="#15171a", width=S)
    d.line((x - 2.2 * S, y + 2.2 * S, x + 2.2 * S, y - 2.2 * S), fill="#15171a", width=S)


def background(width, height, plates, dials):
    """Fond fixe : plaques (x0, y0, x1, y1) et logements des instruments ronds (cx, cy)."""
    img = Image.new("RGB", (width * S, height * S), PANEL)
    d = ImageDraw.Draw(img)
    for x0, y0, x1, y1 in plates:
        d.rounded_rectangle((x0 * S, y0 * S, x1 * S, y1 * S), 8 * S, fill=PLATE, outline=EDGE,
                            width=S)
        for x in (x0 + 11, x1 - 11):
            for y in (y0 + 11, y1 - 11):
                screw(d, x * S, y * S)
    for cx, cy in dials:
        for r, color in ((R + 9, "#121416"), (R + 7, "#3a3f45"), (R + 3, "#121416")):
            d.ellipse([v * S for v in (cx - r, cy - r, cx + r, cy + r)], fill=color)
    return img.reduce(S)


class Dial:
    """Instrument rond, pose sur le fond du panneau (image 1:1 centree sur l'instrument)."""

    SIZE = (2 * R * S, 2 * R * S)

    def __init__(self, panel, center):
        cx, cy = center
        self.back = panel.crop((cx - R, cy - R, cx + R, cy + R))
        mask = Image.new("L", self.SIZE, 0)
        ImageDraw.Draw(mask).ellipse((0, 0, self.SIZE[0] - 1, self.SIZE[1] - 1), fill=255)
        self.mask = mask.reduce(S)

    def finish(self, img):
        return Image.composite(img.reduce(S), self.back, self.mask)


class Horizon(Dial):
    """Horizon artificiel : roulis (+ droite) et tangage (+ haut) en degres."""

    def __init__(self, panel, center):
        super().__init__(panel, center)
        self.font = font(10)

    def render(self, roll, pitch, active=True):
        c = R * S
        img = Image.new("RGB", self.SIZE, SKY if active else "#2a2e33")
        d = ImageDraw.Draw(img)
        a = math.radians(roll)
        ax, ay = math.cos(a), -math.sin(a)      # le long de l'horizon, vers la droite
        ux, uy = -math.sin(a), -math.cos(a)     # vers le ciel

        def at(along, elevation):
            up = (elevation - pitch) * PITCH_PX * S
            return c + along * S * ax + up * ux, c + along * S * ay + up * uy

        far = 400
        left, right = at(-far, 0), at(far, 0)
        down = (-ux * 2 * far * S, -uy * 2 * far * S)
        d.polygon([left, right, (right[0] + down[0], right[1] + down[1]),
                   (left[0] + down[0], left[1] + down[1])],
                  fill=GROUND if active else "#1c1f22")
        d.line((*left, *right), fill=WHITE, width=2 * S)
        for e in range(-90, 91, 5):
            if e and abs(e - pitch) < 27:
                half = 26 if e % 10 == 0 else 12
                d.line((*at(-half, e), *at(half, e)), fill=WHITE, width=S)
                if e % 10 == 0:
                    for side in (-half - 12, half + 12):
                        d.text(at(side, e), str(abs(e)), font=self.font, fill=WHITE, anchor="mm")
        # echelle de roulis, solidaire du ciel ; index fixe en haut
        for m in (-60, -45, -30, -20, -10, 0, 10, 20, 30, 45, 60):
            long = m % 30 == 0
            p, q = (polar(c, c, r * S, m - roll) for r in (R - 3, R - (15 if long else 10)))
            d.line((*p, *q), fill=WHITE, width=(2 if long else 1) * S)
        top = 17 * S
        d.polygon([(c, top), (c - 6 * S, top + 10 * S), (c + 6 * S, top + 10 * S)], fill=AMBER)
        # maquette d'avion fixe
        w = 3 * S
        for sx in (-1, 1):
            d.line([(c + sx * 58 * S, c), (c + sx * 24 * S, c), (c + sx * 24 * S, c + 9 * S)],
                   fill=AMBER, width=w, joint="curve")
        d.ellipse((c - w, c - w, c + w, c + w), fill=AMBER)
        return self.finish(img)


class Compass(Dial):
    """Conservateur de cap : lacet en degres par rapport au centre (+ droite)."""

    def __init__(self, panel, center):
        super().__init__(panel, center)
        self.card = self.limit = None

    def _card(self, limit):
        c = R * S
        img = Image.new("RGB", self.SIZE, FACE)
        d = ImageDraw.Draw(img)
        big = font(14)
        for deg in range(0, 360, 5):
            inner = R - (16 if deg % 30 == 0 else 12 if deg % 10 == 0 else 8)
            d.line((*polar(c, c, (R - 3) * S, deg), *polar(c, c, inner * S, deg)),
                   fill=WHITE if deg % 10 == 0 else DIM, width=(2 if deg % 30 == 0 else 1) * S)
        for deg in range(0, 360, 30):
            label = Image.new("L", (40 * S, 40 * S), 0)
            ImageDraw.Draw(label).text((20 * S, 20 * S), str(deg // 10), font=big, fill=255,
                                       anchor="mm")
            label = label.rotate(-deg, Image.Resampling.BICUBIC)
            x, y = polar(c, c, (R - 28) * S, deg)
            img.paste(WHITE, (round(x) - 20 * S, round(y) - 20 * S), label)
        for deg in (-limit, limit):  # butees : lacet maximal regle
            d.polygon([polar(c, c, (R - 2) * S, deg - 3), polar(c, c, (R - 2) * S, deg + 3),
                       polar(c, c, (R - 14) * S, deg)], fill=AMBER)
        return img

    def render(self, yaw, limit, active=True):
        if limit != self.limit:
            self.card, self.limit = self._card(limit), limit
        c = R * S
        img = self.card.rotate(yaw, Image.Resampling.BILINEAR, fillcolor=FACE)
        d = ImageDraw.Draw(img)
        d.polygon([(c, 24 * S), (c - 6 * S, 6 * S), (c + 6 * S, 6 * S)], fill=AMBER)
        color, w = (WHITE if active else DIM), 3 * S
        d.line((c, c - 30 * S, c, c + 30 * S), fill=color, width=w)
        d.line((c - 28 * S, c - 2 * S, c + 28 * S, c - 2 * S), fill=color, width=w)
        d.line((c - 11 * S, c + 25 * S, c + 11 * S, c + 25 * S), fill=color, width=w)
        return self.finish(img)


def knob(r=9):
    """Repere de position des sticks."""
    n = 2 * (r + 2) * 4
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((6, 6, n - 7, n - 7), fill=FACE, outline=GREEN, width=9)
    m = n / 2
    d.ellipse((m - 7, m - 7, m + 7, m + 7), fill=GREEN)
    return img.reduce(4)
