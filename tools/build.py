"""Render prefabs and write the pack.

    python tools/build.py [prefab-id ...]     # default: all prefabs in prefabs.ORDER

Writes, per prefab:
  assets/rooms/<id>.webp                  tile art (140 px per square)
  packs/_thumbs/mausoleum/<id>.webp       320 px wide thumbnail
  review/<id>.png                         sign-off sheet (gitignored)
and merges the prefab entries into packs/mausoleum.json.
"""
from __future__ import annotations

import json
import sys

from PIL import Image, ImageDraw

import prefabs as P
from lib import GRID, MODULE_DIR

MODULE_ID = "tda-prefab-pack"
PACK_ID = "mausoleum"
PACK_FILE = MODULE_DIR / "packs" / f"{PACK_ID}.json"
PACK_HEADER = {
    "id": PACK_ID,
    "name": "Mausoleum (TDA + FA)",
    "gridSizePx": GRID,
    "family": "mausoleum",
}


def rel(path) -> str:
    return f"modules/{MODULE_ID}/{path.relative_to(MODULE_DIR).as_posix()}"


def wall_json(s) -> dict:
    w = {"c": [s.x0, s.y0, s.x1, s.y1], "light": s.light, "sight": s.sight, "sound": s.sound, "move": s.move}
    if s.door:
        w["door"] = s.door
        w["ds"] = s.ds
    return w


def entry(pf: P.Prefab, img_path, thumb_path) -> dict:
    cv = pf.canvas
    e = {
        "id": pf.id,
        "baseId": pf.id,
        "name": pf.name,
        "categoryPath": [pf.category],
        "tile": {"texture": rel(img_path), "thumbnail": rel(thumb_path), "width": cv.W, "height": cv.H},
        "walls": [wall_json(s) for s in cv.walls],
        "lights": [{"x": l.x, "y": l.y, "config": l.config} for l in cv.lights],
    }
    secondary = list(pf.secondary)
    for ov in cv.overlays:
        path = MODULE_DIR / "assets" / "overlays" / f"{ov['name']}.webp"
        path.parent.mkdir(parents=True, exist_ok=True)
        ov["img"].save(path, "WEBP", quality=90, method=6)
        secondary.append({"texture": rel(path), "x": ov["x"], "y": ov["y"], "width": ov["w"],
                          "height": ov["h"], "hidden": ov["hidden"]})
    if secondary:
        e["secondaryTiles"] = secondary
    if pf.sockets:
        e["generation"] = {"sockets": {P.SOCKET_NAME[s]: ("arch1" if s in pf.openings else "empty") for s in P.SIDES}}
    return e


def review_sheet(pf: P.Prefab, img: Image.Image, path) -> None:
    cv = pf.canvas
    over = img.convert("RGBA")
    d = ImageDraw.Draw(over, "RGBA")
    for x in range(0, cv.W + 1, GRID):
        d.line([(x, 0), (x, cv.H)], fill=(255, 255, 255, 60), width=1)
    for y in range(0, cv.H + 1, GRID):
        d.line([(0, y), (cv.W, y)], fill=(255, 255, 255, 60), width=1)
    for s in cv.walls:
        col = (255, 200, 0, 255) if s.door else (255, 40, 40, 255)
        d.line([(s.x0, s.y0), (s.x1, s.y1)], fill=col, width=5)
        for x, y in ((s.x0, s.y0), (s.x1, s.y1)):
            d.ellipse([x - 6, y - 6, x + 6, y + 6], outline=(255, 255, 255, 255), width=2)
    for l in cv.lights:
        d.ellipse([l.x - 12, l.y - 12, l.x + 12, l.y + 12], fill=(255, 220, 80, 220))
    pad = 30
    rots = [img.rotate(-a, expand=True).resize((cv.W // 3, cv.H // 3) if a % 180 == 0 else (cv.H // 3, cv.W // 3))
            for a in (0, 90, 180, 270)]
    row_h = max(r.height for r in rots)
    sheet = Image.new("RGB", (cv.W * 2 + pad * 3, cv.H + row_h + pad * 3), (40, 40, 46))
    sheet.paste(img, (pad, pad))
    sheet.paste(over.convert("RGB"), (cv.W + pad * 2, pad))
    x = pad
    for a, r in zip((0, 90, 180, 270), rots):
        sheet.paste(r, (x, cv.H + pad * 2))
        ImageDraw.Draw(sheet).text((x + 4, cv.H + pad * 2 + 4), f"{a}°", fill=(255, 255, 255))
        x += r.width + pad
    path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(path)


def main(ids: list[str]) -> None:
    ids = ids or P.ORDER
    pack = {"formatVersion": 2, "pack": PACK_HEADER, "prefabs": []}
    if PACK_FILE.exists():
        pack = json.loads(PACK_FILE.read_text())
        pack["pack"] = PACK_HEADER
    by_id = {p["id"]: p for p in pack["prefabs"]}
    for pid in ids:
        pf = P.BUILDERS[pid]()
        img = pf.canvas.render()
        img_path = MODULE_DIR / "assets" / "rooms" / f"{pid}.webp"
        thumb_path = MODULE_DIR / "packs" / "_thumbs" / PACK_ID / f"{pid}.webp"
        img_path.parent.mkdir(parents=True, exist_ok=True)
        thumb_path.parent.mkdir(parents=True, exist_ok=True)
        img.save(img_path, "WEBP", quality=90, method=6)
        th = img.resize((320, round(320 * img.height / img.width)), Image.LANCZOS)
        th.save(thumb_path, "WEBP", quality=85, method=6)
        by_id[pid] = entry(pf, img_path, thumb_path)
        review_sheet(pf, img, MODULE_DIR / "review" / f"{pid}.png")
        print(f"{pid}: {img.width}x{img.height}, {len(pf.canvas.walls)} walls, {len(pf.canvas.lights)} lights")
    order = {pid: i for i, pid in enumerate(P.ORDER)}
    pack["prefabs"] = sorted(by_id.values(), key=lambda p: order.get(p["id"], 999))
    PACK_FILE.parent.mkdir(parents=True, exist_ok=True)
    PACK_FILE.write_text(json.dumps(pack, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main(sys.argv[1:])
