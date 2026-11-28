"""Game-version format of skeletal meshes: Rebirth 1.005 changed how skeletal meshes are
stored, and costumes built before it crash the game (or show broken textures) until they
are converted. Detection and conversion use the FFVII Rebirth Mesh Patcher's library
(Nexus mod 2217), which is a requirement of this tool anyway.

    OLD  = "1.004"   built for the old game; needs updating to load in the current game
    NEW  = "1.005"   current format
    NONE = ""        no skeletal mesh in it
    ERR  = "?"       could not be read

update(): converts one container through the Mesh Patcher's own patch_mod, written to a
temporary folder first so the installed files are only replaced once it succeeded.
"""
import os, sys, io, contextlib, shutil
import convert                                   # puts the Mesh Patcher lib on sys.path
from convert import iostore, zen
from meshedit import meshfix, skm

OLD, NEW, NONE, ERR = "1.004", "1.005", "", "?"


def payload_format(payload):
    after, _ = skm.parse_head(payload, 0, len(payload), skm.NoNames(), verbose=False)
    lod = skm.parse_lod_header(payload, after)
    return OLD if meshfix.old_format(payload, lod["sections_at"], lod["n_sections"]) else NEW


def package_format(data):
    """Format of the skeletal mesh in one package's bytes, or NONE if it holds none."""
    try:
        pkg = zen.ZenPackage(data)
    except Exception:
        return NONE
    if not any(e["cls"] == skm.SKELETAL_MESH for e in pkg.exports): return NONE
    off = pkg.export_data_start()
    for e in pkg.exports:
        if e["cls"] == skm.SKELETAL_MESH:
            try: return payload_format(data[off:off + e["size"]])
            except Exception: return ERR
        off += e["size"]
    return NONE


def combine(fmts):
    """One verdict for a whole costume: OLD if any mesh is old, else NEW if any is new."""
    fmts = set(fmts)
    for f in (OLD, ERR, NEW):
        if f in fmts: return f
    return NONE


def container_format(toc, chunks=None):
    """Format of the meshes in an open container. chunks: package chunk indices to look at
    (default: every .uasset)."""
    if chunks is None: chunks = [i for i in sorted(toc.paths) if toc.paths[i].endswith(".uasset")]
    out = []
    for i in chunks:
        try: out.append(package_format(toc.read(i)))
        except Exception: out.append(ERR)
    return combine(out)


def utoc_format(utoc):
    toc = iostore.Toc(utoc)
    try: return container_format(toc)
    finally: toc.close()


_patch = None
def _patcher(lib):
    """The Mesh Patcher's patch.py, imported from the folder above its lib (read only:
    no .pyc is written there)."""
    global _patch
    if _patch is None:
        sys.dont_write_bytecode = True
        mp = os.path.dirname(lib)
        if mp not in sys.path: sys.path.insert(0, mp)
        with contextlib.redirect_stdout(io.StringIO()):
            import patch
        _patch = patch
    return _patch


def convert_container(utoc, out_dir, lib, backward=False, log=print):
    """Write a converted copy of the .utoc/.ucas(/.pak) into out_dir with the same names.
    backward=True converts to the old 1.004 layout instead. Returns True if anything changed."""
    p = _patcher(lib)
    p.MODE = p.BACKWARD if backward else p.FORWARD
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            changed = p.patch_mod(os.path.basename(utoc)[:-5], utoc, out_dir=out_dir, no_backup=True)
    finally:
        p.MODE = p.FORWARD
        import gc; gc.collect()                      # patch_mod leaves its source container open
        for line in buf.getvalue().splitlines():
            line = line.strip().replace("\r", "")
            if line and not line.startswith("scanning"): log(line)
    return changed
