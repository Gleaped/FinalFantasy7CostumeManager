"""
modmesh.py -- full parser/writer for the skeletal-mesh layout that FFVII Rebirth
1.005 costume mods use (UE 4.26 cooked, one inlined LOD; accepts 4-byte and 8-byte tangent streams).

parse(payload) splits one SkeletalMesh export into named byte ranges and decoded
fields; build(parsed, ...) reassembles it with new geometry.
"""
import math, struct
import numpy as np

def u32(d, o): return struct.unpack_from("<I", d, o)[0]
def i32(d, o): return struct.unpack_from("<i", d, o)[0]

def find_bounds(d, start=0, limit=1 << 20):
    for o in range(start, min(len(d) - 40, start + limit)):
        if d[o] != 1 or d[o + 1] != 0: continue
        ox, oy, oz, ex, ey, ez, r = struct.unpack_from("<7f", d, o + 2)
        if not all(map(math.isfinite, (ox, oy, oz, ex, ey, ez, r))): continue
        if min(ex, ey, ez) <= 0 or not (0.5 < r < 1e5): continue
        if abs(math.sqrt(ex*ex + ey*ey + ez*ez) - r) / r < 0.02 and abs(ox) < 1e4:
            n = i32(d, o + 30)
            if 0 < n < 256: return o
    raise ValueError("bounds not found")

class R:
    def __init__(s, d, o): s.d, s.o = d, o
    def u8(s): v = s.d[s.o]; s.o += 1; return v
    def u16(s): v = struct.unpack_from("<H", s.d, s.o)[0]; s.o += 2; return v
    def i16(s): v = struct.unpack_from("<h", s.d, s.o)[0]; s.o += 2; return v
    def u32(s): v = u32(s.d, s.o); s.o += 4; return v
    def i32(s): v = i32(s.d, s.o); s.o += 4; return v
    def raw(s, n): v = s.d[s.o:s.o + n]; s.o += n; return bytes(v)
    def bulk(s):
        """BulkSerialize'd TArray: element size, count, data."""
        es, n = s.u32(), s.u32(); return es, n, s.raw(es * n)

def parse_section(r):
    s = {}
    s["strip"] = r.raw(2)
    s["material"] = r.u16(); s["baseIndex"] = r.u32(); s["triangles"] = r.u32()
    s["recompute"] = r.u32(); s["maskChannel"] = r.u8(); s["castShadow"] = r.u32()
    s["visibleRT"] = r.u32()
    s["baseVertex"] = r.u32()
    n_cloth = r.u32(); assert n_cloth == 0, "cloth mapping not supported"
    s["boneMap"] = list(struct.unpack_from(f"<{r.u32()}H", r.d, r.o)); r.o += 2 * len(s["boneMap"])
    s["vertices"] = r.u32(); s["maxInf"] = r.u32()
    s["clothAsset"] = r.i16(); s["clothing"] = r.raw(20)
    if not (s["strip"][1] & 1):
        n1 = r.u32(); r.o += n1 * 4; n2 = r.u32(); r.o += n2 * 8
        s["hadDup"] = True
    s["disabled"] = r.u32()
    return s

def write_section(s):
    out = bytearray(s["strip"][:1] + bytes([s["strip"][1] | 1]))
    out += struct.pack("<HIIIBII", s["material"], s["baseIndex"], s["triangles"], s["recompute"], s["maskChannel"], s["castShadow"], s["visibleRT"])
    out += struct.pack("<II", s["baseVertex"], 0)
    out += struct.pack(f"<I{len(s['boneMap'])}H", len(s["boneMap"]), *s["boneMap"])
    out += struct.pack("<IIh", s["vertices"], s["maxInf"], s["clothAsset"]) + s["clothing"]
    out += struct.pack("<I", s["disabled"])
    return bytes(out)

def parse_tangent_data(es, n, data, nv):
    """Decode supported UE tangent bulk layouts without changing their bytes."""
    if es not in (4, 8):
        raise ValueError(f"unsupported tangent element size {es} (expected 4 or 8)")
    if n != nv or len(data) != es * nv:
        raise ValueError(f"invalid tangent buffer: elem={es}, count={n}, vertices={nv}, bytes={len(data)}")
    return np.frombuffer(data, "<u4")

