"""Prefab definitions for the mausoleum pack.

Each builder returns a Prefab: a Canvas with floor, walls, caps, props and
lights, plus pack metadata. Rooms sit one square in from the tile edge; open
sides get a 1-square passage stub out to the tile edge, so the stubs of two
neighbouring prefabs meet into a 2-square passage.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from lib import CAP_BIG, CAP_SMALL, GRID, Canvas

SIDES = ("N", "E", "S", "W")
SOCKET_NAME = {"N": "top", "E": "right", "S": "bottom", "W": "left"}
NICHE_DEPTH = 105
PILASTER = 76          # round cap at niche piers


@dataclass
class Prefab:
    id: str
    name: str
    category: str
    canvas: Canvas
    openings: set[str]
    sockets: bool = True              # emit generation.sockets (7x7 rooms only)
    secondary: list[dict] = field(default_factory=list)


class Room:
    """A rectangular room with centred 1-square openings and optional niche runs."""

    def __init__(self, cv: Canvas, x0: int, y0: int, x1: int, y1: int,
                 widths: dict[str, int] | None = None) -> None:
        """widths: passage width in squares per side (default 1; use odd numbers to stay centred)."""
        self.cv, self.x0, self.y0, self.x1, self.y1 = cv, x0, y0, x1, y1
        self.widths = widths or {}

    # side frame: along coordinate a (absolute px), outward offset o from the wall line
    def line(self, side: str) -> int:
        return {"N": self.y0, "S": self.y1, "W": self.x0, "E": self.x1}[side]

    def span(self, side: str) -> tuple[int, int]:
        return (self.x0, self.x1) if side in "NS" else (self.y0, self.y1)

    def edge_dist(self, side: str) -> int:
        L = self.line(side)
        return {"N": L, "W": L, "S": self.cv.H - L, "E": self.cv.W - L}[side]

    def xy(self, side: str, a: float, o: float) -> tuple[float, float]:
        L = self.line(side)
        return {"N": (a, L - o), "S": (a, L + o), "W": (L - o, a), "E": (L + o, a)}[side]

    def band(self, side: str) -> tuple[int, int]:
        a0, a1 = self.span(side)
        mid = (a0 + a1) // 2
        half = self.widths.get(side, 1) * GRID // 2
        return mid - half, mid + half

    def _wall(self, side: str, a0: float, o0: float, a1: float, o1: float, **kw) -> None:
        x0, y0 = self.xy(side, a0, o0)
        x1, y1 = self.xy(side, a1, o1)
        self.cv.wall(round(x0), round(y0), round(x1), round(y1), **kw)

    def _floor(self, side: str, a0: float, o0: float, a1: float, o1: float, dark: bool = False) -> None:
        x0, y0 = self.xy(side, a0, o0)
        x1, y1 = self.xy(side, a1, o1)
        self.cv.floor(round(x0), round(y0), round(x1), round(y1), dark=dark)

    def build(self, openings: set[str], niches: dict[str, list[int]] | None = None,
              doors: dict[str, int] | None = None) -> None:
        """openings: sides with a passage; niches: side -> square indices (0-based along the side)."""
        niches = niches or {}
        doors = doors or {}
        cv = self.cv
        cv.floor(self.x0, self.y0, self.x1, self.y1)
        for side in SIDES:
            a0, a1 = self.span(side)
            cuts: list[tuple[int, int]] = []
            stub_lines: set[int] = set()
            if side in openings:
                stub_lines = set(self.band(side))
                b0, b1 = self.band(side)
                cuts.append((b0, b1))
                d = self.edge_dist(side)
                self._floor(side, b0, 0, b1, d)
                self._wall(side, b0, 0, b0, d)
                self._wall(side, b1, 0, b1, d)
                if side in doors:   # door across the passage mouth on the wall line
                    self._wall(side, b0, 0, b1, 0, door=1, ds=doors[side], drawn=False)
            for run in _runs(sorted(niches.get(side, []))):
                n0, n1 = a0 + run[0] * GRID, a0 + (run[-1] + 1) * GRID
                cuts.append((n0, n1))
                self._floor(side, n0, 0, n1, NICHE_DEPTH, dark=True)
                self._wall(side, n0, NICHE_DEPTH, n1, NICHE_DEPTH)
                for k in range(len(run) + 1):
                    a = n0 + k * GRID
                    if a not in stub_lines:     # next to a passage the stub wall is the niche's side
                        self._wall(side, a, 0, a, NICHE_DEPTH)
                    px, py = self.xy(side, a, 0)
                    cv.cap(round(px), round(py), PILASTER, "round")
            for s0, s1 in _subtract((a0, a1), cuts):
                self._wall(side, s0, 0, s1, 0)
        for x, y in ((self.x0, self.y0), (self.x1, self.y0), (self.x0, self.y1), (self.x1, self.y1)):
            cv.cap(x, y, CAP_BIG)

    def niche_centres(self, side: str, squares: list[int], o: float = 38) -> list[tuple[float, float]]:
        a0, _ = self.span(side)
        return [self.xy(side, a0 + s * GRID + GRID / 2, o) for s in squares]


def _runs(sq: list[int]) -> list[list[int]]:
    out: list[list[int]] = []
    for s in sq:
        if out and s == out[-1][-1] + 1:
            out[-1].append(s)
        else:
            out.append([s])
    return out


def _subtract(span: tuple[int, int], cuts: list[tuple[int, int]]) -> list[tuple[int, int]]:
    segs = [span]
    for c0, c1 in sorted(cuts):
        nxt = []
        for s0, s1 in segs:
            if c1 <= s0 or c0 >= s1:
                nxt.append((s0, s1))
                continue
            if c0 > s0:
                nxt.append((s0, c0))
            if c1 < s1:
                nxt.append((c1, s1))
        segs = nxt
    return [s for s in segs if s[1] - s[0] > 0]


# ---- assets ---------------------------------------------------------------
URNS = {
    "white": "Decor/Pottery/Urn_Marble_White_Closed_A1_1x1.png",
    "white2": "Decor/Pottery/Urn_Marble_White_Closed_A2_1x1.png",
    "black": "Decor/Pottery/Urn_Marble_Black_Closed_A1_1x1.png",
    "bronze": "Decor/Pottery/Urn_Metal_Bronze_Closed_A1_1x1.png",
    "bronze2": "Decor/Pottery/Urn_Metal_Bronze_Closed_A2_1x1.png",
}
PLINTH = "Decor/Busts/Plinths/Plinth_Bust_Pedestal_Marble_White_A1_1x1.png"


# ---- prefabs --------------------------------------------------------------
def columbarium_l() -> Prefab:
    """5x5 columbarium, openings E and S. Contents symmetric about the NW-SE diagonal."""
    cv = Canvas(7, 7, floor_offset=(2, 1))
    room = Room(cv, 140, 140, 840, 840)
    niches = {"N": [1, 2, 3], "W": [1, 2, 3]}
    room.build({"E", "S"}, niches)
    order = ["white", "bronze", "white"]
    for side in ("N", "W"):
        for (cx, cy), key in zip(room.niche_centres(side, niches[side]), order):
            cv.fa_prop(URNS[key], cx, cy, squares=1.0)
    # central urn on a pedestal
    cv.fa_prop(PLINTH, 490, 490, squares=1.3)
    cv.fa_prop(URNS["black"], 490, 490, squares=1.0)
    return Prefab("columbarium-l", "Columbarium (corner)", "Side Chambers", cv, {"E", "S"})


def columbarium_t() -> Prefab:
    """5x5 columbarium, openings N, E and S. Contents symmetric about the E-W midline."""
    cv = Canvas(7, 7, floor_offset=(0, 3))
    room = Room(cv, 140, 140, 840, 840)
    niches = {"W": [1, 2, 3]}
    room.build({"N", "E", "S"}, niches)
    for (cx, cy), key in zip(room.niche_centres("W", niches["W"]), ["white", "bronze", "white"]):
        cv.fa_prop(URNS[key], cx, cy, squares=1.0)
    # urns on pedestals along the N and S walls, mirrored across the E-W midline
    for x in (350, 630):
        for y in (210, 770):
            cv.fa_prop(PLINTH, x, y, squares=1.0)
            cv.fa_prop(URNS["white2"], x, y, squares=0.8)
    cv.fa_prop(PLINTH, 490, 490, squares=1.3)
    cv.fa_prop(URNS["black"], 490, 490, squares=1.0)
    return Prefab("columbarium-t", "Columbarium (T-junction)", "Side Chambers", cv, {"N", "E", "S"})


TDA_SARC = {
    "open": "Assets/TDA_ModularDungeon_AssetSarcophagus01_GL.webp",
    "closed": "Assets/TDA_ModularDungeon_AssetSarcophagus02_GL.webp",
    "askew": "Assets/TDA_ModularDungeon_AssetSarcophagus03_GL.webp",
}
BONES = "Gore/Bones/Arranged_Bones/Bones_White_Arranged_A1_2x2.png"
COBWEB = "Natural_Decor/Webs/Cobwebs/Cobweb_Black_A9_2x2.png"


def crypt_t() -> Prefab:
    """5x5 crypt, openings N, E and S. Contents symmetric about the E-W midline."""
    cv = Canvas(7, 7, floor_offset=(1, 4))
    room = Room(cv, 140, 140, 840, 840)
    room.build({"N", "E", "S"})
    # a pair of closed sarcophagi against the west wall, lengthwise E-W, either side of the midline
    cv.tda_prop(TDA_SARC["closed"], 300, 420, rotation=90)
    cv.tda_prop(TDA_SARC["closed"], 300, 560, rotation=90)
    # disturbed sarcophagi along the N and S walls, east of the doors (mirror images)
    cv.tda_prop(TDA_SARC["askew"], 666, 240, rotation=90)
    cv.tda_prop(TDA_SARC["askew"], 666, 740, rotation=90, flip="h")
    # scattered bones in front of the pair, cobwebs in the west corners
    cv.fa_prop(BONES, 520, 490, squares=0.7)
    cv.fa_prop(COBWEB, 225, 225, squares=0.8)
    cv.fa_prop(COBWEB, 225, 755, squares=0.8, flip="v")
    return Prefab("crypt-t", "Crypt (T-junction)", "Side Chambers", cv, {"N", "E", "S"})


BUST = "Decor/Busts/Statue_Bust_Marble_White_A1_1x1.png"


def columbarium_hall() -> Prefab:
    """7x5 hall on the axis, open on all four sides. Symmetric about the N-S axis.

    Niche runs line both long walls either side of the passage; ancestor busts
    on pedestals flank the east and west passages.
    """
    cv = Canvas(9, 7, floor_offset=(3, 2))
    room = Room(cv, 140, 140, 1120, 840)
    niches = {"N": [1, 2, 4, 5], "S": [1, 2, 4, 5]}
    room.build({"N", "E", "S", "W"}, niches)
    order = ["white", "bronze", "bronze", "white"]
    for side in ("N", "S"):
        for (cx, cy), key in zip(room.niche_centres(side, niches[side]), order):
            cv.fa_prop(URNS[key], cx, cy, squares=1.0)
    for x in (230, 1030):
        for y in (330, 650):
            cv.fa_prop(PLINTH, x, y, squares=1.0)
            cv.fa_prop(BUST, x, y, squares=0.85, rotation=90 if x < 630 else -90)
    return Prefab("columbarium-hall", "Columbarium hall (axis, 7x5)", "Axis", cv,
                  {"N", "E", "S", "W"}, sockets=False)


DEATH_STATUE = "Structures/Statues/Statue_Marble_White_Death_2x2.png"
STATUE_BASE = "Structures/Statues/Bases/Base_Marble_Black_Octogon_A_2x2.png"
ALTAR = "Furniture/Altars/Altar_Stone_Slate_F_Runner_Black_A_2x1.png"
SCALES = "Decor/Clutter/Misc/Scales/Scales_Metal_Gold_A1_1x1.png"
BRAZIER = "Lightsources/Braziers/Brazier_A_1x1.png"
BRAZIER_LIT = "Lightsources/Braziers/Lit/Brazier_Orange_A_Lit_1x1.png"
CANDELABRA = "Lightsources/Candelabras/Candelabra_Metal_Gray_A_1x1.png"
FIRE_LIGHT = {"bright": 1, "dim": 3, "color": "#ff9a3c", "alpha": 0.35, "luminosity": 0.5,
              "animation": {"type": "torch", "speed": 2, "intensity": 3}}


def chapel() -> Prefab:
    """7x5 chapel of Kelemvor on the axis, open on all four sides. Symmetric about the N-S axis.

    The god's statue stands free in the middle so every passage stays clear; the
    altar with the golden scales faces south, towards the entrance. The two
    braziers flanking the altar are unlit in the art; each has a hidden lit
    overlay and a light source the GM can switch on.
    """
    return Prefab("chapel", "Chapel of Kelemvor (axis, 7x5)", "Axis", _chapel(1, "chapel"),
                  {"N", "E", "S", "W"}, sockets=False)


def _chapel(south_width: int, tag: str) -> Canvas:
    cv = Canvas(9, 7, floor_offset=(1, 1))
    room = Room(cv, 140, 140, 1120, 840, widths={"S": south_width})
    room.build({"N", "E", "S", "W"})
    cv.fa_prop(STATUE_BASE, 630, 420, squares=1.0)
    cv.fa_prop(DEATH_STATUE, 630, 420, squares=1.0)
    cv.fa_prop(ALTAR, 630, 630, squares=1.0)
    cv.fa_prop(SCALES, 630, 628, squares=0.8)
    for x in (420, 840):
        cv.fa_prop(BRAZIER, x, 630, squares=1.0)
        cv.fa_overlay(f"{tag}-brazier-lit-{'w' if x < 630 else 'e'}", BRAZIER_LIT, x, 630, squares=1.0)
        cv.light(x, 630, **FIRE_LIGHT)
        cv.fa_prop(CANDELABRA, x, 280, squares=1.0)
    return cv


def chapel_wide() -> Prefab:
    """The chapel with a 3-square south entrance, for a wide passage from a wide-north entrance hall.
    The braziers flanking the altar stand on the lines of the wide passage's walls."""
    return Prefab("chapel-wide", "Chapel of Kelemvor, wide south entrance (axis, 7x5)", "Axis",
                  _chapel(3, "chapel-wide"), {"N", "E", "S", "W"}, sockets=False)


