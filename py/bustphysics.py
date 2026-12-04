"""Bust physics for Remake ports, in the layout Outfit Manager (Nexus FF7 Remake mod 2289) uses.

Outfit Manager's jiggle meshes add, per side, a static pivot L/R_Breast_Spo under C_Spine_d, a
weighted bone L/R_Breast_a_Phy under it and a simulated tip L/R_Breast_b_Phy 22 cm along a's +X.
Only a_Phy carries skin weight: a soft radial layer (at most about 0.7) taken from the bones the
chest already follows. The outfit's Bonamik asset (PC####_00_BNM) gets one "Bust" solver with a
kinematic a body and a dynamic b body per side, joined by a cone link. Nothing else in the asset
changes. Outfit Manager's bounce levels scale these bodies and links at run time.

    add_bones(m, names, rnames, rparents)    -> new bone indices, edits the parsed mesh m in place
    add_weights(B, W, pos, centers, a_bones, chest) -> edits the per-vertex bones/weights in place
    add_solver(bnm)                          -> edits a remakebnm.load() tree in place
    remake_layer(B, W, pos, bust, rnames, rworld, chest) -> re-weights a ported chest in place
"""
import struct
import numpy as np

SIDES = ("L", "R")
PARENT = "C_Spine_d"
# local transforms (quaternion xyzw, translation cm) relative to the parent, from Outfit Manager's meshes
SPO = {
    "L": ((0.4311748, 0.53147954, 0.46238342, 0.5637547), (-0.778408, -11.897127, -0.608076)),
    "R": ((0.5637547, 0.46238342, 0.53147954, 0.43117484), (-0.778408, -11.897127, 0.6080723)),
}
TIP = 22.0
# radial falloff of the a_Phy weight (cm from the breast centre -> weight). The centre sits about 3 cm
# inside the surface, so the front of the chest gets about 0.65, close to vanilla Remake Tifa.
FALLOFF_D = np.array([0.0, 1.0, 3.0, 5.0, 7.0, 10.0, 12.0])
FALLOFF_W = np.array([0.70, 0.70, 0.65, 0.45, 0.22, 0.06, 0.0])
RADIUS = 12.0

SOLVER = {"GroupName": "Bust", "IsEnable": 1, "IsUseConeSEQ": 1, "IsEnableDraw": 0, "ColIter": 1, "ConsIter": 0,
          "ConeIter": 2, "LinkIter": 2, "SolverIter": 2, "TagId": 0, "CollisionTagId": 0, "EnableGround": 0,
          "LODdistance": 150.0, "RefUpVec": 0}
BODY = {"Inertia": 0.0, "IsCollision": 0, "IsMultipleCollisionObject": 0, "ColShape": 1, "AddiConstType": 0,
        "LocalTransCoeff": 0.5, "MaxLocalTrans": 1.0, "LocalTransform": [0.0, 0.0, 0.0],
        "LocalRotation": [0.0, 0.0, 0.0, 1.0], "CollisionBatchNo": 0, "LocalScale": [1.0, 1.0, 1.0],
        "ConcaveRatio": 0.0, "ParkRate": 0.0, "Bounciness": 0.0}
BODY_A = {"IsKinematic": 1, "Mass": 0.5, "Radius": 1.0, "Damping": 0.0, "Friction": 0.2, "WindDrag": 1.0,
          "WindLift": 0.15, "AddiConstStr": 0.5, "AddiConstRad": 0.5, "LFcoeff": 1.0, "MaxLF": 15.0,
          "LFdrag": 1.0, "LFlift": 0.15}
BODY_B = {"IsKinematic": 0, "Mass": 0.05, "Radius": 4.5, "Damping": 0.22, "Friction": 0.0, "WindDrag": 0.0,
          "WindLift": 0.0, "AddiConstStr": 0.0, "AddiConstRad": 6.0, "LFcoeff": 0.65, "MaxLF": 12.0,
          "LFdrag": 0.08, "LFlift": 0.08}
LINK = {"LinkType": 1, "IsSelfCollision": 0, "EnableJointTwist": 0, "EnableCone": 1, "EnableConeAnimation": 0,
        "LinkStr": 0.8, "LinkParentStr": 0.5, "ConeInnerStr": 0.16, "ConeOuterStr": 0.36, "ConeParentStr": 0.8,
        "LimitY": 11.0, "LimitZ": 11.0, "ConeOffsetY": 0.0, "ConeOffsetZ": 0.0, "LimitOffsetY": 0.0,
        "LimitOffsetZ": 0.0, "IsCollisionReceiver": 0, "IsCollisionRepulsor": 0, "IsLRA": 0, "LRAstr": 1.0,
        "LRAdamping": 0.0, "LinkBatchNo": 0xFFFFFFFF, "ConeBatchNo": 0, "CollisionBatchNo": 0, "PinRadius": 0.0,
        "PinStr": 0.0, "KdiTrans": 0.0, "KdiRot": 0.0, "ConcaveRatio": 0.0}


