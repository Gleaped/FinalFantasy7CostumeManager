"""
convert.py -- turn an FF7 Remake character mod into a Rebirth DressCode costume.

The Rebirth side comes from a DressCode "template" mod that already carries a
Remake-derived rig for the same character (the *_Integrade mods): its mesh
package, materials, physics and DressCode data asset are reused, and the
Remake mod's geometry and textures are written into them.

    convert(template_dir, mesh_dir, texture_dir, out_mods_dir, new_name, ...)

  template_dir  installed DressCode mod, e.g. End/Mods/Yuffie_Integrade
  mesh_dir      WardrobeReader export of the Remake mesh (mesh.json + buffers)
  texture_dir   folder holding the Remake mod's raw .uasset/.uexp/.ubulk textures
                (searched recursively; may be None to keep the template's)
"""
import os, sys, re, json, struct, shutil, hashlib, glob
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
LIB = os.environ.get("WARDROBE_PATCHER_LIB")         # wardrobe.py sets this to the game's Mesh Patcher lib
if not LIB:
    import wardrobe; LIB = wardrobe.PATCHER
sys.path.insert(0, LIB)
sys.path.append(os.path.join(LIB, "formats"))
import numpy as np
import iostore, zen, rename, pakfile, conheader, loosepak, cityhash, dirindex, writer
import modmesh, build, readerio, tex, dds, props
import texroles

# Remake texture suffix -> what Rebirth's shaders read, and from which channel.
# (Verified by channel correlation against Integrade's own conversion.)
SUFFIXES = {
    "C": [("C", "rgba")],
    "N": [("N", "rg")],
    "B": [("Br", "r")],
    "M": [("Mr", "r"), ("Mg", "g"), ("Mb", "b")],
    "O": [("O", "r")],
    "A": [("A", "r")],
}
DEFAULT_CAP = 4096


# --------------------------------------------------------------- zen helpers
def splice_export(pkg, new_payload, k=0):
    """Replace export k's serial data in a zen package and fix the export table."""
    z = zen.ZenPackage(pkg)
    start = z.export_data_start()
    sizes = [e["size"] for e in z.exports]
    a = start + sum(sizes[:k]); b = a + sizes[k]
    return resize_export(pkg[:a] + new_payload + pkg[b:], z, k, len(new_payload) - sizes[k])

def resize_export(out, z, k, delta):
    """Export k grew by delta bytes: fix its size and every later export's offset."""
    out = bytearray(out)
    for i in range(len(z.exports)):
        e = z.exp_off + i * 72
        off, size = struct.unpack_from("<QQ", out, e)
        if i == k: struct.pack_into("<Q", out, e + 8, size + delta)
        elif i > k: struct.pack_into("<Q", out, e, off + delta)
    return bytes(out)

def export_payload(pkg, k=0):
    z = zen.ZenPackage(pkg); s = z.export_data_start()
    sizes = [e["size"] for e in z.exports]
    a = s + sum(sizes[:k])
    return z, pkg[a:a + sizes[k]]


# --------------------------------------------------------------- textures
def find_remake_textures(texture_dir):
    """{texture name: .uexp path} for every Remake texture under texture_dir."""
    out = {}
    # several folders: the mod's first, then Remake's own cached files; the mod's win
    dirs = [texture_dir] if isinstance(texture_dir, str) else list(texture_dir or [])
    def header(root, d, f):
        """The .uasset for a .uexp: next to it, else at the same path in another folder.
        Mods often ship only .uexp/.ubulk and rely on the game's own header."""
        ua = os.path.join(root, f[:-5] + ".uasset")
        if os.path.exists(ua): return ua
        rel = os.path.relpath(ua, d)
        return next((os.path.join(o, rel) for o in dirs if o != d and os.path.exists(os.path.join(o, rel))), None)
    for d in reversed(dirs):
        for root, _, files in os.walk(d):
            for f in files:
                if not f.endswith(".uexp"): continue
                ua = header(root, d, f)
                if ua:
                    b = open(ua, "rb").read()
                    if b"Texture2D" not in b or b"MaterialInstanceConstant" in b or b"SkeletalMesh" in b:
                        continue      # materials, meshes ...
                elif not SRC_TEX.match(f[:-5]):
                    continue          # no header anywhere and not named like a texture
                out[f[:-5]] = os.path.join(root, f)
    return out

def remake_format(uexp):
    """Pixel format ("PF_DXT1" ...) of a Remake texture .uexp, or None."""
    try: d = open(uexp, "rb").read(4096)
    except OSError: return None
    m = re.search(rb"PF_[A-Za-z0-9_]+(?=\x00)", d)
    return m.group(0).decode() if m else None

def headerless(texture_dir):
    """Textures the mod ships as .uexp/.ubulk only (no .uasset): names, sorted."""
    d = texture_dir if isinstance(texture_dir, str) else texture_dir[0]
    return sorted(f[:-5] for _, _, fs in os.walk(d) for f in fs
                  if f.endswith(".uexp") and f[:-5] + ".uasset" not in fs and SRC_TEX.match(f[:-5]))

def _channels(rgba, spec, dst_fmt):
    """Arrange a decoded RGBA image for the destination format."""
    if spec == "rgba": return rgba
    img = np.zeros_like(rgba); img[..., 3] = 255
    if spec == "rg":
        img[..., :2] = rgba[..., :2]; return img
    c = rgba[..., "rgb".index(spec)]
    if dst_fmt in ("PF_BC4", "PF_BC5"):     # block formats keep R as-is
        img[..., 0] = c
    else:                                   # G8 and colour formats: grey, because
        img[..., 0] = img[..., 1] = img[..., 2] = c   # texconv makes R8 from luminance
    return img

