"""Dessin des deux manettes avec Pillow : RC Motion 3 en 3D et manette Xbox cliquable."""
import math

from PIL import Image, ImageDraw

import cockpit as ck
import reglages

S = ck.S
ROLL, PITCH, YAW = "#ff5d5d", "#57d977", "#4da3ff"      # couleur de chaque axe de rotation


def mix(a, b, k):
    """Couleur entre a (k = 0) et b (k = 1), en (r, v, b)."""
    a, b = (c if isinstance(c, tuple) else tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))
            for c in (a, b))
    return tuple(round(x + (y - x) * k) for x, y in zip(a, b))


# --------------------------------------------------------------------------------------------
# RC Motion 3. Repere du modele : x avant, y droite, z haut (z est inverse au moment de tourner).

def attitude(roll, pitch, yaw):
    """Matrice de rotation, repere x avant, y droite, z bas ; angles en degres."""
    (cr, sr), (cp, sp), (cy, sy) = ((math.cos(math.radians(a)), math.sin(math.radians(a)))
                                    for a in (roll, pitch, yaw))
    return ((cy * cp, cy * sp * sr - sy * cr, cy * sp * cr + sy * sr),
            (sy * cp, sy * sp * sr + cy * cr, sy * sp * cr - cy * sr),
            (-sp, cp * sr, cp * cr))


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def unit(v):
    n = math.sqrt(sum(c * c for c in v)) or 1.0
    return tuple(c / n for c in v)


class Part:
    """Morceau de la manette : sommets, faces, couleur, et nom du mouvement ou du voyant."""

    def __init__(self, rings, color, name="", bias=0.0, stripes=None):
        self.color, self.name, self.bias = color, name, bias
        self.verts = [v for ring in rings for v in ring]
        self.faces, n = [], len(rings[0])
        for r in range(len(rings) - 1):
            for i in range(n):
                j = (i + 1) % n
                self.faces.append(((r * n + i, r * n + j, (r + 1) * n + j, (r + 1) * n + i),
                                   stripes if stripes and i % 2 else color))
        last = (len(rings) - 1) * n
        self.faces.append((tuple(range(n - 1, -1, -1)), color))
        self.faces.append((tuple(range(last, last + n)), color))


def revolve(center, axis, profile, n=20):
    """Anneaux d'une forme de revolution : profil [(rayon, hauteur le long de l'axe)]."""
    axis = unit(axis)
    a = unit(cross((0, 1, 0) if abs(axis[1]) < 0.9 else (1, 0, 0), axis))
    b = cross(axis, a)
    turn = [(math.cos(2 * math.pi * i / n), math.sin(2 * math.pi * i / n)) for i in range(n)]
    return [[tuple(center[k] + axis[k] * h + r * (a[k] * c + b[k] * s) for k in range(3))
             for c, s in turn] for r, h in profile]


def bar(points, half_width, thick):
    """Anneaux d'une lame courbe dans le plan x-z."""
    rings = []
    for i, (x, z) in enumerate(points):
        (x0, z0), (x1, z1) = points[max(i - 1, 0)], points[min(i + 1, len(points) - 1)]
        dx, _, dz = unit((x1 - x0, 0, z1 - z0))
        nx, nz = -dz * thick, dx * thick
        rings.append([(x + nx, -half_width, z + nz), (x - nx, -half_width, z - nz),
                      (x - nx, half_width, z - nz), (x + nx, half_width, z + nz)])
    return rings


# coque : centre x, z ; inclinaison de la section vers l'avant ; demi-profondeur ; demi-largeur
SHELL = [(-2.18, -5.15, 20, 0.50, 0.55), (-2.08, -4.90, 20, 0.98, 0.95),
         (-1.75, -3.95, 20, 1.24, 1.15), (-1.05, -2.00, 18, 1.24, 1.12),
         (-0.45, -0.30, 10, 1.20, 1.10), (-0.10, 1.10, 0, 1.42, 1.30),
         (-0.10, 2.10, -18, 1.72, 1.52), (-0.32, 2.90, -31, 1.66, 1.48),
         (-0.48, 3.22, -35, 1.36, 1.24)]


