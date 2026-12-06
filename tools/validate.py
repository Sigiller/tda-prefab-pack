"""Validate the prefab packs listed in module.json.

Mirrors Archive Engine 1.9.9's pack validator (formatVersion 2, pack/prefab
fields) and adds checks the engine does not make: walls/lights present as
arrays, textures exist and match the tile size, wall coordinates are integers
inside the tile, door values are valid, and every open socket has a passage
stub reaching the tile edge. Needs only Pillow and the committed files, so it
runs in CI without the TDA/FA sources.

    python tools/validate.py
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from PIL import Image

MODULE_DIR = Path(__file__).resolve().parents[1]
FOUNDRY_DATA_PREFIX = "modules/"
SLUG = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
SOCKET_SIDES = ("top", "right", "bottom", "left")


def resolve(path: str) -> Path:
    """Pack paths are relative to the Foundry Data root: modules/<id>/..."""
    module_id = json.loads((MODULE_DIR / "module.json").read_text())["id"]
    prefix = f"{FOUNDRY_DATA_PREFIX}{module_id}/"
    if not path.startswith(prefix):
        raise ValueError(f"path {path!r} must start with {prefix!r}")
    return MODULE_DIR / path[len(prefix):]


def check_pack(path: Path, errors: list[str]) -> None:
    def err(msg: str) -> None:
        errors.append(f"{path.relative_to(MODULE_DIR)}: {msg}")

    data = json.loads(path.read_text())
    if data.get("formatVersion") != 2:
        err("formatVersion must be 2")
    pack = data.get("pack")
    if not isinstance(pack, dict):
        err("pack must be an object")
        return
    for key in ("id", "name"):
        if not isinstance(pack.get(key), str) or not pack[key]:
            err(f"pack.{key} must be a non-empty string")
    if not isinstance(pack.get("gridSizePx"), (int, float)) or pack["gridSizePx"] <= 0:
        err("pack.gridSizePx must be a positive number")
    fam = pack.get("family")
    if fam is not None and (not SLUG.match(fam) or fam.endswith("-compatible")):
        err("pack.family must be a kebab-case slug not ending in -compatible")
    grid = pack.get("gridSizePx", 140)

    prefabs = data.get("prefabs")
    if not isinstance(prefabs, list) or not prefabs:
        err("prefabs must be a non-empty array")
        return
    seen: set[str] = set()
    for p in prefabs:
        pid = p.get("id")
        where = f"prefab {pid!r}"
        if not isinstance(pid, str) or not pid:
            err(f"{where}: id must be a non-empty string")
            continue
        if pid in seen:
            err(f"{where}: duplicate id")
        seen.add(pid)
        if not isinstance(p.get("name"), str) or not p["name"]:
            err(f"{where}: name must be a non-empty string")
        if not isinstance(p.get("baseId"), str) or not p["baseId"]:
            err(f"{where}: baseId must be a non-empty string")
        cat = p.get("categoryPath")
        if not isinstance(cat, list) or len(cat) > 5 or any(not isinstance(c, str) or not c.strip() for c in cat):
            err(f"{where}: categoryPath must be an array of at most 5 non-empty strings")
        elif any(c.lower() == "rooms" for c in cat):
            err(f"{where}: categoryPath must not contain 'rooms' (engine treats it as a TDA room tile)")
        for key in ("walls", "lights"):
            if not isinstance(p.get(key), list):
                err(f"{where}: {key} must be an array (the spawner maps it without a fallback)")
        tile = p.get("tile") or {}
        W, H = tile.get("width"), tile.get("height")
        if not isinstance(W, int) or not isinstance(H, int) or W <= 0 or H <= 0:
            err(f"{where}: tile.width/height must be positive integers")
            continue
        if W % grid or H % grid:
            err(f"{where}: tile size {W}x{H} is not a whole number of {grid}px squares")
        for key in ("texture", "thumbnail"):
            try:
                f = resolve(tile.get(key, ""))
            except ValueError as e:
                err(f"{where}: tile.{key}: {e}")
                continue
            if not f.exists():
                err(f"{where}: tile.{key} {f.relative_to(MODULE_DIR)} does not exist")
            elif key == "texture":
                with Image.open(f) as im:
                    if im.size != (W, H):
                        err(f"{where}: texture is {im.size[0]}x{im.size[1]}, tile says {W}x{H}")
        for i, w in enumerate(p.get("walls", [])):
            c = w.get("c")
            if not (isinstance(c, list) and len(c) == 4 and all(isinstance(v, int) for v in c)):
                err(f"{where}: wall {i}: c must be four integers")
                continue
            if not all(0 <= c[k] <= (W if k % 2 == 0 else H) for k in range(4)):
                err(f"{where}: wall {i}: {c} lies outside the {W}x{H} tile")
            if w.get("door", 0) not in (0, 1, 2) or w.get("ds", 0) not in (0, 1, 2):
                err(f"{where}: wall {i}: door/ds must be 0, 1 or 2")
            for k in ("light", "sight", "sound", "move"):
                if k in w and w[k] not in (0, 10, 20, 30, 40):
                    err(f"{where}: wall {i}: {k}={w[k]} is not a wall restriction value")
        for i, l in enumerate(p.get("lights", [])):
            if not all(isinstance(l.get(k), (int, float)) for k in ("x", "y")) or not isinstance(l.get("config"), dict):
                err(f"{where}: light {i}: needs numeric x, y and a config object")
        for i, st in enumerate(p.get("secondaryTiles", []) or []):
            try:
                f = resolve(st.get("texture", ""))
            except ValueError as e:
                err(f"{where}: secondary tile {i}: {e}")
                continue
            if not f.exists():
                err(f"{where}: secondary tile {i}: {f.relative_to(MODULE_DIR)} does not exist")
            x, y, w, h = (st.get(k) for k in ("x", "y", "width", "height"))
            if not all(isinstance(v, int) for v in (x, y, w, h)) or w <= 0 or h <= 0:
                err(f"{where}: secondary tile {i}: x, y, width, height must be integers")
            elif x < 0 or y < 0 or x + w > W or y + h > H:
                err(f"{where}: secondary tile {i}: lies outside the {W}x{H} tile")
        gen = p.get("generation")
        if gen is not None:
            sockets = gen.get("sockets") or {}
            if set(sockets) != set(SOCKET_SIDES):
                err(f"{where}: generation.sockets needs exactly {SOCKET_SIDES}")
            for side, kind in sockets.items():
                if kind != "empty" and not _has_stub(p.get("walls", []), side, W, H):
                    err(f"{where}: socket {side}={kind!r} but no passage stub reaches that tile edge")


def _has_stub(walls: list[dict], side: str, W: int, H: int) -> bool:
    edge = {"top": ("y", 0), "bottom": ("y", H), "left": ("x", 0), "right": ("x", W)}[side]
    axis, val = edge
    hits = 0
    for w in walls:
        x0, y0, x1, y1 = w["c"]
        if axis == "y" and x0 == x1 and val in (y0, y1):
            hits += 1
        if axis == "x" and y0 == y1 and val in (x0, x1):
            hits += 1
    return hits >= 2


def main() -> int:
    manifest = json.loads((MODULE_DIR / "module.json").read_text())
    errors: list[str] = []
    flags = manifest.get("flags", {})
    if flags.get("tdaPrefabsPack") is not True:
        errors.append("module.json: flags.tdaPrefabsPack must be true")
    packs = flags.get("tdaPrefabPacks") or []
    if not packs:
        errors.append("module.json: flags.tdaPrefabPacks lists no packs")
    for rel in packs:
        path = MODULE_DIR / rel
        if not path.exists():
            errors.append(f"module.json: pack {rel} does not exist")
            continue
        check_pack(path, errors)
    for e in errors:
        print(f"ERROR {e}")
    print(f"{len(packs)} pack(s) checked, {len(errors)} error(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