DAIS = "Structures/Platforms/Dwarven/Dwarven_Dias_Rectangle_Stone_Slate_Metal_Brass_B1_4x3.png"
EFFIGY = "_Retired/_Retired_Sarcophagi/Stone_Tomb_Knight_A.png"
GUARD = "Structures/Statues/Statue_Marble_White_Hooded_Figure_Praying_2x2.png"
PLAQUE = "Decor/Clutter/Plaques/Plaque_Metal_Bronze_A_1x1.png"
STONE_DOOR = "Structures/Doors/Door_Stone_Slate_A_1x1.png"


def door_art(cv: Canvas, room: "Room", side: str) -> None:
    """Draw a closed stone door across a passage mouth on the room's wall line."""
    b0, b1 = room.band(side)
    cx, cy = room.xy(side, (b0 + b1) / 2, 0)
    cv.fa_prop(STONE_DOOR, cx, cy, squares=1.0, rotation=0 if side in "NS" else 90)


def _tomb(openings: set[str], tag: str) -> Canvas:
    cv = Canvas(9, 7, floor_offset=(2, 3))
    room = Room(cv, 140, 140, 1120, 840)
    room.build(openings, doors={side: 2 for side in openings})
    cv.fa_prop(DAIS, 630, 365, squares=1.0)
    cv.fa_prop(EFFIGY, 630, 365, squares=0.9)
    cv.fa_prop(PLAQUE, 630, 625, squares=0.7)
    # the mourners face each other across the approach (the art faces south by default)
    cv.fa_prop(GUARD, 420, 700, squares=1.0, rotation=270)
    cv.fa_prop(GUARD, 840, 700, squares=1.0, rotation=90)
    # braziers in the two north corners, either side of the dais
    for x, y in ((252, 256), (1008, 256)):
        cv.fa_prop(BRAZIER, x, y, squares=1.0)
        cv.fa_overlay(f"{tag}-brazier-lit-{'w' if x < 630 else 'e'}", BRAZIER_LIT, x, y, squares=1.0)
        cv.light(x, y, **FIRE_LIGHT)
    for side in openings:
        door_art(cv, room, side)
    return cv