def bone_names():
    """The six bones, parents first: Spo, a, b for each side."""
    return [f"{s}_Breast_{k}" for k in ("Spo", "a_Phy", "b_Phy") for s in SIDES]


def _skeleton_at(m):
    o = m["mat_at"] + 4 + m["nmat"] * 36
    return o


def add_bones(m, name_index, rnames, rparents):
    """Append the six bones to a parsed Remake mesh (remakemesh.parse). name_index: {name: index in the
    .uasset name table} for the six names. Returns {name: bone index}; rnames/rparents are extended."""
    if PARENT not in rnames: raise ValueError(f"the skeleton has no {PARENT}")
    if has_bones(rnames): raise ValueError("the skeleton already has bust physics bones")
    d = bytearray(m["d"]); o = _skeleton_at(m)
    n = struct.unpack_from("<I", d, o)[0]
    info_end = o + 4 + 12 * n
    pose_at = info_end; npose = struct.unpack_from("<I", d, pose_at)[0]; pose_end = pose_at + 4 + 40 * npose
    map_at = pose_end; nmap = struct.unpack_from("<I", d, map_at)[0]; map_end = map_at + 4 + 12 * nmap
    if not (npose == n and nmap == n): raise ValueError("unexpected reference skeleton layout")
    idx = {}; info, pose, nmap_rows = b"", b"", b""
    for k, name in enumerate(bone_names()):
        side, kind = name[0], name.split("_", 2)[2]
        parent = rnames.index(PARENT) if kind == "Spo" else idx[f"{side}_Breast_{'Spo' if kind == 'a_Phy' else 'a_Phy'}"]
        if kind == "Spo": q, t = SPO[side]
        else: q, t = (0.0, 0.0, 0.0, 1.0), ((0.0, 0.0, 0.0) if kind == "a_Phy" else (TIP, 0.0, 0.0))
        bi = n + k
        info += struct.pack("<IIi", name_index[name], 0, parent)
        pose += struct.pack("<10f", *q, *t, 1.0, 1.0, 1.0)
        nmap_rows += struct.pack("<IIi", name_index[name], 0, bi)
        idx[name] = bi; rnames.append(name); rparents.append(parent)
    total = n + len(idx)
    out = (d[:o] + struct.pack("<I", total) + d[o + 4:info_end] + info
           + struct.pack("<I", total) + d[pose_at + 4:pose_end] + pose
           + struct.pack("<I", total) + d[map_at + 4:map_end] + nmap_rows + d[map_end:])
    grow = len(out) - len(d)
    m["d"] = bytes(out)
    for L in m["lods"]:                                   # everything after the skeleton moved
        L.start += grow
    m["lod_count_at"] += grow; m["tail_at"] += grow
    return idx


def has_bones(rnames):
    """True when the skeleton already has all six bones (vanilla Remake Tifa does), False when it has
    none; raises when it has only some of them."""
    got = [n in rnames for n in bone_names()]
    if all(got): return True
    if any(got): raise ValueError("the skeleton has only some of the bust physics bones")
    return False


def has_solver(bnm):
    return any(s.get("GroupName") == "Bust" for s in bnm.get("Solvers", []))


def surface_center(pos, a, b, radius=8.0, depth=3.0):
    """The breast centre for the weight layer: on the chain's axis (a -> b), `depth` cm inside the
    front-most mesh surface within `radius` cm of the axis. The pivot itself sits inside the torso."""
    a = np.asarray(a, float); b = np.asarray(b, float)
    L = np.linalg.norm(b - a)
    if L < 1e-6: return a
    d = (b - a) / L
    rel = pos - a; t = rel @ d
    perp = np.linalg.norm(rel - t[:, None] * d, axis=1)
    sel = (perp < radius) & (t > 0) & (t < 1.5 * L)
    if not sel.any(): return a + d * min(8.0, L)
    return a + d * max(0.0, float(np.percentile(t[sel], 98)) - depth)


def falloff(dist):
    return np.interp(dist, FALLOFF_D, FALLOFF_W, right=0.0)


