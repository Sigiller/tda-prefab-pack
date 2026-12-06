"""Compositing primitives for TDA-style prefab rooms at 140 px per square.

Coordinates are canvas pixels with the origin at the tile's top-left. Walls are
described by their centre lines; the drawn TDA wall strip is centred on them, so
Foundry walls generated from the same segments sit exactly on the drawn walls.
"""
from __future__ import annotations

import math
import os
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

GRID = 140
VOID = (23, 22, 29)
WALL_HALF = 30          # half thickness of the TDA wall strip (60 px)
CAP_BIG = 120           # TDA square pillar cap at room corners
CAP_SMALL = 64          # small cap for pilasters and passage jambs

MODULE_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = MODULE_DIR.parents[1]
TDA_DIR = Path(os.environ.get("TDA_DIR", DATA_DIR / "modules/tda-modular-dungeon-3-4/maps"))
FA_DIR = Path(os.environ.get("FA_DIR", DATA_DIR / "tiles"))

_cache: dict[str, Image.Image] = {}


def load(path: Path | str) -> Image.Image:
    key = str(path)
    if key not in _cache:
        _cache[key] = Image.open(path).convert("RGBA")
    return _cache[key]


def tda(name: str) -> Image.Image:
    return load(TDA_DIR / name)


def fa(rel: str) -> Image.Image:
    return load(FA_DIR / rel)


def wall_strip_texture() -> Image.Image:
    """Horizontal TDA wall strip, 560 px long, 70 px tall, band in rows 5..64 (centre 34.5).

    The original strip has a 5 px outline on top and 3 px at the bottom. A prefab
    rotated by 180 degrees flips that, so the stub walls of two neighbouring
    prefabs would not line up. Mirror the top 12 rows (margin, outline, highlight)
    onto the bottom to make the strip symmetric about its centre line.
    """
    arr = np.asarray(tda("TDA_WallAsset.webp").crop((0, 105, 560, 175))).copy()
    n = arr.shape[0]
    for k in range(12):
        arr[n - 1 - k] = arr[k]
    return Image.fromarray(arr)


def big_cap() -> Image.Image:
    """Square pillar cap from the TDA room corner tile (centred on a grid corner)."""
    c = tda("Rooms/TDA_ModularDungeon_Corner01_GL.webp")
    return c.crop((80, 80, 201, 201))


def round_cap() -> Image.Image:
    """Round pillar cap from the TDA corner tile with semicircular wall bays."""
    c = tda("Rooms/TDA_ModularDungeon_Corner03_GL.webp").crop((360, 80, 481, 201))
    n = c.width
    yy, xx = np.mgrid[0:n, 0:n]
    r = np.hypot(xx - (n - 1) / 2, yy - (n - 1) / 2)
    alpha = np.clip((n / 2 + 0.5 - r) * 255, 0, 255).astype(np.uint8)
    c.putalpha(Image.fromarray(alpha))
    return c


def floor_texture() -> Image.Image:
    return tda("Rooms/TDA_ModularDungeon_Interior01_GL.webp").convert("RGB")


@dataclass
class Seg:
    x0: int
    y0: int
    x1: int
    y1: int
    door: int = 0      # 0 none, 1 door, 2 secret
    ds: int = 0        # 0 closed, 1 open, 2 locked
    drawn: bool = True  # draw the TDA strip for it (doors and railings are drawn separately)
    sight: int = 20
    light: int = 20
    sound: int = 20
    move: int = 20

    @property
    def horizontal(self) -> bool:
        return self.y0 == self.y1

    def norm(self) -> "Seg":
        if (self.x1, self.y1) < (self.x0, self.y0):
            return Seg(self.x1, self.y1, self.x0, self.y0, self.door, self.ds, self.drawn,
                       self.sight, self.light, self.sound, self.move)
        return self


@dataclass
class Light:
    x: int
    y: int
    config: dict