def section(t):
    """Section de la coque a la position t (0 = bas, len(SHELL) - 1 = haut), lissee."""
    i = min(int(t), len(SHELL) - 2)
    f = t - i
    p0, p1, p2, p3 = (SHELL[max(0, min(len(SHELL) - 1, i + k))] for k in (-1, 0, 1, 2))
    return [0.5 * (2 * b + (c - a) * f + (2 * a - 5 * b + 4 * c - d) * f * f
                   + (3 * b - a - 3 * c + d) * f ** 3) for a, b, c, d in zip(p0, p1, p2, p3)]


def shell_point(t, around):
    """Point de la coque ; around en degres : 0 = avant, 90 = droite, 180 = arriere."""
    x, z, lean, depth, width = section(t)
    lean, a = math.radians(lean), math.radians(around)
    u, v = depth * math.cos(a), width * math.sin(a)
    return x + u * math.cos(lean), v, z - u * math.sin(lean)


def shell_normal(t, around):
    p, q = shell_point(t, around - 2), shell_point(t, around + 2)
    lo, hi = shell_point(t - 0.05, around), shell_point(t + 0.05, around)
    return unit(cross([b - a for a, b in zip(p, q)], [b - a for a, b in zip(lo, hi)]))


def button(t, around, r, color, name):
    center, normal = shell_point(t, around), shell_normal(t, around)
    return [Part(revolve(center, normal, [(r + 0.13, -0.3), (r + 0.13, 0.05)]), "#24272b",
                 bias=0.5),
            Part(revolve(center, normal, [(r, 0.0), (r, 0.16), (r * 0.8, 0.22)]), color, name, 0.9)]


TOP = section(len(SHELL) - 1)
STICK_AXIS = (math.sin(math.radians(TOP[2])), 0.0, math.cos(math.radians(TOP[2])))
STICK_UP = (STICK_AXIS[2], 0.0, -STICK_AXIS[0])
STICK = (TOP[0], 0.0, TOP[1])
DIAL = shell_point(5.7, 268)
PIVOT = (1.0, 1.2)

BODY = "#6d7278"
REST = 25.0         # bascule vers l'avant au repos : la poignee se presente bien de dos, en degres
LEAN = math.atan2(SHELL[-1][0] - SHELL[0][0], SHELL[-1][1] - SHELL[0][1]) - math.radians(REST)


def rest_pose(verts):
    """Met la manette dans sa pose de repos, celle affichee apres un recentrage."""
    c, s = math.cos(LEAN), math.sin(LEAN)
    return [(x * c - z * s, y, x * s + z * c) for x, y, z in verts]


def build():
    n, steps = 30, 34
    shell = [[shell_point(k * (len(SHELL) - 1) / steps, 360 * i / n) for i in range(n)]
             for k in range(steps + 1)]
    parts = [Part(shell, BODY),
             Part(revolve(STICK, STICK_AXIS, [(1.12, -0.1), (1.12, 0.06), (0.98, 0.1)], 26),
                  "#4b5056", bias=0.5),
             Part(revolve(STICK, STICK_AXIS, [(0.9, 0.08), (0.8, 0.34), (0.5, 0.58), (0.3, 0.66)]),
                  "#1b1d20", "stick", 0.9),
             Part(revolve(STICK, STICK_AXIS, [(0.3, 0.6), (0.3, 0.92), (0.46, 0.95), (0.46, 1.16),
                                              (0.36, 1.22)]), "#3a3e43", "stick", 1.3),
             Part(revolve(DIAL, (0, -1, 0), [(0.56, -0.2), (0.56, 0.42), (0.46, 0.5)], 24),
                  "#2b2e32", "molette", 0.6, "#83898f"),
             Part(bar([(1.0, 1.7), (1.9, 1.95), (2.7, 1.7), (3.25, 1.05), (3.5, 0.3)], 0.3, 0.13),
                  "#2b2e32", "gachette"),
             Part(bar([(0.7, 0.5), (1.5, 0.35), (2.1, 0.1), (2.25, 0.35)], 0.42, 0.13),
                  "#2b2e32", "gachette"),
             Part(bar([(1.75, 1.9), (1.7, 1.1), (1.75, 0.25)], 0.36, 0.12), "#2b2e32", "gachette")]
    return (parts + button(6.2, 158, 0.5, "#f2691d", "verrou")
            + button(5.3, 205, 0.42, "#33373b", "mode")
            + button(3.95, 262, 0.36, "#33373b", "photo"))


