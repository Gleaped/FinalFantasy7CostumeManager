"""Read and tune cooked Bonamik physics assets (the game's *_BNM packages).

A BNM package is a zen package whose export is a list of tagged properties. The bodies the
simulation moves live in its mBodies array; each body is itself a tagged property list. This
module reads every property of every body (not only m_Bounciness) and edits float fields in
place, so the package size, body count and every other value stay exactly as cooked.

    python bonamik.py dump <container.utoc> [out.json]     every field of every body, as JSON

Field names differ between bodies (springs, limits, gravity, damping...). The dump is what the
tuning profiles in physics.py are written against.
"""
import json, math, os, re, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path: sys.path.insert(0, HERE)

# Vectors and rotators cooked as three little-endian floats.
_VECTOR_STRUCTS = {"Vector": 3, "Rotator": 3, "Vector2D": 2, "Vector4": 4, "Quat": 4, "LinearColor": 4}


def _zen():
    import convert  # noqa: F401  (puts the Mesh Patcher lib on sys.path)
    import zen
    return zen


def _name(raw, offset, z):
    index, number = struct.unpack_from("<II", raw, offset)
    return z.name_at(index, number), offset + 8


def _tags(raw, z, offset, limit):
    """Tagged property headers: [dict(name, type, meta, start, end, bool)] and the end offset."""
    out = []
    while offset <= limit - 8:
        name, offset = _name(raw, offset, z)
        if name == "None":
            return out, offset
        kind, offset = _name(raw, offset, z)
        size = struct.unpack_from("<i", raw, offset)[0]
        offset += 8
        meta, flag = None, None
        if kind == "StructProperty":
            meta, offset = _name(raw, offset, z); offset += 16
        elif kind in ("ArrayProperty", "SetProperty", "EnumProperty", "ByteProperty"):
            meta, offset = _name(raw, offset, z)
        elif kind == "MapProperty":
            a, offset = _name(raw, offset, z); b, offset = _name(raw, offset, z); meta = (a, b)
        elif kind == "BoolProperty":
            flag = bool(raw[offset]); offset += 1
        offset += 1                                   # HasPropertyGuid
        end = offset + size
        if size < 0 or end > limit:
            raise RuntimeError(f"property {name} runs past its export")
        out.append(dict(name=name, type=kind, meta=meta, start=offset, end=end, bool=flag))
        offset = end
    raise RuntimeError("tagged property list has no terminator")


def _value(raw, z, p):
    """A readable value for one property (None for ones this reader does not decode)."""
    k, s, e = p["type"], p["start"], p["end"]
    if k == "FloatProperty" and e - s == 4: return struct.unpack_from("<f", raw, s)[0]
    if k == "DoubleProperty" and e - s == 8: return struct.unpack_from("<d", raw, s)[0]
    if k == "IntProperty" and e - s == 4: return struct.unpack_from("<i", raw, s)[0]
    if k == "UInt32Property" and e - s == 4: return struct.unpack_from("<I", raw, s)[0]
    if k == "BoolProperty": return p["bool"]
    if k == "StrProperty" and e - s >= 4: return _fstring(raw, s)[0]
    if k in ("NameProperty", "EnumProperty") and e - s == 8: return _name(raw, s, z)[0]
    if k == "ByteProperty":
        if e - s == 1: return raw[s]
        if e - s == 8: return _name(raw, s, z)[0]
    if k == "StructProperty":
        n = _VECTOR_STRUCTS.get(p["meta"])
        if n and e - s == 4 * n: return list(struct.unpack_from(f"<{n}f", raw, s))
        try:
            inner, _ = _tags(raw, z, s, e)
            return {q["name"]: _value(raw, z, q) for q in inner}
        except (RuntimeError, struct.error, IndexError, KeyError):
            return None
    return None


def _struct_array(raw, z, p):
    """Elements of an array of tagged structs: [[tag, ...], ...]."""
    count = struct.unpack_from("<i", raw, p["start"])[0]
    if count < 0 or count > 100000: raise RuntimeError("invalid array length")
    offset = p["start"] + 4
    _, offset = _name(raw, offset, z)
    inner_type, offset = _name(raw, offset, z)
    offset += 8
    _, offset = _name(raw, offset, z)
    offset += 17
    if inner_type != "StructProperty": raise RuntimeError("not an array of structs")
    items = []
    for _ in range(count):
        tags, offset = _tags(raw, z, offset, p["end"])
        items.append(tags)
    return items