def tomb() -> Prefab:
    """7x5 tomb of Phylax on the axis. Open W, E, S behind locked stone doors.

    Symmetric about the N-S axis: a dais against the north wall carries the
    knight-effigy sarcophagus; two praying stone mourners flank the south door.
    """
    return Prefab("tomb", "Tomb of the founder (axis, 7x5)", "Axis", _tomb({"W", "E", "S"}, "tomb"),
                  {"W", "E", "S"}, sockets=False)


def tomb_end() -> Prefab:
    """The same tomb as a dead end: only the south passage, behind a locked stone door."""
    return Prefab("tomb-end", "Tomb of the founder, dead end (axis, 7x5)", "Axis", _tomb({"S"}, "tomb-end"),
                  {"S"}, sockets=False)


PEW = "Furniture/Seating/Benches/Pews/Pew_Wood_Dark_A_2x1.png"
FLOOR_SEAL = "Overlays_and_Effects/Magic/Magic_Circles/MagicCircle_Engraved_A_2x2.png"


def _entrance(north_width: int, tag: str) -> Canvas:
    cv = Canvas(9, 7, floor_offset=(0, 0))
    room = Room(cv, 140, 140, 1120, 840, widths={"S": 7, "N": north_width})   # the whole south wall is open
    cv.ground(0, 840, cv.W, 980, GRASS)      # lawn either side of the open front, continues the porch
    room.build({"N", "E", "W", "S"})
    cv.fa_prop(FLOOR_SEAL, 630, 490, squares=1.0, layer=-1)
    if north_width == 1:
        for x in (350, 910):
            cv.fa_prop(PEW, x, 215, squares=1.0)
    else:
        # only two squares of wall remain either side of the wide exit: shorter pews against
        # the north wall (same line as the standard hall), clear of the corner columns
        for x in (313, 947):
            cv.fa_prop(PEW, x, 215, squares=0.8)
    for x in (300, 960):
        cv.fa_prop(BRAZIER, x, 745, squares=1.0)
        cv.fa_overlay(f"{tag}-brazier-lit-{'w' if x < 630 else 'e'}", BRAZIER_LIT, x, 745, squares=1.0)
        cv.light(x, 745, **FIRE_LIGHT)
    return cv