def convert_texture(src, spec, dst_fmt, cap, cache, log):
    """Remake texture (parse_remake dict) -> Rebirth mip chain in dst_fmt."""
    mips = src["mips"]
    full = [m[:2] for m in mips] == tex.full_chain_dims(*mips[0][:2])
    if spec == "rgba" or spec == "rg":
        if src["format"] == dst_fmt and full:
            keep = [m for m in mips if max(m[0], m[1]) <= cap]
            if keep:
                return keep, "copied"
    w, h, data = next((m for m in mips if max(m[0], m[1]) <= cap), mips[0])
    key = (id(src), w)
    if key not in cache:
        cache[key] = dds.decode(src["format"], w, h, data)
    img = _channels(cache[key], spec, dst_fmt)
    size = cap if max(w, h) > cap else None
    return dds.encode(img, dst_fmt, size), "re-encoded" + (f" (scaled to {cap})" if size else "")


# --------------------------------------------------------------- DressCode
def write_container(order, records, out_dir, base, template, mount, root):
    """loosepak.write for a DressCode plugin: mounted at the plugin's Content/,
    each package stored at its path below /<Plugin>/."""
    cid = cityhash.package_id(base)
    header = loosepak.build_header(cid, order, records)
    comp = next((m for m, n in enumerate(template.methods) if n.lower() == "oodle"), None)
    chunks, metas, paths = [], [], []

    def add(spec):
        if "data" in spec:
            payload = spec["data"]
            chunks.append(dict(id=spec["id"], size=len(payload),
                               blocks=rename.pack_blocks(payload, template.block_size, comp)))
            metas.append(hashlib.sha1(payload).digest() + b"\0" * 12 + b"\x01")
        else:
            chunks.append(dict(id=spec["id"], size=spec["size"], blocks=spec["blocks"]))
            metas.append(spec["meta"])
        return len(chunks) - 1

    add(loosepak.fresh(cid.to_bytes(8, "little") + b"\0\0\0\x0a", header))
    for pid in order:
        rec = records[pid]
        assert rec["name"].lower().startswith(root.lower()), rec["name"]
        rel = rec["name"][len(root):]
        spec = dict(rec, id=pid.to_bytes(8, "little") + b"\0\0\0\x02")
        paths.append((rel + ".uasset", add(spec)))
        for bulk in rec["bulks"]:
            paths.append((rel + (".uptnl" if bulk["id"][11] == 4 else ".ubulk"), add(bulk)))

    directory = dirindex.build_dir_index(mount, paths)
    body, ucas, _offlen, block_table = writer.build_container(template, chunks, template.block_size)
    head = bytearray(writer.build_toc_header(template, len(chunks), len(block_table),
                                             len(directory), template.block_size))
    struct.pack_into("<Q", head, 0x38, cid)
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, base + ".utoc"), "wb") as f:
        f.write(bytes(head) + bytes(body) + directory + b"".join(metas))
    with open(os.path.join(out_dir, base + ".ucas"), "wb") as f:
        f.write(ucas)
    with open(os.path.join(out_dir, base + ".pak"), "wb") as f:
        f.write(pakfile.build(pakfile.LOOSE_MOUNT))
    return os.path.join(out_dir, base + ".utoc")

def edit_mod_data(pkg, display_name, keep_mesh):
    """PDA_ModData_Character: keep only the entry for our mesh, and rename it."""
    z, body = export_payload(pkg)
    P = props.Props(body, z.names)
    arr = P.find("Character Data")
    keep = []
    for k, e in enumerate(arr["elements"]):
        sk = P.find("SkeletalMeshData", e["children"])
        if props.soft_path(P, P.find("SkeletalMesh", sk["children"])).split(".")[0].lower() == keep_mesh.lower():
            keep.append(k)
    if not keep: raise ValueError("the DressCode data asset has no entry for the template mesh")
    names = []
    for k, e in enumerate(arr["elements"]):
        g = P.find("GeneralData", e["children"]); t = P.find("Name", g["children"])
        names.append(bytes(P.b[t["start"] + 4:t["end"] - 1]).decode("latin-1"))
    P.keep_elements(arr, keep[:1])
    P = props.Props(bytes(P.b), z.names)
    e = P.find("Character Data")["elements"][0]
    P.set_str(P.find("Name", P.find("GeneralData", e["children"])["children"]), display_name)
    return splice_export(pkg, bytes(P.b)), [n for k, n in enumerate(names) if k != keep[0]]

def edit_meta(pkg, friendly, description):
    z, body = export_payload(pkg)
    P = props.Props(body, z.names)
    for field, value in (("FriendlyName", friendly), ("Description", description)):
        for scope in (lambda: P.find("MetaData")["children"], lambda: None):
            try:
                P.set_str(P.find(field, scope()), value); P = props.Props(bytes(P.b), z.names)
                break
            except KeyError:
                pass
    return splice_export(pkg, bytes(P.b))

def kept_entry_paths(pkg, keep_mesh):
    """Every soft path (PreviewImage, Actor, ...) of the PDA entry we keep."""
    z, body = export_payload(pkg)
    P = props.Props(body, z.names)
    out = []
    def walk(ts):
        for t in ts:
            if t["type"] == "StructProperty" and t["sub"] == "SoftObjectPath":
                out.append(props.soft_path(P, t))
            walk(t["children"])
            for e in t["elements"]: walk(e["children"])
    for e in P.find("Character Data")["elements"]:
        sk = P.find("SkeletalMeshData", e["children"])
        if props.soft_path(P, P.find("SkeletalMesh", sk["children"])).split(".")[0].lower() == keep_mesh.lower():
            walk(e["children"]); break
    return out

