"""
inject.py -- add soft-body physics chains to a character rig, so Bonamik (the game's
physics) moves those parts of the body and BodySliders' groups can scale them.

Regions, each a Spo -> a_Phy -> b_Phy bone chain with Tifa's measured chest chain as the
model (same length and Bonamik settings, turned to face the region):

  chest   L/R_Breast_*   under C_Spine_d     (only added when the rig has none)
  hips    L/R_Butt_*     under C_Hip_a       (BodySliders' hip group uses L/R_Butt_Spo)
  thighs  L/R_Thigh_*    under L/R_UpperLeg_a
  belly   C_Belly_*      under C_Spine_a

Two parts, built only from the game's own data:

  inject_mesh(m, names)   adds missing chains or refreshes explicitly selected existing
                          chains, then weights the skin around each region's measured centre
  inject_bnm(tree, tifa)  adds the matching Bonamik bodies, cones and groups to a BNM

Positions are measured on each mesh, so the chains sit on that body's own shape.
"""
import struct, copy, re
import numpy as np

# Tifa_Integrade (game rig), measured 2026-11-27 -- world space, +x forward, L is -y, +z up
TIFA_TIP = np.array([14.615, 8.035, 131.04])          # |y|; L uses -y
TIFA_B = np.array([10.275, 5.484, 130.615])           # Breast_b_Phy world position
TIFA_SPO_WQ = {"L": (-0.67999, -0.03511, -0.19395, 0.70623),   # Breast_Spo world rotation (xyzw)
               "R": (-0.70623, -0.19393, -0.03513, 0.67999)}
B_LEN = 24.246                                        # a_Phy -> b_Phy along a's +x
INSET = float(np.linalg.norm(TIFA_TIP - TIFA_B))      # b_Phy sits this far inside the surface
SKIP_SLOTS = ("Hair", "Head", "Eye", "Lash", "Brow", "Mouth", "Teeth", "Tongue")
ARM_BONES = ("UpperArm", "Elbow", "ForeArm", "Hand", "Finger", "Thumb", "Neck", "Head")
# How much skin follows each added chain; cooked Bonamik damping and limits stay unchanged.
# The chest follows its chain the way the game's fuller Tifa bodies do (about 0.9 across the
# breast, fading out towards the chest wall), so a chest that had no chain visibly moves.
# The falloff grows with the size of the chest, measured from the spine to its front.
W_MAX, R0, R1 = 0.36, 5.0, 17.0
CHEST_W, CHEST_R0, CHEST_R1 = 0.9, 7.0, 15.0
TIFA_DEPTH = 11.6                                     # Tifa's chest front, cm ahead of C_Spine_d
CHEST_SCALE_MAX = 1.6
MAX_SHIFT = 14.0
W_TOTAL = 0.8                                         # cap across the hips, thigh and belly chains
W_TOTAL_CHEST = 0.92                                  # cap with the chest chain included
# Exaggerated bodies (a chest far deeper than Tifa's) get fuller hips, thigh and belly weights
# too: more of the mesh follows those chains, and it follows them more strongly.
BODY_W_GAIN = 0.8                                     # weight x (1 + gain * (scale - 1))
BODY_W_MAX = 0.92


def body_weight_gain(scale, rig="standard"):
    """(weight factor, radius factor, total cap) for the hips, thighs and belly on a body whose
    chest falloff scale is `scale` (1.0 for Tifa-sized bodies and smaller)."""
    p = rig_profile(rig)
    scale = max(1.0, float(scale))
    gain = (1.0 + BODY_W_GAIN * (scale - 1.0)) * p["body_gain"]
    reach = float(np.sqrt(scale)) * p["body_reach"]
    cap = min(p["body_cap_max"], W_TOTAL * p["body_cap_gain"] * (1.0 + 0.25 * (scale - 1.0)))
    return gain, reach, cap


# Rigs: how much of the mesh follows the added chains. "lustful" is for Lustful bodies, the very
# large, soft bodies (cow costumes and the like): nearly the whole breast, belly, hips and thighs
# follow their chains, out to a wider radius, so each region moves as one heavy mass of fat
# instead of a firm shape with a moving tip. Bones and physics bodies are the same in every rig;
# only skin weights differ, so a rig can be changed by rebuilding the costume.
RIGS = {
    "standard": dict(chest_w=CHEST_W, chest_reach=1.0, chest_scale_max=CHEST_SCALE_MAX, chest_cap=W_TOTAL_CHEST,
                     body_gain=1.0, body_reach=1.0, body_cap_gain=1.0, body_cap_max=BODY_W_MAX, belly_w=None),
    "lustful": dict(chest_w=0.97, chest_reach=1.3, chest_scale_max=2.2, chest_cap=0.97,
                    body_gain=1.35, body_reach=1.25, body_cap_gain=1.2, body_cap_max=0.95, belly_w=0.85),
}
RIG_NAMES = {"standard": "Standard", "lustful": "Lustful body"}
OVERLAP_SHARE = 0.15                                  # soft rigs: weight kept for the weaker overlapping regions


def rig_profile(rig):
    if rig not in RIGS: raise ValueError(f"unknown body rig {rig!r}")
    return RIGS[rig]

# key, bone prefix, parent bone ({s} = side), sides, BNM group, falloff (W_MAX, R0, R1)
REGIONS = [
    dict(key="chest", part="Breast", parent="C_Spine_d", sides="LR", group="Bust", fall=(CHEST_W, CHEST_R0, CHEST_R1)),
    dict(key="hips", part="Butt", parent="C_Hip_a", sides="LR", group="Butt", fall=(0.44, 9.0, 26.0),
         cone=dict(mLimitY=7.0, mLimitZ=5.5)),
    dict(key="thighs", part="Thigh", parent="{s}_UpperLeg_a", sides="LR", group="Thigh", fall=(0.55, 7.0, 22.0),
         cone=dict(mLimitY=5.0, mLimitZ=5.0)),
    dict(key="belly", part="Belly", parent="C_Spine_a", sides="C", group="Belly", fall=(0.4, 6.0, 13.0),
         cone=dict(mLimitY=4.0, mLimitZ=4.0)),
]
REGION_KEYS = ("chest", "hips", "thighs", "belly")
REGION_NAMES = {"chest": "Chest", "hips": "Hips", "thighs": "Thighs", "belly": "Belly"}


