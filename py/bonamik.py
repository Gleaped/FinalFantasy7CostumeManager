"""Read and tune cooked Bonamik physics assets (the game's *_BNM packages).

A BNM package is a zen package whose export is a list of tagged properties. The bodies the
simulation moves live in its mBodies array; each body is itself a tagged property list. This
module reads every property of every body (not only m_Bounciness) and edits float fields in
place, so the package size, body count and every other value stay exactly as cooked.

    python bonamik.py dump <container.utoc> [out.json]     every field of every body, as JSON

Field names differ between bodies (springs, limits, gravity, damping...). The dump is what the
tuning profiles in physics.py are written against.
"""
import json, math, os, struct, sys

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


def dump(raw):
    """Every top-level property and every body field, decoded where possible."""
    z = _zen().ZenPackage(raw)
    start = z.export_data_start()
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
    """The name values of one body (its bone and body names), for selecting bodies by name."""
    out = []
    for t in fields.values():
        if t["type"] == "NameProperty":
            try: out.append(_value(raw, z, t) or "")
            except (struct.error, IndexError, KeyError): pass
    return [n for n in out if n and n != "None"]


def tune(raw, rules, select=None):
    """Return raw with body float fields rescaled.

    rules: {field name: dict(scale=, add=, min=, max=, only_dynamic=True)}; a field named in rules
    but absent from a body is left alone. Vector fields take per-axis lists for scale/add.
    Bodies whose m_Bounciness is 0 (static anchors) are skipped unless only_dynamic is False.
    select: a regular expression; only bodies with a name field matching it are edited.
    The edit keeps the package byte-for-byte except for the edited values.
    """
    import re
    pattern = re.compile(select, re.I) if select else None
    out = bytearray(raw)
    z = _zen().ZenPackage(raw)
    changed = 0
    for _, _, fields in bodies(raw, z):
        if pattern and not any(pattern.search(n) for n in body_names(raw, z, fields)): continue
        bounce = fields.get("m_Bounciness")
        dynamic = bounce is None or struct.unpack_from("<f", raw, bounce["start"])[0] > 0.0
        for name, rule in rules.items():
            t = fields.get(name)
            if t is None or (rule.get("only_dynamic", True) and not dynamic): continue
            n = (t["end"] - t["start"]) // 4
            if t["type"] == "FloatProperty" and n == 1:
                axes = 1
            elif t["type"] == "StructProperty" and _VECTOR_STRUCTS.get(t["meta"]) == n:
                axes = n
            else:
                continue
            vals = list(struct.unpack_from(f"<{axes}f", raw, t["start"]))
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
            struct.pack_into(f"<{axes}f", out, t["start"], *new)
            changed += 1
    if not changed: raise RuntimeError("no body field matched the tuning rules")
    result = bytes(out)
    if len(result) != len(raw) or len(bodies(result)) != len(bodies(raw)):
        raise RuntimeError("tuning changed the package layout")
    return result


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) < 2 or argv[0] != "dump":
        print(__doc__); return 2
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