def reachable(toc, pk, meta, seeds, skip_names_of=()):
    """Packages reachable from `seeds` through dependencies or path mentions."""
    by_name = {}
    for pid, p in pk.items():
        by_name[p["name"].lower()] = pid
    seen, todo = set(), list(seeds)
    while todo:
        pid = todo.pop()
        if pid in seen or pid not in pk: continue
        seen.add(pid)
        todo += [d for d in meta.get(pid, (0, 0, []))[2] if d in pk]
        if pid in skip_names_of: continue
        for n in zen.ZenPackage(toc.read(pk[pid]["chunk"])).names:
            q = by_name.get(n.split(".")[0].lower())
            if q is not None: todo.append(q)
    return seen


# --------------------------------------------------------------- template
PART = re.compile(r"^(?:PC\d{4}_\d{2}|Remake|[A-Za-z]+)_(\w+)$")

def slot_part(slot):
    """PC0005_00_BodyA / Remake_BodyA / Sephiroth_BodyA -> BodyA."""
    m = PART.match(slot)
    return m.group(1) if m else slot

def template_looks(pda_pkg):
    """[(display name, mesh package path)] for every DressCode entry, in order."""
    z, body = export_payload(pda_pkg)
    P = props.Props(body, z.names)
    out = []
    for e in P.find("Character Data")["elements"]:
        g = P.find("GeneralData", e["children"]); t = P.find("Name", g["children"])
        sk = P.find("SkeletalMeshData", e["children"])
        out.append((bytes(P.b[t["start"] + 4:t["end"] - 1]).decode("latin-1"),
                    props.soft_path(P, P.find("SkeletalMesh", sk["children"])).split(".")[0]))
    return out

def template_rig(parsed, names):
    """Reference skeleton [{name, parent}] and material slot names, read from the mesh package."""
    bi = parsed["boneInfo"]; bones = []
    for i in range(parsed["nBones"]):
        ni, num, par = struct.unpack_from("<IIi", bi, i * 12)
        bones.append(dict(name=names[ni] + (f"_{num - 1}" if num else ""), parent=par))
    slots = []
    for mt in parsed["materials"]:
        _, sn, snn = struct.unpack_from("<iII", mt, 0)
        slots.append(names[sn] + (f"_{snn - 1}" if snn else ""))
    return bones, slots

TEX_RE = re.compile(r"^(.+?)_(BodyA|BodyB|Head|Skin|Hair|Fabric)_(C|N|Br|Mr|A|O)$")

def template_prefix(pk, mesh_name):
    """Texture name prefix of the template (PC0005_00, Sephiroth, ...) and the folder holding them."""
    count = {}
    for p in pk.values():
        folder, lf = p["name"].rsplit("/", 1)
        m = TEX_RE.match(lf)
        if m:
            k = (m.group(1), folder + "/"); count[k] = count.get(k, 0) + 1
    if not count: raise ValueError("could not find the template's own textures (*_BodyA_C ...)")
    return max(count, key=lambda k: (count[k], k[1] == mesh_name.rsplit("/", 1)[0] + "/"))

def source_prefix(remake_textures, src):
    """PC0005_00 etc.: from the Remake textures, else from the mesh's material slots."""
    count = {}
    for n in remake_textures:
        if DETAIL.match(n): continue
        m = re.match(r"^(PC\d{4}_\d{2}|[A-Za-z]+\d*)_(\w+?)_([A-Z])$", n)
        if m and m.group(3) in SUFFIXES: count[m.group(1)] = count.get(m.group(1), 0) + 1
    if not count:
        for mt in src["materials"]:
            m = re.match(r"^(PC\d{4}_\d{2})_", mt["slot"])
            if m: count[m.group(1)] = count.get(m.group(1), 0) + 1
    return max(count, key=count.get) if count else ""

FALLBACK_PARTS = ("BodyB", "BodyA", "Fabric", "Skin")
# Template materials a costume part may borrow when it has no counterpart, best first.
# Eyes, mouth, lashes, brows, hair and fur use special shaders and are never borrowed.
BORROW = ("BodyB", "BodyA", "Fabric", "BodyA_deform", "BodyB_deform", "Skin",
          "AlphaA", "AlphaB", "BodyA_alpha", "BodyB_alpha", "Earring")
SPECIAL = {"eye", "mouth", "eyelash", "eyebrow", "hair", "haircore", "fur", "head", "tooth", "tongue"}

# Remake texture names: <stem>_<suffix>; detail normals are shared tiling maps.
SRC_TEX = re.compile(r"^(.+)_(C|N|NB|B|M|O|A)$")
DETAIL = re.compile(r"^(?:Common_)?Detail_\w+_N$")
# Rebirth texture suffix -> (Remake suffix, channel spec)
DST_SRC = {"C": ("C", "rgba"), "N": ("N", "rg"), "NB": ("NB", "rgba"), "Br": ("B", "r"),
           "Mr": ("M", "r"), "Mg": ("M", "g"), "Mb": ("M", "b"), "O": ("O", "r"), "A": ("A", "r")}
OPAQUE = "<opaque>"          # synthetic all-white opacity mask
FLAT = "<flat>"              # synthetic flat fill: the template map's own average value
STUB_TRIS = 32             # a material section this small is a hidden leftover, not a part
FLAT_OK = {"N", "Br", "Mr", "Mg", "Mb", "O"}
DST_TEX = re.compile(r"^(.+)_(C|N|NB|Br|Mr|Mg|Mb|O|A)$")

def mat_leaf(path):
    """MaterialInstanceConstant'/Game/.../PC0003_00_Skin.PC0003_00_Skin' -> PC0003_00_Skin."""
    return (path or "").rstrip("'").split("/")[-1].split(".")[0]