class Dji:
    """RC Motion 3 en 3D, vue de derriere dans l'axe, entouree d'un cercle par axe de rotation."""

    AZIMUTH, ELEVATION, FAR = 0.0, 22.0, 42.0

    def __init__(self, width, height, scale=26.5):
        self.size, self.scale = (width * S, height * S), scale * S
        self.parts, self.font = build(), ck.font(9)
        # milieu de la coque et du joystick : place au centre des cercles
        body = rest_pose([v for p in self.parts if p.color == BODY or p.name == "stick"
                        for v in p.verts])
        self.middle = [(min(v[i] for v in body) + max(v[i] for v in body)) / 2 for i in (0, 2)]
        (ca, sa), (ce, se) = ((math.cos(math.radians(a)), math.sin(math.radians(a)))
                              for a in (self.AZIMUTH, self.ELEVATION))
        self.right = (-sa, ca, 0.0)
        self.up = (ca * se, sa * se, -ce)
        self.view = (ca * ce, sa * ce, se)
        self.light = unit(tuple(-0.75 * v + 0.7 * u - 0.45 * r
                                for v, u, r in zip(self.view, self.up, self.right)))

    def project(self, p):
        """Point du monde -> x, y dans l'image et eloignement."""
        x, y, z = p
        (rx, ry, rz), (ux, uy, uz), (vx, vy, vz) = self.right, self.up, self.view
        depth = x * vx + y * vy + z * vz
        k = self.scale * self.FAR / (self.FAR + depth)
        return (self.size[0] / 2 + k * (x * rx + y * ry + z * rz),
                self.size[1] / 2 - k * (x * ux + y * uy + z * uz), depth)

    def moved(self, part, pose):
        """Sommets d'une piece mobile (joystick, gachette, molette)."""
        if part.name == "stick":
            kx, ky = 0.55 * pose["x"], 0.55 * pose["y"]
            out = []
            for v in part.verts:
                h = sum((v[i] - STICK[i]) * STICK_AXIS[i] for i in range(3))
                out.append((v[0] + h * ky * STICK_UP[0], v[1] + h * kx,
                            v[2] + h * ky * STICK_UP[2]))
            return out
        if part.name == "gachette":     # tirer (negatif) ramene la gachette vers la poignee
            (px, pz), a = PIVOT, math.radians(-16 * pose["trigger"])
        elif part.name == "molette":
            (px, _, pz), a = DIAL, math.radians(pose["wheel"])
        else:
            return part.verts
        c, s = math.cos(a), math.sin(a)
        return [(px + (x - px) * c + (z - pz) * s, y, pz + (z - pz) * c - (x - px) * s)
                for x, y, z in part.verts]

    def rings(self, roll, pitch, yaw, full):
        """[(couleur, points du cercle, points de l'arc, reperes des butees)], comme un cardan."""
        turn = [math.radians(a) for a in range(0, 361, 5)]
        out = []
        for color, radius, angle, limits, m, start, side in (
                # chaque cercle est porte par le precedent ; l'arc part de la position centree
                (YAW, 6.5, yaw, full[2], attitude(0, 0, 0), (1, 0, 0), (0, 1, 0)),
                (PITCH, 6.15, pitch, full[1], attitude(0, 0, yaw), (1, 0, 0), (0, 0, -1)),
                (ROLL, 5.8, roll, full[0], attitude(0, pitch, yaw), (0, 0, -1), (0, 1, 0))):
            def at(a, r=radius, m=m, start=start, side=side):
                p = [r * (math.cos(a) * u + math.sin(a) * v) for u, v in zip(start, side)]
                return self.project([sum(row[k] * p[k] for k in range(3)) for row in m])
            end = math.radians(angle)
            count = max(1, int(abs(angle) / 4))
            ticks = [(at(s * math.radians(limit), radius - 0.22),
                      at(s * math.radians(limit), radius + 0.22)) for s, limit in zip((-1, 1), limits)]
            out.append((color, [at(a) for a in turn],
                        [at(end * i / count) for i in range(count + 1)], ticks))
        return out

    def render(self, angles, pose, lit=(), limits=((35, 35),) * 3, active=True):
        """angles : roulis, tangage, lacet ; pose : x, y, trigger, wheel ; lit : pieces actives ;
        limits : angle maximal de chaque axe dans les deux sens."""
        img = Image.new("RGB", self.size, ck.PLATE)
        d = ImageDraw.Draw(img)
        rings = self.rings(*angles, limits)
        if not active:
            rings = [(ck.EDGE, *r[1:]) for r in rings]
        self.draw_rings(d, rings, True)
        self.draw_body(d, attitude(*angles), pose, lit, active)
        self.draw_rings(d, rings, False)
        self.draw_trigger(d, pose["trigger"], active)
        return img.reduce(S)

    def draw_trigger(self, d, value, active):
        """Jauge de la gachette, cachee par la poignee vue de dos (tiree : vers le bas)."""
        x, y, half = self.size[0] - 36 * S, self.size[1] - 48 * S, 34 * S
        d.rectangle((x - 7 * S, y - half, x + 7 * S, y + half), fill=ck.FACE, outline=ck.EDGE,
                    width=S)
        end = y - value * (half - S)
        d.rectangle((x - 6 * S, min(y, end), x + 6 * S, max(y, end)), fill=ck.GREEN)
        d.line((x - 10 * S, y, x + 10 * S, y), fill=ck.WHITE if active else ck.EDGE, width=S)
        d.text((x, y - half - 9 * S), "Gâchette", font=self.font, fill=ck.DIM, anchor="mm")

    def draw_rings(self, d, rings, back):
        """Moitie arriere (avant la manette) ou avant (apres) des cercles ; arcs toujours devant."""
        for color, circle, _, ticks in rings:
            faint = mix(ck.PLATE, color, 0.28 if back else 0.5)
            strong = mix(ck.PLATE, color, 0.65) if back else color
            for points, fill in [(circle, faint)] + [(t, strong) for t in ticks]:
                for p, q in zip(points, points[1:]):
                    if (p[2] + q[2] > 0) is back:
                        d.line((p[0], p[1], q[0], q[1]), fill=fill, width=2 * S)
        if back:
            return
        for color, _, arc, _ in rings:
            w, r = 5 * S, 5 * S / 2 - 1
            for p, q in zip(arc, arc[1:]):
                d.line((p[0], p[1], q[0], q[1]), fill=color, width=w)
                d.ellipse((q[0] - r, q[1] - r, q[0] + r, q[1] + r), fill=color)  # joint arrondi
        for color, _, arc, _ in rings:
            (x, y, _), r = arc[-1], 6 * S
            d.ellipse((x - r, y - r, x + r, y + r), fill=color, outline=ck.WHITE, width=S)

    def draw_body(self, d, m, pose, lit, active):
        (a, b, c), (e, f, g), (h, i, j) = m
        todo = []
        lx, ly, lz = self.light
        mx, mz = self.middle
        for part in self.parts:
            local = [(x - mx, y, z - mz) for x, y, z in rest_pose(self.moved(part, pose))]
            world = [(a * x + b * y - c * z, e * x + f * y - g * z, h * x + i * y - j * z)
                     for x, y, z in local]
            flat = [self.project(p) for p in world]
            on = part.name in lit
            for index, color in part.faces:
                p, q, r = (flat[index[k]] for k in (0, 1, 2))
                if (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]) <= 0:
                    continue            # face arriere
                u, v, w = (world[index[k]] for k in (0, 1, 2))
                nx, ny, nz = unit(cross([s - t for s, t in zip(v, u)],
                                        [s - t for s, t in zip(w, u)]))
                shade = max(0.0, -(nx * lx + ny * ly + nz * lz))
                depth = sum(flat[k][2] for k in index) / len(index) - part.bias
                todo.append((depth, shade, ck.GREEN if on else color, index, flat))
        todo.sort(key=lambda t: -t[0])
        for _, shade, color, index, flat in todo:
            fill = mix("#08090a", color, 0.3 + 0.75 * shade)
            if not active:
                fill = mix(fill, ck.PLATE, 0.45)
            fill = tuple(min(255, v) for v in fill)
            d.polygon([flat[k][:2] for k in index], fill=fill, outline=fill)


