"""rb2rm.py -- port a Rebirth character mod back to FF7 Remake.

    port(source, character=None, mesh=None, name=None, out=wardrobe.OUT, install=False, log=print)

source: a Rebirth mod folder (End\\Mods\\X, or any folder holding its .utoc/.ucas), one .utoc,
or a .zip/.rar/.7z download.

Remake has no DressCode, so the costume replaces the character's standard outfit
(PC####_00_<Name>_Standard). What is built, from the user's own vanilla Remake files
(the Remake cache) and the mod:

  mesh      Remake's vanilla PC####_00 package with its LOD list replaced by one LOD holding
            the mod's geometry. Bones the Remake skeleton lacks fold into their nearest
            Remake ancestor. Every Rebirth part goes onto the Remake material that fits it
            (hair on Hair, face on Head, body skin on Skin, clothing on the cloth slots).
  textures  Remake materials read fixed texture names (PC0002_00_BodyA_C ...). The parts that
            land on one texture set are packed into one atlas and their UVs moved to match.
            Rebirth's split maps are folded back: Br -> B, Mr/Mg/Mb -> M.
  output    <output folder>\\<Name>_Remake\\zzz<Name>_P.pak, an uncompressed v4 pak mounted at
            ../../../End/Content/GameContents/ like the community Remake mods.
            Installing copies it to <Remake>\\End\\Content\\Paks\\~mods\\<Name>.
"""
import os, sys, re, glob, json, struct, hashlib, shutil, subprocess, time
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import numpy as np
import convert                                  # puts the Mesh Patcher lib on sys.path
from convert import iostore, zen, rename, conheader, modmesh, tex, dds
import matpack
from meshedit import meshfix
import legacypkg, remakemesh, pakv4, inject
import meshformat
import wardrobe
from wardrobe import WardrobeError

REBIRTH_CACHE = os.environ.get("WARDROBE_REBIRTH_CACHE", os.path.join(wardrobe.ROOT, "rebirth_cache"))
MOUNT = "../../../End/Content/GameContents/"
CAP = 4096
GAP, PAD = 8, 4
MAX_REPEAT = 4.0     # a part's texture may tile this many times before its UVs are clamped
SUF_RM = re.compile(r"_(NB|B|M|C|N|O|A)$")
# Texture names and their maps (game suffixes, painting-tool names, unnamed): see texroles.py
from pkgnames import package_name
from texroles import SUF_RB, CANON, SIZE_TAIL, KEYWORDS, COLOUR_FORMATS, GREY, classify_name as classify_texture, fill_unnamed
FIXED = ("Eye", "Eyelash", "Eyebrow", "Mouth", "Hair", "Head", "Skin")
# Base-game folders a mod borrows from: player outfits, NPCs (NP####), shared parts (Common/Mouth)
GAME_REF = re.compile(rb"/Game/(Character/[A-Za-z]+/[A-Za-z0-9_]+)/(?:Material|Texture)s?/[A-Za-z0-9_/]+")
GAME_FOLDER = re.compile(r"/Game/(Character/[A-Za-z]+/[A-Za-z0-9_]+)/")


# ------------------------------------------------------------------ the Rebirth cache
# Most Rebirth costume mods reuse some of the game's own textures and materials (eyes, hair,
# skin...). A port to Remake needs those pictures, so they are read from the user's own
# Rebirth install into REBIRTH_CACHE: on demand during a port, or ahead of time from the
# Game caches page (cache_rebirth).
def _cache_dir(folder):
    return os.path.join(REBIRTH_CACHE, "End", "Content", *folder.split("/"))


def rebirth_cache_info():
    """{"Character/<kind>/<folder>": (files, bytes)} for every outfit, NPC or shared folder cached."""
    out = {}
    base = os.path.join(REBIRTH_CACHE, "End", "Content", "Character")
    for d in sorted(glob.glob(os.path.join(base, "*", "*"))):
        if not os.path.isdir(d): continue
        fs = [os.path.join(r, f) for r, _, n in os.walk(d) for f in n]
        kind = os.path.basename(os.path.dirname(d))
        if fs: out[f"Character/{kind}/" + os.path.basename(d)] = (len(fs), sum(os.path.getsize(f) for f in fs))
    return out


def standard_folder(character):
    ids = {v: k for k, v in wardrobe.CHARACTERS.items()}
    return f"Character/Player/{ids[character]}_00_{character}_Standard"


def cache_rebirth(folders, log=print):
    """Copy the textures and materials of Rebirth outfit folders ("Character/Player/PC0002_00_Tifa_Standard",
    or a character name for that character's standard outfit) from the Rebirth install into
    REBIRTH_CACHE. Returns {folder: files written}."""
    if not os.path.isfile(wardrobe.READER): raise WardrobeError(f"WardrobeReader is missing: {wardrobe.READER}")
    paks = os.path.join(wardrobe.GAME, "End", "Content", "Paks")
    if not glob.glob(os.path.join(paks, "*.utoc")): raise WardrobeError(f"no Rebirth game files found in {paks}")
    out = {}
    for f in folders:
        if f in wardrobe.CHARACTERS.values(): f = standard_folder(f)
        f = f.strip("/")
        log(f"Caching {f} from your Rebirth install (textures and materials)")
        r = subprocess.run([wardrobe.READER, paks, "rebirth", "extract", f + "/", REBIRTH_CACHE, "/(Material|Texture)/"],
                           capture_output=True, text=True, errors="replace")
        if r.returncode: raise WardrobeError("WardrobeReader extract failed:\n  " + "\n  ".join((r.stderr or r.stdout).strip().splitlines()[-6:]))
        out[f] = r.stdout.count("\n  ")
        log(f"  {out[f]} files")
    return out


def clear_rebirth_cache(folders=None, log=print):
    """Delete cached outfit folders (all of them when folders is None). They are only copies
    of the user's own game files and are read again when needed."""
    for f in (folders or list(rebirth_cache_info())):
        d = _cache_dir(f)
        if os.path.isdir(d) and os.path.normcase(os.path.abspath(d)).startswith(os.path.normcase(os.path.abspath(REBIRTH_CACHE))):
            shutil.rmtree(d); log(f"Removed {d}")


def rebirth_cache_needs(source, log=lambda s: None):
    """Which base-game outfit folders a Rebirth mod borrows textures or materials from.
    Returns dict(folders={folder: cached?}, refs=n, format=meshformat verdict)."""
    import meshformat as mf
    utocs = find_utocs(source, log)
    ship, refs, fmts = set(), {}, []
    for u in utocs:
        toc = iostore.Toc(u)
        try:
            pk = rename.read_packages(toc)
            ship |= {p["name"].lower() for p in pk.values()}
            for p in pk.values():
                raw = toc.read(p["chunk"])
                fmts.append(mf.package_format(raw))
                for m in GAME_REF.finditer(raw):
                    refs.setdefault(m.group(0).decode(), m.group(1).decode())
        finally:
            toc.close()
    need = {}
    for ref, folder in refs.items():
        if ref.lower() in ship: continue
        need.setdefault(folder, 0); need[folder] += 1
    have = rebirth_cache_info()
    return dict(folders={f: f in have for f in need}, refs=sum(need.values()), format=mf.combine(fmts))


# ------------------------------------------------------------------ other installed mods
_INDEX = {}


def installed_roots():
    """Where Rebirth mods are installed: End\\Mods (DressCode) and Content\\Paks\\~mods."""
    g = getattr(wardrobe, "GAME", None)
    if not g: return []
    roots = [os.path.join(g, "End", "Mods"), os.path.join(g, "End", "Content", "Paks", "~mods")]
    return [r for r in roots if os.path.isdir(r)]


def package_index(roots):
    """{package name (lower case): [utoc]} for every container under roots. Only the
    containers' directory indexes are read, so this is quick; it is kept for the session."""
    key = tuple(os.path.normcase(os.path.abspath(r)) for r in roots)
    if key in _INDEX: return _INDEX[key]
    idx = {}
    for r in roots:
        for u in glob.glob(os.path.join(r, "**", "*.utoc"), recursive=True):
            try: toc = iostore.Toc(u)
            except Exception: continue
            try:
                for p in toc.paths.values():
                    n = package_name(toc.mount, p)
                    if n: idx.setdefault(n.lower(), []).append(u)
            finally:
                toc.close()
    _INDEX[key] = idx
    return idx