def group_set(names):
    """{Remake suffix or 'DN': texture name} for a set of texture names."""
    s, names = {}, sorted(names)
    stems = {}
    for n in names:
        m = SRC_TEX.match(n)
        if m and not DETAIL.match(n): stems[m.group(1)] = stems.get(m.group(1), 0) + 1
    # the material's main stem first (PC0001_00_Head_N before PC0001_00_HeadWrinkle_N)
    for n in sorted(names, key=lambda n: (-stems.get(SRC_TEX.match(n).group(1), 0) if SRC_TEX.match(n) else 0,
                                          len(n), n)):
        if DETAIL.match(n): s.setdefault("DN", n); continue
        m = SRC_TEX.match(n)
        if m: s.setdefault(m.group(2), n)
    # painting-tool names ("Jacket_BaseColor", "Jacket_Normal_DX") fill maps still missing
    for n in names:
        if not SRC_TEX.match(n) and not n.startswith("Common_"):
            k = texroles.remake_map(n)
            if k: s.setdefault(k, n)
    return s

def source_sets(src, raw_dir, remake, src_prefix):
    """Per Remake material slot: the textures its material really reads, as far as the mod shows.
    A material the mod ships is read for its texture references; otherwise the mod's
    textures named after the material (or after the slot) are used. {} = vanilla, unknown."""
    assets = {}
    dirs = [raw_dir] if isinstance(raw_dir, str) else list(raw_dir or [])
    for d in dirs:
        for r, _, fs in os.walk(d):
            for f in fs:
                if f.endswith(".uasset"): assets.setdefault(f[:-7].lower(), os.path.join(r, f))
    out = []
    for mt in src["materials"]:
        leaf = mat_leaf(mt.get("material"))
        s, how = {}, "vanilla"
        p = assets.get(leaf.lower()) if leaf else None
        if p and leaf not in remake:
            b = open(p, "rb").read()
            if os.path.exists(p[:-7] + ".uexp"): b += open(p[:-7] + ".uexp", "rb").read()
            refs = {x.decode("latin-1") for x in re.findall(rb"([A-Za-z0-9_]{3,})\x00", b)} & set(remake)
            s, how = group_set(refs), f"material {leaf} " + ("shipped by the mod" if p.startswith(dirs[0]) else "from your Remake install")
            # textures named after what they show ("body", "cow_fix"): placed by pixel format
            loose = sorted(n for n in refs if n not in s.values() and not n.startswith("Common_") and not SRC_TEX.match(n))
            if loose and ("C" not in s or "N" not in s):
                s, notes = texroles.fill_unnamed(s, loose, lambda n: remake_format(remake[n]))
                if notes: how += " (" + "; ".join(notes) + ")"
        if not s:
            for stem in (leaf, f"{src_prefix}_{slot_part(mt['slot'])}", mt["slot"]):
                s = group_set(n for n in remake if SRC_TEX.match(n) and SRC_TEX.match(n).group(1) == stem)
                if s: how = f"textures {stem}_*"; break
        out.append((s, how))
    # Remake names a character's skin atlas {prefix}_Body_*, read by the Skin material.
    # When the mod ships that atlas and no material of its own claims it, Skin gets it.
    used = {v for s, _ in out for v in s.values()}
    body = group_set(n for n in remake if SRC_TEX.match(n) and SRC_TEX.match(n).group(1) == f"{src_prefix}_Body")
    for i, mt in enumerate(src["materials"]):
        if not out[i][0] and slot_part(mt["slot"]).lower() == "skin" and body and not used & set(body.values()):
            out[i] = (body, f"textures {src_prefix}_Body_* (Remake's skin atlas)")
    return out

def skin_sources(src, raw_dir):
    """Remake slots whose material uses Remake's skin shader (EndMaterialInstance_Skin*)."""
    assets = {}
    for d in ([raw_dir] if isinstance(raw_dir, str) else list(raw_dir or [])):
        for r, _, fs in os.walk(d):
            for f in fs:
                if f.endswith(".uasset"): assets.setdefault(f[:-7].lower(), os.path.join(r, f))
    out = set()
    for mt in src["materials"]:
        p = assets.get(mat_leaf(mt.get("material")).lower())
        if p and b"EndMaterialInstance_Skin" in open(p, "rb").read(): out.add(mt["slot"])
    return out

# template slots a skin part may move to, best first; never the face's small parts
SKIN_PREF = ("skin", "head")
NOT_SKIN_TARGET = {"mouth", "eye", "tooth", "tongue", "eyelash", "eyebrow"}