def bnm_injected_regions(raw):
    """Region keys with a Wardrobe VII-added Bonamik body in this BNM payload."""
    return {r["key"] for r in REGIONS
            if re.search(rb"Bdy_Inj_[LRC]_" + re.escape(r["part"].encode()) + rb"_", raw)}


def overwrite_region_keys(mode, selected=None, wardrobe_owned=()):
    """Resolve the selected overwrite scope; additions remain governed by selected."""
    if mode not in ("missing", "wardrobe", "all", "body"):
        raise ValueError(f"unknown physics overwrite mode: {mode}")
    selected = set(REGION_KEYS if selected is None else selected)
    if selected - set(REGION_KEYS): raise ValueError("unknown physics region")
    if mode == "all": return selected
    if mode == "body": return selected & {"hips", "thighs", "belly"}
    if mode == "wardrobe": return selected & set(wardrobe_owned)
    return set()


def chain_names(r, side):
    return [f"{side}_{r['part']}_Spo", f"{side}_{r['part']}_a_Phy", f"{side}_{r['part']}_b_Phy"]

def region_bones(r):
    return [n for s in r["sides"] for n in chain_names(r, s)]

NEW = region_bones(REGIONS[0])
MARKERS = {r["key"]: f"{r['sides'][0]}_{r['part']}_a_Phy" for r in REGIONS}   # one bone name per region


def qmul(a, b):
    ax, ay, az, aw = a; bx, by, bz, bw = b
    return np.array([aw*bx+ax*bw+ay*bz-az*by, aw*by-ax*bz+ay*bw+az*bx, aw*bz+ax*by-ay*bx+az*bw, aw*bw-ax*bx-ay*by-az*bz])
def qconj(q): return np.array([-q[0], -q[1], -q[2], q[3]])
def qrot(q, v):
    u = np.array(q[:3]); w = q[3]; v = np.array(v, float)
    return v + 2*np.cross(u, np.cross(u, v) + w*v)

def q_from_axes(x, y, z):
    """Quaternion (xyzw) of the rotation whose columns are the unit axes x, y, z."""
    m = np.array([x, y, z]).T; t = np.trace(m)
    if t > 0:
        s = np.sqrt(t + 1) * 2; return np.array([(m[2, 1] - m[1, 2]) / s, (m[0, 2] - m[2, 0]) / s, (m[1, 0] - m[0, 1]) / s, s / 4])
    i = int(np.argmax(np.diag(m))); j, k = (i + 1) % 3, (i + 2) % 3
    s = np.sqrt(1 + m[i, i] - m[j, j] - m[k, k]) * 2; q = np.zeros(4)
    q[i] = s / 4; q[j] = (m[j, i] + m[i, j]) / s; q[k] = (m[k, i] + m[i, k]) / s; q[3] = (m[k, j] - m[j, k]) / s
    return q

def facing(d):
    """Chain frame pointing +x along d, with +y as close to straight down as it can be:
    the same layout as Tifa's chest chain (its cone offsets assume +y is down)."""
    x = np.array(d, float); x /= np.linalg.norm(x)
    y = np.array([0, 0, -1.0]) - x * -x[2]; y /= np.linalg.norm(y)
    return q_from_axes(x, y, np.cross(x, y))

def poses(m):
    return [list(struct.unpack_from("<10f", m["bonePose"], i*40)) for i in range(m["nBones"])]
def bone_list(m, names):
    out = []
    for i in range(m["nBones"]):
        ni, num, par = struct.unpack_from("<IIi", m["boneInfo"], i*12)
        out.append(dict(name=names[ni] + (f"_{num - 1}" if num else ""), parent=par))
    return out
def world(bones, pose):
    W = []
    for i, b in enumerate(bones):
        q = np.array(pose[i][:4]); t = np.array(pose[i][4:7])
        if b["parent"] < 0: W.append((q, t)); continue
        pq, pt = W[b["parent"]]
        W.append((qmul(pq, q), pt + qrot(pq, t)))
    return W
def influences(m):
    """Bone influences per vertex (4 for converted meshes, 8 for most Rebirth mods).
    Each vertex stores K u8 bone indices then K u8 weights."""
    if m.get("sw16") or m.get("swVariable"): raise ValueError("unsupported skin weight format (16-bit or variable)")
    k = m.get("swMaxInf") or 4
    if len(m["swData"]) != len(m["pos"]) * 2 * k: raise ValueError("unexpected skin weight size")
    return k

def skin(m):
    K = influences(m)
    sw = np.frombuffer(m["swData"], np.uint8).reshape(-1, 2 * K); nv = len(m["pos"])
    gb = np.zeros((nv, K), np.int64)
    for s in m["sections"]:
        a, b = s["baseVertex"], s["baseVertex"] + s["vertices"]
        bm = np.array(s["boneMap"])
        gb[a:b] = bm[np.minimum(sw[a:b, :K], len(bm) - 1)]     # unused slots (weight 0) may hold any index
    return gb, sw[:, K:].astype(float) / 255
def slot_names(m, names):
    out = []
    for mt in m["materials"]:
        _, sn, snn = struct.unpack_from("<iII", mt, 0)
        out.append(names[sn] + (f"_{snn - 1}" if snn else ""))
    return out


def has_chest_chain(m, names):
    return "L_Breast_a_Phy" in {b["name"] for b in bone_list(m, names)}

def missing_regions(m, names):
    have = {b["name"] for b in bone_list(m, names)}
    return [r["key"] for r in REGIONS if MARKERS[r["key"]] not in have]