@dataclass
class Canvas:
    wsq: int
    hsq: int
    floor_offset: tuple[int, int] = (0, 0)   # in squares, into Interior01
    walls: list[Seg] = field(default_factory=list)
    lights: list[Light] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.W, self.H = self.wsq * GRID, self.hsq * GRID
        self.floor_mask = Image.new("L", (self.W, self.H), 0)
        self.dark_mask = Image.new("L", (self.W, self.H), 0)   # recess floors (darker)
        self.props: list[tuple[Image.Image, float, float, int]] = []  # img, cx, cy, layer
        self.caps: list[tuple[int, int, int, str]] = []
        self.overlays: list[dict] = []
        self.grounds: list[tuple[tuple[int, int, int, int], str, float]] = []

    def ground(self, x0: int, y0: int, x1: int, y1: int, rel: str, brightness: float = 0.8) -> None:
        """Fill a rectangle of the void with a tiled FA ground texture (grass, dirt) before the floor."""
        self.grounds.append(((x0, y0, x1, y1), rel, brightness))

    # ---- geometry -------------------------------------------------------
    def floor(self, x0: int, y0: int, x1: int, y1: int, dark: bool = False) -> None:
        box = (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
        Image.Image.paste(self.floor_mask, 255, box)
        if dark:
            Image.Image.paste(self.dark_mask, 255, box)

    def wall(self, x0: int, y0: int, x1: int, y1: int, **kw) -> None:
        assert x0 == x1 or y0 == y1, "walls are axis-aligned"
        if (x0, y0) != (x1, y1):
            self.walls.append(Seg(x0, y0, x1, y1, **kw).norm())

    def rail(self, x0: int, y0: int, x1: int, y1: int, thickness: int = 34) -> None:
        """A low balustrade: a half-thickness TDA wall strip drawn as a prop, and a Foundry
        wall that blocks movement only (sight, light and sound pass over it)."""
        strip = wall_strip_texture()
        scale = thickness / 60.0
        s = strip.resize((round(strip.width * scale), round(strip.height * scale)), Image.LANCZOS)
        length = abs(x1 - x0) + abs(y1 - y0)
        piece = _tile_along(s, 0, length, axis=0)
        if x0 == x1:
            piece = piece.rotate(90, expand=True)
        self.props.append((piece, (x0 + x1) / 2, (y0 + y1) / 2, -1))   # under caps, over steps
        self.wall(x0, y0, x1, y1, drawn=False, sight=0, light=0, sound=0, move=20)

    def cap(self, x: int, y: int, size: int = CAP_BIG, shape: str = "square") -> None:
        self.caps.append((x, y, size, shape))

    def prop(self, img: Image.Image, cx: float, cy: float, size_px: float | tuple[float, float],
             rotation: float = 0, layer: int = 0, flip: str = "") -> None:
        """flip: "" | "h" (mirror left-right) | "v" (mirror top-bottom), applied before rotation."""
        if isinstance(size_px, tuple):
            w, h = size_px
        else:
            scale = size_px / max(img.width, img.height)
            w, h = img.width * scale, img.height * scale
        im = img.resize((max(1, round(w)), max(1, round(h))), Image.LANCZOS)
        if "h" in flip:
            im = im.transpose(Image.FLIP_LEFT_RIGHT)
        if "v" in flip:
            im = im.transpose(Image.FLIP_TOP_BOTTOM)
        if rotation:
            im = im.rotate(-rotation, resample=Image.BICUBIC, expand=True)
        self.props.append((im, cx, cy, layer))

    def fa_prop(self, rel: str, cx: float, cy: float, squares: float = 1.0,
                rotation: float = 0, layer: int = 0, flip: str = "") -> None:
        """Place an FA asset whose filename ends with _WxH; scale 200 px/sq -> 140 px/sq * squares."""
        img = fa(rel)
        scale = (GRID / 200.0) * squares
        self.prop(img, cx, cy, (img.width * scale, img.height * scale), rotation, layer, flip)

    def tda_prop(self, name: str, cx: float, cy: float, rotation: float = 0,
                 layer: int = 0, flip: str = "") -> None:
        """Place a TDA asset at its native 140 px per square."""
        img = tda(name)
        self.prop(img, cx, cy, (img.width, img.height), rotation, layer, flip)

    def light(self, x: int, y: int, **config) -> None:
        self.lights.append(Light(x, y, config))

    def overlay(self, name: str, img: Image.Image, cx: float, cy: float, w: int, h: int,
                hidden: bool = True) -> None:
        """A secondary tile shipped with the prefab (e.g. a lit brazier over the baked unlit one).

        build.py writes the image to assets/overlays/<name>.webp at w x h.
        """
        self.overlays.append({"name": name, "img": img.resize((w, h), Image.LANCZOS),
                              "x": round(cx - w / 2), "y": round(cy - h / 2), "w": w, "h": h, "hidden": hidden})

    def fa_overlay(self, name: str, rel: str, cx: float, cy: float, squares: float = 1.0,
                   hidden: bool = True) -> None:
        img = fa(rel)
        scale = (GRID / 200.0) * squares
        self.overlay(name, img, cx, cy, round(img.width * scale), round(img.height * scale), hidden)

    # ---- rendering ------------------------------------------------------
    def render(self) -> Image.Image:
        W, H = self.W, self.H
        base = Image.new("RGB", (W, H), VOID)
        ft = floor_texture()
        ox, oy = self.floor_offset[0] * GRID, self.floor_offset[1] * GRID
        # floor: tile Interior01 starting at the offset (it repeats seamlessly enough)
        fx = np.asarray(ft)
        big = np.tile(fx, (math.ceil((H + oy) / fx.shape[0]) + 1, math.ceil((W + ox) / fx.shape[1]) + 1, 1))
        floor_rgb = Image.fromarray(big[oy:oy + H, ox:ox + W])

        # walls: mitred 90-degree corners, columns over T-junctions and tile-edge seams
        drawn = [s for s in self.walls if s.drawn]
        wall_layer, auto_caps = self._draw_walls(drawn)
        wall_alpha = wall_layer.split()[3]

        shadow = wall_alpha.filter(ImageFilter.GaussianBlur(26))
        sh = np.asarray(shadow).astype(np.float32) / 255.0
        f = np.asarray(floor_rgb).astype(np.float32)
        f *= (1.0 - 0.55 * np.clip(sh * 1.6, 0, 1))[..., None]
        dark = np.asarray(self.dark_mask).astype(np.float32) / 255.0
        f *= (1.0 - 0.35 * dark)[..., None]
        floor_rgb = Image.fromarray(np.clip(f, 0, 255).astype(np.uint8))
        for (gx0, gy0, gx1, gy1), rel, k in self.grounds:   # outdoor ground under everything
            tex = fa(rel).convert("RGB")
            tex = tex.resize((round(tex.width * GRID / 200), round(tex.height * GRID / 200)), Image.LANCZOS)
            arr = np.asarray(tex).astype(np.float32) * k
            reps = (math.ceil(H / arr.shape[0]) + 1, math.ceil(W / arr.shape[1]) + 1, 1)
            g = Image.fromarray(np.clip(np.tile(arr, reps)[:H, :W], 0, 255).astype(np.uint8))
            base.paste(g.crop((gx0, gy0, gx1, gy1)), (gx0, gy0))
        base.paste(floor_rgb, (0, 0), self.floor_mask)

        out = base.convert("RGBA")
        for im, cx, cy, layer in sorted([p for p in self.props if p[3] < 0], key=lambda p: p[3]):
            out.alpha_composite(im, (round(cx - im.width / 2), round(cy - im.height / 2)))
        out.alpha_composite(wall_layer)
        caps = {"square": big_cap(), "round": round_cap()}
        explicit = {(x, y) for x, y, _, _ in self.caps}
        all_caps = [c for c in auto_caps if (c[0], c[1]) not in explicit] + self.caps
        for x, y, size, shape in all_caps:
            src = caps[shape]
            c = src if size == src.width else src.resize((size, size), Image.LANCZOS)
            _paste_clipped(out, c, x - c.width // 2, y - c.height // 2)
        for im, cx, cy, layer in sorted([p for p in self.props if p[3] >= 0], key=lambda p: p[3]):
            out.alpha_composite(im, (round(cx - im.width / 2), round(cy - im.height / 2)))
        return out.convert("RGB")

    def _draw_walls(self, segs: list[Seg]) -> tuple[Image.Image, list[tuple[int, int, int, str]]]:
        """Render wall bands with mitred L-corners.

        Returns the wall layer and caps to add: a column over every T-junction
        (a wall ending on another wall's side) and a half-column at every point
        where a wall meets the tile edge, so neighbouring prefabs complete it.
        """
        W, H, h = self.W, self.H, WALL_HALF
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        strip = wall_strip_texture()
        vstrip = strip.rotate(90, expand=True)
        ends: dict[tuple[int, int], list[tuple[int, tuple[int, int]]]] = {}
        for i, s in enumerate(segs):
            a, b = (s.x0, s.y0), (s.x1, s.y1)
            ends.setdefault(a, []).append((i, _dir(a, b)))
            ends.setdefault(b, []).append((i, _dir(b, a)))
        caps: list[tuple[int, int, int, str]] = []
        seams: set[tuple[tuple[float, float], tuple[float, float]]] = set()
        for i, s in enumerate(segs):
            a, b = (s.x0, s.y0), (s.x1, s.y1)
            u = _dir(a, b)
            n = (-u[1], u[0])
            ext_a, ext_b = 0.0, 0.0
            clips: list[tuple[tuple[float, float], tuple[float, float]]] = []
            for p, d, sign in ((a, u, -1), (b, (-u[0], -u[1]), +1)):
                others = [e for j, e in ends.get(p, []) if j != i]
                perp = [e for e in others if e[0] * d[0] + e[1] * d[1] == 0]
                ext = 0.0
                if len(perp) == 1 and len(others) == 1:
                    e = perp[0]
                    ext = h
                    m = (d[0] - e[0], d[1] - e[1])
                    clips.append((p, m))
                    outer = (p[0] - h * (d[0] + e[0]), p[1] - h * (d[1] + e[1]))
                    inner = (p[0] + h * (d[0] + e[0]), p[1] + h * (d[1] + e[1]))
                    seams.add(tuple(sorted((outer, inner))))
                elif others:
                    ext = 0.0   # collinear continuation or a 3-way node: butt ends meet flush
                elif _on_side_of(p, segs, i):
                    ext = h     # T-junction: tuck the end under the other wall, cover with a column
                    caps.append((p[0], p[1], 72, "round"))
                elif p[0] in (0, W) or p[1] in (0, H):
                    caps.append((p[0], p[1], 80, "round"))   # half-column; the neighbour draws the rest
                if sign < 0:
                    ext_a = ext
                else:
                    ext_b = ext
            A = (a[0] - u[0] * ext_a, a[1] - u[1] * ext_a)
            B = (b[0] + u[0] * ext_b, b[1] + u[1] * ext_b)
            poly = [(A[0] + n[0] * h, A[1] + n[1] * h), (B[0] + n[0] * h, B[1] + n[1] * h),
                    (B[0] - n[0] * h, B[1] - n[1] * h), (A[0] - n[0] * h, A[1] - n[1] * h)]
            for p, m in clips:
                poly = _clip_halfplane(poly, p, m)
            if len(poly) < 3:
                continue
            self._fill_band(layer, poly, s, strip, vstrip)
        d = ImageDraw.Draw(layer)
        for p0, p1 in seams:
            d.line([p0, p1], fill=(28, 27, 33, 235), width=2)
        # a T-junction column right next to a tile-edge half-column reads as a double pillar:
        # drop the T column, the half-column already covers most of that joint
        seam_caps = [c for c in caps if c[2] == 80]
        caps = [c for c in caps if not (c[2] == 72 and any(math.hypot(c[0] - s[0], c[1] - s[1]) < 60 for s in seam_caps))]
        return layer, caps

    def _fill_band(self, layer: Image.Image, poly, s: Seg, strip: Image.Image, vstrip: Image.Image) -> None:
        xs, ys = [p[0] for p in poly], [p[1] for p in poly]
        bx0, by0 = max(0, math.floor(min(xs)) - 1), max(0, math.floor(min(ys)) - 1)
        bx1, by1 = min(self.W, math.ceil(max(xs)) + 1), min(self.H, math.ceil(max(ys)) + 1)
        bw, bh = bx1 - bx0, by1 - by0
        if bw <= 0 or bh <= 0:
            return
        k = 4
        m = Image.new("L", (bw * k, bh * k), 0)
        ImageDraw.Draw(m).polygon([((x - bx0) * k, (y - by0) * k) for x, y in poly], fill=255)
        mask = m.resize((bw, bh), Image.BOX)
        if s.horizontal:
            tex = _tile_along(strip, bx0 % strip.width, bw, axis=0)
            piece = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
            piece.paste(tex, (0, s.y0 - strip.height // 2 - by0))
        else:
            tex = _tile_along(vstrip, by0 % vstrip.height, bh, axis=1)
            piece = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
            piece.paste(tex, (s.x0 - vstrip.width // 2 - bx0, 0))
        alpha = np.asarray(piece.split()[3]).astype(np.uint16) * np.asarray(mask).astype(np.uint16) // 255
        piece.putalpha(Image.fromarray(alpha.astype(np.uint8)))
        layer.alpha_composite(piece, (bx0, by0))


def _dir(a: tuple[int, int], b: tuple[int, int]) -> tuple[int, int]:
    return (int(np.sign(b[0] - a[0])), int(np.sign(b[1] - a[1])))


def _on_side_of(p: tuple[int, int], segs: list[Seg], skip: int) -> bool:
    for j, s in enumerate(segs):
        if j == skip:
            continue
        if s.horizontal and p[1] == s.y0 and s.x0 < p[0] < s.x1:
            return True
        if not s.horizontal and p[0] == s.x0 and s.y0 < p[1] < s.y1:
            return True
    return False


def _clip_halfplane(poly, p, m):
    """Keep the part of a convex polygon where (q - p) . m >= 0."""
    def side(q):
        return (q[0] - p[0]) * m[0] + (q[1] - p[1]) * m[1]
    out = []
    for i in range(len(poly)):
        q, r = poly[i], poly[(i + 1) % len(poly)]
        sq, sr = side(q), side(r)
        if sq >= 0:
            out.append(q)
        if (sq >= 0) != (sr >= 0):
            t = sq / (sq - sr)
            out.append((q[0] + t * (r[0] - q[0]), q[1] + t * (r[1] - q[1])))
    return out


def _paste_clipped(out: Image.Image, img: Image.Image, x: int, y: int) -> None:
    """alpha_composite that tolerates images hanging over the canvas edge."""
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(out.width, x + img.width), min(out.height, y + img.height)
    if x1 <= x0 or y1 <= y0:
        return
    out.alpha_composite(img.crop((x0 - x, y0 - y, x1 - x, y1 - y)), (x0, y0))


def _tile_along(tex: Image.Image, start: int, length: int, axis: int) -> Image.Image:
    arr = np.asarray(tex)
    n = arr.shape[1] if axis == 0 else arr.shape[0]
    reps = math.ceil((start + length) / n) + 1
    big = np.concatenate([arr] * reps, axis=1 if axis == 0 else 0)
    cut = big[:, start:start + length] if axis == 0 else big[start:start + length, :]
    return Image.fromarray(cut)
