"""remakebnm.py -- read and write FF7 Remake Bonamik physics assets (*_BNM .uasset/.uexp).

    a = load(uasset_bytes, uexp_bytes)     # dict tree (see SCHEMA), plus a["_pkg"], a["_tail"]
    ua, ue = save(a)                       # bytes back; unchanged data round-trips byte for byte

The export body uses unversioned property serialization: every struct starts with a
header of u16 fragments (skip | has-zeros | is-last | value count) over the struct's
schema indices, then an optional zero mask, then the values that are present and not
zero. The schema below was recovered from the game's own reflection tables (one index
per static-array element). Objects are plain dicts keyed by field name (array elements
as "Name[i]"); a field that is absent was not written (the game uses its default).
"""
import struct
import legacypkg

U32, I32, F, B, S, E, V, Q, OBJ = "u32", "i32", "f", "b", "s", "e", "vec", "quat", "obj"

SCHEMA = {
    "Asset": [("SkeletalMesh", OBJ), ("VersionNo", U32), ("SceneManager", "SceneManager"), ("Solvers", ["Solver"]),
              ("Bodies", ["Body"]), ("Links", ["Link"]), ("Planes", ["Plane"]), ("ShapeMatchings", ["ShapeMatching"]),
              ("Possessions", ["Possession"]), ("TotalKinematics", U32), ("TotalConstraints", U32), ("TotalCones", U32),
              ("TotalLinks", U32), ("TotalCollisions", U32), ("TotalSelfCollisions", U32), ("TotalChainRootParticles", U32),
              ("TotalPCLinkCones", U32), ("TotalLateralLinkCones", U32)],
    "SceneManager": [("IsEnable", B), ("IsUseGPU", B), ("SubStep", U32), ("Dt", F), ("TotalGroup", U32), ("GroupName", S, 48),
                     ("IsEnableLSS", B), ("LSScoeff_tran", F), ("LSScoeff_rot", F), ("RootName", S), ("IsEnableLocalForce", B),
                     ("Gravity", V), ("WindForce", V), ("DirRange", V), ("ForceRange", V),
                     ("TotalLinkBatches", U32), ("TotalLinksInBatch", U32, 15),
                     ("TotalConeBatches", U32), ("TotalConesInBatch", U32, 15),
                     ("TotalCollisionBatches", U32), ("TotalCollisionsInBatch", U32, 15),
                     ("TotalSelfCollisionBatches", U32), ("TotalSelfCollisionsInBatch", U32, 15),
                     ("JointLinkSimulationMode", E), ("FastMotionHandlingMode", E), ("EnableGroundCollision", B)],
    "Solver": [("GroupId", U32), ("GroupName", S), ("IsEnable", B), ("IsUseConeSEQ", B), ("IsEnableDraw", B), ("ColIter", U32),
               ("ConsIter", U32), ("ConeIter", U32), ("LinkIter", U32), ("SolverIter", U32), ("TagId", U32),
               ("CollisionTagId", U32), ("EnableGround", B), ("LODdistance", F), ("RefUpVec", I32)],
    "Body": [("Index", U32), ("JointName", S), ("ParentBodyName", S), ("ChildBodyName", S), ("ParentId", I32), ("ChildId", I32),
             ("GroupId", U32), ("ColId", I32, 8), ("IsKinematic", B), ("IsCollision", B), ("IsMultipleCollisionObject", B),
             ("Mass", F), ("Inertia", F), ("Radius", F), ("Damping", F), ("Bounciness", F), ("Friction", F), ("WindDrag", F),
             ("WindLift", F), ("LocalTransCoeff", F), ("MaxLocalTrans", F), ("ColShape", E), ("AddiConstType", E),
             ("AddiConstStr", F), ("AddiConstRad", F), ("LocalTransform", V), ("LocalRotation", Q), ("CollisionBatchNo", U32),
             ("LocalScale", V), ("ConcaveRatio", F), ("LFcoeff", F), ("ParkRate", F), ("MaxLF", F), ("LFdrag", F), ("LFlift", F)],
    "Link": [("ParentBodyName", S), ("ChildBodyName", S), ("ParentId", U32), ("ChildId", U32), ("LinkType", E),
             ("IsSelfCollision", B), ("EnableJointTwist", B), ("EnableCone", B), ("EnableConeAnimation", B), ("LinkStr", F),
             ("LinkParentStr", F), ("ConeInnerStr", F), ("ConeOuterStr", F), ("ConeParentStr", F), ("LimitY", F), ("LimitZ", F),
             ("ConeOffsetY", F), ("ConeOffsetZ", F), ("LimitOffsetY", F), ("LimitOffsetZ", F), ("IsCollisionReceiver", B),
             ("IsCollisionRepulsor", B), ("IsLRA", B), ("LRAstr", F), ("LRAdamping", F), ("LinkBatchNo", U32),
             ("ConeBatchNo", U32), ("CollisionBatchNo", U32), ("PinRadius", F), ("PinStr", F), ("KdiTrans", F), ("KdiRot", F),
             ("ConcaveRatio", F)],
    "Plane": [("GroupId", U32), ("ParticleAName", S), ("ParticleBName", S), ("ParticleCName", S), ("ParticleA", I32),
              ("ParticleB", I32), ("ParticleC", I32), ("Index", U32), ("Thickness", F), ("Offset", F), ("IsCollision", B),
              ("CollisionBatchNo", I32), ("ColId", I32, 8)],
    "ShapeMatching": [("TotalParticle", I32), ("RegionSize", I32), ("Stiffness", F), ("ParticleIds", U32, 64)],
    "Possession": [],
}
_FMT = {U32: "<I", I32: "<i", OBJ: "<i", F: "<f", V: "<3f", Q: "<4f"}