# --------------------------------------------------------------------------------------------
# Manette Xbox

STICKS = {"L": (122, 168), "R": (272, 248)}
WELL, KNOB, REACH = 45, 19, 13          # rayon du logement, du champignon, course
PAD, ARM, HALF = (170, 248), 35, 11
ROUND = {"A": (322, 196, 15), "B": (350, 168, 15), "X": (294, 168, 15), "Y": (322, 140, 15),
         "Back": (192, 168, 10), "Start": (252, 168, 10), "Guide": (222, 128, 17)}
BOXES = {"LT": (92, 12, 152, 62), "RT": (292, 12, 352, 62),
         "LB": (80, 70, 170, 90), "RB": (274, 70, 364, 90)}
LETTERS = {"A": "#5cc48a", "B": "#e4604f", "X": "#4da3ff", "Y": "#f0c93c"}
WAYS = {"X-": (-1, 0), "X+": (1, 0), "Y-": (0, 1), "Y+": (0, -1)}
CROSS = {"Gauche": (-1, 0), "Droite": (1, 0), "Bas": (0, 1), "Haut": (0, -1)}
OUTLINE = [(222, 96), (170, 94), (120, 97), (82, 118), (60, 165), (40, 235), (28, 300), (38, 342),
           (68, 350), (100, 322), (130, 296), (170, 290), (222, 290)]