def map_slots(src, tpl_slots, log, tpl_alpha=None, sets=None, skin_src=None, tpl_skin=None):
    """Remake slot name -> template slot name.

    Same name, then same part (BodyA, Hair ...), then the part of the material the
    slot uses (HairCore uses PC0003_00_Hair -> Hair). A costume part with no
    counterpart (PurpleDress, Cape ...) gets a template material nothing else uses,
    so it can carry its own textures; alpha-masked parts prefer alpha materials and
    opaque ones avoid them. Only when none is free does it share one."""
    tpl_alpha = tpl_alpha or {}
    by_part = {}
    for s in tpl_slots: by_part.setdefault(slot_part(s).lower(), s)
    tris, idx = {}, {}
    for s in src["sections"]:
        slot = src["materials"][s["material"]]["slot"]
        tris[slot] = tris.get(slot, 0) + s.get("triangles", s.get("numTriangles", 0))
        idx.setdefault(slot, s["material"])
    out, taken, pending, skin_pending = {}, set(), [], []
    # A leftover stub (a part the mod hid by shrinking it to a few triangles) does not
    # hold on to a template material; a real costume part may borrow it.
    total = sum(tris.values()) or 1
    minor = lambda slot: tris[slot] < 0.01 * total
    for slot in sorted(tris, key=lambda x: -tris[x]):
        leaf = mat_leaf(src["materials"][idx[slot]].get("material"))
        hit = (slot if slot in tpl_slots else by_part.get(slot_part(slot).lower())
               or (by_part.get(slot_part(leaf).lower()) if leaf else None)
               or (by_part.get("hair") if slot_part(slot).lower().startswith("hair") else None))   # HairTail
        if hit is None: pending.append(slot); continue
        # Skin drawn with Remake's skin shader must not land on a cloth/leather material
        # (some costumes put a whole body in the BodyB slot): it moves to a free skin one.
        if (skin_src and tpl_skin and slot in skin_src and not minor(slot) and not tpl_skin.get(hit)
                and any(tpl_skin.values())):
            skin_pending.append((slot, hit)); continue
        if hit != slot: out[slot] = hit
        if tris[slot] and not minor(slot): taken.add(hit)
    for slot, hit in skin_pending:
        free = [s for s in tpl_slots if tpl_skin.get(s) and s not in taken
                and slot_part(s).lower() not in NOT_SKIN_TARGET]
        free.sort(key=lambda s: SKIN_PREF.index(slot_part(s).lower()) if slot_part(s).lower() in SKIN_PREF else 9)
        if free:
            log(f"Material {slot} is skin, but the template's {hit} material is not; it gets the template's "
                f"{free[0]} skin material instead")
            hit = free[0]
        if hit != slot: out[slot] = hit
        taken.add(hit)
    for slot in pending:
        alpha = bool(sets and "A" in sets[idx[slot]][0])
        free = [s for s in tpl_slots if s not in taken and slot_part(s).lower() not in SPECIAL]
        rank = lambda s: (tpl_alpha.get(s, False) != alpha,
                          BORROW.index(slot_part(s)) if slot_part(s) in BORROW else len(BORROW))
        free.sort(key=rank)
        if free and (alpha or not tpl_alpha.get(free[0], False)):
            hit = free[0]
            log(f"Material {slot} has no counterpart in the template; it gets the template's unused "
                f"{hit} material with its own textures")
        else:
            hit = next((by_part[f.lower()] for f in FALLBACK_PARTS if f.lower() in by_part), tpl_slots[0])
            log(f"Warning: material {slot} has no counterpart and no template material is free; it shares "
                f"{hit} (those parts will be textured like {slot_part(hit)})")
        if tris[slot]: taken.add(hit)
        out[slot] = hit
    return out

# BodySliders groups that need dedicated bones (BodySliders GameProfiles/FF7Rebirth.json)
SLIDER_BONES = {"Chest": ("L_Breast_Spo", "R_Breast_Spo"), "Hips": ("L_Butt_Spo", "R_Butt_Spo")}   # rig bone names

def physics_report(src, tpl_bones, fallbacks):
    """What the output keeps of body physics, cloth/hair physics and slider bones."""
    tset = {b["name"] for b in tpl_bones}
    names = [b["name"] for b in src["bones"]]
    nin = src["influences"]
    w = np.bincount(src["bone"][:, :nin].ravel(), weights=src["weight"][:, :nin].ravel().astype(float),
                    minlength=len(names))
    w = w / max(w.sum(), 1)
    lines, jig = [], {}
    for g, bones in SLIDER_BONES.items():
        have = all(x in tset for x in bones)
        jig[g] = have
        lines.append(f"{g} physics/slider: " + ("yes (rig has " + ", ".join(bones) + ")" if have
                                                else "not available, this character's Rebirth rig has no such bones"))
    lost = float(sum(w[i] for i, n in enumerate(names) if n not in tset))
    phy = sorted({x for x, _ in fallbacks if "_Phy" in x or x.endswith("_Spo")})
    lines.append("Cloth/hair physics: " + (f"{len(phy)} physics bones are not in the rig; {100 * lost:.2f}% of the "
                                           "weight follows their parents, so those parts will be stiffer" if phy else "all kept"))
    return dict(lines=lines, body=jig, lost=lost, folded=phy)