def has_all_chains(m, names):
    return not missing_regions(m, names)

def addable_regions(m, names, regions=None):
    """Missing regions whose parent bones the rig has (the ones inject_mesh would add).
    regions: limit to these region keys (default: all)."""
    have = {b["name"] for b in bone_list(m, names)}
    return [r["key"] for r in REGIONS if MARKERS[r["key"]] not in have and (regions is None or r["key"] in regions)
            and all(r["parent"].format(s=s) in have for s in r["sides"])]

def body_mask(m, slots, spine_z=None):
    """Vertices that may follow a chain: not hair, eyes, mouth ... A Head-slot section
    that reaches down past the spine is a whole body drawn with the skin material, so it
    is kept; each region's own tests leave the face alone."""
    keep = np.zeros(len(m["pos"]), bool)
    for s in m["sections"]:
        sl = slots[s["material"]] if s["material"] < len(slots) else ""
        sl = sl.casefold()
        a, b = s["baseVertex"], s["baseVertex"] + s["vertices"]
        if any(k.casefold() in sl for k in SKIP_SLOTS):
            if not ("head" in sl and spine_z is not None and b > a and m["pos"][a:b, 2].min() < spine_z - 20):
                continue
        keep[a:b] = True
    return keep


def anatomical_mask(m, slots, allowed):
    """Prefer body/skin sections for locating chains; garments remain weight targets."""
    anchors = np.zeros(len(m["pos"]), bool)
    for s in m["sections"]:
        sl = slots[s["material"]] if s["material"] < len(slots) else ""
        if not {"body", "skin", "nude"}.intersection(re.findall(r"[a-z0-9]+", sl.casefold())):
            continue
        a, b = s["baseVertex"], s["baseVertex"] + s["vertices"]
        anchors[a:b] = allowed[a:b]
    # a body drawn mostly with other materials: its few skin sections can't place the chains
    return anchors if anchors.sum() >= max(20, 0.1 * allowed.sum()) else allowed


def chest_tip(m, spine, keep):
    """Symmetric chest tip (x, |y|, z): mean of the most forward chest points per side."""
    pos = m["pos"]; tips = []
    for sg in (-1, 1):
        y = pos[:, 1] * sg
        sel = keep & (pos[:, 2] > spine[2] - 22) & (pos[:, 2] < spine[2] + 6) & (y > 4) & (y < 16) & (pos[:, 0] > spine[0])
        P = pos[sel]
        if len(P) < 20: return None
        thr = np.percentile(P[:, 0], 97); t = P[P[:, 0] >= thr].mean(0); t[1] = abs(t[1]); tips.append(t)
    return (tips[0] + tips[1]) / 2

def _sym(tips):
    if any(t is None for t in tips): return None
    t = (tips[0] + tips[1]) / 2; return {"L": t * [1, -1, 1], "R": t.copy()}

def hips_tips(pos, keep, hip):
    """Rear-most points of each side of the seat, below the hip joint."""
    tips = []
    for sg in (-1, 1):
        y = pos[:, 1] * sg
        sel = keep & (pos[:, 2] > hip[2] - 24) & (pos[:, 2] < hip[2] + 2) & (y > 2.5) & (y < 16) & (pos[:, 0] < hip[0] - 3)
        P = pos[sel]
        if len(P) < 20: tips.append(None); continue
        thr = np.percentile(P[:, 0], 3); t = P[P[:, 0] <= thr].mean(0); t[1] = abs(t[1]); tips.append(t)
    return _sym(tips)

THIGH_DIR = np.array([-0.55, 0.835, 0.0])            # outward and back (y sign per side)

def thigh_tips(pos, keep, legs):
    """Outer-back point of each thigh a third of the way from hip to knee."""
    tips = []
    for sg, (top, knee) in zip((-1, 1), legs):
        zc = top[2] - (top[2] - knee[2]) / 3; c = np.array([top[0], top[1], zc]); d = THIGH_DIR * [1, sg, 1]
        rad = np.linalg.norm(pos[:, :2] - c[:2], axis=1)
        sel = keep & (np.abs(pos[:, 2] - zc) < 3) & (rad < 14) & (pos[:, 1] * sg > abs(c[1]) - 4)
        P = pos[sel]
        if len(P) < 20: tips.append(None); continue
        pr = (P - c) @ d; thr = np.percentile(pr, 97); t = P[pr >= thr].mean(0); t[1] = abs(t[1]); tips.append(t)
    return _sym(tips)

def belly_tip(pos, keep, hip, spa, spb):
    """Front-most point of the belly between the hip and the middle of the spine."""
    sel = keep & (pos[:, 2] > hip[2] + 3) & (pos[:, 2] < (spa[2] + spb[2]) / 2) & (np.abs(pos[:, 1]) < 5) & (pos[:, 0] > spa[0])
    P = pos[sel]
    if len(P) < 20: return None
    thr = np.percentile(P[:, 0], 97); t = P[P[:, 0] >= thr].mean(0); t[1] = 0.0
    return {"C": t}

def chest_falloff_scale(depth, scale_max=CHEST_SCALE_MAX):
    """How much wider the chest weight falloff is than Tifa's, for a chest `depth` cm ahead of
    the spine (bigger chests reach further from the chain)."""
    return float(np.clip(depth / TIFA_DEPTH, 1.0, scale_max))


def _quant(ws):
    """floats summing to 1 -> u8 summing to 255, largest first."""
    q = np.floor(np.array(ws) * 255).astype(int); r = 255 - q.sum()
    for i in np.argsort(-(np.array(ws) * 255 - q))[:r]: q[i] += 1
    return q

def _smooth(d, r0, r1):
    """Smooth radial falloff: full influence inside r0, zero outside r1."""
    f = np.clip((r1 - d) / (r1 - r0), 0, 1)
    return f * f * (3 - 2 * f)


def _gate_above(v, start, end):
    """Continuous 0->1 mask as v moves from start to end."""
    return 1.0 - _smooth(np.asarray(v, dtype=float), start, end)


