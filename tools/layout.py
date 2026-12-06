"""Tomb of Phylax layout: placements, a stub-alignment check and a preview.

    python tools/layout.py [--layout=3x3|3x5]          # check + review/tomb-of-phylax-preview.png
    python tools/layout.py [--layout=...] --json       # print placements for the assembly macro

Placements are tile centres in map pixels (origin at the map's top-left), with
the same clockwise rotation Archive Engine applies around the drop point.
"""
from __future__ import annotations

import json
import math
import sys
from collections import Counter

from PIL import Image, ImageDraw

from lib import GRID, MODULE_DIR

PACK = json.loads((MODULE_DIR / "packs" / "mausoleum.json").read_text())
PREFABS = {p["id"]: p for p in PACK["prefabs"]}

X = {"L": 490, "M": 1610, "R": 2730}
def Y(row: int) -> int:
    return 490 + 980 * (row - 1)

LAYOUTS = {
    # 3x3 rooms with the tomb as a dead end north of the middle column; chapel in the centre,
    # joined to the entrance hall by a 3-square passage (the wide variants)
    "3x3": ([
        ("tomb-end", X["M"], Y(1), 0),
        ("columbarium-l", X["L"], Y(2), 0), ("columbarium-hall", X["M"], Y(2), 0), ("columbarium-l", X["R"], Y(2), 90),
        ("crypt-t", X["L"], Y(3), 0), ("chapel-wide", X["M"], Y(3), 0), ("crypt-t", X["R"], Y(3), 180),
        ("columbarium-l", X["L"], Y(4), 270), ("entrance-wide", X["M"], Y(4), 0), ("columbarium-l", X["R"], Y(4), 180),
        ("porch", X["M"], 3920 + 280, 0),
    ], 3220, 3920 + 560),
    # first version: 3x5 rooms, tomb in the north row
    "3x5": ([
        ("columbarium-l", X["L"], Y(1), 0), ("tomb", X["M"], Y(1), 0), ("columbarium-l", X["R"], Y(1), 90),
        ("crypt-t", X["L"], Y(2), 0), ("columbarium-hall", X["M"], Y(2), 0), ("crypt-t", X["R"], Y(2), 180),
        ("columbarium-t", X["L"], Y(3), 0), ("chapel", X["M"], Y(3), 0), ("columbarium-t", X["R"], Y(3), 180),
        ("crypt-t", X["L"], Y(4), 0), ("columbarium-hall", X["M"], Y(4), 180), ("crypt-t", X["R"], Y(4), 180),
        ("columbarium-l", X["L"], Y(5), 270), ("entrance", X["M"], Y(5), 0), ("columbarium-l", X["R"], Y(5), 180),
        ("porch", X["M"], 4900 + 280, 0),
    ], 3220, 4900 + 560),
}
LAYOUT = next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--layout=")), "3x3")
PLACEMENTS, MAP_W, MAP_H = LAYOUTS[LAYOUT]


def rot(x: float, y: float, cx: float, cy: float, deg: int) -> tuple[int, int]:
    r = math.radians(deg)
    c, s = round(math.cos(r)), round(math.sin(r))
    dx, dy = x - cx, y - cy
    return round(cx + dx * c - dy * s), round(cy + dx * s + dy * c)


def placed_walls():
    out = []
    for pid, cx, cy, deg in PLACEMENTS:
        p = PREFABS[pid]
        W, H = p["tile"]["width"], p["tile"]["height"]
        ox, oy = cx - W / 2, cy - H / 2
        for w in p["walls"]:
            x0, y0, x1, y1 = w["c"]
            a = rot(ox + x0, oy + y0, cx, cy, deg)
            b = rot(ox + x1, oy + y1, cx, cy, deg)
            out.append((pid, a, b, w))
    return out


def tile_boxes():
    boxes = []
    for pid, cx, cy, deg in PLACEMENTS:
        p = PREFABS[pid]
        W, H = p["tile"]["width"], p["tile"]["height"]
        if deg % 180:
            W, H = H, W
        boxes.append((pid, cx - W // 2, cy - H // 2, cx + W // 2, cy + H // 2))
    return boxes


def check() -> list[str]:
    errors = []
    boxes = tile_boxes()
    for i, a in enumerate(boxes):
        if (a[1] - 0) % GRID or (a[2] - 0) % GRID:
            errors.append(f"{a[0]} at {a[1:3]} is off the grid")
        for b in boxes[i + 1:]:
            if a[1] < b[3] and b[1] < a[3] and a[2] < b[4] and b[2] < a[4]:
                errors.append(f"tiles overlap: {a[0]} {a[1:]} and {b[0]} {b[1:]}")
    edges_x = {v for b in boxes for v in (b[1], b[3])}
    edges_y = {v for b in boxes for v in (b[2], b[4])}
    ends = Counter()
    for pid, a, b, w in placed_walls():
        for p in (a, b):
            on_edge = any(p[0] == v for v in edges_x) or any(p[1] == v for v in edges_y)
            inside_some = sum(1 for bx in boxes if bx[1] <= p[0] <= bx[3] and bx[2] <= p[1] <= bx[4])
            if on_edge and inside_some >= 2:
                ends[p] += 1
    lonely = [p for p, n in ends.items() if n == 1]
    if lonely:
        errors.append(f"{len(lonely)} passage stub end(s) without a matching neighbour: {sorted(lonely)[:8]}")
    return errors


def preview(path) -> None:
    img = Image.new("RGB", (MAP_W, MAP_H), (23, 22, 29))
    for pid, cx, cy, deg in PLACEMENTS:
        tile = Image.open(MODULE_DIR / PREFABS[pid]["tile"]["texture"].split("/", 2)[2]).convert("RGBA")
        t = tile.rotate(-deg, expand=True)
        img.paste(t, (cx - t.width // 2, cy - t.height // 2), t)
    over = img.copy()
    d = ImageDraw.Draw(over)
    for pid, a, b, w in placed_walls():
        col = (255, 200, 0) if w.get("door") else ((80, 200, 255) if w.get("sight", 20) == 0 else (255, 40, 40))
        d.line([a, b], fill=col, width=6)
    side = Image.new("RGB", (MAP_W * 2 + 60, MAP_H), (40, 40, 46))
    side.paste(img, (0, 0))
    side.paste(over, (MAP_W + 60, 0))
    side.thumbnail((2400, 2400))
    path.parent.mkdir(parents=True, exist_ok=True)
    side.save(path)


if __name__ == "__main__":
    if "--json" in sys.argv:
        print(json.dumps([{"id": p, "x": x, "y": y, "rotation": r} for p, x, y, r in PLACEMENTS]))
        sys.exit(0)
    errs = check()
    for e in errs:
        print("ERROR", e)
    out = MODULE_DIR / "review" / "tomb-of-phylax-preview.png"
    preview(out)
    print(f"{len(PLACEMENTS)} tiles, map {MAP_W}x{MAP_H} px ({MAP_W // GRID}x{MAP_H // GRID} squares), "
          f"{len(errs)} error(s); preview: {out}")
    sys.exit(1 if errs else 0)