# --------------------------------------------------------------- main
def convert(template_dir, mesh_dir, texture_dir, out_root, new, display_name=None,
            cap=DEFAULT_CAP, log=print, look=0):
    display_name = display_name or new.replace("_", " ")
    old = os.path.basename(template_dir.rstrip("\\/"))
    toc = iostore.Toc(os.path.join(template_dir, "Content", "Paks", "WindowsNoEditor", f"{old}End-WindowsNoEditor.utoc"))
    pk = rename.read_packages(toc)
    meta = conheader.store_meta(toc, pk)
    by_name = {p["name"].lower(): pid for pid, p in pk.items()}
    old_root, root = f"/{old}/", f"/{new}/"
    leaf = lambda pid: pk[pid]["name"].rsplit("/", 1)[-1]

    # ---------------------------------------------------------------- mesh
    pda_pid = next(pid for pid, p in pk.items() if p["name"].endswith("/PDA_ModData_Character"))
    looks = template_looks(toc.read(pk[pda_pid]["chunk"]))
    if isinstance(look, str) and not look.isdigit():
        hit = [i for i, (n, _) in enumerate(looks) if look.lower() in n.lower()]
        if not hit: raise ValueError(f"no look matching {look!r}; the template has: " + ", ".join(n for n, _ in looks))
        look = hit[0]
    look = int(look or 0)
    look_name, mesh_path = looks[look]
    mesh_pid = by_name.get(mesh_path.lower())
    if mesh_pid is None: raise ValueError(f"template look {look_name!r} points at {mesh_path}, which is not in the template")
    mesh_name = pk[mesh_pid]["name"]
    raw = toc.read(pk[mesh_pid]["chunk"])
    z_mesh, payload = export_payload(raw)
    parsed = modmesh.parse(payload)
    tpl = build.split_template(parsed, payload)
    tpl_bones, tpl["slotNames"] = template_rig(parsed, z_mesh.names)
    src = readerio.load(mesh_dir)
    # texture prefixes: the template's (PC0005_00, Sephiroth, ...) and the Remake mod's
    char, assets = template_prefix(pk, mesh_name)
    remake = find_remake_textures(texture_dir)
    # the prefix comes from the mod's own textures, not Remake's cached ones
    src_prefix = source_prefix(remake if isinstance(texture_dir, str) else find_remake_textures(texture_dir[0]), src)
    # template slot -> its material instance and the template textures it reads
    mesh_deps = [d for d in meta[mesh_pid][2] if d in pk]
    def slot_mi(slot):
        want = {slot.lower(), f"{char}_{slot_part(slot)}".lower()}
        return next((d for d in mesh_deps if leaf(d).lower() in want), None)
    is_tex = lambda d: bool(DST_TEX.match(leaf(d)) or DETAIL.match(leaf(d)))
    tmi = {s: slot_mi(s) for s in tpl["slotNames"]}
    tdeps = {s: [d for d in meta[mi][2] if d in pk and is_tex(d)] if mi else [] for s, mi in tmi.items()}
    tpl_alpha = {s: any(leaf(d).endswith("_A") for d in ds) for s, ds in tdeps.items()}
    sets = source_sets(src, texture_dir, remake, src_prefix)
    tpl_skin = {s: bool(mi) and any("Surface_Skin" in n for n in zen.ZenPackage(toc.read(pk[mi]["chunk"])).names)
                for s, mi in tmi.items()}
    slot_map = map_slots(src, tpl["slotNames"], log, tpl_alpha, sets,
                         skin_sources(src, texture_dir), tpl_skin)
    src_slot = [mt["slot"] for mt in src["materials"]]
    src_mat = {mt["slot"]: mt.get("material") or "" for mt in src["materials"]}
    for mt in src["materials"]:
        if mt["slot"] in slot_map: mt["slot"] = slot_map[mt["slot"]]
    log(f"Template {old}: look {look} '{look_name.strip()}' -> {leaf(mesh_pid)} ({len(tpl_bones)} bones)")
    log(f"Mesh   {src['name']}: {src['vertices']:,} vertices, {len(src['sections'])} sections")
    m = build.build(tpl, tpl_bones, src, log=lambda s: None)
    if m["fallbacks"]:
        fb = sorted({x for x, _ in m["fallbacks"]})
        log(f"       {len(fb)} Remake-only bones folded into their parents: "
            + ", ".join(fb[:10]) + (" ..." if len(fb) > 10 else ""))
    rep = physics_report(src, tpl_bones, m["fallbacks"])
    for line in rep["lines"]: log("       " + line)
    new_payload = build.serialise(m)
    chk = modmesh.parse(new_payload)
    assert len(chk["pos"]) == src["vertices"] and len(chk["sections"]) == len(src["sections"])

    # ---------------------------------------------------------- keep set
    meta_pid = next((pid for pid, p in pk.items() if p["name"].endswith("/DA_ModMetaData")), None)
    seeds = [mesh_pid, pda_pid] + ([meta_pid] if meta_pid else [])
    for sp in kept_entry_paths(toc.read(pk[pda_pid]["chunk"]), mesh_name):
        q = by_name.get(sp.split(".")[0].lower())
        if q is not None: seeds.append(q)
    keep = reachable(toc, pk, meta, seeds, skip_names_of={pda_pid})
    dropped = sorted(pk[pid]["name"][len(old_root):] for pid in pk if pid not in keep)

    # ---------------------------------------------------------- textures
    # Each template material the new mesh uses gets the textures of the Remake
    # material(s) mapped onto it. A template texture read by several materials
    # that want different pictures (Integrade's Skin and BodyB both read
    # BodyB_*) is copied under a new name and the material is pointed at the copy.
    jobs = {}        # target leaf -> (remake texture name, spec)
    clones = {}      # new leaf -> (template texture pid, new package path)
    retarget = {}    # material pid -> {old texture pkg: new texture pkg}
    tri_of = [0] * len(src["materials"])
    for s in src["sections"]: tri_of[s["material"]] += s.get("triangles", s.get("numTriangles", 0))
    by_slot = {}     # template slot -> [(tris, set, how, remake slot)]
    for i, mt in enumerate(src["materials"]):
        # stubs (parts the mod hid by shrinking them) don't decide any texture
        if tri_of[i] > STUB_TRIS: by_slot.setdefault(mt["slot"], []).append((tri_of[i],) + sets[i] + (src_slot[i],))
    def default(d, srcsuf):
        """Name-based replacement, as the Remake game would apply it: the mod's
        <prefix>_<part>_<suffix> replaces the template's <char>_<part>_<suffix>."""
        lf = leaf(d)
        if DETAIL.match(lf): return lf if lf in remake else None
        m = DST_TEX.match(lf)
        if not m or not m.group(1).startswith(char): return None
        n = f"{src_prefix}{m.group(1)[len(char):]}_{srcsuf}"
        return n if n in remake else None
    wants = {}       # texture pid -> {material pid: (remake name, spec) | None}
    weight = {}
    for slot, users in by_slot.items():
        mi = tmi.get(slot)
        if mi is None: continue
        users.sort(key=lambda u: -u[0])
        tr, S, how, first = users[0]
        major = [u for u in users if u[0] >= 0.01 * sum(tri_of)]
        if len({tuple(sorted(u[1].items())) for u in major if u[1]}) > 1:   # an unknown (vanilla) set is no conflict
            log(f"Warning: {', '.join(u[3] for u in major)} share the template's {slot} material but use "
                f"different textures; {first}'s are used")
        if S: log(f"Material {slot:<22} <- {first} ({how})")
        weight[mi] = sum(u[0] for u in users)
        # The mod's own material without an opacity mask, or a borrowed template
        # material: the template's mask would cut holes in the wrong places.
        borrowed = slot_part(slot).lower() not in (slot_part(first).lower(),
                                                    slot_part(mat_leaf(src_mat.get(first, ""))).lower())
        opaque = bool(S) and "A" not in S and (how.startswith("material") or borrowed)
        # A texture set of the mod's own (IronBull_*, PlugsuitA_*), not named like the
        # character's: a map it lacks must not fall back to the template's picture,
        # whose layout belongs to other UVs. It gets a flat fill of that map's average.
        own = [v for k, v in S.items() if k != "DN"]
        # A set read from a real material is complete: what it lacks is missing, not vanilla.
        custom = bool(own) and (borrowed or how.startswith("material") or not any(v.startswith(src_prefix + "_") for v in own))
        for d in tdeps[slot]:
            lf = leaf(d)
            if opaque and lf.endswith("_A"):
                wants.setdefault(d, {})[mi] = (OPAQUE, "r"); continue
            m = DST_TEX.match(lf)
            if custom and m and not DETAIL.match(lf) and m.group(2) in FLAT_OK and DST_SRC[m.group(2)][0] not in S:
                wants.setdefault(d, {})[mi] = (FLAT, "r"); continue
            if DETAIL.match(lf):
                n = S.get("DN") or default(d, "N"); w = (n, "rg") if n else None
            else:
                srcsuf, spec = DST_SRC[DST_TEX.match(lf).group(2)]
                n = S.get(srcsuf) or default(d, srcsuf)
                if n and srcsuf == "NB" and not n.endswith("_NB"): n = None
                w = (n, spec) if n else None
            wants.setdefault(d, {})[mi] = w
    taken = {leaf(p).lower() for p in pk}
    for d, ws in wants.items():
        vals = sorted(set(ws.values()), key=lambda v: (v is not None, -sum(weight[m] for m in ws if ws[m] == v)))
        primary = vals[0]           # keep the template's picture in place when anyone still needs it
        if primary is not None: jobs[leaf(d)] = primary
        folder = pk[d]["name"].rsplit("/", 1)[0][len(old_root):]
        for v in vals[1:]:
            dsuf = DST_TEX.match(leaf(d)).group(2) if DST_TEX.match(leaf(d)) else "N"
            stem = (f"{char}_W7_Opaque" if v[0] == OPAQUE else f"{char}_W7_Flat" if v[0] == FLAT else
                    SRC_TEX.match(v[0]).group(1) if SRC_TEX.match(v[0]) else v[0])
            tgt, k = f"{stem}_{dsuf}", 1
            while tgt.lower() in taken: k += 1; tgt = f"{stem}_W7{k}_{dsuf}"
            taken.add(tgt.lower())
            path = root + folder + "/" + tgt
            clones[tgt] = (d, path); jobs[tgt] = v
            for m, w in ws.items():
                if w == v: retarget.setdefault(m, {})[pk[d]["name"].lower()] = path

    # ---------------------------------------------------------- renames
    renames = {p["name"].lower(): root + p["name"][len(old_root):] for p in pk.values()}
    # A path ending in _<number> (the preview pictures, ".../20250628224415_1") is stored
    # in other packages' name tables as its base plus an FName number, so the base must
    # move to the new mod folder too, or DressCode looks for the picture in the template.
    for p in list(pk.values()):
        m = re.match(r"^(.*)_([1-9]\d*)$", p["name"])
        if m and m.group(1).startswith(old_root):
            renames.setdefault(m.group(1).lower(), root + m.group(1)[len(old_root):])
    maps = rename.build_maps(pk, renames)
    pkgid = maps[0]

    def bulks_of(pid, new_pid):
        return [loosepak.copied(toc, i, new_pid) for i in range(toc.n)
                if toc.chunk_ids[i][11] in (3, 4) and int.from_bytes(toc.chunk_ids[i][:8], "little") == pid]

    cache, decoded = {}, {}
    def texture(pid, new_pid, data, tgt):
        name, spec = jobs[tgt]
        dst_fmt = tex.parse(data)["format"]
        if name == OPAQUE:
            mips, how = dds.encode(np.full((128, 128, 4), 255, np.uint8), dst_fmt), "solid white (no mask)"
        elif name == FLAT:
            t = tex.parse(data)
            k = next(i for i, x in enumerate(t["mips"]) if "inline" in x)   # largest mip stored inline
            mp = t["mips"][k]
            px = dds.decode(t["format"], mp["w"], mp["h"], tex.mip_bytes(data, t, k))
            avg = px.reshape(-1, 4).mean(0).round().astype(np.uint8)
            if tgt.endswith("_O"): avg[:] = 255            # no baked occlusion rather than a grey cast
            mips = dds.encode(np.broadcast_to(avg, (128, 128, 4)).copy(), dst_fmt)
            how = "flat fill " + "/".join(str(x) for x in avg[:3]) + " (the mod has no such map)"
        else:
            if name not in decoded: decoded[name] = tex.load_remake(remake[name])
            mips, how = convert_texture(decoded[name], spec, dst_fmt, cap, cache, log)
        z = zen.ZenPackage(data)
        out, bulk, delta = tex.rebuild_rebirth(data, mips, z.export_data_start())
        t0 = tex.parse(data)["start"]
        k = 0; o = z.export_data_start()
        for i, e in enumerate(z.exports):
            if o <= t0 < o + e["size"]: k = i; break
            o += e["size"]
        out = resize_export(out, z, k, delta)
        old_ids = [bytes(toc.chunk_ids[i]) for i in range(toc.n)
                   if toc.chunk_ids[i][11] == 3 and int.from_bytes(toc.chunk_ids[i][:8], "little") == pid]
        cid = new_pid.to_bytes(8, "little") + (old_ids[0][8:] if old_ids else b"\0\0\0\x03")
        log(f"Texture {tgt:<24} <- {name}.{spec:<4} {mips[0][0]}x{mips[0][1]} {dst_fmt[3:]:<5} {how}")
        return out, ([loosepak.fresh(cid, bulk)] if bulk else [])

    order, records = [], {}
    def add(new_pid, name, data_or_chunk, deps, bulks, pid):
        exp, bun, _ = meta.get(pid, (1, 1, []))
        rec = dict(data_or_chunk, name=name, exp=exp, bun=bun, deps=deps, bulks=bulks)
        records[new_pid] = rec; order.append(new_pid)

    other_names = []
    for pid, p in pk.items():
        if pid not in keep: continue
        new_pid = pkgid.get(pid, pid)
        name = renames[p["name"].lower()]
        data = toc.read(p["chunk"])
        r_renames, r_maps = renames, maps
        if pid in retarget:
            r_renames = dict(renames); r_renames.update(retarget[pid])
            objs = {pk[by_name[o]]["name"].lower(): {pk[by_name[o]]["name"].rsplit("/", 1)[-1]: n.rsplit("/", 1)[-1]}
                    for o, n in retarget[pid].items()}
            r_maps = rename.build_maps(pk, r_renames, objs)
        data = rename.rewrite_package(data, p["name"], r_renames, r_maps, fix_arcs=True)
        deps = [r_maps[0].get(d, d) for d in meta.get(pid, (1, 1, []))[2]]
        bulks = None
        if pid == mesh_pid:
            data = splice_export(data, new_payload)
        elif pid == pda_pid:
            data, other_names = edit_mod_data(data, display_name, renames[mesh_name.lower()])
        elif pid == meta_pid:
            data = edit_meta(data, display_name, f"{display_name}: FF7 Remake mod converted by Wardrobe VII "
                                                 f"(rig and materials from {old})")
        elif leaf(pid) in jobs:
            data, bulks = texture(pid, new_pid, data, leaf(pid))
        if bulks is None: bulks = bulks_of(pid, new_pid)
        add(new_pid, name, dict(data=data), deps, bulks, pid)

    for tgt, (spid, nname) in clones.items():
        sname = pk[spid]["name"]
        c_renames = dict(renames); c_renames[sname.lower()] = nname
        objs = {sname.lower(): {leaf(spid): tgt}}
        c_maps = rename.build_maps(pk, c_renames, objs)
        new_pid = cityhash.package_id(nname)
        data = rename.rewrite_package(toc.read(pk[spid]["chunk"]), sname, c_renames, c_maps, objs[sname.lower()], fix_arcs=True)
        data, bulks = texture(spid, new_pid, data, tgt)
        add(new_pid, nname, dict(data=data), [c_maps[0].get(d, d) for d in meta[spid][2]], bulks, spid)

    # ---------------------------------------------------------- write
    mod = os.path.normpath(os.path.join(out_root, new))
    paks = os.path.join(mod, "Content", "Paks", "WindowsNoEditor")
    if os.path.exists(mod): shutil.rmtree(mod)
    utoc = write_container(order, records, paks, f"{new}End-WindowsNoEditor", toc,
                           f"../../../End/Mods/{new}/Content/", root)
    tpak = glob.glob(os.path.join(template_dir, "Content", "Paks", "WindowsNoEditor", "*.pak"))[0]
    # AssetRegistry support is only needed when building a new DressCode plugin. Keep
    # it lazy so physics retrofits, mesh scans and the GUI can run without this optional
    # converter-only dependency being present in the Mesh Patcher library.
    try:
        import registry
    except ModuleNotFoundError as e:
        if e.name == "assetreg":
            raise RuntimeError("The Mesh Patcher library is missing assetreg.py. Reinstall/update the FFVII Rebirth Mesh Patcher library, then retry the conversion.") from e
        raise
    pak, reg_rows = registry.carry_over(tpak, old, new, {r["name"].lower() for r in records.values()},
                                        {nname: pk[spid]["name"].replace(f"/{old}/", f"/{new}/")
                                         for spid, nname in clones.values()})
    open(utoc[:-5] + ".pak", "wb").write(pak)
    log(f"AssetRegistry: {len(reg_rows)} assets registered")
    up = json.load(open(os.path.join(template_dir, f"{old}.uplugin")))
    up.update(FriendlyName=display_name, Description=f"Converted from FF7 Remake ({src['name']}) by Wardrobe VII",
              CreatedBy=f"Wardrobe VII (rig: {up.get('CreatedBy') or old})")
    json.dump(up, open(os.path.join(mod, f"{new}.uplugin"), "w"), indent=2)
    toc.close()
    problems = rename.verify(utoc)
    log(f"Packages {len(order)} ({len(clones)} new texture copies, {len(dropped)} template-only packages left out)")
    if other_names: log(f"Left out the template's other looks: {', '.join(n.strip() for n in other_names)}")
    log("Verify: " + ("OK" if not problems else "; ".join(map(str, problems[:8]))))
    return dict(mod=mod, problems=problems, dropped=dropped, utoc=utoc, physics=rep, look=look_name.strip())


if __name__ == "__main__":
    import argparse
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("template"); a.add_argument("mesh"); a.add_argument("textures"); a.add_argument("out"); a.add_argument("name")
    a.add_argument("--display"); a.add_argument("--cap", type=int, default=DEFAULT_CAP); a.add_argument("--look", default="0")
    x = a.parse_args()
    convert(x.template, x.mesh, x.textures, x.out, x.name, x.display, x.cap, look=x.look)
