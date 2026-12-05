"""texroles.py -- tell which map a costume texture is (colour, normal, roughness ...).

Both games name their textures <stem>_<map> (PC0003_00_BodyA_C, PC0003_00_Skin_N ...).
Mods made with painting tools often keep the tool's names instead ("Jacket_Base_Color_4096",
"Coat_Roughness"), and some name a texture after what it shows ("body", "cow_fix") with
no hint of its map at all. This module handles all three:

    classify_name(leaf)                         -> (stem, map) or None
    fill_unnamed(tex, unnamed, fmt_of, own)     -> (tex, notes)

fill_unnamed() places textures whose names say nothing by their pixel format: a BC5
texture is a normal map and an sRGB colour format (DXT1/DXT5/BC7/BGRA8) is the colour
map. It only fills maps the material is still missing.

No game files or third-party libraries are needed, so this is unit tested on its own.
"""
import re

# Rebirth map suffixes (Remake's are C, N, NB, B, M, O, A)
SUF_RB = re.compile(r"_(NB|Br|Mr|Mg|Mb|C|N|O|A)$", re.I)
# One channel of a packed AO/roughness/metallic map, split into its own texture ("Body_ARM_G")
PACKED = re.compile(r"[_\-\s]*(ARM|ORM)[_\-\s]*([RGB])$", re.I)
PACKED_MAP = {"r": "O", "g": "Mg", "b": "Mr"}
# what is left of a stem once the map name is cut off: "Body_DO" (diffuse + opacity) is "Body"
STEM_TAIL = re.compile(r"[_\-\s]+(do)$", re.I)
CANON = {s.lower(): s for s in ("NB", "Br", "Mr", "Mg", "Mb", "C", "N", "O", "A")}
SIZE_TAIL = re.compile(r"([_\-\s.]*(\d{3,5}(px)?|[1248]k))+$", re.I)
# Metallic goes to Mr and roughness to Mg, as in the game's own maps.
KEYWORDS = (
    (re.compile(r"[_\-\s]*(base[_\-\s]*colou?r|albedo|diffuse|basecol|colou?r|diff|alb|bc|d)$", re.I), "C"),
    (re.compile(r"[_\-\s]*(normal([_\-\s]*(map|gl|dx|opengl|directx))?|nrm|nor|nml)$", re.I), "N"),
    (re.compile(r"[_\-\s]*(roughness|rougness|rugness|rough|rgh)$", re.I), "Mg"),
    (re.compile(r"[_\-\s]*(metallic|metalness|metal|mtl)$", re.I), "Mr"),
    (re.compile(r"[_\-\s]*(alpha|opacity|mask|transparency)$", re.I), "A"),
    (re.compile(r"[_\-\s]*(ambient[_\-\s]*occlusion|occlusion|ao)$", re.I), "O"),
)
NORMAL_FORMATS = {"PF_BC5"}
COLOUR_FORMATS = {"PF_DXT1", "PF_DXT5", "PF_BC7", "PF_B8G8R8A8", "PF_R8G8B8A8", "PF_BC1", "PF_BC3"}


def classify_name(leaf):
    """(stem, map) for a texture name, or None when the name says nothing about its map."""
    m = SUF_RB.search(leaf)
    if m: return leaf[:m.start()].lower(), CANON[m.group(1).lower()]
    base = SIZE_TAIL.sub("", leaf)
    m = PACKED.search(base)
    if m and m.start(): return STEM_TAIL.sub("", base[:m.start()]).lower(), PACKED_MAP[m.group(2).lower()]
    for rx, k in KEYWORDS:
        m = rx.search(base)
        # a bare one-letter keyword ("D") needs a separator in front of it
        if m and (len(m.group(1)) > 2 or m.group(0)[:1] in "_- "):
            return STEM_TAIL.sub("", base[:m.start()]).lower(), k
    return None


GREY = 0.04   # mean saturation below which a texture is a grey data map (roughness, AO, wetness)


def fill_unnamed(tex, unnamed, fmt_of, own=lambda n: True, sat_of=None):
    """Give maps to textures whose names say nothing, by their pixel format.

    tex      {map: texture path} already found from the names
    unnamed  texture paths the names could not place, in the material's order
    fmt_of   path -> pixel format ("PF_BC5" ...) or None when it is not a readable texture
    own      path -> True when the mod ships the texture (it wins over a borrowed one)
    sat_of   path -> mean colour saturation (0..1) or None; a grey texture in a colour format
             (a roughness or wetness map saved as DXT1) only becomes the colour map when
             nothing with colour in it is left

    Returns (new tex, [notes]). When the colour map comes from the mod itself, maps borrowed
    from the base game are dropped: they were painted for the game's UV layout, not the mod's."""
    tex = dict(tex); notes = []
    fmts = {n: fmt_of(n) for n in unnamed}
    order = sorted(unnamed, key=lambda n: (not own(n), unnamed.index(n)))
    if "C" not in tex:
        cands = [n for n in order if fmts[n] in COLOUR_FORMATS]
        if sat_of and len(cands) > 1:
            sat = {n: sat_of(n) for n in cands}
            cands.sort(key=lambda n: (not own(n), sat[n] is not None and sat[n] < GREY))
        c = cands[0] if cands else None
        if c:
            tex["C"] = c
            notes.append(f"{c.rsplit('/', 1)[-1]} has no map suffix; used as the colour map ({fmts[c]})")
            if own(c):
                for k in [k for k, v in tex.items() if k != "C" and not own(v)]:
                    notes.append(f"dropped the borrowed {k} map {tex[k].rsplit('/', 1)[-1]} (painted for another UV layout)")
                    del tex[k]
    if "N" not in tex:
        nm = next((n for n in order if fmts[n] in NORMAL_FORMATS and n not in tex.values()), None)
        if nm:
            tex["N"] = nm
            notes.append(f"{nm.rsplit('/', 1)[-1]} has no map suffix; used as the normal map ({fmts[nm]})")
    return tex, notes


# Remake's maps for a classified name, used when a Remake mod's texture names have no suffix.
TO_REMAKE = {"C": "C", "N": "N", "NB": "NB", "Br": "B", "O": "O", "A": "A"}


def remake_map(leaf):
    """The Remake map (C, N, B, O, A, NB) a tool-named texture is, or None."""
    c = classify_name(leaf)
    return TO_REMAKE.get(c[1]) if c else None
