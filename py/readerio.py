"""Load a mesh exported by WardrobeReader (mesh.json + raw buffers)."""
import json, os
import numpy as np

MAXINF = 12

def load(d):
    m = json.load(open(os.path.join(d, "mesh.json")))
    n, nuv = m["vertices"], m["uvSets"]
    m["pos"] = np.fromfile(os.path.join(d, "pos.f32"), np.float32).reshape(n, 3)
    m["tangent"] = np.fromfile(os.path.join(d, "tangent.u32"), np.uint32).reshape(n, 2)
    m["uv"] = np.fromfile(os.path.join(d, "uv.f32"), np.float32).reshape(n, nuv, 2)
    m["bone"] = np.fromfile(os.path.join(d, "bone.u16"), np.uint16).reshape(n, MAXINF)
    m["weight"] = np.fromfile(os.path.join(d, "weight.u16"), np.uint16).reshape(n, MAXINF)
    m["index"] = np.fromfile(os.path.join(d, "index.u32"), np.uint32)
    c = os.path.join(d, "color.u8")
    m["color"] = np.fromfile(c, np.uint8).reshape(n, 4) if os.path.exists(c) else None
    return m

def qmul(a, b):
    ax, ay, az, aw = a; bx, by, bz, bw = b
    return np.array([aw*bx + ax*bw + ay*bz - az*by, aw*by - ax*bz + ay*bw + az*bx,
                     aw*bz + ax*by - ay*bx + az*bw, aw*bw - ax*bx - ay*by - az*bz])

def qrot(q, v):
    u = np.array(q[:3]); w = q[3]
    return v + 2*np.cross(u, np.cross(u, v) + w*v)

def world(bones):
    """Component-space (t, q) per bone, UE convention: child = parent * local."""
    W = []
    for b in bones:
        t, q = np.array(b["t"], float), np.array(b["q"], float)
        if b["parent"] >= 0:
            pt, pq = W[b["parent"]]
            t = pt + qrot(pq, t); q = qmul(pq, q)
        W.append((t, q / np.linalg.norm(q)))
    return W