def _expand(sname):
    out = []
    for name, t, *dim in SCHEMA[sname]:
        n = dim[0] if dim else 1
        out += [(name if n == 1 else f"{name}[{i}]", t) for i in range(n)]
    return out


_FIELDS = {k: _expand(k) for k in SCHEMA}
_INDEX = {k: {nm: i for i, (nm, _) in enumerate(v)} for k, v in _FIELDS.items()}


# ------------------------------------------------------------------ values
def _rstr(d, o):
    n = struct.unpack_from("<i", d, o)[0]; o += 4
    if n == 0: return "", o
    if n > 0: return d[o:o + n - 1].decode("latin-1"), o + n
    n = -n; return d[o:o + 2 * n - 2].decode("utf-16-le"), o + 2 * n


def _wstr(s):
    if s == "": return b"\0\0\0\0"
    try: b = s.encode("latin-1"); return struct.pack("<i", len(b) + 1) + b + b"\0"
    except UnicodeEncodeError:
        b = s.encode("utf-16-le"); return struct.pack("<i", -(len(b) // 2 + 1)) + b + b"\0\0"


def _zero(t):
    if t == S: return ""
    if t == V: return [0.0, 0.0, 0.0]
    if t == Q: return [0.0, 0.0, 0.0, 0.0]
    if isinstance(t, list): return []
    if t == F: return 0.0
    return 0


def _read_val(d, o, t):
    if isinstance(t, list):
        n = struct.unpack_from("<i", d, o)[0]; o += 4; out = []
        for _ in range(n): v, o = read_struct(d, o, t[0]); out.append(v)
        return out, o
    if t in (B, E): return d[o], o + 1
    if t == S: return _rstr(d, o)
    if t in (V, Q): f = _FMT[t]; return list(struct.unpack_from(f, d, o)), o + struct.calcsize(f)
    if t in _FMT: return struct.unpack_from(_FMT[t], d, o)[0], o + 4
    return read_struct(d, o, t)


def _write_val(t, v):
    if isinstance(t, list): return struct.pack("<i", len(v)) + b"".join(write_struct(t[0], x) for x in v)
    if t in (B, E): return bytes([int(v)])
    if t == S: return _wstr(v)
    if t in (V, Q): return struct.pack(_FMT[t], *v)
    if t in _FMT: return struct.pack(_FMT[t], v)
    return write_struct(t, v)


def _is_zero(t, v):
    if isinstance(t, list): return len(v) == 0
    if t in SCHEMA: return False
    return not any(_write_val(t, v))


# ------------------------------------------------------------------ structs
def read_struct(d, o, sname):
    """One struct at o -> (dict, offset after it)."""
    fields = _FIELDS[sname]; frs = []
    while True:
        p = struct.unpack_from("<H", d, o)[0]; o += 2
        frs.append((p & 0x7f, bool(p & 0x80), p >> 9))
        if p & 0x100: break
    idx = 0; present = []; zbits = []
    for skip, hz, n in frs:
        idx += skip
        run = list(range(idx, idx + n)); idx += n
        present += run
        if hz: zbits += run
    zero = set()
    if zbits:
        nb = len(zbits)
        if nb <= 8: m = d[o]; o += 1
        elif nb <= 16: m = struct.unpack_from("<H", d, o)[0]; o += 2
        else:
            w = (nb + 31) // 32; m = int.from_bytes(d[o:o + 4 * w], "little"); o += 4 * w
        zero = {zbits[i] for i in range(nb) if m >> i & 1}
    if idx > len(fields): raise ValueError(f"{sname}: header covers {idx} fields, the schema has {len(fields)}")
    out = {}
    for i in present:
        nm, t = fields[i]
        if i in zero: out[nm] = _zero(t)
        else: out[nm], o = _read_val(d, o, t)
    return out, o


def write_struct(sname, obj):
    fields = _FIELDS[sname]; ix = _INDEX[sname]
    try: present = sorted(ix[k] for k in obj)
    except KeyError as e: raise KeyError(f"{sname} has no field {e}") from None
    zero = {i for i in present if _is_zero(fields[i][1], obj[fields[i][0]])}
    # fragments: runs of consecutive present indices; skips and counts are 7-bit
    frs = []; last = 0; k = 0
    while k < len(present):
        skip = present[k] - last
        while skip > 127: frs.append([127, []]); skip -= 127
        run = [present[k]]; k += 1
        while k < len(present) and present[k] == run[-1] + 1 and len(run) < 127: run.append(present[k]); k += 1
        frs.append([skip, run]); last = run[-1] + 1
    if not frs: frs = [[0, []]]
    out = bytearray(); zbits = []
    for j, (skip, run) in enumerate(frs):
        hz = any(i in zero for i in run)
        if hz: zbits += run
        out += struct.pack("<H", skip | (0x80 if hz else 0) | (0x100 if j == len(frs) - 1 else 0) | (len(run) << 9))
    if zbits:
        m = sum(1 << b for b, i in enumerate(zbits) if i in zero); nb = len(zbits)
        out += m.to_bytes(1 if nb <= 8 else 2 if nb <= 16 else 4 * ((nb + 31) // 32), "little")
    for i in present:
        if i not in zero: nm, t = fields[i]; out += _write_val(t, obj[nm])
    return bytes(out)


# ------------------------------------------------------------------ package
def load(uasset, uexp):
    p = legacypkg.Pkg(uasset); e = p.main_export(); a, b = p.export_range(e)
    v, end = read_struct(uexp, a, "Asset")
    v["_pkg"] = p; v["_export"] = e; v["_head"] = bytes(uexp[:a]); v["_tail"] = bytes(uexp[end:b]); v["_after"] = bytes(uexp[b:])
    return v


def save(a):
    p = a["_pkg"]; body = write_struct("Asset", {k: x for k, x in a.items() if not k.startswith("_")}) + a["_tail"]
    p.set_export_size(a["_export"], len(body))
    return bytes(p.data), a["_head"] + body + a["_after"]


def read_files(uasset_path):
    return load(open(uasset_path, "rb").read(), open(uasset_path[:-6] + "uexp", "rb").read())


if __name__ == "__main__":
    import sys
    for f in sys.argv[1:]:
        ua = open(f, "rb").read(); ue = open(f[:-6] + "uexp", "rb").read()
        x = load(ua, ue); ua2, ue2 = save(x)
        print(f.replace("\\", "/").split("/")[-1], "round trip", "OK" if (ua2, ue2) == (ua, ue) else "DIFFERS",
              {k: len(x.get(k, [])) for k in ("Solvers", "Bodies", "Links", "Planes", "ShapeMatchings")})