def _gate_below(v, full, zero):
    """Continuous 1->0 mask as v moves from full to zero."""
    return _smooth(np.asarray(v, dtype=float), full, zero)


def _body_influence_gate(armw, hairw):
    return _gate_below(armw, 0.0, 0.25) * _gate_below(hairw, 0.0, 0.05)


def _side_gate(pos, side, inner=-1.5, outer=1.5):
    return _gate_above(pos[:, 1] * (-1 if side == "L" else 1), inner, outer)


def _hip_thigh_vertical_gates(z, hip_z):
    # full seats reach well below the hip joint
    butt = (_gate_above(z, hip_z - 30.0, hip_z - 14.0)
            * _gate_below(z, hip_z + 1.0, hip_z + 16.0))
    thigh = _gate_below(z, hip_z - 12.0, hip_z + 8.0)
    return butt, thigh


def _hips_region_gate(pos, hip, side):
    butt_z, _ = _hip_thigh_vertical_gates(pos[:, 2], hip[2])
    return (_gate_below(pos[:, 0], hip[0] - 2.0, hip[0] + 10.0)
            * butt_z
            * _side_gate(pos, side, -5.0, 5.0))


def _thigh_region_gate(pos, hip, upper_leg, side):
    _, thigh_z = _hip_thigh_vertical_gates(pos[:, 2], hip[2])
    radial = np.linalg.norm(pos[:, :2] - upper_leg[:2], axis=1)
    return _side_gate(pos, side, -3.0, 5.0) * thigh_z * _gate_below(radial, 16.0, 24.0)


