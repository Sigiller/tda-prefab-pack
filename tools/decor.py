"""Scene decor for the Tomb of Phylax (3x3 layout): loose FA tiles placed on the scene,
not baked into the prefabs, so the GM can move or delete them.

    python tools/decor.py            # review/tomb-of-phylax-decor.png + review/tomb-of-phylax-decor.json
    python tools/decor.py --json     # print the tile list for the Foundry placement macro

This is the first draft. The signed-off decor (hand-moved candles, extra candle lights)
is the snapshot tools/scenes/tomb-of-phylax.json; build scenes from that, not from here.

Coordinates are map pixels (origin at the map's top-left, 140 px per square), the
same frame as layout.py. Each entry becomes a Tile with texture `tiles/<path>`,
its centre at (x, y), size = FA size * 140/200 * scale.
"""
from __future__ import annotations

import json
import random
import sys

from PIL import Image

import layout
from lib import FA_DIR, GRID, MODULE_DIR

SCALE = GRID / 200.0
rng = random.Random(7)

COBWEB = "Natural_Decor/Webs/Cobwebs/Cobweb_Black_A9_2x2.png"
COBWEB_S = "Natural_Decor/Webs/Cobwebs/Cobweb_Black_A3_1x1.png"
SPILL = "Decor/Pottery/Urn_Marble_White_Side_Spill_A_1x1.png"
BROKEN = "Decor/Pottery/Urn_Marble_White_Side_Broken_A_1x1.png"
CANDLES = "Lightsources/Candles/Arranged_Candles/Candles_Black_Arranged_A{}_1x1.png"
SKULL = "Gore/Bones/Arranged_Bones/Bones_White_Arranged_A3_2x2.png"
RUBBLE = "Rubble/Rubble_Pieces/Stone/Rubble_Stone_Slate_A1{}_1x1.png"
FLOWER = "Flora/Flowers/Flower_White_A{}_1x1.png"
FLOWER_DARK = "Flora/Flowers/Flower_Black_A{}_1x1.png"
LEAF = "Natural_Decor/Leaves/Fallen_Leaf_{}_C{}_1x1.png"

entries: list[dict] = []


def add(path: str, x: float, y: float, scale: float = 1.0, rotation: float = 0) -> None:
    entries.append({"path": path, "x": round(x), "y": round(y), "scale": scale, "rotation": rotation})


def corner(cx: int, cy: int, half_w: int, half_h: int, which: str) -> tuple[int, int, int]:
    """Point just inside a room corner, and the rotation that turns a top-left cobweb into it."""
    sx = -1 if "W" in which else 1
    sy = -1 if "N" in which else 1
    rot = {"NW": 0, "NE": 90, "SE": 180, "SW": 270}[which]
    return cx + sx * (half_w - 62), cy + sy * (half_h - 62), rot


# side rooms: 5x5 interiors (half 350); middle rooms: 7x5 (half 490 x 350)
Lx, Rx, Mx = 490, 2730, 1610
Y1, Y2, Y3 = 1470, 2450, 3430

# corner columbaria: cobweb in the outer corner, a spilled urn under a niche wall, candle stubs at the pedestal
for cx, cy, outer, spill in ((Lx, Y1, "NW", (-210, -280)), (Rx, Y1, "NE", (210, -280)),
                              (Lx, Y3, "SW", (-210, 280)), (Rx, Y3, "SE", (210, 280))):
    x, y, r = corner(cx, cy, 350, 350, outer)
    add(COBWEB, x, y, 0.8, r)
    add(SPILL, cx + spill[0], cy + spill[1], 1.0, rng.choice([0, 30, 300]))
    add(CANDLES.format(rng.randint(1, 4)), cx + (95 if "W" in outer else -95), cy + (95 if "N" in outer else -95), 0.8)

# crypts: a skull pile by the far sarcophagi, rubble and cobwebs on the passage side
for cx, side in ((Lx, "W"), (Rx, "E")):
    s = -1 if side == "W" else 1
    add(SKULL, cx + s * 40, Y2 + 230, 0.55, rng.choice([0, 90]))
    for k, (dx, dy) in enumerate(((-s * 60, -150), (-s * 90, 160))):
        add(RUBBLE.format(k + 1), cx + dx, Y2 + dy, 0.9, rng.randint(0, 359))
    for which in (("NE", "SE") if side == "W" else ("NW", "SW")):
        x, y, r = corner(cx, Y2, 350, 350, which)
        add(COBWEB_S, x, y, 1.0, r)