def entrance() -> Prefab:
    """7x5 entrance hall at the south end of the axis. Open N, E, W; the whole south wall
    is open (7 squares, no door) onto the porch. Symmetric about the N-S axis.

    Mourners' pews along the north wall, an engraved seal in the floor, and two
    braziers either side of the entrance with hidden lit overlays and light sources.
    """
    return Prefab("entrance", "Entrance hall (axis, 7x5)", "Axis", _entrance(1, "entrance"),
                  {"N", "E", "W", "S"}, sockets=False)


def entrance_wide() -> Prefab:
    """The entrance hall with a 3-square north exit, for a wide passage to a wide-south chapel."""
    return Prefab("entrance-wide", "Entrance hall, wide north exit (axis, 7x5)", "Axis",
                  _entrance(3, "entrance-wide"), {"N", "E", "W", "S"}, sockets=False)


STEP = "Structures/Stairs_and_Ladders/Stairs_Stone/Stairs_Stone_Slate_C_1x1.png"
GRASS = "Textures/Natural_Textures/Grass/Grass_A_01.jpg"
BUSHES = ["Flora/Bushes/Bush_Green_B1_1x1.png", "Flora/Bushes/Bush_Green_A2_1x1.png",
          "Flora/Bushes/Bush_Green_C1_1x1.png", "Flora/Bushes/Bush_Green_B3_1x1.png"]