def inject_mesh(m, names, log=print, regions=None, overwrite_regions=(), preserve_regions=(), rig="standard"):
    """Edit parsed mesh m in place, adding missing chains and optionally replacing
    existing chains' placement and skin weights. names is the mutable package name table.
    rig: the weight profile (see RIGS)."""
    rp = rig_profile(rig)
    bones = bone_list(m, names)
    idx = {b["name"]: i for i, b in enumerate(bones)}
    overwrite_regions = set(overwrite_regions)
    preserve_regions = set(preserve_regions)
    if overwrite_regions - set(REGION_KEYS) or preserve_regions - set(REGION_KEYS):
        raise ValueError("unknown physics overwrite region")
    if overwrite_regions & preserve_regions: raise ValueError("a region cannot be overwritten and preserved")
    preserve_ids = {idx[n] for r in REGIONS if r["key"] in preserve_regions
                    for side in r["sides"] for n in chain_names(r, side) if n in idx}
    replace_parent = {}
    todo = []
    for r in REGIONS:
        if regions is not None and r["key"] not in regions: continue
        sides = []
        for side in r["sides"]:
            chain = chain_names(r, side)
            present = [n in idx for n in chain]
            if all(present):
                if r["key"] in overwrite_regions:
                    parent = r["parent"].format(s=side)
                    if parent not in idx:
                        raise ValueError(f"cannot replace {r['key']} chain: no {parent} bone")
                    sides.append(side)
                    parent_idx = idx[parent]
                    for n in chain:
                        replace_parent[idx[n]] = parent_idx
                continue
            if any(present):
                if r["key"] in overwrite_regions:
                    raise ValueError(f"rig has part of a {r['key']} {side} chain; refusing to guess")
                continue
            parent = r["parent"].format(s=side)
            if parent not in idx:
                log(f"  {REGION_NAMES[r['key']].lower()}: no {parent} bone, skipped")
                continue
            sides.append(side)
        if sides:
            work = dict(r)
            work["_sides"] = "".join(sides)
            todo.append(work)
    if not todo:
        log("  no selected physics chains need changes"); return False
    if rig != "standard" and "chest" not in overwrite_regions and all(r["key"] != "chest" for r in todo):
        # a fuller rig widens the hips, thighs and belly towards the chest: an existing chest chain
        # keeps its weights instead of giving part of them to those regions
        chest_ids = {idx[n] for side in "LR" for n in chain_names(REGIONS[0], side) if n in idx}
        if chest_ids:
            preserve_regions = preserve_regions | {"chest"}
            preserve_ids = preserve_ids | chest_ids
    if "C_Spine_d" not in idx: raise ValueError("no C_Spine_d bone")
    pose = poses(m); W = world(bones, pose)
    st = W[idx["C_Spine_d"]][1]
    slots = slot_names(m, names); keep = body_mask(m, slots, st[2]); pos = m["pos"]
    gb, w = skin(m)
    bad = np.array([any(k in b["name"] for k in ARM_BONES) for b in bones])
    armw = (w * bad[gb]).sum(1)
    hair = np.array(["hair" in b["name"].casefold() for b in bones])
    hairw = (w * hair[gb]).sum(1)
    body_gate = _body_influence_gate(armw, hairw)
    keep2 = keep & (body_gate >= 0.5)
    anchors = anatomical_mask(m, slots, keep2)
    body = keep.astype(float) * body_gate
    P = lambda n: W[idx[n]][1]

    # -- where each chain goes: {region key: {side: (b_world, world rotation)}} -----------
    place, masks = {}, {}
    chest_scale = 1.0
    size = chest_tip(m, st, anchors)                   # how exaggerated the body is
    body_scale = chest_falloff_scale(size[0] - st[0], rp["chest_scale_max"]) if size is not None else 1.0
    gain, reach, body_cap = body_weight_gain(body_scale, rig)
    if rig != "standard": log(f"  {RIG_NAMES[rig].lower()} rig: fuller, wider weights so each region moves as one soft mass")
    if body_scale > 1.0 and any(r["key"] != "chest" for r in todo):
        log(f"  large body (chest {size[0] - st[0]:.1f} cm deep): hips, thighs and belly weights x{gain:.2f}")
    for r in todo:
        k = r["key"]
        if k == "chest":
            found = chest_tip(m, st, anchors)
            if found is None:
                log("  could not find the chest on this mesh; using Tifa's position"); found = TIFA_TIP.copy()
            shift = np.clip(found - TIFA_TIP, -MAX_SHIFT, MAX_SHIFT); tip = TIFA_TIP + shift
            pl = {}
            for side, sg in (("L", -1), ("R", 1)):
                b = np.array([tip[0], sg * tip[1], tip[2]]) - (TIFA_TIP - TIFA_B) * np.array([1, sg, 1])
                pl[side] = (b, np.array(TIFA_SPO_WQ[side]), np.array([found[0], sg * found[1], found[2]]))
            place[k] = pl
            chest_scale = chest_falloff_scale(found[0] - st[0], rp["chest_scale_max"])
            log(f"  chest: front {found[0] - st[0]:.1f} cm ahead of the spine; weight falloff x{chest_scale:.2f}")
            masks[k] = lambda sg, _st=st: body * _gate_above(pos[:, 0], _st[0] - 2.0, _st[0] + 2.0) * _side_gate(pos, "L" if sg < 0 else "R")
            continue
        if k == "hips":
            hip = P("C_Hip_a"); tips = hips_tips(pos, anchors, hip)
            dirs = {s: np.array([-0.93, sg * 0.25, -0.25]) for s, sg in (("L", -1), ("R", 1))}
            masks[k] = lambda sg, _h=hip: body * _hips_region_gate(pos, _h, "L" if sg < 0 else "R")
        elif k == "thighs":
            legs = [(P(f"{s}_UpperLeg_a"), P(f"{s}_Foreleg_a") if f"{s}_Foreleg_a" in idx else P(f"{s}_UpperLeg_a") - [0, 0, 36])
                    for s in "LR"]
            tips = thigh_tips(pos, anchors, legs); hip = P("C_Hip_a")
            dirs = {s: THIGH_DIR * [1, sg, 1] for s, sg in (("L", -1), ("R", 1))}
            masks[k] = lambda sg, _h=hip, _l=legs: body * _thigh_region_gate(pos, _h, _l[(sg + 1) // 2][0], "L" if sg < 0 else "R")
        else:   # belly
            hip, spa = P("C_Hip_a"), P("C_Spine_a")
            spb = P("C_Spine_b") if "C_Spine_b" in idx else spa + [0, 0, 8]
            tips = belly_tip(pos, anchors, hip, spa, spb)
            dirs = {"C": np.array([1.0, 0, -0.15])}
            masks[k] = lambda sg, _h=hip, _a=spa: body * _gate_above(pos[:, 0], _a[0] - 2.0, _a[0] + 2.0) * _gate_above(pos[:, 2], _h[2] - 2.0, _h[2] + 3.0)
        if tips is None or any(np.linalg.norm(tips[s] - P(r["parent"].format(s=s))) > 30 for s in tips):
            log(f"  {REGION_NAMES[k].lower()}: could not find that part of the body; chain kept without new weights")
            tips = None
        pl = {}
        for s in r["_sides"]:
            d = dirs[s] / np.linalg.norm(dirs[s])
            t = tips[s] if tips else P(r["parent"].format(s=s)) + d * 12
            pl[s] = (t - d * INSET, facing(d), t if tips else None)
        place[k] = pl
        if tips: log(f"  {REGION_NAMES[k].lower()}: centre " + ", ".join(f"{s} {np.round(pl[s][2], 1).tolist()}" for s in r["_sides"]))

    # -- bones ------------------------------------------------------------
    nb0 = m["nBones"]; info = bytearray(m["boneInfo"]); bp = bytearray(m["bonePose"]); bmap = bytearray(m["boneMap"])
    chain_idx = {}
    added_bones = updated_bones = 0
    for r in todo:
        for s in r["_sides"]:
            par = idx[r["parent"].format(s=s)]; pq, pt = W[par]
            b_world, wq, _ = place[r["key"]][s]
            spo_world = b_world - qrot(wq, [B_LEN, 0, 0])
            lq = qmul(qconj(pq), wq); lt = qrot(qconj(pq), spo_world - pt)
            spo, a, b = chain_names(r, s)
            chain = [(spo, par, list(lq) + list(lt) + [1, 1, 1]),
                     (a, None, [0, 0, 0, 1, 0, 0, 0, 1, 1, 1]),
                     (b, None, [0, 0, 0, 1, B_LEN, 0, 0, 1, 1, 1])]
            prev = par
            for n, pp, p in chain:
                pp = prev if pp is None else pp
                if n in idx:
                    i = idx[n]
                    struct.pack_into("<i", info, i * 12 + 8, pp)
                    struct.pack_into("<10f", bp, i * 40, *p)
                    updated_bones += 1
                else:
                    if n not in names: names.append(n)
                    i = nb0 + added_bones
                    info += struct.pack("<IIi", names.index(n), 0, pp)
                    bp += struct.pack("<10f", *p)
                    bmap += struct.pack("<IIi", names.index(n), 0, i)
                    idx[n] = i
                    added_bones += 1
                chain_idx[n] = i
                prev = i
    m["boneInfo"], m["bonePose"], m["boneMap"] = bytes(info), bytes(bp), bytes(bmap)
    m["nBones"] = nb0 + added_bones
    m["required"] = sorted(set(m["required"]) | set(chain_idx.values()))
    m["active"] = sorted(set(m["active"]) | set(chain_idx.values()))

    # -- weights ----------------------------------------------------------
    wa = {}                                          # a_Phy global bone index -> weight per vertex
    chest_bones = set()
    for r in todo:
        wmax, r0, r1 = r["fall"]
        if r["key"] == "chest":
            wmax = rp["chest_w"]
            r0, r1 = r0 * chest_scale * rp["chest_reach"], r1 * chest_scale * rp["chest_reach"]
        else:
            if r["key"] == "belly" and rp["belly_w"] is not None: wmax = rp["belly_w"] / gain
            wmax, r0, r1 = min(0.95, wmax * gain), r0 * reach, r1 * reach
        for s in r["_sides"]:
            chain = chain_names(r, s)
            c = place[r["key"]][s][2]
            if c is None: continue
            sg = -1 if s == "L" else 1
            f = _smooth(np.linalg.norm(pos - c, axis=1), r0, r1)
            # Region masks are continuous floats, not boolean cut-outs: this avoids
            # visible weight seams at the pelvis, side split and thigh boundary.
            gate = np.asarray(masks[r["key"]](sg), dtype=float)
            wa[chain_idx[chain[1]]] = wmax * f * np.clip(gate, 0.0, 1.0)
            if r["key"] == "chest": chest_bones.add(chain_idx[chain[1]])
    if wa:
        body_only = [g for g in wa if g not in chest_bones]
        if body_only:                                # hips, thighs and belly together stay at body_cap
            sub = sum(wa[g] for g in body_only)
            over = sub > body_cap
            for g in body_only: wa[g][over] *= body_cap / sub[over]
        tot = sum(wa.values())
        cap = np.full(len(pos), rp["chest_cap"] if chest_bones else body_cap)
        if preserve_ids:
            preserved = (w * np.isin(gb, tuple(preserve_ids))).sum(1)
            cap = np.minimum(cap, np.maximum(0.0, 1.0 - preserved))
        over = tot > cap
        if rig != "standard" and len(wa) > 1 and over.any():
            # soft rigs: where regions overlap (the belly under the breasts), the region that holds
            # the vertex most keeps nearly all its weight and the others share what is left (at
            # least OVERLAP_SHARE), so neither mass is halved and the smaller one still moves there
            keys = list(wa)
            M = np.stack([wa[g] for g in keys])
            dom = M.argmax(0)
            rest = tot - M[dom, np.arange(M.shape[1])]
            top = np.minimum(M[dom, np.arange(M.shape[1])], cap - np.minimum(rest, OVERLAP_SHARE))
            scale = np.where(rest > 0, np.clip((cap - top) / np.maximum(rest, 1e-12), 0.0, 1.0), 1.0)
            for j, g in enumerate(keys):
                wa[g][over] = np.where(dom[over] == j, top[over], wa[g][over] * scale[over])
        else:
            for g in wa: wa[g][over] *= cap[over] / tot[over]
        tot = sum(wa.values())
    else:
        tot = np.zeros(len(pos))
    K = influences(m)
    sw = np.frombuffer(m["swData"], np.uint8).reshape(-1, 2 * K).copy()
    moved = 0
    for s in m["sections"]:
        a, b = s["baseVertex"], s["baseVertex"] + s["vertices"]
        replace_local = {}
        for g, parent in replace_parent.items():
            if g not in s["boneMap"]: continue
            if parent not in s["boneMap"]:
                if len(s["boneMap"]) >= 255: raise ValueError("section bone map full")
                s["boneMap"].append(parent)
            replace_local[s["boneMap"].index(g)] = s["boneMap"].index(parent)
        preserve_local = {s["boneMap"].index(g) for g in preserve_ids if g in s["boneMap"]}
        fallback_local = {}
        if preserve_regions:
            for r in todo:
                for side in r["_sides"]:
                    a_bone = chain_idx[chain_names(r, side)[1]]
                    parent = idx[r["parent"].format(s=side)]
                    if parent not in s["boneMap"]:
                        if len(s["boneMap"]) >= 255: raise ValueError("section bone map full")
                        s["boneMap"].append(parent)
                    fallback_local[a_bone] = s["boneMap"].index(parent)
        vs = []
        for v in range(a, b):
            has_replaced_weight = bool(replace_local) and any(
                sw[v, K + j] and int(sw[v, j]) in replace_local for j in range(K))
            if tot[v] > 0.0 or has_replaced_weight:
                vs.append(v)
        if not vs: continue
        loc = {}
        for g in wa:
            if any(wa[g][v] > 0.0 for v in vs):
                if g not in s["boneMap"]:
                    if len(s["boneMap"]) >= 255: raise ValueError("section bone map full")
                    s["boneMap"].append(g)
                loc[g] = s["boneMap"].index(g)
        mx = s["maxInf"]
        for v in vs:
            inf = {}; protected_inf = {}
            for j in range(K):
                li = int(sw[v, j])
                if not sw[v, K + j]: continue
                weight = sw[v, K + j] / 255
                if li in preserve_local:
                    protected_inf[li] = protected_inf.get(li, 0) + weight
                    continue
                li = replace_local.get(li, li)
                inf[li] = inf.get(li, 0) + weight
            if preserve_regions:
                protected_total = sum(protected_inf.values())
                remaining = sum(inf.values())
                keep_w = max(0.0, 1.0 - protected_total - tot[v])
                if remaining > 0.0:
                    inf = {k: x * keep_w / remaining for k, x in inf.items()}
                inf.update(protected_inf)
            elif replace_local:
                remaining = sum(inf.values())
                if remaining > 0.0:
                    keep_w = 1 - tot[v]
                    inf = {k: x * keep_w / remaining for k, x in inf.items()}
                elif tot[v] > 0.0:
                    new_total = sum(wa[g][v] for g in loc)
                    inf = {loc[g]: wa[g][v] / new_total for g in loc if wa[g][v] > 0.0}
            else:
                keep_w = 1 - tot[v]
                inf = {k: x * keep_w for k, x in inf.items()}
            for g, li in loc.items():
                if wa[g][v] > 0.0: inf[li] = inf.get(li, 0) + wa[g][v]
            if preserve_regions:
                remainder = 1.0 - sum(inf.values())
                if remainder > 1e-8:
                    fallback = next((fallback_local[g] for g in fallback_local if g in wa and wa[g][v] > 0.0), None)
                    if fallback is None and replace_local:
                        fallback = next(iter(replace_local.values()))
                    if fallback is not None: inf[fallback] = inf.get(fallback, 0.0) + remainder
            if preserve_regions:
                fixed = [(g, x) for g, x in inf.items() if g in preserve_local]
                other = [(g, x) for g, x in inf.items() if g not in preserve_local]
                top = fixed + sorted(other, key=lambda kv: -kv[1])[:K - len(fixed)]
            else:
                top = sorted(inf.items(), key=lambda kv: -kv[1])[:K]
            tw = sum(x for _, x in top)
            if tw <= 0.0: continue
            q = _quant([x / tw for _, x in top])
            row = [0] * (2 * K)
            for j, ((k, _), qq) in enumerate(zip(top, q)):
                row[j] = k; row[K + j] = qq
            sw[v] = row; mx = max(mx, sum(1 for qq in q if qq)); moved += 1
        s["maxInf"] = min(K, mx)
    m["swData"] = sw.tobytes()
    actions = []
    if added_bones: actions.append(f"added {added_bones} bones")
    if updated_bones: actions.append(f"replaced {updated_bones} existing bones")
    log(f"  {'; '.join(actions)} ({', '.join(REGION_NAMES[r['key']].lower() for r in todo)}); "
        f"{moved} vertices updated; total physics influence capped at {rp['chest_cap'] if chest_bones else body_cap:.2f}")
    return True


# ------------------------------------------------------------------ BNM
# -- breast weights a costume ships with ---------------------------------------------------
# Some costumes come with their own chest chain and weights in which the breasts follow the
# chain at full strength right up to a line above the nipple and then not at all. In motion the
# upper breast moves while the chest just above it stays put, which shows as a shelf. Those
# costumes get the upper edge of their breast weights blended into the chest; costumes whose
# breast weights already fade out (including every chain Wardrobe VII adds) are left alone.
EDGE_SIGMA = 4.5            # cm: width of the blend
EDGE_RAMP = 3.0             # cm above the nipple line over which the blend fades in
EDGE_REACH = 20.0           # cm above the nipple line that can be changed
EDGE_SLOPE = 0.2            # weight lost per cm across the upper edge that counts as hard
EDGE_W_MAX = 0.95


def _chest_edge_setup(m, names):
    bones = bone_list(m, names); idx = {b["name"]: i for i, b in enumerate(bones)}
    if "C_Spine_d" not in idx: return None
    sides = [s for s in "LR" if f"{s}_Breast_a_Phy" in idx]
    if not sides: return None
    W = world(bones, poses(m)); spine = W[idx["C_Spine_d"]][1]
    slots = slot_names(m, names); keep = body_mask(m, slots, spine[2])
    gb, w = skin(m)
    arm = np.array([any(k in b["name"] for k in ARM_BONES) for b in bones])
    armw = (w * arm[gb]).sum(1)
    return dict(bones=bones, idx=idx, sides=sides, spine=spine, verts=np.where(keep)[0], gb=gb, w=w, armw=armw)


def _edge_slope(P, f, gate, hot, tip_z):
    """Steepest fall, per cm of height, of the breast weight above the nipple line: the mean
    weight of 1 cm slices of a 6 cm wide column through the breast, from slice to slice."""
    tip_y = np.average(P[hot, 1], weights=f[hot] * np.maximum(P[hot, 0], 0) ** 4 + 1e-12)
    col = (gate > 0.5) & (np.abs(P[:, 1] - tip_y) < 3.0) & (P[:, 2] < tip_z + EDGE_REACH)
    zb = np.floor(P[col, 2] - tip_z).astype(int); fc = f[col]
    rows = [(z, fc[zb == z].mean()) for z in np.unique(zb) if (zb == z).sum() >= 3]
    steps = [(a - b) / (zb_ - za) for (za, a), (zb_, b) in zip(rows, rows[1:]) if zb_ - za <= 2]
    return float(max(steps, default=0.0))


def _upper_edge(m, st, side, sigma, blend=True):
    """(slope, verts, old, new) for one side's breast weights above the nipple line, or None
    when that side has no breast weights. old/new are the breast bones' summed weight; without
    `blend` only the slope is worked out."""
    pos = m["pos"]; v = st["verts"]; P = pos[v]; sg = -1 if side == "L" else 1
    ids = [st["idx"][n] for n in (f"{side}_Breast_a_Phy", f"{side}_Breast_b_Phy") if n in st["idx"]]
    f = (st["w"] * np.isin(st["gb"], ids)).sum(1)[v]
    hot = np.where(f > 0)[0]
    if len(hot) < 20: return None
    tip_z = np.average(P[hot, 2], weights=f[hot] * np.maximum(P[hot, 0], 0) ** 4 + 1e-12)
    gate = (_gate_above(P[:, 2], tip_z, tip_z + EDGE_RAMP) * _side_gate(P, side, 0.5, 2.5)
            * _gate_below(st["armw"][v], 0.0, 0.25)
            * _gate_above(P[:, 0], st["spine"][0] - 2.0, st["spine"][0] + 2.0))
    cand = np.where((gate > 0) & (P[:, 2] < tip_z + EDGE_REACH))[0]
    if not len(cand): return None
    slope = _edge_slope(P, f, gate, hot, tip_z)
    if not blend: return dict(slope=slope, tip_z=float(tip_z))
    near = np.where((P[:, 2] > tip_z - 3 * sigma) & (P[:, 2] < tip_z + EDGE_REACH + 3 * sigma))[0]
    Q, fq = P[near], f[near]
    blur = f[cand].copy()
    for c0 in range(0, len(cand), 1024):
        cc = cand[c0:c0 + 1024]
        d2 = ((P[cc, None, :] - Q[None, :, :]) ** 2).sum(-1)
        g = np.exp(-d2 / (2 * sigma * sigma)); g[d2 > (3 * sigma) ** 2] = 0
        blur[c0:c0 + len(cc)] = (g * fq).sum(1) / g.sum(1)
    old = f[cand]; new = old + gate[cand] * (blur - old)
    return dict(slope=slope, tip_z=float(tip_z), verts=v[cand], old=old, new=new, ids=ids)


def chest_edge_hardness(m, names, sigma=EDGE_SIGMA):
    """{side: steepest weight change per cm at the upper edge of the breast weights}."""
    st = _chest_edge_setup(m, names)
    if st is None: return {}
    out = {}
    for side in st["sides"]:
        e = _upper_edge(m, st, side, sigma, blend=False)
        if e is not None: out[side] = e["slope"]
    return out


def soften_chest_edge(m, names, log=print, sigma=EDGE_SIGMA, slope=EDGE_SLOPE):
    """Blend a hard upper edge of the costume's own breast weights into the chest, in place.
    Only weights above the nipple line, on the front of the chest and away from the arms, change;
    weight taken from or given to the breast bones comes from or goes back to the vertex's other
    bones in proportion. Returns True when the mesh changed."""
    st = _chest_edge_setup(m, names)
    if st is None: return False
    K = influences(m)
    sw = np.frombuffer(m["swData"], np.uint8).reshape(-1, 2 * K).copy()
    gb, w = st["gb"], st["w"]
    section_of = np.zeros(len(m["pos"]), np.int64)
    for i, s in enumerate(m["sections"]):
        section_of[s["baseVertex"]:s["baseVertex"] + s["vertices"]] = i
    changed = 0
    for side in st["sides"]:
        e = _upper_edge(m, st, side, sigma, blend=False)
        if e is None or e["slope"] <= slope: continue
        e = _upper_edge(m, st, side, sigma)
        a_id = st["idx"][f"{side}_Breast_a_Phy"]
        for v, old, new in zip(e["verts"], e["old"], e["new"]):
            nw = float(np.clip(new, 0.0, EDGE_W_MAX))
            if abs(nw - old) * 255 <= 0.5: continue
            ws = w[v].copy(); mine = np.isin(gb[v], e["ids"]) & (ws > 0)
            if not mine.any():
                free = np.where(ws == 0)[0]
                bm = list(m["sections"][section_of[v]]["boneMap"])
                if not len(free) or a_id not in bm: continue
                sw[v, free[0]] = bm.index(a_id); mine[free[0]] = True; ws[free[0]] = 0.0
                share = mine.astype(float)
            else:
                share = np.where(mine, ws, 0.0) / ws[mine].sum()
            rest = ws[~mine].sum()
            if rest <= 0: continue
            ws[~mine] *= (1.0 - nw) / rest
            ws[mine] = nw * share[mine]
            sw[v, K:] = _quant(ws); changed += 1
        log(f"  {side} breast: upper edge {e['slope']:.2f}/cm, blended into the chest")
    if not changed: return False
    m["swData"] = sw.tobytes()
    log(f"  breast weights blended into the chest on {changed} vertices")
    return True


def _d(node): return {x[0]: x[3] for x in node}
def _G(n, k): return next(x for x in n if x[0] == k)
def _set(node, k, v):
    _G(node, k)[3] = v

def _bnm_parents(tree):
    return {_d(b).get("mParentName") or "" for b in _G(tree, "mBodies")[3]}

def bnm_missing(tree):
    par = _bnm_parents(tree)
    return [r["key"] for r in REGIONS if not any(p.endswith(f"_{r['part']}_b_Phy") for p in par)]

def has_bnm_chain(tree):
    """True when the BNM has bodies for every region."""
    return not bnm_missing(tree)

def inject_bnm(tree, tifa_tree, log=print):
    """Add Bonamik bodies (a kinematic, b dynamic), cones and a group for every region the
    BNM lacks, copied from Tifa's chest bodies. Collision bodies are left out: they hang
    off Tifa-only arm and spine bodies. Returns True if anything was added."""
    miss = bnm_missing(tree)
    if not miss:
        log("  BNM already has every physics chain"); return False
    tb = _G(tifa_tree, "mBodies")[3]; tc = _G(tifa_tree, "mCones")[3]
    pick = [b for b in tb if _d(b)["mGroupName"] == "Bust"]
    assert len(pick) == 4, [_d(b)["mName"] for b in pick]
    body_group = next(g for g in _G(tifa_tree, "mGroups")[3] if _d(g)["m_GroupName"] == "Bust")
    bodies = _G(tree, "mBodies")[3]; cones = _G(tree, "mCones")[3]; groups = _G(tree, "mGroups")[3]
    have = {_d(b)["mName"] for b in bodies}; gnames = {_d(g)["m_GroupName"] for g in groups}
    added = []
    for r in REGIONS:
        if r["key"] not in miss: continue
        ren = {}
        for b in pick:
            par = _d(b)["mParentName"]                      # L/R_Breast_a/b_Phy
            side = par[0]
            if r["sides"] == "C":
                if side != "L": continue
                side = "C"
            npar = f"{side}_{r['part']}_{par.split('_', 2)[2]}"
            nb = copy.deepcopy(b); new = "Bdy_Inj_" + npar + "_0_1"; assert new not in have, new
            _set(nb, "mName", new); _set(nb, "mParentName", npar); _set(nb, "mGroupName", r["group"])
            ren[_d(b)["mName"]] = new; bodies.append(nb); have.add(new)
        nc = 0
        for c in tc:
            d = _d(c)
            if d["mA"] in ren and d["mB"] in ren:
                x = copy.deepcopy(c); _set(x, "mA", ren[d["mA"]]); _set(x, "mB", ren[d["mB"]])
                for k, v in r.get("cone", {}).items(): _set(x, k, v)
                if r["sides"] == "C":
                    io = list(d["mInnerOffset"]); io[0] = 0.0; _set(x, "mInnerOffset", io)
                cones.append(x); nc += 1
        if r["group"] not in gnames:
            g = copy.deepcopy(body_group); _set(g, "m_GroupName", r["group"]); groups.append(g); gnames.add(r["group"])
        added.append(f"{REGION_NAMES[r['key']].lower()} +{len(ren)} bodies +{nc} cones")
    log("  BNM: " + "; ".join(added))
    return True