# ------------------------------------------------------------------ the Rebirth side
class Source:
    """Every package of the mod's containers, plus base-game /Game packages from the Rebirth cache."""

    def __init__(self, utocs, log=print, installed=None):
        """installed: folders of other installed mods to borrow missing packages from (a costume
        can use a material or skin another mod ships, such as a shared nude-skin mod).
        None means the Rebirth install's End\\Mods and ~mods; () turns it off."""
        self.log = log; self.by = {}; self.tocs = []; self.tried = set(); self.images = {}
        self.own = {os.path.normcase(os.path.abspath(u)) for u in utocs}
        self.installed = installed_roots() if installed is None else list(installed)
        self.borrowed = []
        for u in utocs: self._add(u)

    def _add(self, u):
        toc = iostore.Toc(u); pk = rename.read_packages(toc)
        T = dict(toc=toc, pk=pk, meta=conheader.store_meta(toc, pk), res=matpack.object_resolver(toc), path=u)
        T["bulk"] = {}
        for i in range(toc.n):
            cid = bytes(toc.chunk_ids[i])
            if cid[11] in (3, 4): T["bulk"][(int.from_bytes(cid[:8], "little"), cid[11])] = i
        self.tocs.append(T)
        for pid, p in pk.items(): self.by.setdefault(p["name"].lower(), (T, pid))

    def _from_installed(self, name):
        """Load the installed mod container that holds package `name`, if any. -> hit or None"""
        if not self.installed: return None
        for u in package_index(self.installed).get(name.lower(), ()):
            if os.path.normcase(os.path.abspath(u)) in self.own or u in self.tried: continue
            self.tried.add(u)
            try: self._add(u)
            except Exception as e:
                self.log(f"  could not read {u} ({e})"); continue
            self.borrowed.append(u)
            self.log(f"  {name.rsplit('/', 1)[-1]} comes from another installed mod: {os.path.basename(u)}")
            hit = self.by.get(name.lower())
            if hit: return hit
        return None

    def _game_file(self, name, ext):
        f = os.path.join(REBIRTH_CACHE, "End", "Content", *name[len("/Game/"):].split("/")) + ext
        if not os.path.isfile(f) and ext == ".uasset":
            m = GAME_FOLDER.match(name)
            if m and m.group(1) not in self.tried:
                self.tried.add(m.group(1))
                self.log(f"  {m.group(1)} is not in the Rebirth cache yet; reading it from your Rebirth install (once)")
                try: cache_rebirth([m.group(1)], log=lambda s: None)
                except WardrobeError as e: self.log(f"  {e}")
        return f if os.path.isfile(f) else None

    def raw(self, name):
        hit = self.by.get(name.lower())
        if not hit and name.startswith("/Game/"):
            f = self._game_file(name, ".uasset")
            if f: return open(f, "rb").read()
        hit = hit or self._from_installed(name)
        if hit:
            T, pid = hit; return T["toc"].read(T["pk"][pid]["chunk"])
        return None

    def bulk(self, name, optional=False):
        hit = self.by.get(name.lower())
        if not hit and name.startswith("/Game/"):
            f = self._game_file(name, ".uptnl" if optional else ".ubulk")
            if f: return open(f, "rb").read()
            if self._game_file(name, ".uasset"): return None    # the game's own texture, no bulk of that kind
        hit = hit or self._from_installed(name)
        if hit:
            T, pid = hit; i = T["bulk"].get((pid, 4 if optional else 3))
            return None if i is None else T["toc"].read(i)
        return None

    def texture_size(self, name):
        t = self._tex(name)
        return (t["width"], t["height"]) if t else None

    def texture_format(self, name):
        """The pixel format ("PF_BC5" ...) of a texture, or None when name is not a readable texture."""
        t = self._tex(name)
        return t["format"] if t else None

    def _tex(self, name):
        raw = self.raw(name)
        if raw is None: return None
        try: return tex.parse(raw)
        except Exception: return None

    def saturation(self, name):
        """Mean colour saturation (0..1) of a texture, or None when it can't be read."""
        img = self.image(name)
        if img is None: return None
        px = img[::max(1, img.shape[0] // 64), ::max(1, img.shape[1] // 64), :3].reshape(-1, 3).astype(np.float32)
        mx = px.max(1); mn = px.min(1)
        return float(np.mean((mx - mn) / np.maximum(mx, 1)))

    def image(self, name):
        """The largest mip (at most CAP) that is actually present, decoded to RGBA uint8."""
        if name in self.images: return self.images[name]
        img = None
        raw = self.raw(name)
        if raw is not None:
            try:
                t = tex.parse(raw); fmt = t["format"]; bulk = opt = False
                for mp in t["mips"]:
                    w, h = mp["w"], mp["h"]
                    if max(w, h) > CAP: continue
                    if "inline" in mp: data = raw[mp["inline"]:mp["inline"] + mp["size"]]
                    else:
                        if mp["flags"] & 0x800:
                            if opt is False: opt = self.bulk(name, True)
                            b = opt
                        else:
                            if bulk is False: bulk = self.bulk(name)
                            b = bulk
                        if b is None: continue
                        data = b[mp["offset"]:mp["offset"] + mp["size"]]
                    if len(data) != mp["size"] or (fmt in tex.BPP and mp["size"] != tex.mip_size(fmt, w, h)): continue
                    img = dds.decode(fmt, w, h, data); break
            except Exception as e:
                self.log(f"  warning: could not read texture {name} ({e})")
        if img is None: self.log(f"  warning: texture {name} is not available; its part gets a flat fill")
        self.images[name] = img
        return img


def mi_info(src, path, depth=0):
    """dict(path, leaf, rmi, tex={suffix: texture package}) of a Rebirth material instance."""
    leaf = path.rsplit("/", 1)[-1]
    info = dict(path=path, leaf=leaf, rmi="", tex={})
    raw = src.raw(path)
    if raw is None: return info
    names = [n for n in zen.ZenPackage(raw).names if n.startswith("/")]
    hit = src.by.get(path.lower())
    if hit:
        T, pid = hit
        names += [T["pk"][d]["name"] for d in T["meta"].get(pid, ((), (), ()))[2] if d in T["pk"]]
    info["rmi"] = next((n for n in names if "/Renderer/MaterialInstance/" in n), "")
    stems = {}; own = {}; unnamed = []
    for n in names:
        if n.startswith(("/Game/Renderer/", "/Engine/", "/Script/")) or n.lower() == path.lower(): continue
        lf = n.rsplit("/", 1)[-1]
        if lf.startswith("Common_"): continue
        c = classify_texture(lf)
        if not c:
            if n not in unnamed: unnamed.append(n)
            continue
        stems.setdefault(c[0], {}).setdefault(c[1], n)
        # a texture packed in the mod itself beats one borrowed from the game
        own[c[0]] = own.get(c[0], 0) + (n.lower() in src.by)
    # the stem with the most maps first (a Skin MI can name a second, partial set). Sets named
    # the game's way are merged with each other. Maps the mod ships itself are merged too, even
    # under another stem ("Dress_BaseColor" next to "Sweet_Body_N"): the material binds them, so
    # Rebirth draws with them. A borrowed game map is not added to a mod-painted set, because it
    # was painted for a different UV layout.
    first_game_named = True
    order = sorted(stems, key=lambda s: (-len(stems[s]), -own.get(s, 0)))
    for i, st in enumerate(order):
        game_named = all(SUF_RB.search(v.rsplit("/", 1)[-1]) for v in stems[st].values())
        if not i: first_game_named = game_named
        for k, v in stems[st].items():
            if i and not (game_named and first_game_named) and v.lower() not in src.by: continue
            info["tex"].setdefault(k, v)
    info["painted"] = bool(order) and not first_game_named
    # Textures named after what they show ("body", "cow_fix") carry no map suffix: place them
    # by pixel format (and colour) so a costume whose names say nothing still keeps its pictures.
    if unnamed and ("C" not in info["tex"] or "N" not in info["tex"]):
        info["tex"], info["notes"] = fill_unnamed(info["tex"], unnamed, src.texture_format,
                                                  lambda n: n.lower() in src.by, src.saturation)
    # "_A" is the game's alpha mask (BC4), but some exports use it for albedo: a coloured "_A"
    # texture in a colour format is the colour map when nothing else is
    a_ = info["tex"].get("A")
    if "C" not in info["tex"] and a_ and src.texture_format(a_) in COLOUR_FORMATS and (src.saturation(a_) or 0) >= GREY:
        info["tex"]["C"] = a_
        info.setdefault("notes", []).append(f"{a_.rsplit('/', 1)[-1]} has colour in it; used as the colour map too")
    # A material instance that sets only some maps inherits the rest from its parent ("Head_nude"
    # sets the AO map and takes colour, normal and roughness from the game's PC0002_09_Head).
    c = info["tex"].get("C")
    if depth < 3 and (c is None or SUF_RB.search(c.rsplit("/", 1)[-1])):
        for n in unnamed:
            if src.texture_format(n) is not None or n.startswith("/Game/Renderer/"): continue
            parent = mi_info(src, n, depth + 1)
            got = [k for k, v in parent["tex"].items() if k not in info["tex"]]
            for k in got: info["tex"][k] = parent["tex"][k]
            if got:
                info.setdefault("notes", []).append(f"{', '.join(sorted(got))} from the parent material {n.rsplit('/', 1)[-1]}")
                info["rmi"] = info["rmi"] or parent["rmi"]
            if "C" in info["tex"]: break
    return info


def role_of(leaf, rmi="", alpha=False, slot=""):
    l = leaf.lower(); r = rmi.lower(); sl = (slot or "").lower()
    # the game's eye shader, or a mesh slot named for the eyes (some mods give the eyes a
    # material with another name, even the eyelash one)
    if re.search(r"rmi_surface_eye(_|$)", r): return "Eye"
    if (sl and sl != l and "eye" in l and re.search(r"(^|_)eye(s|ball)?($|_|\d)", sl)
            and "lash" not in sl and "brow" not in sl): return "Eye"
    if "eyelash" in l: return "Eyelash"
    if "eyebrow" in l: return "Eyebrow"
    if re.search(r"(^|_)eye(s|ball)?($|_|\d)", l) or re.search(r"(^|[a-z_])eye\d*$", l): return "Eye"
    if any(k in l for k in ("mouth", "teeth", "tongue")): return "Mouth"
    # a see-through film over the eyes or glasses (Rebirth's glass shaders): Remake has no such
    # material, so it goes on the alpha-tested slot fully transparent instead of painting over the eyes
    if "/surface/rmi_surface_glass" in r or r.rsplit("/", 1)[-1].startswith("rmi_surface_glass"): return "glass"
    accessory = re.search(r"acc|tie|band|clip|pin|ornament|ribbon|phone|gear|wear", l)
    if "hair" in r or ("hair" in l and not accessory): return "Hair"
    if re.search(r"(^|_)(head|face)", l) and "acc" not in l: return "Head"
    if "skin" in r and re.search(r"head|face", l) and not accessory: return "Head"     # CelesHead, CustomHead
    if "skin" in r and re.search(r"(^|_)(head|face)($|_|\d)", sl): return "Head"       # a make-up layer in the head slot
    if "skin" in r or re.search(r"(^|_)skin", l): return "Skin"
    return "alpha" if alpha else "cloth"


def find_utocs(source, log):
    source = os.path.abspath(source)
    if not os.path.exists(source): raise WardrobeError(f"not found: {source}")
    if source.lower().endswith(".utoc"): return [source]
    if os.path.isdir(source):
        u = glob.glob(os.path.join(source, "**", "*.utoc"), recursive=True)
        if not u: raise WardrobeError(f"no .utoc found in {source} (a Rebirth mod has .utoc/.ucas files)")
        return sorted(u)
    if source.lower().endswith(wardrobe.ARCHIVES):
        h = hashlib.md5(f"{source}{os.path.getsize(source)}{os.path.getmtime(source)}".encode()).hexdigest()[:8]
        work = os.path.join(wardrobe.CACHE, "rb_" + re.sub(r"\W+", "_", os.path.splitext(os.path.basename(source))[0])[:40] + "_" + h)
        if not os.path.isfile(os.path.join(work, "staged.ok")):
            shutil.rmtree(work, ignore_errors=True)
            log(f"Extracting {os.path.basename(source)}")
            wardrobe.extract_archive(source, work, log)
            open(os.path.join(work, "staged.ok"), "w").write(source)
        return find_utocs(work, log)
    raise WardrobeError(f"{source} is not a Rebirth mod folder, .utoc or archive")


def mesh_payload(raw):
    zz = zen.ZenPackage(raw)
    k = max(range(len(zz.exports)), key=lambda i: zz.exports[i]["size"])
    z, pay = convert.export_payload(raw, k)
    try: old = meshformat.payload_format(pay) == meshformat.OLD
    except Exception: old = False
    if old: pay = meshfix.convert_payload(pay)[0]         # a pre-1.005 mod: read it as the current layout
    return z, modmesh.parse(pay)


VARIANT = re.compile(r"_(Condition|Wet|Dirty)\d*$", re.I)


def find_mesh(src, want=None, log=print):
    """(package name, zen, parsed mesh, raw) of the costume's skeletal mesh."""
    cands = []
    for T in src.tocs:
        for pid, p in T["pk"].items():
            raw = T["toc"].read(p["chunk"])
            if b"SkeletalMeshData" in raw[:200000]:
                try: cands += [mp for _, mp in convert.template_looks(raw)]
                except Exception: pass
    seen = []
    for T in src.tocs:
        for pid, p in T["pk"].items():
            if p["name"] not in cands: cands.append(p["name"])
    best = None
    for name in cands:
        if name in seen: continue
        seen.append(name)
        if want and want.lower() not in name.lower(): continue
        raw = src.raw(name)
        if raw is None or b"SkeletalMesh" not in raw[:100000]: continue
        try: z, m = mesh_payload(raw)
        except Exception: continue
        # the costume itself, not its dirty/wet look (those swap every material for a shared overlay)
        rank = (not VARIANT.search(name), len(m["pos"]))
        if best is None or rank > best[4]: best = (name, z, m, raw, rank)
    if best is None:
        raise WardrobeError("no skeletal mesh this tool can read was found in the mod" + (f" matching {want!r}" if want else ""))
    return best[:4]


# ------------------------------------------------------------------ the Remake side
def remake_target(pc):
    base = os.path.join(wardrobe.REMAKE_CACHE, "End", "Content", "GameContents", "Character", "Player")
    for d in sorted(glob.glob(os.path.join(base, f"{pc}_00_*_Standard"))):
        ua = os.path.join(d, "Model", f"{pc}_00.uasset")
        if os.path.isfile(ua) and os.path.isfile(ua[:-6] + "uexp"): return d, ua
    raise WardrobeError(f"{wardrobe.CHARACTERS.get(pc, pc)} is not in your Remake cache; cache it first (Remake cache tab)")


def remake_slots(folder, P, m):
    """[dict(index, mi, role, set=stem or None, tex={suffix: name})] for the vanilla Remake mesh."""
    d = m["d"]; out = []
    for i in range(m["nmat"]):
        imp = struct.unpack_from("<i", d, m["mat_at"] + 4 + 36 * i)[0]
        mi = P.imports[-imp - 1]["name"] if imp < 0 else f"slot{i}"
        stems = {}
        f = os.path.join(folder, "Material", mi + ".uasset")
        if os.path.isfile(f):
            for t in legacypkg.Pkg(open(f, "rb").read()).imports:
                if t["class"] != "Texture2D" or t["name"].startswith("Common_"): continue
                mm = SUF_RM.search(t["name"])
                if mm: stems.setdefault(t["name"][:mm.start()], {})[mm.group(1)] = t["name"]
        st = max(stems, key=lambda s: len(stems[s])) if stems else None
        tx = stems.get(st, {})
        out.append(dict(index=i, mi=mi, set=st, tex=tx, role=role_of(mi, "", "A" in tx)))
    return out


def remake_bones(P, m):
    d = m["d"]; o = m["mat_at"] + 4 + m["nmat"] * 36
    n = struct.unpack_from("<I", d, o)[0]
    names = remakemesh.bone_names(m, P.names)
    parents = [struct.unpack_from("<i", d, o + 4 + 12 * i + 8)[0] for i in range(n)]
    return names, parents


def remake_world(m, parents):
    """Bind-pose world positions of the Remake mesh's bones."""
    d = m["d"]; n = len(parents); o = m["mat_at"] + 4 + m["nmat"] * 36 + 4 + 12 * n + 4
    pose = [list(struct.unpack_from("<10f", d, o + 40 * i)) for i in range(n)]
    return np.array([w[1] for w in inject.world([dict(parent=p) for p in parents], pose)])


PHYS = re.compile(r"_Phy$", re.I)


def simulated(folder, pc, rnames):
    """Indices of the Remake bones the outfit's physics asset (BNM) moves."""
    f = os.path.join(folder, "Model", f"{pc}_00_BNM.uexp")
    blob = open(f, "rb").read() + open(f[:-4] + "uasset", "rb").read() if os.path.isfile(f) else b""
    return [i for i, n in enumerate(rnames) if PHYS.search(n) and n.encode() in blob]


def physics_targets(rbb, rworld, rnames, sim, wremake, used, max_dist=18.0):
    """Rebirth-only bones that swing (physics chains: names ending _Phy, or anything below
    one) are moved onto the nearest bone the Remake outfit simulates, so cloth, hair and
    body movement keeps moving in Remake instead of freezing onto the hips.
    Returns {rebirth bone index: remake bone index}."""
    rix = {n.lower(): i for i, n in enumerate(rnames)}
    rphys = np.array(sim, np.int64)
    if not len(rphys): return {}
    def swings(i):
        while i >= 0:
            if PHYS.search(rbb[i]["name"]): return True
            i = rbb[i]["parent"]
        return False
    out = {}
    for i in used:
        n = rbb[i]["name"]
        if n.lower() in rix or not swings(i): continue
        side = n[:2] if n[:2] in ("L_", "R_") else None
        pool = rphys if side is None else rphys[[not rnames[j].startswith("R_" if side == "L_" else "L_") for j in rphys]]
        if not len(pool): continue
        dist = np.linalg.norm(wremake[pool] - rworld[i], axis=1)
        k = int(np.argmin(dist))
        if dist[k] <= max_dist: out[i] = int(pool[k])
    return out


# ------------------------------------------------------------------ atlas
def _axis(n_out, u0, u1, size, start):
    """Source sample positions for n_out output pixels covering [u0, u1] (wrapping)."""
    t = u0 + (np.arange(n_out) + 0.5 - start) / max(1e-9, n_out - 2 * start) * (u1 - u0)
    s = t * size - 0.5
    i0 = np.floor(s).astype(np.int64); f = (s - i0).astype(np.float32)
    return i0 % size, (i0 + 1) % size, f


def sample(img, u0, u1, v0, v1, w, h, pad):
    """Bilinear resample of img's [u0,u1]x[v0,v1] (UV units, wrapping) into (h+2pad, w+2pad)."""
    H, W = img.shape[:2]
    x0, x1, fx = _axis(w + 2 * pad, u0, u1, W, pad)
    y0, y1, fy = _axis(h + 2 * pad, v0, v1, H, pad)
    out = np.empty((len(y0), len(x0), img.shape[2]), np.uint8)
    for a in range(0, len(y0), 256):
        b = min(len(y0), a + 256)
        rows = img[y0[a:b]].astype(np.float32) * (1 - fy[a:b, None, None]) + img[y1[a:b]].astype(np.float32) * fy[a:b, None, None]
        out[a:b] = np.clip(rows[:, x0] * (1 - fx[None, :, None]) + rows[:, x1] * fx[None, :, None] + 0.5, 0, 255).astype(np.uint8)
    return out


def _skyline(rects, canvas):
    """Bottom-left skyline packing; -> [(x, y)] inside corners, or None if they do not fit."""
    sky = np.zeros(canvas, np.int64); pos = [None] * len(rects)
    for i in sorted(range(len(rects)), key=lambda i: (-rects[i][1], -rects[i][0])):
        W, H = rects[i][0] + 2 * PAD + GAP, rects[i][1] + 2 * PAD + GAP
        if W - GAP > canvas: return None
        best = None
        for x in range(0, canvas - W + GAP + 1, 4):
            y = int(sky[x:x + W].max())
            if y + H - GAP <= canvas and (best is None or y < best[1]): best = (x, y)
        if best is None: return None
        x, y = best; sky[x:x + W] = y + H; pos[i] = (x + PAD, y + PAD)
    return pos


def pack(sizes, canvas):
    """Pack (w, h) rects into a canvas x canvas square at the largest common scale that fits.
    -> (scale, [(w, h)], [(x, y)]) with x, y the inside corner (padding is around it)."""
    rs = lambda s: [(max(4, int(w * s)), max(4, int(h * s))) for w, h in sizes]
    if _skyline(rs(1.0), canvas): return 1.0, rs(1.0), _skyline(rs(1.0), canvas)
    lo, hi = 0.0, 1.0
    for _ in range(14):
        mid = (lo + hi) / 2
        if _skyline(rs(mid), canvas): lo = mid
        else: hi = mid
    pos = _skyline(rs(lo), canvas)
    if not pos: raise WardrobeError("could not fit the texture atlas")
    return lo, rs(lo), pos


def pow2(n, cap=CAP):
    p = 4
    while p < n and p < cap: p *= 2
    return p


def vanilla_avg(folder, name):
    f = os.path.join(folder, "Texture", name + ".uexp")
    t = tex.load_remake(f)
    w, h, data = next((mp for mp in t["mips"] if max(mp[0], mp[1]) <= 64), t["mips"][-1])
    img = dds.decode(t["format"], w, h, data)
    return t, img.reshape(-1, 4).mean(0)


def painted_m(m):
    """Metallic/roughness from a painting tool (Substance and the like), reshaped to look in
    Remake the way the costume looks in Rebirth. Those exports often give whole cloth panels
    a mid metallic value (a satin look) that Rebirth's wide surface materials soften, while
    Remake's shader turns it into polished silver. Only near-full metal (trims, jewellery)
    stays metal; everything else becomes cloth, at least as rough as the game's own cloth."""
    m = m.copy()
    metal = m[..., 0] >= 224
    m[..., 0] = np.where(metal, m[..., 0], 0)
    m[..., 1] = np.where(metal, m[..., 1], np.maximum(m[..., 1], 170))
    return m


def cell_pixels(src, cell, suf, region, rect, pad):
    """RGBA block for one atlas cell and one Remake map, or None to keep the background."""
    u0, u1, v0, v1 = region; w, h = rect
    def get(k):
        n = cell["tex"].get(k)
        img = src.image(n) if n else None
        return None if img is None else sample(img, u0, u1, v0, v1, w, h, pad)
    shape = (h + 2 * pad, w + 2 * pad, 4)
    if suf == "C": return get("C")
    if suf == "NB": return get("NB")
    if suf == "N":
        n = get("N"); out = np.empty(shape, np.uint8); out[...] = (128, 128, 255, 255)
        if n is not None: out[..., :2] = n[..., :2]
        return out
    if suf == "B":
        b = get("Br")
        if b is None: return None
        out = np.empty(shape, np.uint8); out[..., :3] = b[..., :1]; out[..., 3] = 255; return out
    if suf == "A" and cell.get("glass"):
        out = np.zeros(shape, np.uint8); out[..., 3] = 255; return out
    if suf in ("O", "A"):
        o = get(suf); out = np.full(shape, 255, np.uint8)
        if o is not None: out[..., :3] = o[..., :1]
        return out
    if suf == "M":
        ch = [get(k) for k in ("Mr", "Mg", "Mb")]
        if all(c is None for c in ch): return None
        out = np.zeros(shape, np.uint8); out[..., 3] = 255
        for i, c in enumerate(ch):
            # metallic, roughness, and the third channel (near white in the game's maps)
            if c is not None: out[..., i] = c[..., 0]
            else: out[..., i] = (0, 160, 245)[i]
        if cell.get("painted"):
            out[...] = painted_m(out)
        return out
    return None


# ------------------------------------------------------------------ checks
SMALL_PART = 0.02     # parts under 2% of the triangles (stubs, lashes) may stay untextured
NO_ATLAS = ("Mouth",) # Remake keeps the shared mouth textures


def untextured_parts(parts):
    """Visible parts whose textures were not found: they would come out as a flat colour."""
    total = sum(p["tris"] for p in parts) or 1
    return [p for p in parts if not p["tex"] and p["role"] not in NO_ATLAS and p["tris"] >= SMALL_PART * total]


def read_parts(src, raw, rb, z):
    """One dict per mesh material: slot, material path, role, textures found, triangles."""
    res = {}
    for T in src.tocs: res.update(T["res"])
    mslots = matpack.material_slots(raw)
    snames = inject.slot_names(rb, z.names)
    parts = []
    for i in range(len(rb["materials"])):
        path = None
        if i < len(mslots):
            r = res.get(mslots[i][1])
            if r: path = r[0]
        info = mi_info(src, path) if path else dict(path=None, leaf=snames[i] if i < len(snames) else f"mat{i}", rmi="", tex={})
        info["slot"] = snames[i] if i < len(snames) else info["leaf"]
        info["role"] = role_of(info["leaf"] if path else info["slot"], info["rmi"], "A" in info["tex"], info["slot"])
        if info["role"] == "Eye" and re.search(r"eyelash|eyebrow", info["leaf"], re.I):
            info["tex"] = {}               # the eyelash/eyebrow material on the eyes: Remake's own eye is kept
        info["tris"] = sum(s["triangles"] for s in rb["sections"] if s["material"] == i)
        c = info["tex"].get("C")
        info["key"] = c or (info["path"] if info["tex"] else None)
        sz = src.texture_size(c) if c else None
        info["area"] = (sz[0] * sz[1]) if sz else 0
        info["mat"] = i
        parts.append(info)
    return parts


def lod0_material_map(rb, names):
    """LOD 0's LODMaterialMap from the mesh's LODInfo (section k -> material index), or [] when
    the mesh has none. The engine draws section k with LODMaterialMap[k] when that is a valid
    material index, otherwise with the section's own; unused entries hold values like 65535."""
    props = rb.get("props") or b""
    try:
        key = struct.pack("<II", names.index("LODMaterialMap"), 0)
        arr, intp = names.index("ArrayProperty"), names.index("IntProperty")
    except ValueError:
        return []
    o = props.find(key)
    while o >= 0:
        try:
            if (struct.unpack_from("<I", props, o + 8)[0] == arr and struct.unpack_from("<I", props, o + 24)[0] == intp):
                n = struct.unpack_from("<I", props, o + 33)[0]
                if 0 <= n <= 4096:
                    return list(struct.unpack_from(f"<{n}i", props, o + 37))
        except struct.error:
            return []
        o = props.find(key, o + 1)
    return []


def apply_material_map(rb, names):
    """Give each LOD 0 section the material the engine really draws it with (see lod0_material_map).
    Returns the number of sections changed."""
    lmm = lod0_material_map(rb, names)
    n, changed = len(rb["materials"]), 0
    for k, sec in enumerate(rb["sections"]):
        if k < len(lmm) and 0 <= lmm[k] < n and lmm[k] != sec["material"]:
            sec["material"] = lmm[k]; changed += 1
    return changed


def stray_materials(rb):
    """Material numbers that sections use but the mesh's material list doesn't have."""
    n = len(rb["materials"])
    return sorted({sec["material"] for sec in rb["sections"] if not 0 <= sec["material"] < n})


def has_geometry(rb, mat):
    return any(sec["material"] == mat and sec["vertices"] and sec["triangles"] for sec in rb["sections"])


def inspect(source, mesh=None, log=lambda s: None):
    """What a port of this Rebirth mod would use, without building anything:
    dict(mesh, character pc, parts=[...], untextured=[slot], problems=[text])."""
    src = Source(find_utocs(source, log), log)
    try:
        mname, z, rb, raw = find_mesh(src, mesh, log)
        apply_material_map(rb, list(z.names))
        problems = []
        if rb["swVariable"]: problems.append("variable skin weights (not supported yet)")
        pcs = re.findall(r"PC(\d{4})", mname) or re.findall(r"/Game/Character/Player/PC(\d{4})_", "\n".join(z.names))
        pc = ("PC" + max(set(pcs), key=pcs.count)) if pcs else None
        weapon = re.search(r"(^|/)WE\d{4}", mname) or (pc not in wardrobe.CHARACTERS and re.search(r"/WE\d{4}", "\n".join(z.names)))
        if weapon or pc not in wardrobe.CHARACTERS:
            what = "a weapon, not a costume" if weapon else "not one of Remake's playable characters"
            return dict(mesh=mname, pc=pc, parts=[], untextured=[], problems=[], skipped=what)
        parts = read_parts(src, raw, rb, z)
        stray = stray_materials(rb)
        if stray:
            problems.append(f"parts use material number(s) {', '.join(map(str, stray))}, which the mesh doesn't list; "
                            "the port gives them the main part's textures")
        un = untextured_parts(parts)
        problems += [f"{p['slot']} ({p['tris']} tris, material {p['leaf']}) has no readable textures" for p in un]
        return dict(mesh=mname, pc=pc, parts=parts, untextured=[p["slot"] for p in un], problems=problems)
    finally:
        for T in src.tocs: T["toc"].close()


def check_all(folders, log=print):
    """inspect() every Rebirth costume under the given folders (End\\Mods, ~mods, downloads).
    Returns {mod folder: problems or error}; an empty list means it ports cleanly."""
    found = []
    for f in folders:
        for u in sorted(glob.glob(os.path.join(f, "**", "*.utoc"), recursive=True)):
            d = os.path.dirname(u)
            if d not in found: found.append(d)
    if not os.path.isfile(wardrobe.READER):
        log(f"Note: WardrobeReader is missing ({wardrobe.READER}), so textures a costume borrows from the "
            "base game can only be read if they are already in the Rebirth cache")
    out = {}
    for d in found:
        try:
            r = inspect(d)
            if r.get("skipped"):
                out[d] = []; log(f"N/A   {d}  [{r['mesh'].rsplit('/', 1)[-1]}] {r['skipped']}"); continue
            out[d] = r["problems"]
            log(("OK    " if not r["problems"] else "ISSUE ") + f"{d}  [{r['mesh'].rsplit('/', 1)[-1]}]")
            for p in r["problems"]: log(f"        {p}")
        except WardrobeError as e:
            out[d] = [f"skipped: {e}"]; log(f"SKIP  {d}  ({e})")
        except Exception as e:
            out[d] = [f"error: {type(e).__name__}: {e}"]; log(f"ERROR {d}  ({type(e).__name__}: {e})")
    return out


# ------------------------------------------------------------------ the port
OUTPUT_MODES = {
    "standard": "Standard: replaces the character's standard outfit",
    "outfit_manager": "Standard, with Outfit Manager bust physics (Nexus FF7 Remake mod 2289)",
}
CHEST = re.compile(r"^(C_Spine_[a-d]|[LR]_(Bust|Breast|Pectoral)\w*)$", re.I)


def remake_bust_layer(B, W, pos, bust, rnames, rworld, log=print):
    """Weight the chest to Remake's bust chain the way Remake's own outfits are (see
    bustphysics.remake_layer). Returns vertices on the layer."""
    import bustphysics
    chest = {i for i, n in enumerate(rnames) if CHEST.match(n) and i not in bust.values()}
    moved, n_ = bustphysics.remake_layer(B, W, pos, bust, rnames, rworld, chest)
    if moved:
        log(f"Bust physics: {moved} vertices had Rebirth bust weights; moved to the chest so "
            "Remake's bust physics does not drag the chest down")
    log(f"Bust physics: {n_} vertices follow Remake's bust bones")
    return n_


def port(source, character=None, mesh=None, name=None, out=wardrobe.OUT, install=False, log=print, mode="standard"):
    if mode not in OUTPUT_MODES: raise WardrobeError(f"unknown Remake output mode {mode!r}")
    wardrobe.ensure_texconv(log)
    t0 = time.time()
    utocs = find_utocs(source, log)
    log("Reading " + ", ".join(os.path.basename(u) for u in utocs))
    src = Source(utocs, log)
    mname, z, rb, raw = find_mesh(src, mesh, log)
    remapped = apply_material_map(rb, list(z.names))
    if remapped: log(f"Materials: {remapped} section(s) use another material than their own number (the mesh's LOD material map)")
    nv = len(rb["pos"])
    log(f"Mesh {mname}: {nv} vertices, {len(rb['indices']) // 3} triangles, {len(rb['sections'])} sections")
    if rb["swVariable"]: raise WardrobeError("this mesh uses variable skin weights, which the port does not handle yet")
    # character
    pcs = re.findall(r"PC(\d{4})", mname) or re.findall(r"/Game/Character/Player/PC(\d{4})_", "\n".join(z.names))
    pc = None
    if character:
        ids = {v.lower(): k for k, v in wardrobe.CHARACTERS.items()}
        pc = ids.get(character.lower())
        if not pc: raise WardrobeError(f"Remake has no player id for {character}")
    elif pcs:
        pc = "PC" + max(set(pcs), key=pcs.count)
    if pc not in wardrobe.CHARACTERS: raise WardrobeError("could not tell which character this is; pass --character")
    char = wardrobe.CHARACTERS[pc]
    log(f"Character {char} ({pc}): replacing Remake's standard outfit")
    folder, ua = remake_target(pc)
    P = legacypkg.Pkg(open(ua, "rb").read()); vexp = open(ua[:-6] + "uexp", "rb").read()
    vm = remakemesh.parse(vexp)
    slots = remake_slots(folder, P, vm)
    rnames, rparents = remake_bones(P, vm)
    bust = None
    if mode == "outfit_manager":
        import bustphysics
        names6 = bustphysics.bone_names()
        if bustphysics.has_bones(rnames):
            bust = {n: rnames.index(n) for n in names6}
            log(f"Bust physics: {char}'s Remake skeleton already has the Outfit Manager bust bones; using them")
        else:
            bust = bustphysics.add_bones(vm, dict(zip(names6, P.add_names(names6))), rnames, rparents)
            log("Bust physics: added " + ", ".join(names6) + " (Outfit Manager layout)")
    if bust is None:
        # Remake's own rig may already carry the bust chain (Tifa's does): the port then uses
        # Remake's bust weighting too, see remake_bust_layer()
        import bustphysics
        try:
            if bustphysics.has_bones(rnames): bust = {n: rnames.index(n) for n in bustphysics.bone_names()}
        except ValueError:
            pass
    rworld = remake_world(vm, rparents)

    # --- Rebirth parts
    parts = read_parts(src, raw, rb, z)
    stray = stray_materials(rb)
    if stray:
        main = max(parts, key=lambda p: p["tris"])
        for sec in rb["sections"]:
            if sec["material"] in stray: sec["material"] = main["mat"]
        main["tris"] = sum(x["triangles"] for x in rb["sections"] if x["material"] == main["mat"])
        log(f"Warning: parts use material number(s) {', '.join(map(str, stray))}, which the mesh doesn't list; "
            f"they get {main['slot']}'s textures")

    # --- map parts onto Remake slots
    by_role = {}
    for s in slots: by_role.setdefault(s["role"], []).append(s)
    load = {}
    def add_load(p, s):
        if s["set"] and p["key"]:
            keys = load.setdefault(s["set"], {})
            keys[p["key"]] = p["area"] or 1 << 20
    assign = {}
    for p in parts:
        r = p["role"]
        if r == "Eyebrow" and "Eyebrow" not in by_role: r = "Hair"
        if r in FIXED and r in by_role:
            assign[p["mat"]] = by_role[r][0]; add_load(p, by_role[r][0])
    rest = sorted((p for p in parts if p["mat"] not in assign), key=lambda p: -(p["area"] or 0))
    for p in rest:
        group = [s for s in by_role.get("alpha", []) if s["set"]] if p["role"] in ("alpha", "glass") else []
        group = group or [s for s in by_role.get("cloth", []) if s["set"]] or [s for s in slots if s["set"]]
        if not group: raise WardrobeError("the Remake mesh has no material this part can use")
        # a part whose texture is already in a set stays with it
        s = next((s for s in group if p["key"] and p["key"] in load.get(s["set"], {})), None)
        s = s or min(group, key=lambda s: (sum(load.get(s["set"], {}).values()), s["index"]))
        assign[p["mat"]] = s; add_load(p, s)
    for p in parts:
        s = assign[p["mat"]]
        log(f"  {p['slot']:<34} {p['tris']:>7} tris  {p['role']:<7} -> {s['mi']}" + ("" if p["tex"] else "  (no textures found)"))
        for n in p.get("notes", ()): log(f"      {n}")
    untextured = untextured_parts(parts)
    for p in untextured:
        log(f"Warning: {p['slot']} ({p['tris']} triangles) has no textures the port could read; it will be a flat colour in Remake")

    # --- atlases, one per Remake texture set
    uv = rb["uv"].astype(np.float32).copy()
    uv0 = uv[:, 0].copy()
    idx = np.asarray(rb["indices"], np.int64)
    sets = {}
    for p in parts:
        s = assign[p["mat"]]
        if not has_geometry(rb, p["mat"]): continue      # a listed material no part of the mesh uses
        if p["role"] == "Eye" and not p["tex"]: continue  # nothing usable: Remake's own eye texture stays
        if s["set"] and s["role"] != "Mouth": sets.setdefault(s["set"], dict(tex={}, parts=[]))["parts"].append(p)
    for s in slots:  # slots sharing a set (BodyA and Earring) read different maps of it
        if s["set"] in sets:
            for k, v in s["tex"].items(): sets[s["set"]]["tex"].setdefault(k, v)
    files = {}
    rel = "Character/Player/" + os.path.basename(folder) + "/"
    for st, S in sets.items():
        cells = {}
        for p in S["parts"]:
            cl = cells.setdefault(p["key"], dict(tex=p["tex"], painted=p.get("painted", False), glass=True, mats=[]))
            cl["mats"].append(p["mat"]); cl["glass"] = cl["glass"] and p["role"] == "glass"
        keys = list(cells)
        secs_of = lambda c: [s for s in rb["sections"] if s["material"] in c["mats"] and s["vertices"]]
        if len(keys) == 1 and keys[0] is not None:
            c = cells[keys[0]]
            ims = [src.texture_size(n) for n in c["tex"].values()]
            ims = [x for x in ims if x]
            W = pow2(max(x[0] for x in ims)); H = pow2(max(x[1] for x in ims))
            layout = {keys[0]: ((0.0, 1.0, 0.0, 1.0), (W, H), (0, 0), 0)}
            canvas = (W, H)
            log(f"Texture set {st}: 1 part texture, {W}x{H}, UVs unchanged")
        else:
            regions, sizes = {}, []
            for k in keys:
                c = cells[k]
                if k is None:
                    regions[k] = (0.0, 1.0, 0.0, 1.0); sizes.append((16, 16)); continue
                vs = np.concatenate([np.arange(s["baseVertex"], s["baseVertex"] + s["vertices"]) for s in secs_of(c)])
                tri = np.concatenate([idx[s["baseIndex"]:s["baseIndex"] + 3 * s["triangles"]] for s in secs_of(c)]).reshape(-1, 3)
                tile = np.zeros((nv, 2), np.float32)
                if len(tri):
                    cen = np.floor(uv0[tri].mean(1))
                    for j in range(3): tile[tri[:, j]] = cen
                uv0[vs] -= tile[vs]
                lo = uv0[vs].min(0); hi = uv0[vs].max(0)
                span = (hi - lo).max()
                if span > MAX_REPEAT:
                    log(f"  note: {cells[k]['tex'].get('C', k)} repeats {span:.0f} times across its UVs; clamped to {MAX_REPEAT}")
                    hi = np.minimum(np.maximum(hi, lo + 1e-3), lo + MAX_REPEAT)
                elif span > 1.1:
                    # a tiled pattern (cow print, fishnet): the atlas cell holds every repeat, so it
                    # keeps tiling in Remake instead of stretching one copy over the whole part
                    log(f"  note: {cells[k]['tex'].get('C', k)} tiles {span:.1f} times; the repeats are baked into the atlas")
                sz = src.texture_size(c["tex"].get("C") or next(iter(c["tex"].values()))) or (1024, 1024)
                regions[k] = (float(lo[0]), float(hi[0]), float(lo[1]), float(hi[1]))
                sizes.append((max(4, int((hi[0] - lo[0]) * sz[0])), max(4, int((hi[1] - lo[1]) * sz[1]))))
            total = sum((w + 2 * PAD + GAP) * (h + 2 * PAD + GAP) for w, h in sizes)
            side = pow2(int(np.sqrt(total * 1.2)) + 1)
            side = max(side, 256)
            scale, rects, pos = pack(sizes, side)
            layout = {k: (regions[k], rects[i], pos[i], PAD) for i, k in enumerate(keys)}
            canvas = (side, side)
            log(f"Texture set {st}: {len(keys)} part textures packed into {side}x{side}" + (f" at {scale:.0%}" if scale < 1 else ""))
            for k in keys:
                (u0_, u1_, v0_, v1_), (w, h), (x, y), _ = layout[k]
                for s in secs_of(cells[k]):
                    a, b = s["baseVertex"], s["baseVertex"] + s["vertices"]
                    if k is None:
                        uv[a:b, 0] = ((x + w / 2) / side, (y + h / 2) / side); continue
                    # clipped to the cell: a clamped part must not read its neighbours' pixels
                    uv[a:b, 0, 0] = (x + np.clip((uv0[a:b, 0] - u0_) / max(1e-6, u1_ - u0_), 0, 1) * w) / side
                    uv[a:b, 0, 1] = (y + np.clip((uv0[a:b, 1] - v0_) / max(1e-6, v1_ - v0_), 0, 1) * h) / side
        # write every map of the set
        for suf, tname in sorted(S["tex"].items()):
            t, avg = vanilla_avg(folder, tname)
            img = np.empty((canvas[1], canvas[0], 4), np.uint8); img[...] = np.clip(avg + 0.5, 0, 255).astype(np.uint8)
            for k in keys:
                region, (w, h), (x, y), pad = layout[k]
                if k is None: continue
                px = cell_pixels(src, cells[k], suf, region, (w, h), pad)
                if px is None: continue
                img[y - pad:y + h + pad, x - pad:x + w + pad] = px
            mips = dds.encode(img, t["format"])
            tua = os.path.join(folder, "Texture", tname + ".uasset")
            a, b, c = tex.rebuild_remake(open(tua, "rb").read(), open(tua[:-6] + "uexp", "rb").read(), mips)
            files[rel + "Texture/" + tname + ".uasset"] = a
            files[rel + "Texture/" + tname + ".uexp"] = b
            if c: files[rel + "Texture/" + tname + ".ubulk"] = c
        log(f"  wrote {', '.join(sorted(S['tex'].values()))}")

    # --- skeleton fold
    rbb = inject.bone_list(rb, z.names)
    rix = {n.lower(): i for i, n in enumerate(rnames)}
    fold = np.zeros(len(rbb), np.int64); folded = []
    for i, b in enumerate(rbb):
        j = i
        while j >= 0 and rbb[j]["name"].lower() not in rix: j = rbb[j]["parent"]
        fold[i] = rix[rbb[j]["name"].lower()] if j >= 0 else 0
        if j != i: folded.append(b["name"])
    # physics chains: onto the nearest bone Remake simulates instead of a rigid parent
    stride0 = len(rb["swData"]) // nv
    rows0 = np.frombuffer(bytes(rb["swData"]), np.uint8).reshape(nv, stride0)
    k0 = stride0 // 3 if rb["sw16"] else stride0 // 2
    lb0 = rows0[:, :2 * k0].copy().view("<u2").astype(np.int64) if rb["sw16"] else rows0[:, :k0].astype(np.int64)
    lw0 = rows0[:, 2 * k0:3 * k0] if rb["sw16"] else rows0[:, k0:2 * k0]
    used = set()
    for s_ in rb["sections"]:
        a_, b_ = s_["baseVertex"], s_["baseVertex"] + s_["vertices"]
        bm = np.asarray(s_["boneMap"], np.int64)
        if len(bm): used.update(bm[np.minimum(lb0[a_:b_][lw0[a_:b_] > 0], len(bm) - 1)].tolist())
    rbworld = np.array([w[1] for w in inject.world(rbb, inject.poses(rb))])
    moved = physics_targets(rbb, rbworld, rnames, simulated(folder, pc, rnames), rworld, used)
    for i, j in moved.items(): fold[i] = j
    if moved:
        log(f"Physics: {len(moved)} swinging Rebirth bones follow Remake's simulated bones (" +
            ", ".join(sorted({rnames[j] for j in moved.values()})[:5]) + (" ..." if len(set(moved.values())) > 5 else "") + ")")
    still = [rbb[i]["name"] for i in used if rbb[i]["name"].lower() not in rix and i not in moved and PHYS.search(rbb[i]["name"])]
    if still: log(f"  {len(still)} swinging bones have no simulated bone nearby in this Remake outfit and move with the body")
    if folded:
        log(f"{len(folded)} Rebirth-only bones fold into their Remake parents (" + ", ".join(folded[:6]) + (" ..." if len(folded) > 6 else "") + ")")

    # --- skin weights
    stride = len(rb["swData"]) // nv
    rows = np.frombuffer(bytes(rb["swData"]), np.uint8).reshape(nv, stride)
    if rb["sw16"]:
        K = stride // 3; lb = rows[:, :2 * K].copy().view("<u2").astype(np.int64); lw = rows[:, 2 * K:3 * K].astype(np.int64)
    else:
        K = stride // 2; lb = rows[:, :K].astype(np.int64); lw = rows[:, K:2 * K].astype(np.int64)
    G = np.zeros((nv, K), np.int64)
    for s in rb["sections"]:
        a, b = s["baseVertex"], s["baseVertex"] + s["vertices"]
        bm = np.asarray(s["boneMap"], np.int64)
        if len(bm): G[a:b] = fold[bm[np.minimum(lb[a:b], len(bm) - 1)]]
    nb = len(rnames)
    vid = np.repeat(np.arange(nv), K); key = vid * nb + G.ravel(); w = lw.ravel(); ok = w > 0
    u, inv = np.unique(key[ok], return_inverse=True); sw = np.bincount(inv, w[ok])
    uvv, ub = u // nb, u % nb
    o = np.lexsort((-sw, uvv)); uvv, ub, sw = uvv[o], ub[o], sw[o]
    start = np.searchsorted(uvv, np.arange(nv)); rank = np.arange(len(uvv)) - start[uvv]
    keep = rank < 8
    B = np.zeros((nv, 8), np.int64); Wf = np.zeros((nv, 8), np.float64)
    B[uvv[keep], rank[keep]] = ub[keep]; Wf[uvv[keep], rank[keep]] = sw[keep]
    tot = Wf.sum(1); empty = tot <= 0
    Wf[empty, 0] = 1; tot[empty] = 1
    if bust:
        Wf = Wf / tot[:, None]; tot = np.ones(nv)
        remake_bust_layer(B, Wf, np.asarray(rb["pos"], np.float64), bust, rnames, rworld, log)
    Wq = np.floor(Wf / tot[:, None] * 255).astype(np.int64)
    Wq[:, 0] += 255 - Wq.sum(1)

    # --- sections + vertex buffer
    L = vm["lods"][0]; v0s = L.secs[0]
    tang = np.frombuffer(meshfix.convert_tangents_4_to_8(np.ascontiguousarray(rb["tangent"]).tobytes()), np.int8).reshape(nv, 8)
    tb = (tang.view(np.uint8) ^ 0x80).copy()
    tb[:, 3] = 128; tb[:, 7] = np.where(tang[:, 7] > 0, 255, 0)
    nuv = L.nuv
    if L.vstride != 20 + 4 * nuv: raise WardrobeError(f"unexpected Remake vertex layout ({L.vstride} bytes, {nuv} UVs)")
    vb = np.zeros((nv, L.vstride), np.uint8)
    vb[:, 0:8] = tb
    vb[:, 8:20] = np.ascontiguousarray(rb["pos"], np.float32).view(np.uint8).reshape(nv, 12)
    for k in range(nuv):
        vb[:, 20 + 4 * k:24 + 4 * k] = np.ascontiguousarray(uv[:, min(k, uv.shape[1] - 1)], np.float16).view(np.uint8).reshape(nv, 4)
    wb = np.zeros((nv, 16), np.uint8)
    secs, used = [], set()
    for s in rb["sections"]:
        a, b = s["baseVertex"], s["baseVertex"] + s["vertices"]
        bones = sorted(set(B[a:b][Wq[a:b] > 0].tolist())) or [0]
        if len(bones) > 256: raise WardrobeError(f"a section uses {len(bones)} bones; Remake allows 256")
        ba = np.asarray(bones, np.int64)
        loc = np.searchsorted(ba, np.where(Wq[a:b] > 0, B[a:b], ba[0]))
        loc[Wq[a:b] == 0] = 0
        wb[a:b, :8] = loc; wb[a:b, 8:] = Wq[a:b]
        used.update(bones)
        S = remakemesh.Sec()
        S.strip, S.pre, S.tail = v0s.strip, v0s.pre, v0s.tail
        S.mat = assign[s["material"]]["index"]; S.base = s["baseIndex"]; S.tris = s["triangles"]
        S.bv = a; S.bonemap = bones; S.nv = s["vertices"]
        S.maxinf = int(max(1, (Wq[a:b] > 0).sum(1).max())) if b > a else 1
        S.cloth = 0
        secs.append(S)
    act = set()
    for g in used:
        while g >= 0 and g not in act: act.add(g); g = rparents[g]
    L.secs = secs
    L.idx = np.ascontiguousarray(idx, np.uint32); L.idx_size = 4
    L.active = sorted(act); L.unk = 0; L.nverts = nv; L.required = list(range(nb))
    L.vbuf = vb; L.extra = 1; L.wstride = 16; L.wbuf = wb
    tri = idx.reshape(-1, 3)
    L.adj = np.ascontiguousarray(tri[:, [0, 1, 2, 0, 1, 1, 2, 2, 0, 0, 1, 2]].ravel(), np.uint32); L.adj_size = 4
    L.clothbuf = None; L.perv = None
    vm["lods"] = [L]
    # bounds: the union of vanilla's and the costume's
    d = bytearray(vm["d"]); bo = modmesh.find_bounds(d) + 2
    o3 = np.array(struct.unpack_from("<3f", d, bo)); e3 = np.array(struct.unpack_from("<3f", d, bo + 12))
    pos = np.asarray(rb["pos"], np.float64)
    lo = np.minimum(o3 - e3, pos.min(0)); hi = np.maximum(o3 + e3, pos.max(0))
    struct.pack_into("<7f", d, bo, *((lo + hi) / 2), *((hi - lo) / 2), float(np.linalg.norm((hi - lo) / 2)))
    vm["d"] = bytes(d)
    uexp = remakemesh.write(vm)
    chk = remakemesh.parse(uexp)
    assert remakemesh.write(chk) == uexp and chk["lods"][0].nverts == nv
    P.set_export_size(P.main_export(), P.exports[P.main_export()]["serial_size"] + len(uexp) - len(vexp))
    mrel = rel + f"Model/{pc}_00"
    files[mrel + ".uasset"] = bytes(P.data); files[mrel + ".uexp"] = uexp
    if bust and mode == "outfit_manager":
        import bustphysics, remakebnm
        bua = os.path.join(folder, "Model", f"{pc}_00_BNM.uasset")
        if not os.path.isfile(bua): raise WardrobeError(f"the Remake cache has no {pc}_00_BNM; cache Remake again with models")
        bnm = remakebnm.read_files(bua)
        if bustphysics.has_solver(bnm):
            log(f"Bust physics: {pc}_00_BNM already has a Bust solver; kept the game's own")
        else:
            bustphysics.add_solver(bnm)
            files[mrel + "_BNM.uasset"], files[mrel + "_BNM.uexp"] = remakebnm.save(bnm)
            log(f"Bust physics: added the Bust solver to {pc}_00_BNM")
    dot = normal_check(chk)
    log(f"Mesh: {nv} vertices, {len(secs)} sections, {len(act)} active bones; normal check {dot:+.2f} (vanilla is about -0.7)")

    # --- pak
    name = re.sub(r"[^A-Za-z0-9_]", "_", name or default_name(source))
    od = os.path.join(out, name + "_Remake")
    os.makedirs(od, exist_ok=True)
    for f in glob.glob(os.path.join(od, "*.pak")): os.remove(f)
    pak = pakv4.write(os.path.join(od, f"zzz{name}_P.pak"), MOUNT, files)
    json.dump(dict(tool="WardrobeVII", game="Remake", source=os.path.abspath(source), character=char, mode=mode,
                   replaces=f"{pc}_00 ({char}'s standard outfit)", time=time.strftime("%Y-%m-%d %H:%M")),
              open(os.path.join(od, wardrobe.MARKER), "w", encoding="utf-8"), indent=1)
    log(f"Output: {pak} ({os.path.getsize(pak) / 1e6:.1f} MB, {len(files)} files, {time.time() - t0:.0f} s)")
    result = dict(mod=od, pak=pak, character=char, files=sorted(files), normal_dot=dot,
                  untextured=[p["slot"] for p in untextured])
    if install: result["installed"] = install_remake(od, log)
    return result


def normal_check(m):
    """Mean dot of face normals with the stored vertex normals (vanilla Remake: about -0.6 to -0.85)."""
    L = m["lods"][0]
    v = L.vbuf; pos = v[:, 8:20].copy().view(np.float32).reshape(-1, 3)
    n = (v[:, 4:7].astype(np.float32) - 128) / 127
    t = np.asarray(L.idx, np.int64).reshape(-1, 3)[::7]
    f = np.cross(pos[t[:, 1]] - pos[t[:, 0]], pos[t[:, 2]] - pos[t[:, 0]])
    ln = np.linalg.norm(f, axis=1); ok = ln > 1e-9
    f = f[ok] / ln[ok, None]; vn = n[t[ok, 0]]
    vn /= np.maximum(np.linalg.norm(vn, axis=1, keepdims=True), 1e-9)
    return float((f * vn).sum(1).mean())


def default_name(source):
    base = os.path.splitext(os.path.basename(os.path.abspath(source).rstrip("\\/")))[0]
    base = re.sub(r"-\d+(-\d+)*$", "", base)
    base = re.sub(r"_P$", "", base, flags=re.I)
    return re.sub(r"[^A-Za-z0-9]+", "_", base).strip("_")[:48] or "Costume"


def remake_mods(remake=None):
    return os.path.join(remake or wardrobe.settings().get("remake") or wardrobe.REMAKE, "End", "Content", "Paks", "~mods")


def install_remake(od, log=print):
    name = os.path.basename(od.rstrip("\\/"))
    name = name[:-len("_Remake")] if name.endswith("_Remake") else name
    dst = os.path.join(remake_mods(), name)
    if not os.path.isdir(os.path.dirname(os.path.dirname(dst))):
        raise WardrobeError(f"FF7 Remake was not found at {os.path.dirname(os.path.dirname(dst))}")
    bk = None
    if os.path.exists(dst):
        bk = os.path.join(wardrobe.BACKUPS, f"{name}_remake_before_port_{time.strftime('%Y%m%d_%H%M%S')}")
        shutil.copytree(dst, bk); shutil.rmtree(dst)
        log(f"Backed up the installed {name} to {bk}")
    # an older copy of this port that was turned off would clash with the new one when it is
    # switched back on: keep it with the backups instead
    import remakemods
    off = os.path.join(remakemods.disabled_dir() or "", name) if remakemods.disabled_dir() else None
    if off and os.path.isdir(off):
        bk_off = os.path.join(wardrobe.BACKUPS, f"{name}_remake_turned_off_{time.strftime('%Y%m%d_%H%M%S')}")
        shutil.move(off, bk_off)
        log(f"Moved the older turned-off copy of {name} to {bk_off}")
    shutil.copytree(od, dst)
    key = f"{name} (Remake)"   # kept apart from a Rebirth install of the same name
    m = wardrobe.manifest(); prev = m.get(key, {})
    m[key] = dict(path=dst, game="Remake", time=time.strftime("%Y-%m-%d %H:%M"), character=wardrobe._marker(dst).get("character"),
                   backup=bk or prev.get("backup"), first_install=prev.get("first_install", not bk), shared=[])
    wardrobe._save_manifest(m)
    turn_off_rivals(dst, log)
    log(f"Installed to {dst} (restart Remake; it replaces the standard outfit)")
    return dst


def turn_off_rivals(dst, log=print):
    """Turn off the other Remake mods that replace the same outfit as the port at dst.

    A port rewrites the whole outfit: the mesh and every texture its atlas packs into. With two
    such mods on, Remake takes some files from one and some from the other, so the mesh reads
    another costume's texture layout and comes out scrambled. Turned-off mods move to the
    disabled area (nothing is deleted) and can be switched back on the Costumes page."""
    import remakemods
    me = remakemods.scan_one(dst)
    if not me or not me["meshes"]: return []
    try: cands = remakemods.candidates()
    except WardrobeError: return []
    off = []
    for o in cands:
        if not o["enabled"] or os.path.normcase(os.path.abspath(o["path"])) == os.path.normcase(os.path.abspath(dst)): continue
        if not set(o["meshes"]) & set(me["meshes"]): continue
        try:
            remakemods.set_enabled(o, False, log=lambda s: None)
            off.append(o["label"])
            log(f"Turned off {o['label']}: it replaces the same outfit, and two of them together scramble the textures "
                "(switch between them on the Costumes page)")
        except WardrobeError as e:
            log(f"Warning: {o['label']} replaces the same outfit and could not be turned off ({e}); "
                "turn one of them off, or the textures come out scrambled")
    return off


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Port a Rebirth character mod to FF7 Remake")
    ap.add_argument("source", nargs="+", help="mod folder, .utoc or archive (with --check: any number of folders to scan)")
    ap.add_argument("--character"); ap.add_argument("--mesh"); ap.add_argument("--name")
    ap.add_argument("--mode", default="standard", choices=sorted(OUTPUT_MODES))
    ap.add_argument("--out", default=wardrobe.OUT); ap.add_argument("--install", action="store_true")
    ap.add_argument("--check", action="store_true", help="only report what each costume would lose in a port; build nothing")
    a = ap.parse_args()
    if a.check:
        r = check_all(a.source)
        skipped = sum(1 for v in r.values() if v and all(x.startswith("skipped:") for x in v))
        bad = sum(1 for v in r.values() if v) - skipped
        print(f"{len(r)} mods checked: {bad} with issues, {skipped} skipped (no costume mesh)"); sys.exit(1 if bad else 0)
    try: port(a.source[0], a.character, a.mesh, a.name, a.out, a.install, mode=a.mode)
    except WardrobeError as e: print("Error:", e); sys.exit(1)