def porch() -> Prefab:
    """9x4 porch below the entrance, as wide as the entrance's open south wall (7 squares).

    The entrance's side walls run on for one square and end in facade pilasters;
    then an open portico with four columns and a 7-wide flight of steps down to
    the street. Lawn with bushes on both sides. Symmetric about the N-S axis.
    """
    cv = Canvas(9, 4, floor_offset=(1, 2))
    cv.ground(0, 0, cv.W, cv.H, GRASS)
    cv.floor(140, 0, 1120, 420)          # stub + portico, full width of the entrance
    cv.wall(140, 0, 140, 140)
    cv.wall(1120, 0, 1120, 140)
    cv.cap(140, 140, CAP_BIG)            # facade pilasters where the side walls end
    cv.cap(1120, 140, CAP_BIG)
    for x in (280, 490, 770, 980):       # portico columns
        cv.cap(x, 345, 104, "round")
    for x in (140, 1120):                # balustrades along both sides of the portico and steps
        cv.rail(x, 140, x, 548)
        for y in (280, 420, 548):
            cv.cap(x, y, 52, "round")
    for i in range(7):
        cv.fa_prop(STEP, 210 + GRID * i, 492, squares=1.0, layer=-2)
    for (x, y), bush in zip(((70, 90), (70, 250), (70, 400), (70, 505)), BUSHES):
        cv.fa_prop(bush, x, y, squares=1.0)
        cv.fa_prop(bush, cv.W - x, y, squares=1.0, flip="h")
    return Prefab("porch", "Porch with steps (9x4)", "Axis", cv, {"N"}, sockets=False)


BUILDERS = {
    "columbarium-l": columbarium_l,
    "columbarium-t": columbarium_t,
    "crypt-t": crypt_t,
    "columbarium-hall": columbarium_hall,
    "chapel": chapel,
    "chapel-wide": chapel_wide,
    "tomb": tomb,
    "tomb-end": tomb_end,
    "entrance": entrance,
    "entrance-wide": entrance_wide,
    "porch": porch,
}
ORDER = list(BUILDERS)