def add_weights(B, W, pos, centers, a_bones, chest):
    """Blend the a_Phy layer into per-vertex weights. B: (nv, K) bone indices, W: (nv, K) float
    weights (rows sum to 1), pos: (nv, 3). centers: {side: (3,) breast centre}; a_bones: {side: bone};
    chest: bone indices the layer may draw from (chest and spine bones). Returns vertices changed."""
    nv, K = B.shape
    sides = list(centers)
    cen = np.array([centers[s] for s in sides])
    dist = np.linalg.norm(pos[:, None, :] - cen[None], axis=2)
    near = dist.argmin(1); dmin = dist[np.arange(nv), near]
    chest = np.asarray(sorted(chest), np.int64)
    on_chest = np.isin(B, chest) & (W > 0)
    share = (W * on_chest).sum(1)
    wa = np.minimum(falloff(dmin), share)
    todo = np.nonzero((wa > 0.004) & (dmin < RADIUS))[0]
    for v in todo:
        a = a_bones[sides[near[v]]]
        take = wa[v]
        W[v] = np.where(on_chest[v], W[v] * (1 - take / share[v]), W[v])
        slot = np.nonzero(W[v] <= 0)[0]
        if len(slot): j = slot[0]
        else:
            j = int(W[v].argmin()); take += W[v, j]       # drop the smallest influence into the new one
        B[v, j] = a; W[v, j] = take
    return len(todo)


def remake_layer(B, W, pos, bust, rnames, rworld, chest):
    """Weight a ported chest to Remake's bust chain the way Remake's own outfits are weighted.

    Rebirth and Remake simulate the bust differently: Rebirth costumes hang much of the chest
    on the simulated tip (b_Phy), while Remake moves only a soft layer on the pivot (a_Phy) and
    lets the tip swing much further. Rebirth's weights on Remake's chain make the chest sag far
    below its shape. So any weight on the six bust bones goes back to the chest bone (C_Spine_d)
    and the Remake layer is added on top. Weights do not move the mesh at rest, so the chest
    keeps its size and shape.

    B, W: (nv, K) bone indices and float weights (rows sum to 1), edited in place.
    bust: {bone name: index} for the six bones; rworld: (n, 3) bone world positions;
    chest: bone indices the layer may draw from. Returns (vertices moved off the chain,
    vertices on the new layer)."""
    six = np.array(sorted(bust.values()), np.int64)
    on = np.isin(B, six) & (W > 0)
    moved = int(on.any(1).sum())
    if moved:
        B[on] = rnames.index(PARENT)
        chest = set(chest) | {rnames.index(PARENT)}
    a_bones = {sd: bust[f"{sd}_Breast_a_Phy"] for sd in SIDES}
    centers = {sd: surface_center(pos, rworld[bust[f"{sd}_Breast_a_Phy"]], rworld[bust[f"{sd}_Breast_b_Phy"]])
               for sd in SIDES}
    return moved, add_weights(B, W, pos, centers, a_bones, chest)


def add_solver(bnm):
    """Append the Bust solver, its four bodies and two cone links to a remakebnm.load() tree."""
    sm = bnm["SceneManager"]
    if has_solver(bnm): raise ValueError("the asset already has a Bust solver")
    gid = int(sm.get("TotalGroup", len(bnm.get("Solvers", []))))
    bnm.setdefault("Solvers", []).append(dict(SOLVER, GroupId=gid))
    bodies = bnm.setdefault("Bodies", []); links = bnm.setdefault("Links", [])
    for side in SIDES:
        ia = len(bodies); ib = ia + 1
        a, b = f"{side}_Breast_a_Phy", f"{side}_Breast_b_Phy"
        cols = {f"ColId[{k}]": -1 for k in range(8)}
        bodies.append(dict(BODY, **BODY_A, **cols, Index=ia, JointName=a, ParentBodyName="", ChildBodyName=b + "_Body0",
                           ParentId=-1, ChildId=ib, GroupId=gid))
        bodies.append(dict(BODY, **BODY_B, **cols, Index=ib, JointName=b, ParentBodyName=a + "_Body0", ChildBodyName="",
                           ParentId=ia, ChildId=-1, GroupId=gid))
        links.append(dict(LINK, ParentBodyName=a, ChildBodyName=b, ParentId=ia, ChildId=ib))
    sm["TotalGroup"] = gid + 1
    sm["TotalConesInBatch[0]"] = int(sm.get("TotalConesInBatch[0]", 0)) + 2
    for k in ("TotalKinematics", "TotalCones", "TotalLinks", "TotalChainRootParticles"):
        bnm[k] = int(bnm.get(k, 0)) + 2
    return bnm