def parse(d):
    m = {}
    b = find_bounds(d)
    m["props"] = d[:b]
    r = R(d, b)
    m["strip"] = r.raw(2); m["bounds"] = struct.unpack_from("<7f", d, r.o); r.o += 28
    nm = r.u32(); m["materials"] = [r.raw(40) for _ in range(nm)]
    nb = r.u32(); m["boneInfo"] = r.raw(nb * 12)
    npose = r.u32(); m["bonePose"] = r.raw(npose * 40)
    nmap = r.u32(); m["boneMap"] = r.raw(nmap * 12)
    m["nBones"] = nb
    m["cooked"] = r.u32(); nl = r.u32(); assert nl == 1, f"{nl} LODs"
    m["lodStrip"] = r.raw(2); m["lodFlags"] = r.raw(8)
    nreq = r.u32(); m["required"] = list(struct.unpack_from(f"<{nreq}H", d, r.o)); r.o += 2 * nreq
    m["sections"] = [parse_section(r) for _ in range(r.u32())]
    nact = r.u32(); m["active"] = list(struct.unpack_from(f"<{nact}H", d, r.o)); r.o += 2 * nact
    m["buffersSizeAt"] = r.o; m["buffersSize"] = r.u32()
    sd_start = r.o
    m["sdStrip"] = r.raw(2)
    m["indexSize"] = r.u8(); es, n, data = r.bulk(); m["indices"] = np.frombuffer(data, "<u2" if es == 2 else "<u4").astype(np.uint32)
    stride, nv = r.u32(), r.u32(); es, n, data = r.bulk(); assert es == 12
    m["pos"] = np.frombuffer(data, "<f4").reshape(-1, 3); m["posStride"] = stride
    m["smvbStrip"] = r.raw(2); m["nTex"] = r.u32(); nv2 = r.u32(); m["fullUV"] = r.u32(); m["highTan"] = r.u32()
    es, n, data = r.bulk()
    # Rebirth templates are not all identical: some use packed 4-byte tangents,
    # while others retain the 8-byte FPackedNormal pair (TangentX + TangentZ).
    # Conversion replaces this template stream with Remake's tangents in the
    # 4-byte Rebirth 1.005 format, so parsing must preserve either input layout
    # long enough for build.build() to replace it.
    m["tangentElem"] = es
    m["tangent"] = parse_tangent_data(es, n, data, nv)
    es, n, data = r.bulk(); m["uvElem"] = es
    m["uv"] = np.frombuffer(data, "<f2" if es == 4 else "<f4").reshape(nv, m["nTex"], 2).astype(np.float32)
    # skin weights
    m["swStrip"] = r.raw(2)
    m["swVariable"] = r.u32(); m["swMaxInf"] = r.u32(); m["swNumBones"] = r.u32(); m["swNumVerts"] = r.u32(); m["sw16"] = r.u32()
    es, n, data = r.bulk(); m["swElem"] = es; m["swData"] = data
    m["lookupStrip"] = r.raw(2); m["lookupVerts"] = r.u32(); es, n, data = r.bulk(); m["lookup"] = data
    m["afterWeights"] = r.o
    m["rest"] = d[r.o:]
    m["sdStart"] = sd_start
    return m

def describe(m, d):
    print("props", len(m["props"]), "bounds", [round(x, 2) for x in m["bounds"]], "materials", len(m["materials"]), "bones", m["nBones"])
    print("required", len(m["required"]), "sections", len(m["sections"]), "active", len(m["active"]), "buffersSize", m["buffersSize"], "remaining after field", len(d) - m["sdStart"])
    for s in m["sections"]: print("  sec mat", s["material"], "base", s["baseIndex"], "tris", s["triangles"], "bv", s["baseVertex"], "verts", s["vertices"], "maxInf", s["maxInf"], "bonemap", len(s["boneMap"]), "strip", s["strip"].hex(), "dup", s.get("hadDup", False), "rt", s["visibleRT"], "recompute", s["recompute"], s["castShadow"])
    print("indices", len(m["indices"]), "size", m["indexSize"], "verts", len(m["pos"]), "stride", m["posStride"], "nTex", m["nTex"], "fullUV", m["fullUV"], "highTan", m["highTan"], "uvElem", m["uvElem"])
    print("skin: variable", m["swVariable"], "maxInf", m["swMaxInf"], "numBones", m["swNumBones"], "verts", m["swNumVerts"], "16bit", m["sw16"], "elem", m["swElem"], "bytes", len(m["swData"]), "lookup", m["lookupVerts"], len(m["lookup"]))
    print("rest", len(m["rest"]), m["rest"][:96].hex())
