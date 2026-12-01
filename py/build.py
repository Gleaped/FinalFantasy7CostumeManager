"""
build.py -- assemble a Rebirth 1.005 skeletal-mesh export from a parsed template
(modmesh.parse) and a Remake mesh exported by WardrobeReader (readerio.load).

The template supplies everything the Remake mesh cannot: tagged properties,
reference skeleton, material slots, per-section render flags, and the buffer
layout. The Remake mesh supplies geometry, UVs, tangents and skin weights.
"""
import struct
import numpy as np
import modmesh

def bulk(es, n, data):
    return struct.pack("<II", es, n) + data

# ---------------------------------------------------------------- serialise
def serialise(m):
    """Inverse of modmesh.parse for a (possibly edited) parsed template."""
    nv = len(m["pos"])
    o = bytearray(m["props"])
    o += m["strip"] + struct.pack("<7f", *m["bounds"])
    o += struct.pack("<I", len(m["materials"])) + b"".join(m["materials"])
    o += struct.pack("<I", m["nBones"]) + m["boneInfo"]
    o += struct.pack("<I", len(m["bonePose"]) // 40) + m["bonePose"]
    o += struct.pack("<I", len(m["boneMap"]) // 12) + m["boneMap"]
    o += struct.pack("<II", m["cooked"], 1) + m["lodStrip"] + m["lodFlags"]
    o += struct.pack(f"<I{len(m['required'])}H", len(m["required"]), *m["required"])
    o += struct.pack("<I", len(m["sections"])) + b"".join(modmesh.write_section(s) for s in m["sections"])
    o += struct.pack(f"<I{len(m['active'])}H", len(m["active"]), *m["active"])
    sd = bytearray(m["sdStrip"])
    idx = m["indices"].astype("<u4" if m["indexSize"] == 4 else "<u2")
    sd += bytes([m["indexSize"]]) + bulk(m["indexSize"], len(idx), idx.tobytes())
    sd += struct.pack("<II", m["posStride"], nv) + bulk(12, nv, m["pos"].astype("<f4").tobytes())
    sd += m["smvbStrip"] + struct.pack("<IIII", m["nTex"], nv, m["fullUV"], m["highTan"])
    sd += bulk(4, m["tangent"].size, m["tangent"].astype("<u4").tobytes())
    uv = m["uv"].astype("<f2" if m["uvElem"] == 4 else "<f4")
    sd += bulk(m["uvElem"], nv * m["nTex"], uv.tobytes())
    sd += m["swStrip"] + struct.pack("<IIIII", m["swVariable"], m["swMaxInf"], nv * m["swMaxInf"], nv, m["sw16"])
    sd += bulk(m["swElem"], len(m["swData"]) // m["swElem"], m["swData"])
    sd += m["lookupRaw"]
    if m.get("colorHead") is None: sd += m["tail"]
    else: sd += m["colorHead"] + struct.pack("<I", nv) + bulk(4, nv, m["color"].astype(np.uint8).tobytes()) + m["tail"]
    # buffersSize tracks the streamed block; keep the template's offset from it
    size = m["buffersSize"] + (len(sd) - m["streamedLen"]) if "streamedLen" in m else m["buffersSize"]
    o += struct.pack("<I", size) + sd
    return bytes(o)

def split_template(m, payload):
    """Pull the pieces serialise() needs that parse() leaves as raw ranges."""
    sw_end = payload.find(m["swData"][:64], m["sdStart"]) + len(m["swData"])
    m["lookupRaw"] = payload[sw_end:m["afterWeights"]]
    rest = m["rest"]
    # colour vertex buffer: strip(2) stride(4) numVerts(4) bulk(4, n) data, then tail.
    # Meshes without vertex colours (most vanilla-replacers) have only the 10-byte tail.
    if len(rest) == 10:
        m["colorHead"] = None; m["color"] = None; m["tail"] = rest
        m["streamedLen"] = len(payload) - m["sdStart"]
        return m
    assert struct.unpack_from("<I", rest, 2)[0] == 4, "unexpected colour stride"
    n = struct.unpack_from("<I", rest, 6)[0]
    m["colorHead"] = rest[:6]
    m["color"] = np.frombuffer(rest[18:18 + 4 * n], np.uint8).reshape(n, 4)
    m["tail"] = rest[18 + 4 * n:]
    m["streamedLen"] = len(payload) - m["sdStart"]   # bytes after the buffersSize field
    return m

# ------------------------------------------------------------------ helpers
def bone_names_from_json(bones):
    return [b["name"] for b in bones]

def nearest(ref, q, chunk=2048):
    """Index of the nearest ref point for each q point (brute force, chunked)."""
    out = np.empty(len(q), np.int64); dist = np.empty(len(q))
    r2 = (ref * ref).sum(1)
    for a in range(0, len(q), chunk):
        b = q[a:a + chunk]
        d = r2[None, :] - 2 * b @ ref.T + (b * b).sum(1)[:, None]
        out[a:a + chunk] = d.argmin(1)
        dist[a:a + chunk] = np.sqrt(np.maximum(d[np.arange(len(b)), out[a:a + chunk]], 0))
    return out, dist

def tangents_from_packed(t2):
    """Remake FPackedNormal pair (TangentX, TangentZ) -> 1.005 4-byte words."""
    from meshedit import meshfix
    # CUE4Parse hands FPackedNormal back in the old biased form (Data ^ 0x80808080);
    # meshfix wants the signed UE4.20+ bytes, so undo the bias first. Without this
    # every normal is scrambled and the body shades in dark blotches in game.
    signed = t2.astype("<u4") ^ np.uint32(0x80808080)
    return np.frombuffer(meshfix.convert_tangents_8_to_4(signed.tobytes()), "<u4")

def bounds(pos):
    lo, hi = pos.min(0), pos.max(0)
    c = (lo + hi) / 2; e = (hi - lo) / 2
    r = float(np.sqrt((e * e).sum()))   # UE: sphere of the box (what the template stores)
    return (*map(float, c), *map(float, e), r)

# -------------------------------------------------------------------- build
def build(tpl, tpl_bones, src, log=print, colored_slots=("Skin", "Head", "Mouth")):
    """
    tpl       : split_template(modmesh.parse(...)) of the DressCode template mesh
    tpl_bones : template reference skeleton, list of {name, parent}
    src       : readerio.load() of the Remake mesh
    Returns a new parsed dict ready for serialise().
    """
    m = dict(tpl)
    tnames = [b["name"] for b in tpl_bones]
    tindex = {n: i for i, n in enumerate(tnames)}
    tslots = {}
    # template material slot names come from its section->material mapping via the json
    for i, s in enumerate(tpl["slotNames"]): tslots[s] = i

    # --- bones: Remake global index -> template index (nearest present ancestor)
    sb = src["bones"]
    remap = np.zeros(len(sb), np.int64); fallbacks = []
    for i, b in enumerate(sb):
        j = i
        while j >= 0 and sb[j]["name"] not in tindex: j = sb[j]["parent"]
        if j < 0: raise ValueError(f"bone {b['name']} has no ancestor in the template skeleton")
        if j != i: fallbacks.append((b["name"], sb[j]["name"]))
        remap[i] = tindex[sb[j]["name"]]

    nv = src["vertices"]; nin = src["influences"]
    G = src["bone"][:, :nin].astype(np.int64); W = src["weight"][:, :nin].astype(np.int64)
    if src["weight16"]:   # 16-bit source weights -> 8-bit, keep the sum at 255
        W = np.rint(W * 255 / np.maximum(W.sum(1, keepdims=True), 1)).astype(np.int64)
    if nin > 4:
        order = np.argsort(-W, 1)[:, :4]
        G = np.take_along_axis(G, order, 1); W = np.take_along_axis(W, order, 1)
    elif nin < 4:
        G = np.pad(G, ((0, 0), (0, 4 - nin))); W = np.pad(W, ((0, 0), (0, 4 - nin)))
    # renormalise to 255 (largest weight absorbs rounding)
    tot = W.sum(1)
    W = np.where(tot[:, None] > 0, np.floor(W * 255 / np.maximum(tot, 1)[:, None]), W).astype(np.int64)
    W[np.arange(nv), W.argmax(1)] += 255 - W.sum(1)

    # --- sections
    tpl_by_mat = {s["material"]: s for s in tpl["sections"]}
    bones_local = np.zeros((nv, 4), np.uint8)
    sections = []; used = set()
    for s in src["sections"]:
        slot = src["materials"][s["material"]]["slot"]
        if slot not in tslots: raise ValueError(f"material slot {slot} not in template")
        mi = tslots[slot]
        base = tpl_by_mat.get(mi) or tpl["sections"][0]
        a, b = s["baseVertex"], s["baseVertex"] + s["vertices"]
        newmap = [int(remap[g]) for g in s["boneMap"]]
        lut = {g: k for k, g in enumerate(s["boneMap"])}
        loc = np.vectorize(lambda g: lut.get(int(g), 0), otypes=[np.int64])(G[a:b]) if b > a else np.zeros((0, 4))
        loc = np.where(W[a:b] > 0, loc, 0)
        if len(newmap) > 255: raise ValueError(f"section {slot}: {len(newmap)} bones (8-bit limit)")
        bones_local[a:b] = loc
        maxinf = int(max(1, (W[a:b] > 0).sum(1).max())) if b > a else 1
        used.update(newmap)
        sec = dict(base)
        sec.update(material=mi, baseIndex=s["baseIndex"], triangles=s["triangles"], baseVertex=a,
                   vertices=s["vertices"], boneMap=newmap, maxInf=maxinf)
        sections.append(sec)

    # --- active bones = used bones and all their ancestors (sorted, as UE builds it)
    parents = [b["parent"] for b in tpl_bones]
    act = set()
    for i in used:
        while i >= 0 and i not in act: act.add(i); i = parents[i]
    m["active"] = sorted(act)
    m["sections"] = sections

    # --- vertex streams
    m["pos"] = src["pos"].astype(np.float32)
    m["indices"] = src["index"].astype(np.uint32)
    m["indexSize"] = 4 if nv > 65535 or tpl["indexSize"] == 4 else 2
    m["tangent"] = tangents_from_packed(src["tangent"])
    m["tangentElem"] = 4  # output is always Rebirth 1.005 packed 4-byte tangents
    m["highTan"] = 0  # output tangents are packed 4-byte normals, regardless of template
    uv = src["uv"]
    if uv.shape[1] < tpl["nTex"]: uv = np.concatenate([uv, np.repeat(uv[:, :1], tpl["nTex"] - uv.shape[1], 1)], 1)
    m["uv"] = uv[:, :tpl["nTex"]].astype(np.float32)
    sw = np.empty((nv, 8), np.uint8); sw[:, :4] = bones_local; sw[:, 4:] = W.astype(np.uint8)
    m["swData"] = sw.tobytes(); m["swMaxInf"] = 4; m["sw16"] = 0; m["swElem"] = 1

    # --- vertex colours: transfer from the template by nearest vertex in the same slot
    tcol = tpl["color"]; col = np.full((nv, 4), 255, np.uint8)
    tsec_of = np.zeros(len(tpl["pos"]), np.int64)
    for s in tpl["sections"]: tsec_of[s["baseVertex"]:s["baseVertex"] + s["vertices"]] = s["material"]
    for s, sec in zip(src["sections"], sections):
        a, b = sec["baseVertex"], sec["baseVertex"] + sec["vertices"]
        ref = np.nonzero(tsec_of == sec["material"])[0]
        if not len(ref): continue
        j, dist = nearest(tpl["pos"][ref].astype(np.float64), m["pos"][a:b].astype(np.float64))
        col[a:b] = tcol[ref[j]]
        log(f"    colours {tpl['slotNames'][sec['material']]:<22} {b - a:>6} verts, median match {np.median(dist):.2f} cm")
    m["color"] = col

    m["bounds"] = bounds(m["pos"])
    m["fallbacks"] = fallbacks
    return m