def smooth(points, steps=8):
    """Courbe fermee passant par tous les points."""
    out, n = [], len(points)
    for i in range(n):
        p0, p1, p2, p3 = (points[(i + k) % n] for k in (-1, 0, 1, 2))
        for s in range(steps):
            f = s / steps
            out.append(tuple(0.5 * (2 * b + (c - a) * f + (2 * a - 5 * b + 4 * c - e) * f * f
                                    + (3 * b - a - 3 * c + e) * f ** 3)
                             for a, b, c, e in zip(p0, p1, p2, p3)))
    return out


class Xbox:
    """Manette Xbox vue de face : chaque sortie reglable est une zone cliquable."""

    def __init__(self, width, height):
        self.size = (width, height)
        self.k = min(width / 400, height / 356)
        self.dx, self.dy = width / 2 - 222 * self.k, height / 2 - 180 * self.k
        self.big, self.small = ck.font(13), ck.font(9)
        self.base = Image.new("RGB", (width * S, height * S), ck.PLATE)
        d = ImageDraw.Draw(self.base)
        right = [(444 - x, y) for x, y in reversed(OUTLINE[1:-1])]
        d.polygon([self.at(*p) for p in smooth(OUTLINE + right)], fill="#34393f",
                  outline="#5a6068", width=2 * S)

    def at(self, x, y):
        return (self.dx + x * self.k) * S, (self.dy + y * self.k) * S

    def box(self, x0, y0, x1, y1):
        return (*self.at(x0, y0), *self.at(x1, y1))

    def disc(self, x, y, r):
        return self.box(x - r, y - r, x + r, y + r)

    def center(self, target):
        """Point cliquable d'une sortie, en pixels de l'image."""
        if target in ROUND:
            x, y = ROUND[target][:2]
        elif target in BOXES:
            x0, y0, x1, y1 = BOXES[target]
            x, y = (x0 + x1) / 2, (y0 + y1) / 2
        elif target in CROSS:
            x, y = (c + v * (ARM - 10) for c, v in zip(PAD, CROSS[target]))
        else:
            x, y = STICKS[target[0]]
            if target[1:] in WAYS:
                x, y = (c + v * (WELL - 7) for c, v in zip((x, y), WAYS[target[1:]]))
        return self.dx + x * self.k, self.dy + y * self.k

    def hit(self, px, py):
        """Sortie sous le pointeur, ou None."""
        x, y = (px - self.dx) / self.k, (py - self.dy) / self.k
        for name, (cx, cy, r) in ROUND.items():
            if math.hypot(x - cx, y - cy) <= r:
                return name
        for name, (x0, y0, x1, y1) in BOXES.items():
            if x0 <= x <= x1 and y0 <= y <= y1:
                return name
        for side, (cx, cy) in STICKS.items():
            dx, dy = x - cx, y - cy
            if math.hypot(dx, dy) <= KNOB:
                return side + "3"
            if math.hypot(dx, dy) <= WELL + 3:
                return side + (("X+" if dx > 0 else "X-") if abs(dx) > abs(dy) else
                               ("Y-" if dy > 0 else "Y+"))
        dx, dy = x - PAD[0], y - PAD[1]
        if min(abs(dx), abs(dy)) <= HALF and max(abs(dx), abs(dy)) <= ARM:
            return (("Droite" if dx > 0 else "Gauche") if abs(dx) > abs(dy) else
                    ("Bas" if dy > 0 else "Haut"))
        return None

    def render(self, axes, mask, used=(), hover=None, selected=None):
        """axes, mask : etat vu par Windows ; used : sorties commandees par la RC Motion 3."""
        img = self.base.copy()
        d = ImageDraw.Draw(img)

        def look(target, on):
            """Fond, contour, epaisseur du contour, couleur du texte."""
            fill = ck.GREEN if on else ck.FACE
            ink = ck.FACE if on else ck.WHITE if target in used else "#7b828a"
            if target == selected:
                return fill, ck.AMBER, 3 * S, ink
            if target == hover:
                return fill, ck.WHITE, 2 * S, ink
            return fill, "#7d848c" if target in used else ck.EDGE, S, ink

        def pressed(name):
            return bool(mask & reglages.BUTTONS[name])

        def arrow(x, y, way, size, color):
            wx, wy = way
            d.polygon([self.at(x + wx * size, y + wy * size),
                       self.at(x - wx * size * 0.6 - wy * size, y - wy * size * 0.6 - wx * size),
                       self.at(x - wx * size * 0.6 + wy * size, y - wy * size * 0.6 + wx * size)],
                      fill=color)

        for name, (x0, y0, x1, y1) in BOXES.items():
            level = axes.get(name, 0.0)
            fill, edge, w, ink = look(name, name in reglages.BUTTONS and pressed(name))
            radius = (12 if name in axes else 8) * S
            d.rounded_rectangle(self.box(x0, y0, x1, y1), radius, fill=fill)
            if level > 0.01:            # course de la gachette
                top = y1 - (y1 - y0) * level
                d.rounded_rectangle(self.box(x0, min(top, y1 - 1), x1, y1),
                                    min(radius, (y1 - top) * self.k * S / 2), fill=ck.GREEN)
                ink = ck.FACE if level > 0.45 else ink
            d.rounded_rectangle(self.box(x0, y0, x1, y1), radius, outline=edge, width=w)
            d.text(self.at((x0 + x1) / 2, (y0 + y1) / 2), name, font=self.big, fill=ink,
                   anchor="mm")

        for name, (x, y, r) in ROUND.items():
            on = pressed(name)
            fill, edge, w, ink = look(name, on)
            if name in LETTERS and not on:
                ink = LETTERS[name] if name in used else mix(ck.FACE, LETTERS[name], 0.45)
            elif name in LETTERS:
                fill = LETTERS[name]
            d.ellipse(self.disc(x, y, r), fill=fill, outline=edge, width=w)
            if name == "Guide":
                for s in (-1, 1):
                    d.line((*self.at(x - 6, y - 6 * s), *self.at(x + 6, y + 6 * s)), fill=ink,
                           width=3 * S)
            elif name in LETTERS:
                d.text(self.at(x, y), name, font=self.big, fill=ink, anchor="mm")
            else:
                arrow(x, y, (-1, 0) if name == "Back" else (1, 0), 4, ink)
                d.text(self.at(x, y + 18), name, font=self.small, fill=ck.DIM, anchor="mm")

        # croix : quatre bras separes, puis le centre
        cx, cy = PAD
        for name, (wx, wy) in sorted(CROSS.items(), key=lambda c: c[0] in (hover, selected)):
            fill, edge, w, ink = look(name, pressed(name))
            x0, x1 = sorted((cx + wx * HALF - abs(wy) * HALF, cx + wx * ARM + abs(wy) * HALF))
            y0, y1 = sorted((cy + wy * HALF - abs(wx) * HALF, cy + wy * ARM + abs(wx) * HALF))
            d.rounded_rectangle(self.box(x0, y0, x1, y1), 4 * S, fill=fill, outline=edge, width=w)
            arrow(cx + wx * (ARM - 11), cy + wy * (ARM - 11), (wx, wy), 5, ink)

        for side, (x, y) in STICKS.items():
            d.ellipse(self.disc(x, y, WELL), fill="#1a1d20", outline="#5a6068", width=S)
            vx, vy = axes.get(side + "X", 0.0), axes.get(side + "Y", 0.0)
            for way, (wx, wy) in WAYS.items():
                target = side + way
                amount = max(0.0, (vx if way[0] == "X" else vy) * (1 if way[1] == "+" else -1))
                color = "#a4abb2" if target in used else "#4b5157"
                color = mix(color, ck.GREEN, min(1.0, amount * 1.6))
                if target in (hover, selected):
                    a = {"X+": 0, "Y-": 90, "X-": 180, "Y+": 270}[way]
                    d.pieslice(self.disc(x, y, WELL), a - 45, a + 45,
                               fill=mix("#1a1d20", ck.AMBER if target == selected else ck.WHITE,
                                        0.3))
                    color = ck.AMBER if target == selected else ck.WHITE
                arrow(x + wx * (WELL - 8), y + wy * (WELL - 8), (wx, wy), 5, color)
            name = side + "3"
            fill, edge, w, ink = look(name, pressed(name))
            kx, ky = x + vx * REACH, y - vy * REACH
            moving = math.hypot(vx, vy) > 0.05 and name not in (hover, selected)
            d.ellipse(self.disc(kx, ky, KNOB), fill=fill if pressed(name) else "#454b52",
                      outline=ck.GREEN if moving else edge, width=2 * S if moving else w)
            d.text(self.at(kx, ky), name, font=self.small, fill=ink, anchor="mm")
        return img.reduce(S)