# columbarium hall: white flowers left at the busts, a broken urn under a niche
for bx in (Mx - 380, Mx + 380):
    for by in (Y1 - 140, Y1 + 180):
        add(FLOWER.format(rng.randint(1, 6)), bx + (60 if bx < Mx else -60), by, 0.7)
add(BROKEN, Mx - 300, Y1 + 270, 1.0, 20)

# chapel: candles on the altar's ends, dark flowers laid in front of it
for dx in (-105, 105):
    add(CANDLES.format(2 if dx < 0 else 3), Mx + dx, Y2 + 115, 0.6)
for dx in (-70, 0, 70):
    add(FLOWER_DARK.format(rng.randint(1, 6)), Mx + dx, Y2 + 290, 0.6, rng.randint(0, 359))

# entrance: leaves blown in through the open front
for _ in range(9):
    add(LEAF.format(rng.choice(["Brown1", "Brown2", "Yellow"]), rng.randint(1, 43)),
        Mx + rng.randint(-430, 430), Y3 + rng.randint(120, 330), 0.9, rng.randint(0, 359))

# tomb: candles beside the dais, a few flowers on the plaque, cobwebs in the south corners
for dx in (-320, 320):
    add(CANDLES.format(1 if dx < 0 else 4), Mx + dx, 490 + 40, 0.9)
for dx in (-40, 40):
    add(FLOWER.format(rng.randint(1, 6)), Mx + dx, 490 + 165, 0.6, rng.randint(0, 359))
for which in ("SW", "SE"):
    x, y, r = corner(Mx, 490, 490, 350, which)
    add(COBWEB_S, x, y, 1.0, r)

# porch: leaves on the portico and the steps
for _ in range(10):
    add(LEAF.format(rng.choice(["Brown1", "Yellow", "Red", "Multicolour"]), rng.randint(1, 43)),
        Mx + rng.randint(-470, 470), 3920 + rng.randint(20, 520), 0.9, rng.randint(0, 359))


def tiles() -> list[dict]:
    out = []
    for e in entries:
        with Image.open(FA_DIR / e["path"]) as im:
            w, h = round(im.width * SCALE * e["scale"]), round(im.height * SCALE * e["scale"])
        out.append({"src": f"tiles/{e['path']}", "x": e["x"], "y": e["y"], "width": w, "height": h,
                    "rotation": e["rotation"]})
    return out


def preview(path) -> None:
    base = Image.new("RGB", (layout.MAP_W, layout.MAP_H), (23, 22, 29))
    for pid, cx, cy, deg in layout.PLACEMENTS:
        tile = Image.open(MODULE_DIR / layout.PREFABS[pid]["tile"]["texture"].split("/", 2)[2]).convert("RGBA")
        t = tile.rotate(-deg, expand=True)
        base.paste(t, (cx - t.width // 2, cy - t.height // 2), t)
    out = base.convert("RGBA")
    for t in tiles():
        im = Image.open(FA_DIR / t["src"][len("tiles/"):]).convert("RGBA").resize((t["width"], t["height"]), Image.LANCZOS)
        im = im.rotate(-t["rotation"], resample=Image.BICUBIC, expand=True)
        out.alpha_composite(im, (t["x"] - im.width // 2, t["y"] - im.height // 2))
    out = out.convert("RGB")
    out.thumbnail((1800, 2600))
    out.save(path)


if __name__ == "__main__":
    data = tiles()
    if "--json" in sys.argv:
        print(json.dumps(data))
        sys.exit(0)
    missing = [e["path"] for e in entries if not (FA_DIR / e["path"]).exists()]
    for m in missing:
        print("MISSING", m)
    review = MODULE_DIR / "review"
    review.mkdir(exist_ok=True)
    (review / "tomb-of-phylax-decor.json").write_text(json.dumps(data, indent=1))
    preview(review / "tomb-of-phylax-decor.png")
    print(f"{len(data)} decor tiles, {len(missing)} missing; preview: {review / 'tomb-of-phylax-decor.png'}")