def _unv_plain(value):
    if isinstance(value, tuple) and len(value) == 3 and isinstance(value[1], str):
        value = value[2]
    if isinstance(value, dict):
        return {key: _unv_plain(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_unv_plain(item) for item in value]
    return value


def bodies(raw, z=None):
    """[(export index, body index, {field: tag})] for every mBodies element in a BNM package."""
    z = z or _zen().ZenPackage(raw)
    start = z.export_data_start()
    out = []
    for ei, export in enumerate(z.exports):
        end = start + export["size"]
        top, _ = _tags(raw, z, start, end)
        for p in top:
            if p["name"] == "mBodies" and p["type"] == "ArrayProperty" and p["meta"] == "StructProperty":
                for bi, tags in enumerate(_struct_array(raw, z, p)):
                    out.append((ei, bi, {t["name"]: t for t in tags}))
        start = end
    return out


# ---------------------------------------------------------------- unversioned packages
# Rebirth cooks its BNMs with unversioned properties (no names, just a fragment header of
# property indices). Their order comes from bnm_schema.json, learned from tagged BNMs.
_UNVERSIONED = 0x2000
_SCALARS = {"FloatProperty": "f", "IntProperty": "i", "UInt32Property": "I", "DoubleProperty": "d",
            "ObjectProperty": "i", "Int64Property": "q", "UInt64Property": "Q"}
_SCHEMA = None


def _schema_path():
    """bnm_schema.json: next to this file, or in the app bundle (PyInstaller unpacks data files
    to sys._MEIPASS) or the app folder's py\\ when the exe was built without it."""
    here = [HERE, getattr(sys, "_MEIPASS", ""), os.path.join(os.path.dirname(sys.executable), "py")]
    for d in here:
        f = os.path.join(d, "bnm_schema.json") if d else ""
        if f and os.path.isfile(f): return f
    raise RuntimeError("bnm_schema.json is missing from this build of Wardrobe VII; "
                       "reinstall the release or rebuild with WardrobeVII.spec")


def _schema():
    global _SCHEMA
    if _SCHEMA is None:
        with open(_schema_path(), encoding="utf-8") as stream:
            raw = json.load(stream)
        _SCHEMA = {s: {i: (n, t, tuple(m) if isinstance(m, list) else m) for i, n, t, m in v} for s, v in raw.items()}
    return _SCHEMA


def _unv_header(raw, o):
    frags, zeros = [], 0
    while True:
        v = struct.unpack_from("<H", raw, o)[0]; o += 2
        skip, hz, last, num = v & 0x7F, (v >> 7) & 1, (v >> 8) & 1, v >> 9
        frags.append((skip, hz, num)); zeros += num if hz else 0
        if last: break
    mask = []
    if zeros:
        size = 1 if zeros <= 8 else 2 if zeros <= 16 else 4 * ((zeros + 31) // 32)
        bits = int.from_bytes(raw[o:o + size], "little"); o += size
        mask = [(bits >> k) & 1 for k in range(zeros)]
    present, idx, zi = [], 0, 0
    for skip, hz, num in frags:
        idx += skip
        for _ in range(num):
            zero = bool(mask[zi]) if hz else False; zi += hz
            present.append((idx, zero)); idx += 1
    return present, o


def _fstring(raw, o):
    n = struct.unpack_from("<i", raw, o)[0]; o += 4
    if n == 0: return "", o
    if n < 0: return raw[o:o - 2 * n - 2].decode("utf-16-le"), o - 2 * n
    return raw[o:o + n - 1].decode("utf-8", "replace"), o + n


def _unv_value(raw, z, o, kind, meta):
    if kind == "BoolProperty": return bool(raw[o]), o + 1
    if kind == "FixedArrayProperty":
        inner, count, inner_meta = meta
        values = []
        for _ in range(count):
            value, o = _unv_value(raw, z, o, inner, inner_meta)
            values.append(value)
        return values, o
    if kind in _SCALARS:
        f = _SCALARS[kind]; return struct.unpack_from("<" + f, raw, o)[0], o + struct.calcsize(f)
    if kind == "NameProperty": return _name(raw, o, z)
    if kind in ("EnumProperty", "ByteProperty"): return raw[o], o + 1
    if kind == "StrProperty": return _fstring(raw, o)
    if kind == "StructProperty":
        n = _VECTOR_STRUCTS.get(meta)
        if n: return list(struct.unpack_from(f"<{n}f", raw, o)), o + 4 * n
        return _unv_struct(raw, z, o, meta)
    if kind == "ArrayProperty":
        count = struct.unpack_from("<i", raw, o)[0]; o += 4
        if count < 0 or count > 100000: raise RuntimeError(f"invalid array length in {kind}")
        inner, sname = meta
        items = []
        for _ in range(count):
            v, o = _unv_value(raw, z, o, inner, sname)
            items.append(v)
        return items, o
    raise RuntimeError(f"unversioned {kind} not supported")


def _unv_struct(raw, z, o, sname):
    fields = _schema().get(sname)
    if fields is None: raise RuntimeError(f"no schema for {sname}")
    present, o = _unv_header(raw, o)
    out = {}
    for idx, zero in present:
        if idx not in fields: raise RuntimeError(f"{sname}: property index {idx} not in bnm_schema.json")
        name, kind, meta = fields[idx]
        if zero:
            if kind in _SCALARS or kind in ("EnumProperty", "ByteProperty"):
                out[name] = 0
            elif kind == "BoolProperty":
                out[name] = False
            elif kind == "ArrayProperty":
                out[name] = []
            elif kind == "FixedArrayProperty":
                inner, count, inner_meta = meta
                empty = False if inner == "BoolProperty" else 0 if inner in _SCALARS or inner in ("ByteProperty", "EnumProperty") else ""
                out[name] = [empty] * count
            else:
                out[name] = None
            continue
        out[name], o = _unv_value(raw, z, o, kind, meta)
    return out, o


def dump(raw):
    """Every top-level property and every body field, decoded where possible."""
    z = _zen().ZenPackage(raw)
    start = z.export_data_start()
    if getattr(z, "pkg_flags", 0) & _UNVERSIONED:
        return [_unv_plain(props) for props in _unv_assets(raw, z)]
    exports = []
    for export in z.exports:
        end = start + export["size"]
        top, _ = _tags(raw, z, start, end)
        props = {}
        for p in top:
            if p["type"] == "ArrayProperty" and p["meta"] == "StructProperty":
                try:
                    props[p["name"]] = [{t["name"]: _value(raw, z, t) for t in tags} for tags in _struct_array(raw, z, p)]
                    continue
                except (RuntimeError, struct.error):
                    pass
            props[p["name"]] = _value(raw, z, p) if p["type"] != "ArrayProperty" else f"<array of {p['meta']}>"
        exports.append(props)
        start = end
    return exports


def body_names(raw, z, fields):
    """The name values of one tagged body (its bone and body names), for selecting bodies by name."""
    out = []
    for t in fields.values():
        try:
            if t["type"] == "NameProperty": out.append(_value(raw, z, t) or "")
            elif t["type"] == "StrProperty": out.append(_fstring(raw, t["start"])[0])
        except (struct.error, IndexError, KeyError, UnicodeDecodeError): pass
    return [n for n in out if n and n != "None"]


def _unv_walk(raw, z, o, sname):
    """Like _unv_struct, but every field is (offset or None, kind, value): floats and vectors keep
    their byte offset so they can be edited in place. Nested structs and arrays hold walked records."""
    fields = _schema().get(sname)
    if fields is None: raise RuntimeError(f"no schema for {sname}")
    present, o = _unv_header(raw, o)
    rec = {}
    for idx, zero in present:
        if idx not in fields: raise RuntimeError(f"{sname}: property index {idx} not in bnm_schema.json")
        name, kind, meta = fields[idx]
        if zero:
            if kind == "BoolProperty":
                value = False
            elif kind in _SCALARS or kind in ("EnumProperty", "ByteProperty"):
                value = 0
            elif kind == "ArrayProperty":
                value = []
            else:
                value = None
            rec[name] = (None, kind, value)
            continue
        if kind == "FloatProperty":
            rec[name] = (o, kind, struct.unpack_from("<f", raw, o)[0]); o += 4
        elif kind == "StructProperty" and meta in _VECTOR_STRUCTS:
            n = _VECTOR_STRUCTS[meta]
            rec[name] = (o, "vector", list(struct.unpack_from(f"<{n}f", raw, o))); o += 4 * n
        elif kind == "StructProperty":
            sub, o = _unv_walk(raw, z, o, meta); rec[name] = (None, kind, sub)
        elif kind == "ArrayProperty" and meta[0] == "StructProperty" and meta[1] not in _VECTOR_STRUCTS:
            count = struct.unpack_from("<i", raw, o)[0]; o += 4
            if count < 0 or count > 100000: raise RuntimeError(f"invalid array length in {sname}.{name}")
            items = []
            for _ in range(count):
                sub, o = _unv_walk(raw, z, o, meta[1]); items.append(sub)
            rec[name] = (None, kind, items)
        else:
            v, o = _unv_value(raw, z, o, kind, meta); rec[name] = (None, kind, v)
    return rec, o


def _apply_rule(out, offset, vals, rule, name):
    axes = len(vals)
    sc, ad = rule.get("scale", 1.0), rule.get("add", 0.0)
    sc = sc if isinstance(sc, list) else [sc] * axes
    ad = ad if isinstance(ad, list) else [ad] * axes
    new = []
    for i, v in enumerate(vals):
        x = v * sc[i] + ad[i]
        if "min" in rule: x = max(rule["min"], x)
        if "max" in rule: x = min(rule["max"], x)
        if not math.isfinite(x): raise RuntimeError(f"{name}: non-finite result")
        new.append(x)
    struct.pack_into(f"<{axes}f", out, offset, *new)


def _unversioned(z):
    return bool(getattr(z, "pkg_flags", 0) & _UNVERSIONED)


def _unv_assets(raw, z):
    start = z.export_data_start()
    out = []
    use_v2 = any("BonamikAsset_v2" in export.get("name", "") for export in z.exports)
    for export in z.exports:
        export_name = export.get("name", "")
        is_v2 = "BonamikAsset_v2" in export_name
        if use_v2 and not is_v2:
            start += export["size"]
            continue
        schema = "SQEX_BonamikAsset_v2" if is_v2 else "SQEX_BonamikAsset"
        rec, end = _unv_walk(raw, z, start, schema)
        export_end = start + export["size"]
        if end > export_end:
            raise RuntimeError(f"{export_name or schema}: decoded export exceeds its declared size")
        # Some v2 exports end with alignment bytes; anything else is an unknown field.
        if is_v2 and any(raw[end:export_end]):
            raise RuntimeError(f"{export_name}: decoded export has unparsed non-zero data")
        out.append(rec)
        start = export_end
    return out


def _shape(raw):
    """Body and cone-link counts, to check an edit kept the layout."""
    z = _zen().ZenPackage(raw)
    if _unversioned(z):
        return [
            (
                len(a.get("mBodies", a.get("m_Bodies", (None, None, [])))[2]),
                len(a.get("mCones", a.get("m_Links", (None, None, [])))[2]),
            )
            for a in _unv_assets(raw, z)
        ]
    return len(bodies(raw, z))


_GENERIC = re.compile(r"BonamikBody_\d+$")


def tune(raw, rules, select=None, cones=None):
    """Return raw with Bonamik float fields rescaled, in place.

    rules: {body field: dict(scale=, add=, min=, max=, only_dynamic=True)}; a field named in rules
    but absent from a body is left alone. Vector fields take per-axis lists for scale/add.
    Legacy bodies with zero m_Bounciness and v2 kinematic bodies are skipped unless
    only_dynamic is False.
    cones: the same kind of rules for cone links (mLimitY, mLimitZ, mInnerConeStr ...), which
    hold the swing limits; decoded from both legacy and v2 unversioned packages.
    select: a regular expression; only bodies (and cone links whose ends) match it are edited.
    A body with a generic name (BonamikBody_N, as NPC assets have) is matched by its parent bone.
    The package keeps its size and layout; only the edited values change.
    """
    import re
    pattern = re.compile(select, re.I) if select else None
    out = bytearray(raw)
    z = _zen().ZenPackage(raw)
    changed = 0
    if _unversioned(z):
        for asset in _unv_assets(raw, z):
            parents = {}
            is_v2 = "m_Bodies" in asset
            body_field = "m_Bodies" if is_v2 else "mBodies"
            link_field = "m_Links" if is_v2 else "mCones"
            for body in asset.get(body_field, (None, None, []))[2]:
                name = (
                    body.get("m_JointName", (None, None, ""))[2]
                    if is_v2 else body.get("mName", (None, None, ""))[2]
                ) or ""
                # NPC bodies have generic names (BonamikBody_4): only then does their parent bone
                # say what they are (a named body under a breast bone may be clothing)
                parent = ""
                if is_v2:
                    parent = body.get("m_ParentBodyName", (None, None, ""))[2] or ""
                elif _GENERIC.match(name):
                    parent = body.get("mParentName", (None, None, ""))[2] or ""
                parents[name] = parent
                child = ""
                if is_v2:
                    child = body.get("m_ChildBodyName", (None, None, ""))[2] or ""
                if pattern and not any(pattern.search(v) for v in (name, parent, child) if v): continue
                if is_v2:
                    kinematic = body.get("m_IsKinematic", (None, None, True))[2]
                    dynamic = not bool(kinematic)
                else:
                    dynamic = (body.get("m_Bounciness", (None, None, 1.0))[2] or 0.0) > 0.0
                for field, rule in rules.items():
                    t = body.get(field)
                    if t is None or t[0] is None or (rule.get("only_dynamic", True) and not dynamic): continue
                    _apply_rule(out, t[0], t[2] if isinstance(t[2], list) else [t[2]], rule, field)
                    changed += 1
            for cone in asset.get(link_field, (None, None, []))[2] if cones else ():
                ends = (
                    [cone.get(k, (None, None, ""))[2] or "" for k in ("m_ParentBodyName", "m_ChildBodyName")]
                    if is_v2 else [cone.get(k, (None, None, ""))[2] or "" for k in ("mA", "mB")]
                )
                ends += [parents.get(e, "") for e in ends]
                if pattern and not any(e and pattern.search(e) for e in ends): continue
                for field, rule in cones.items():
                    field_name = field
                    if is_v2:
                        field_name = {"mLimitY": "m_LimitY", "mLimitZ": "m_LimitZ"}.get(field, field)
                    t = cone.get(field_name)
                    if t is None or t[0] is None: continue
                    _apply_rule(out, t[0], t[2] if isinstance(t[2], list) else [t[2]], rule, field)
                    changed += 1
    else:
        for _, _, fields in bodies(raw, z):
            if pattern and not any(pattern.search(n) for n in body_names(raw, z, fields)): continue
            bounce = fields.get("m_Bounciness")
            dynamic = bounce is None or struct.unpack_from("<f", raw, bounce["start"])[0] > 0.0
            for name, rule in rules.items():
                t = fields.get(name)
                if t is None or (rule.get("only_dynamic", True) and not dynamic): continue
                n = (t["end"] - t["start"]) // 4
                if t["type"] == "FloatProperty" and n == 1: axes = 1
                elif t["type"] == "StructProperty" and _VECTOR_STRUCTS.get(t["meta"]) == n: axes = n
                else: continue
                _apply_rule(out, t["start"], list(struct.unpack_from(f"<{axes}f", raw, t["start"])), rule, name)
                changed += 1
    if not changed: raise RuntimeError("no physics field matched the tuning rules")
    result = bytes(out)
    if len(result) != len(raw) or _shape(result) != _shape(raw):
        raise RuntimeError("tuning changed the package layout")
    return result


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) < 2 or argv[0] != "dump":
        print(__doc__); return 2
    _zen()                                            # puts the Mesh Patcher lib on sys.path
    import iostore, rename
    toc = iostore.Toc(argv[1])
    try:
        report = {}
        for p in rename.read_packages(toc).values():
            if p["name"].endswith("_BNM"):
                try: report[p["name"]] = dump(toc.read(p["chunk"]))
                except Exception as e: report[p["name"]] = f"unreadable: {type(e).__name__}: {e}"
    finally:
        toc.close()
    text = json.dumps(report, indent=1, default=str)
    if len(argv) > 2: open(argv[2], "w", encoding="utf-8").write(text)
    else: print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
