"""Body physics + BodySliders support for outfits whose rig has no soft-body chains.

Two parts:
  1. A small shared container (physics/z_WardrobePhysics_P.*) holding each playable
     character's outfit physics assets (BNM) with chest, hips, thigh and belly bodies
     added, at /Game/WardrobeVII/Physics/. It is installed once into
     Paks/~mods/ZZ-WardrobeVII Body Physics.
  2. Per costume: missing Spo -> a_Phy -> b_Phy chains are added, or explicitly selected
     existing chains are refreshed; skin weights are applied around each region, and the
     mesh's physics-asset import is pointed at the matching BNM in the container. BodySliders'
     groups drive those same bones.
  3. Shared PC7 cutscene meshes get a local overlay with the same chains and matching BNM;
     these assets are generated from the user's game files, not shipped in the bundle.
"""
import json, struct, os, sys, re, glob, shutil, functools, hashlib, math, time, tempfile, uuid, zipfile, posixpath
HERE = os.path.dirname(os.path.abspath(__file__))
import convert                                   # sets up the Mesh Patcher lib path
from convert import iostore, rename, cityhash, modmesh, build, template_looks, export_payload, splice_export
import inject, zen

ROOT = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(HERE)
BUNDLE = os.path.join(ROOT, "physics")
BUILTIN_MODEL_DIR = os.path.join(BUNDLE, "models")
MODEL_LIBRARY_DIR = os.path.join(ROOT, "PhysicsModels")
BASE = "z_WardrobePhysics_P"
CONTAINER_DIR = "ZZ-WardrobeVII Body Physics"
MODEL_CONTAINER_DIR = "ZZ-WardrobeVII Physics Models"
CUTSCENE_CONTAINER_DIR = "ZZ-WardrobeVII Cutscene Body Physics"
CUTSCENE_CONTAINER_BASE = "z_WardrobeVII_CutsceneBodyPhysics"
CUTSCENE_REVISION = 1
TARGETS = {}
try:                                             # every outfit BNM the bundled container injects
    import json as _json
    TARGETS = _json.load(open(os.path.join(BUNDLE, "targets.json"), encoding="utf-8"))
except (OSError, ValueError):
    pass
# characters the container has a physics asset for, read from its outfit folders (PCxxxx_nn_Name_Look)
CHARACTERS = {m.group(1) for m in (re.search(r"/PC\d+_\d\d_([A-Za-z0-9]+)_", k) for k in TARGETS) if m}
LEAF = {old.split("/")[-1]: new for old, new in TARGETS.items()}    # BNM leaf name -> container path
_BNM_RE = re.compile(rb"/Game/(?:[A-Za-z0-9_]+/)+(" + b"|".join(re.escape(k.encode()) for k in LEAF) + rb")") if LEAF else None
_MODEL_BNM_RE = re.compile(rb"(/Game/(?:[A-Za-z0-9_]+/)+PC\d{4}_\d\d(?:_[A-Za-z0-9]+)*_BNM)")
_INJECTED_BNM_REGIONS = None
SHARED_PHYSICS_CHARACTER_ID = "PC0002"
PHYSICS_INTENSITY_PROFILES = (
    {"id": "realistic", "label": "Natural", "legacy_label": "Realistic (low)", "increment": 0.0},
    {"id": "medium", "label": "Enhanced", "legacy_label": "Medium", "increment": 0.10},
    {"id": "high", "label": "Advanced", "legacy_label": "High", "increment": 0.20},
)
_PLAYER_BNM_PATH = re.compile(
    r"^/Game/(?:[A-Za-z0-9_]+/)+PC\d{4}_\d{2}(?:_[A-Za-z0-9]+)*_BNM$", re.IGNORECASE
)


def bnm_refs(raw):
    """Physics-asset paths in a package whose leaf is one the container covers, wherever
    they point (the game's own folder or an earlier injected copy): {path: leaf}."""
    if _BNM_RE is None: return {}
    return {m.group(0).decode(): m.group(1).decode() for m in _BNM_RE.finditer(raw)}


def _model_bnm_refs(raw):
    """All player physics-asset references, including outfit targets outside the bundled list."""
    return {
        match.group(1).decode(): match.group(1).decode().rsplit("/", 1)[-1]
        for match in _MODEL_BNM_RE.finditer(raw)
    }


def _sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def container_status(game):
    """'ok' / 'missing' / 'old' (installed copy differs from the bundled one) / 'unbundled'."""
    src = os.path.join(BUNDLE, BASE + ".utoc")
    if not os.path.isfile(src): return "unbundled"
    dst = os.path.join(game, "End", "Content", "Paks", "~mods", CONTAINER_DIR)
    if not os.path.isfile(os.path.join(dst, BASE + ".utoc")): return "missing"
    same = all(os.path.isfile(os.path.join(dst, BASE + e)) and _sha(os.path.join(dst, BASE + e)) == _sha(os.path.join(BUNDLE, BASE + e))
               for e in (".pak", ".ucas", ".utoc"))
    return "ok" if same else "old"


def supported_model_targets(package_names):
    """Player physics assets present in a mod container."""
    known = {path.casefold(): path for path in TARGETS}
    targets = set()
    for name in package_names:
        if name.casefold() in known:
            targets.add(known[name.casefold()])
        elif _PLAYER_BNM_PATH.fullmatch(name):
            targets.add(name)
    return tuple(sorted(targets, key=str.casefold))


def _model_id(name, paths):
    digest = hashlib.sha256()
    for path in paths:
        digest.update(os.path.basename(path).encode("utf-8"))
        with open(path, "rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
    slug = re.sub(r"[^A-Za-z0-9_]+", "_", name).strip("_") or "PhysicsModel"
    return f"{slug[:32]}_{digest.hexdigest()[:12]}"


def _read_name(raw, offset, z):
    index, number = struct.unpack_from("<II", raw, offset)
    return z.name_at(index, number), offset + 8


def _read_tagged_property_list(raw, z, offset, limit):
    properties = []
    while offset <= limit - 8:
        name, offset = _read_name(raw, offset, z)
        if name == "None":
            return properties, offset
        if offset > limit - 17:
            raise RuntimeError("truncated tagged property header")
        kind, offset = _read_name(raw, offset, z)
        size = struct.unpack_from("<i", raw, offset)[0]
        offset += 8
        metadata = None
        if kind == "StructProperty":
            metadata, offset = _read_name(raw, offset, z)
            offset += 16
        elif kind in ("ArrayProperty", "SetProperty", "EnumProperty", "ByteProperty"):
            metadata, offset = _read_name(raw, offset, z)
        elif kind == "MapProperty":
            first, offset = _read_name(raw, offset, z)
            second, offset = _read_name(raw, offset, z)
            metadata = (first, second)
        elif kind == "BoolProperty":
            offset += 1
        offset += 1                            # HasPropertyGuid
        end = offset + size
        if size < 0 or end > limit:
            raise RuntimeError("tagged property exceeds its export")
        properties.append(dict(name=name, type=kind, metadata=metadata, start=offset, end=end))
        offset = end
    raise RuntimeError("tagged property list has no None terminator")


def _body_bounciness_fields(raw):
    """Return (value offset, value) pairs for m_Bounciness fields in mBodies arrays."""
    z = zen.ZenPackage(raw)
    start = z.export_data_start()
    fields = []
    for export in z.exports:
        end = start + export["size"]
        top, _ = _read_tagged_property_list(raw, z, start, end)
        for array in top:
            if array["name"] != "mBodies" or array["type"] != "ArrayProperty" or array["metadata"] != "StructProperty":
                continue
            count = struct.unpack_from("<i", raw, array["start"])[0]
            if count < 0 or count > 100000:
                raise RuntimeError("invalid mBodies array length")
            offset = array["start"] + 4
            _inner_name, offset = _read_name(raw, offset, z)
            inner_type, offset = _read_name(raw, offset, z)
            offset += 8
            _struct_name, offset = _read_name(raw, offset, z)
            offset += 17                       # struct GUID and HasPropertyGuid
            if inner_type != "StructProperty" or offset > array["end"]:
                raise RuntimeError("unsupported mBodies array layout")
            for _ in range(count):
                body, offset = _read_tagged_property_list(raw, z, offset, array["end"])
                for prop in body:
                    if prop["name"] != "m_Bounciness":
                        continue
                    if prop["type"] != "FloatProperty" or prop["end"] - prop["start"] != 4:
                        raise RuntimeError("unsupported m_Bounciness property format")
                    value = struct.unpack_from("<f", raw, prop["start"])[0]
                    if not math.isfinite(value):
                        raise RuntimeError("non-finite m_Bounciness value")
                    fields.append((prop["start"], value))
        start = end
    if not fields:
        raise RuntimeError("no m_Bounciness fields found in mBodies")
    return fields


def _edit_body_bounciness(raw, increment):
    """Raise every positive body bounciness while preserving static bodies and package size."""
    if increment not in {profile["increment"] for profile in PHYSICS_INTENSITY_PROFILES}:
        raise ValueError(f"unsupported physics intensity increment: {increment}")
    fields = _body_bounciness_fields(raw)
    out = bytearray(raw)
    for offset, value in fields:
        if value > 0.0 and increment:
            struct.pack_into("<f", out, offset, min(value + increment, 1.0))
    result = bytes(out)
    edited = _body_bounciness_fields(result)
    if len(edited) != len(fields):
        raise RuntimeError("physics intensity profile changed the body count")
    for (_, original), (_, value) in zip(fields, edited):
        expected = min(original + increment, 1.0) if original > 0.0 and increment else original
        if abs(value - expected) > 1e-6:
            raise RuntimeError("physics intensity profile failed value verification")
    return result


def _read_profile_baselines(toc, packages, targets):
    """Return body bounciness values for isolated, tagged physics-only models."""
    package_names = {p["name"].casefold(): p for p in packages.values()}
    if {target.casefold() for target in targets} != set(package_names):
        return None
    baselines = {}
    has_dynamic_body = False
    for target in targets:
        fields = _body_bounciness_fields(toc.read(package_names[target.casefold()]["chunk"]))
        values = [value for _, value in fields]
        has_dynamic_body |= any(value > 0.0 for value in values)
        baselines[target.casefold()] = values
    return baselines if has_dynamic_body else None


def _profile_variants(model, baselines):
    variants = []
    for profile in PHYSICS_INTENSITY_PROFILES:
        variant = dict(model)
        profile_id = hashlib.sha256(f"{model['id']}:{profile['id']}".encode("utf-8")).hexdigest()[:12]
        variant.update(
            id=f"Physics_{profile['id']}_{profile_id}",
            name=f"{model['name']} - {profile['label']}",
            label=f"{model['label']} - {profile['label']}",
            profile=dict(profile),
            _profile_baselines=baselines,
        )
        variants.append(variant)
    return variants


def _character_names_for_targets(targets):
    names_by_id = {}
    for path in TARGETS:
        match = re.search(r"/(PC\d{4})_\d{2}_([A-Za-z0-9]+)_", path, re.IGNORECASE)
        if match:
            names_by_id.setdefault(match.group(1).upper(), match.group(2))
    return sorted(
        {names_by_id.get(character_id, character_id)
         for character_id in (_target_character_id(target) for target in targets)
         if character_id},
        key=str.casefold,
    )


def _load_model_metadata(directory):
    path = os.path.join(directory, "model.json")
    if not os.path.isfile(path):
        return {}
    with open(path, encoding="utf-8") as stream:
        metadata = _json.load(stream)
    if not isinstance(metadata, dict) or metadata.get("schema") != 1:
        raise RuntimeError(f"unsupported physics model metadata: {path}")
    model_id = metadata.get("id")
    if model_id is not None and (
        not isinstance(model_id, str) or not re.fullmatch(r"[A-Za-z0-9_]+", model_id)
    ):
        raise RuntimeError(f"invalid physics model ID in {path}")
    model_name = metadata.get("name")
    if model_name is not None and (not isinstance(model_name, str) or not model_name.strip()):
        raise RuntimeError(f"invalid physics model name in {path}")
    tuning = metadata.get("tuning")
    if tuning is not None:
        _check_tuning(tuning, path)
    return metadata


# A physics model may only change how the bodies move, never where they rest: every region keeps
# the size and shape the costume was made with. Gravity, mass, positions, rotations, offsets and
# constraint sizes are off limits; settings that pull a body back to its pose may only get
# stronger, and swing limits may only get narrower.
MOTION_FIELDS = {
    "m_Bounciness", "m_Damping", "mVelocityDamping", "mConstraintDamping", "m_Friction",
    "mActorFictitiousForce", "mActorCentrifugal", "mActorImpulse", "mActorRotDrag", "mActorTransDrag",
    "mChainRootFictitiousForce", "mChainRootCentrifugal", "mChainRootImpulse", "mChainRootRotDrag",
    "mChainRootTransDrag", "mBodyDrag", "mBodyLift", "m_WindDrag", "m_WindLift",
}
RESTORING_FIELDS = {"m_ParkRate"}                               # may only grow
NARROWING_CONE_FIELDS = {"mLimitY", "mLimitZ"}                  # swing limits may only shrink
STIFFENING_CONE_FIELDS = {"mInnerConeStr", "mOuterConeStr", "mConeParentStr"}   # may only grow


def _rule_direction(rule):
    """+1 when a rule can only raise a value, -1 when it can only lower it, 0 otherwise
    (values are taken as positive, as these settings are)."""
    sc, ad = rule.get("scale", 1.0), rule.get("add", 0.0)
    scs = sc if isinstance(sc, list) else [sc]
    ads = ad if isinstance(ad, list) else [ad]
    if all(x >= 1.0 for x in scs) and all(x >= 0.0 for x in ads) and "max" not in rule: return 1
    if all(0.0 <= x <= 1.0 for x in scs) and all(x <= 0.0 for x in ads) and "min" not in rule: return -1
    return 0


def tuning_groups(tuning):
    """A tuning's groups of rules: the top-level one, then any listed under "more" (each with
    its own "bodies", "fields" and "cones"), so one model can tune several body parts."""
    return [tuning] + list(tuning.get("more") or [])


CHEST_BODY_SAMPLES = ("Bdy_Tifa_L_Breast_b_Phy_0_1", "Bdy_Inj_L_Breast_b_Phy_0_1", "L_Breast_a_Phy", "R_Breast_b_Phy")
def _lower_body_group(group):
    """A group marked "lower_body" must select only hips, thighs or belly, never the chest."""
    if not group.get("lower_body"): return False
    try: rx = re.compile(group.get("bodies") or "", re.I)
    except re.error: return False
    return bool(group.get("bodies")) and not any(rx.search(n) for n in CHEST_BODY_SAMPLES)


def motion_only_problems(tuning):
    """Rules in a tuning that could change the resting shape (empty when it only changes motion).
    All groups, including lower-body groups, must preserve resting shape."""
    bad = []
    for group in tuning_groups(tuning):
        lower = _lower_body_group(group)
        if group.get("lower_body") and not lower: bad.append("lower_body group that selects the chest")
        for name, rule in (group.get("fields") or {}).items():
            if name in MOTION_FIELDS: continue
            if name in RESTORING_FIELDS and _rule_direction(rule) == 1: continue
            bad.append(name)
        for name, rule in (group.get("cones") or {}).items():
            if name in NARROWING_CONE_FIELDS and _rule_direction(rule) == -1: continue
            if name in STIFFENING_CONE_FIELDS and _rule_direction(rule) == 1: continue
            bad.append("cone " + name)
    return bad


def _group_ok(group, top):
    allowed = {"bodies", "fields", "cones"} | ({"more"} if top else {"lower_body"})
    ok = (isinstance(group, dict) and set(group) <= allowed and isinstance(group.get("fields"), dict)
          and group["fields"] and isinstance(group.get("cones", {}), dict))
    if ok and group.get("bodies") is not None:
        try: re.compile(group["bodies"])
        except (re.error, TypeError): ok = False
    rules = list((group.get("fields") or {}).items()) + list((group.get("cones") or {}).items()) if ok else []
    for name, rule in rules:
        if not isinstance(name, str) or not isinstance(rule, dict) or not set(rule) <= {"scale", "add", "min", "max", "only_dynamic"}:
            return False
        for k in ("scale", "add"):
            v = rule.get(k, 1.0 if k == "scale" else 0.0)
            vals = v if isinstance(v, list) else [v]
            if not vals or not all(isinstance(x, (int, float)) and math.isfinite(x) for x in vals):
                return False
    return ok


def _check_tuning(tuning, path):
    """model.json "tuning": {"bodies": regex, "fields": {field: {scale, add, min, max}},
    "cones": {...}, "more": [further groups of the same shape]}.
    Only motion settings may be tuned (see MOTION_FIELDS)."""
    ok = _group_ok(tuning, True) and isinstance(tuning.get("more", []), list) and \
        all(_group_ok(g, False) for g in tuning.get("more", []))
    if not ok:
        raise RuntimeError(f"invalid physics model tuning in {path}")
    bad = motion_only_problems(tuning)
    if bad:
        raise RuntimeError(f"physics model tuning in {path} would change the resting shape: " + ", ".join(bad))


def _tune_package(raw, tuning):
    """The first group must match the asset; later groups tune the parts the asset has."""
    import bonamik
    for i, g in enumerate(tuning_groups(tuning)):
        try:
            raw = bonamik.tune(raw, g["fields"], select=g.get("bodies"), cones=g.get("cones"))
        except RuntimeError as exc:
            if i == 0 or "no physics field matched" not in str(exc): raise
    return raw


def stale_bundled_model(metadata, builtin_dir):
    """True for a bundled model folder an earlier version installed under an ID that has since
    been renamed, when the renamed model is bundled too. Copying a new release over an old one
    leaves such folders behind, and they would list every model twice."""
    from physics_names import LEGACY_IDS
    new_id = LEGACY_IDS.get(metadata.get("id") or "")
    if not new_id: return False
    for f in glob.glob(os.path.join(builtin_dir, "*", "model.json")):
        try:
            with open(f, encoding="utf-8") as stream:
                if _json.load(stream).get("id") == new_id: return True
        except (OSError, ValueError):
            continue
    return False


def _model_containers(root, source_kind):
    """(utoc, model folder) pairs under a model root. A bundled model whose model.json says
    "source": "body_physics" has no container of its own: it tunes the outfit physics assets
    of the body-physics container, so every character and outfit keeps its own bodies."""
    out = []
    for u in sorted(glob.glob(os.path.join(root, "**", "*.utoc"), recursive=True)):
        out.append((u, os.path.dirname(u)))
    if source_kind == "bundled":
        shared = os.path.join(BUNDLE, BASE + ".utoc")
        for meta in sorted(glob.glob(os.path.join(root, "*", "model.json"))):
            folder = os.path.dirname(meta)
            if any(d == folder for _, d in out): continue
            try:
                with open(meta, encoding="utf-8") as stream: source = _json.load(stream).get("source")
            except (OSError, ValueError):
                continue
            if source == "body_physics": out.append((shared, folder))
    return out


def model_candidates(game, log=lambda s: None, include_profiles=True):
    """Bundled, imported, and installed IoStore models that contain player physics assets.

    Legacy .pak-only physics mods remain installable/toggleable as ordinary mods, but
    cannot be inventoried here because they do not expose an IoStore package table.
    """
    pak_root = os.path.join(game, "End", "Content", "Paks", "~mods")
    disabled_root = os.path.join(game, "End", "WardrobeVII_Disabled", "~mods")
    roots = (
        (pak_root, True, "installed"),
        (disabled_root, False, "installed"),
        (BUILTIN_MODEL_DIR, False, "bundled"),
        (MODEL_LIBRARY_DIR, False, "imported"),
    )
    found = []
    for root, enabled, source_kind in roots:
        for u, source_dir in _model_containers(root, source_kind):
            relative = os.path.relpath(source_dir, root)
            mod_name = relative.split(os.sep, 1)[0]
            if source_kind == "installed" and mod_name.casefold() in {
                CONTAINER_DIR.casefold(), MODEL_CONTAINER_DIR.casefold()
            }:
                continue
            metadata = {}
            if source_kind != "installed":
                try:
                    metadata = _load_model_metadata(source_dir)
                except (OSError, ValueError, RuntimeError) as exc:
                    log(f"Could not inspect physics model metadata for {u}: {exc}")
                    continue
            if source_kind == "bundled" and stale_bundled_model(metadata, BUILTIN_MODEL_DIR):
                continue    # a folder left by an earlier version under the model's old name
            model_name = metadata.get("name") or mod_name
            toc, profile_baselines = None, None
            try:
                toc = iostore.Toc(u)
                packages = rename.read_packages(toc)
                targets = supported_model_targets(p["name"] for p in packages.values())
                if not enabled and source_kind != "bundled":
                    try:
                        profile_baselines = _read_profile_baselines(toc, packages, targets)
                    except (RuntimeError, ValueError, KeyError, IndexError, AttributeError, struct.error) as exc:
                        log(f"Physics intensity profiles unavailable for {mod_name}: {exc}")
            except Exception as exc:
                log(f"Could not inspect physics model container {u}: {type(exc).__name__}: {exc}")
                continue
            finally:
                if toc is not None: toc.close()
            if not targets: continue
            ucas = u[:-5] + ".ucas"
            if not os.path.isfile(ucas):
                log(f"Could not inspect physics model container {u}: matching .ucas file is missing")
                continue
            characters = _character_names_for_targets(targets)
            model_id = metadata.get("id") or _model_id(mod_name, (u, ucas))
            found.append(dict(
                name=model_name, path=source_dir, source_dir=source_dir, utoc=u,
                enabled=enabled, source_kind=source_kind, managed=source_kind != "installed",
                container=os.path.basename(u), label=model_name, targets=targets,
                characters=characters, id=model_id, source_model_id=model_id,
                tuning=metadata.get("tuning"), _profile_baselines=profile_baselines,
                _order=metadata.get("order", 99),
            ))
    # bundled models in their own order (subtle to strong), everything else as found
    bundled = sorted((m for m in found if m["source_kind"] == "bundled"), key=lambda m: m["_order"])
    it = iter(bundled)
    found = [next(it) if m["source_kind"] == "bundled" else m for m in found]
    for m in found: m.pop("_order", None)
    counts = {}
    for model in found: counts[model["name"]] = counts.get(model["name"], 0) + 1
    for model in found:
        if counts[model["name"]] > 1:
            model["label"] = f"{model['name']} / {model['container']}"
    expanded = []
    for model in found:
        baselines = model.pop("_profile_baselines", None)
        if baselines and include_profiles:
            expanded.extend(_profile_variants(model, baselines))
        else:
            expanded.append(model)
    found = expanded
    labels = {}
    for model in found: labels[model["label"]] = labels.get(model["label"], 0) + 1
    for model in found:
        if labels[model["label"]] > 1:
            model["label"] += f" [{model['id'][:8]}]"
    return found


def _model_display_name(utoc):
    stem = os.path.splitext(os.path.basename(utoc))[0]
    stem = re.sub(r"^z_", "", stem, flags=re.IGNORECASE)
    stem = re.sub(r"_P$", "", stem, flags=re.IGNORECASE)
    return re.sub(r"(?<!^)(?=[A-Z])", " ", stem).strip() or stem


def _validate_model_source(utoc):
    if not utoc.lower().endswith(".utoc") or not os.path.isfile(utoc):
        raise RuntimeError("select an IoStore .utoc file")
    ucas = utoc[:-5] + ".ucas"
    if not os.path.isfile(ucas):
        raise RuntimeError(f"matching .ucas file is missing beside {os.path.basename(utoc)}")
    if os.path.isfile(utoc[:-5] + ".sig"):
        raise RuntimeError("signed physics model containers cannot be imported without their signing key")
    toc = iostore.Toc(utoc)
    try:
        packages = rename.read_packages(toc)
        package_names = {package["name"].casefold() for package in packages.values()}
        targets = supported_model_targets(package["name"] for package in packages.values())
        target_names = {target.casefold() for target in targets}
        if not targets:
            raise RuntimeError("the container has no supported player physics targets")
        if package_names != target_names:
            extras = sorted(package["name"] for package in packages.values()
                            if package["name"].casefold() not in target_names)
            raise RuntimeError("only isolated physics-only containers can be imported"
                               + (": " + ", ".join(extras[:8]) if extras else ""))
    finally:
        toc.close()
    pak = utoc[:-5] + ".pak"
    if os.path.isfile(pak):
        with open(pak, "rb") as stream:
            _mount, _seed, files = convert.pakfile.read_entries(stream.read(), iostore.oodle_decompress)
        if files:
            raise RuntimeError("the .pak sidecar contains files; only isolated physics-only containers can be imported")
    return targets, [utoc, ucas] + ([pak] if os.path.isfile(pak) else [])


def _import_one_model(utoc, name, library_dir, log):
    targets, source_files = _validate_model_source(utoc)
    name = (name or _model_display_name(utoc)).strip()
    if not name:
        raise RuntimeError("a physics model needs a non-empty name")
    model_id = "Imported_" + _model_id(name, source_files)[:48]
    os.makedirs(library_dir, exist_ok=True)
    destination = os.path.join(library_dir, model_id)
    if os.path.isdir(destination):
        log(f"{name}: already exists in the imported model library")
        return dict(id=model_id, name=name, source_dir=destination, targets=targets)
    stage = tempfile.mkdtemp(prefix=".physics-model-import-", dir=library_dir)
    try:
        for source in source_files:
            shutil.copy2(source, os.path.join(stage, os.path.basename(source)))
        with open(os.path.join(stage, "model.json"), "w", encoding="utf-8") as stream:
            _json.dump({"schema": 1, "id": model_id, "name": name}, stream, indent=2)
            stream.write("\n")
        os.replace(stage, destination)
    finally:
        if os.path.isdir(stage):
            shutil.rmtree(stage, ignore_errors=True)
    log(f"Imported {name} into the Wardrobe VII physics library")
    return dict(id=model_id, name=name, source_dir=destination, targets=targets)


def import_physics_models(source, library_dir=MODEL_LIBRARY_DIR, log=lambda s: None):
    """Import isolated physics-only IoStore models from a .utoc, folder, or .zip archive."""
    source = os.path.abspath(os.fspath(source))
    if os.path.isdir(source):
        containers = sorted(glob.glob(os.path.join(source, "**", "*.utoc"), recursive=True))
        if not containers:
            raise RuntimeError("the selected folder contains no IoStore .utoc containers")
        imported = []
        for utoc in containers:
            try:
                imported.append(_import_one_model(utoc, None, library_dir, log))
            except (OSError, RuntimeError, ValueError, KeyError, zipfile.BadZipFile) as exc:
                log(f"Skipped {os.path.basename(utoc)}: {exc}")
        if not imported:
            raise RuntimeError("no isolated physics-only containers could be imported from that folder")
        return imported
    if source.lower().endswith(".utoc"):
        return [_import_one_model(source, None, library_dir, log)]
    if not source.lower().endswith(".zip"):
        raise RuntimeError("choose a .utoc file, a folder, or a .zip mod archive")

    os.makedirs(library_dir, exist_ok=True)
    imported = []
    with zipfile.ZipFile(source) as archive:
        entries = {}
        for info in archive.infolist():
            if info.is_dir():
                continue
            normalized = posixpath.normpath(info.filename.replace("\\", "/"))
            if normalized.startswith("/") or normalized == ".." or normalized.startswith("../"):
                raise RuntimeError("the archive contains an unsafe path")
            entries[normalized.casefold()] = info
        utocs = [info for info in archive.infolist()
                 if not info.is_dir() and info.filename.casefold().endswith(".utoc")]
        for info in utocs:
            stem = info.filename[:-5]
            companions = [entries.get((stem + ext).replace("\\", "/").casefold())
                          for ext in (".ucas", ".pak", ".sig")]
            if not companions[0]:
                log(f"Skipped {os.path.basename(info.filename)}: matching .ucas file is missing")
                continue
            if companions[2]:
                log(f"Skipped {os.path.basename(info.filename)}: signed model containers are not supported")
                continue
            temporary = tempfile.mkdtemp(prefix="wardrobe-physics-archive-")
            try:
                temporary_utoc = os.path.join(temporary, os.path.basename(stem) + ".utoc")
                for ext, companion in zip((".utoc", ".ucas", ".pak"), (info, companions[0], companions[1])):
                    if companion is None:
                        continue
                    if companion.file_size > 512 * 1024 * 1024:
                        raise RuntimeError("a physics model archive entry exceeds the 512 MiB import limit")
                    destination = os.path.join(temporary, os.path.basename(stem) + ext)
                    with archive.open(companion) as stream, open(destination, "wb") as output:
                        shutil.copyfileobj(stream, output)
                try:
                    imported.append(_import_one_model(
                        temporary_utoc, _model_display_name(temporary_utoc), library_dir, log
                    ))
                except (OSError, RuntimeError, ValueError, KeyError) as exc:
                    log(f"Skipped {os.path.basename(info.filename)}: {exc}")
            finally:
                shutil.rmtree(temporary, ignore_errors=True)
    if not imported:
        raise RuntimeError("the archive contained no importable physics-only IoStore models")
    return imported


class _AlignedMetas:
    """rename_container with drop= writes the source's chunk checksum table row for row, so once
    packages are dropped every later row describes the wrong chunk (and the table has rows for
    chunks that are gone). While active, the table is built for the chunks actually written."""

    def __init__(self, toc, packages, drop):
        dropped = {n.lower() for n in (drop or ())}
        gone = {pid for pid, info in packages.items() if info["name"].lower() in dropped}
        self.skip = {info["chunk"] for pid, info in packages.items() if pid in gone}
        self.skip |= {i for i in range(toc.n) if int.from_bytes(toc.chunk_ids[i][:8], "little") in gone}

    def __enter__(self):
        import writer
        self.writer, self.orig = writer, writer.build_metas_from
        skip = self.skip
        if skip:
            def aligned(toc, modified):
                rows = self.orig(toc, modified)
                return b"".join(rows[i * 33:(i + 1) * 33] for i in range(toc.n) if i not in skip)
            writer.build_metas_from = aligned
        return self

    def __exit__(self, *exc):
        self.writer.build_metas_from = self.orig
        return False


def _container_path_for(toc, packages):
    pathof = {v["name"]: os.path.splitext(toc.paths[v["chunk"]])[0] for v in packages.values()}
    prefix = next((path[:-len(name) + 6] for name, path in pathof.items()
                   if name.startswith("/Game/") and path.endswith(name[6:])), None)

    def path_for(name):
        if name in pathof: return pathof[name]
        if prefix is not None and name.startswith("/Game/"): return prefix + name[6:]
        raise RuntimeError(f"can't place {name} in this container (unexpected mount layout)")

    return path_for


def _model_asset_paths(model):
    prefix = f"/Game/WardrobeVII/PhysicsModels/{model['id']}"
    return {path.rsplit("/", 1)[-1]: prefix + "/" + path.rsplit("/", 1)[-1]
            for path in model["targets"]}


def _target_character_id(path):
    match = re.search(r"/(PC\d{4})_\d{2}_", path, re.IGNORECASE)
    return match.group(1).upper() if match else None


def _has_shared_tifa_physics(model):
    return any(
        _target_character_id(target) == SHARED_PHYSICS_CHARACTER_ID
        for target in model.get("targets", ())
    )


def _character_key(name):
    return re.sub(r"[^a-z0-9]", "", (name or "").casefold())


def _character_id_from_name(name):
    key = _character_key(name)
    for target in TARGETS:
        match = re.search(r"/(PC\d{4})_\d{2}_([A-Za-z0-9]+)_", target, re.IGNORECASE)
        if match and _character_key(match.group(2)) == key:
            return match.group(1).upper()
    known = {
        "cloud": "PC0000", "barret": "PC0001", "tifa": "PC0002",
        "aerith": "PC0003", "redxiii": "PC0004", "yuffie": "PC0005",
        "caitsith": "PC0006", "vincent": "PC0007", "cid": "PC0008",
        "zack": "PC0009", "sephiroth": "PC0010",
    }
    return known.get(key)


def model_available_for_costume(model, costume):
    """A model must contain targets for every detected rig in the costume."""
    targets = model.get("targets", ())
    if not targets:
        return False
    names = set(costume.get("characters") or ())
    if costume.get("character"):
        names.add(costume["character"])
    if not names:
        return True
    costume_ids = {_character_id_from_name(name) for name in names}
    if None in costume_ids:
        return False
    model_ids = {_target_character_id(target) for target in targets}
    model_ids.discard(None)
    return bool(costume_ids) and (
        costume_ids.issubset(model_ids) or _has_shared_tifa_physics(model)
    )


def _model_asset_path_for_reference(model, reference, asset_paths):
    by_leaf = {leaf.casefold(): path for leaf, path in asset_paths.items()}
    leaf = reference.rsplit("/", 1)[-1].casefold()
    if leaf in by_leaf:
        return by_leaf[leaf]

    character_id = _target_character_id(reference)
    if not character_id:
        return None
    matching_character = [
        target for target in model.get("targets", ())
        if _target_character_id(target) == character_id
    ]
    candidates = matching_character or [
        target for target in model.get("targets", ())
        if _target_character_id(target) == SHARED_PHYSICS_CHARACTER_ID
    ]
    candidates.sort(key=lambda target: (
        0 if character_id and re.search(rf"/{character_id}_00_", target, re.IGNORECASE) else 1,
        target.casefold(),
    ))
    if not candidates:
        return None
    return by_leaf.get(candidates[0].rsplit("/", 1)[-1].casefold())


def _verify_profile_container(toc, model, packages):
    profile = model.get("profile")
    if not profile: return
    by_name = {p["name"].casefold(): p for p in packages.values()}
    expected_names = {path.casefold() for path in _model_asset_paths(model).values()}
    if set(by_name) != expected_names:
        raise RuntimeError("namespaced physics intensity profile package set is invalid")
    baselines = model.get("_profile_baselines") or {}
    increment = profile.get("increment")
    asset_paths = _model_asset_paths(model)
    for target in model["targets"]:
        path = asset_paths[target.rsplit("/", 1)[-1]]
        baseline = baselines.get(target.casefold())
        if baseline is None:
            raise RuntimeError("physics intensity profile is missing its source body values")
        fields = _body_bounciness_fields(toc.read(by_name[path.casefold()]["chunk"]))
        values = [value for _, value in fields]
        if len(values) != len(baseline):
            raise RuntimeError("namespaced physics intensity profile body count changed")
        for original, value in zip(baseline, values):
            expected = min(original + increment, 1.0) if original > 0.0 and increment else original
            if abs(value - expected) > 1e-6:
                raise RuntimeError("namespaced physics intensity profile failed value verification")


def _clone_model_container(model, out_dir):
    """Clone a physics-only IoStore container into a private package namespace."""
    toc = iostore.Toc(model["utoc"])
    profile = model.get("profile")
    try:
        packages = rename.read_packages(toc)
        names = {p["name"].casefold(): p["name"] for p in packages.values()}
        targets = {p.casefold() for p in model["targets"]}
        extras = sorted(n for n in names.values() if n.casefold() not in targets)
        if extras:
            raise RuntimeError("the container also contains non-target packages; cannot isolate it safely: "
                               + ", ".join(extras[:8]))
        if set(names) != targets:
            raise RuntimeError("the model target list changed since it was scanned; rescan installed physics models")
        redirects = {old.casefold(): _model_asset_paths(model)[old.rsplit("/", 1)[-1]]
                     for old in model["targets"]}
        base = "z_WardrobeVII_Model_" + model["id"] + "_P"
        post_edit = None
        if profile:
            known = next((p for p in PHYSICS_INTENSITY_PROFILES if p["id"] == profile.get("id")), None)
            baselines = model.get("_profile_baselines") or {}
            if (known is None or profile.get("increment") != known["increment"]
                    or set(baselines) != targets):
                raise RuntimeError("invalid physics intensity profile")
            post_edit = {
                target.casefold(): functools.partial(
                    _edit_body_bounciness, increment=known["increment"]
                )
                for target in model["targets"]
            }
        elif model.get("tuning"):
            post_edit = {target.casefold(): functools.partial(_tune_package, tuning=model["tuning"])
                         for target in model["targets"]}
        written = rename.rename_container(
            toc, redirects, toc.mount, _container_path_for(toc, packages), out_dir, base,
            container_name="WardrobeVII_Physics_Model_" + model["id"], quiet=True,
            post_edit=post_edit,
        )
    finally:
        toc.close()
    problems = rename.verify(written)
    if problems:
        raise RuntimeError("namespaced physics model failed package verification: "
                           + "; ".join(map(str, problems[:8])))
    verify_toc = iostore.Toc(written)
    expected = {p.casefold() for p in redirects.values()}
    try:
        verified_packages = rename.read_packages(verify_toc)
        actual = {p["name"].casefold() for p in verified_packages.values()}
        if actual != expected:
            raise RuntimeError("namespaced physics model package verification failed")
        _verify_profile_container(verify_toc, model, verified_packages)
    finally:
        verify_toc.close()

    source_pak = model["utoc"][:-5] + ".pak"
    if os.path.isfile(model["utoc"][:-5] + ".sig"):
        raise RuntimeError("signed physics model containers cannot be namespaced without their signing key")
    if os.path.isfile(source_pak):
        with open(source_pak, "rb") as stream:
            _mount, _seed, files = convert.pakfile.read_entries(stream.read(), iostore.oodle_decompress)
        if files:
            raise RuntimeError("the model's .pak sidecar contains files; cannot isolate it safely")
        shutil.copy2(source_pak, os.path.join(out_dir, base + ".pak"))
    return written


MODEL_STAMP = "wardrobe-model.json"
MODEL_BUILD = 2                       # raise when the way model containers are built changes


def model_stamp(model):
    """What an installed model container was built from: the model's settings and its source
    container. A container whose stamp differs is out of date and is built again."""
    src = model.get("utoc") or ""
    files = [src, src[:-5] + ".ucas"] if src.endswith(".utoc") else []
    data = dict(build=MODEL_BUILD, id=model.get("id"), targets=sorted(model.get("targets") or ()),
                tuning=model.get("tuning"), profile=(model.get("profile") or {}).get("id"),
                source=[_sha(f) for f in files if os.path.isfile(f)])
    return hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()


def installed_model_stamp(dst):
    try:
        with open(os.path.join(dst, MODEL_STAMP), encoding="utf-8") as fh: return json.load(fh).get("stamp")
    except (OSError, ValueError, AttributeError):
        return None


def model_container_current(model, game):
    """True when the installed copy of a model was built from its current settings."""
    dst = os.path.join(game, "End", "Content", "Paks", "~mods", MODEL_CONTAINER_DIR, model["id"])
    return installed_model_stamp(dst) == model_stamp(model)


def ensure_model_container(model, game, out_root, log=print):
    """Install a verified namespaced copy of a physics model, building it again when the
    installed copy was made from other settings (an earlier version of the model)."""
    root = os.path.join(game, "End", "Content", "Paks", "~mods", MODEL_CONTAINER_DIR)
    dst = os.path.join(root, model["id"])
    base = "z_WardrobeVII_Model_" + model["id"] + "_P"
    stamp = model_stamp(model)
    if os.path.isdir(dst):
        installed = os.path.join(dst, base + ".utoc")
        if installed_model_stamp(dst) == stamp and os.path.isfile(installed) \
                and os.path.isfile(installed[:-5] + ".ucas") and not rename.verify(installed):
            toc = iostore.Toc(installed)
            try:
                packages = rename.read_packages(toc)
                actual = {p["name"].casefold() for p in packages.values()}
                if actual == {p.casefold() for p in _model_asset_paths(model).values()}:
                    _verify_profile_container(toc, model, packages)
            finally: toc.close()
            expected = {p.casefold() for p in _model_asset_paths(model).values()}
            if actual == expected: return dst
        log(f"Physics model {model['name']}: the installed copy is out of date; building it again")

    os.makedirs(out_root, exist_ok=True)
    os.makedirs(root, exist_ok=True)
    work = tempfile.mkdtemp(prefix="_physics_model_", dir=out_root)
    stage = os.path.join(root, ".wardrobe-model-stage-" + uuid.uuid4().hex)
    old = os.path.join(root, ".wardrobe-model-old-" + uuid.uuid4().hex)
    try:
        _clone_model_container(model, work)
        with open(os.path.join(work, MODEL_STAMP), "w", encoding="utf-8") as fh:
            json.dump(dict(stamp=stamp, model=model["id"], time=time.strftime("%Y-%m-%d %H:%M")), fh)
        shutil.copytree(work, stage)
        if os.path.isdir(dst):
            try: os.replace(dst, old)
            except OSError as exc:
                raise RuntimeError(f"could not replace the physics model {model['name']} (close the game first): {exc}") from exc
        try:
            os.replace(stage, dst)
        except OSError:
            if os.path.isdir(old) and not os.path.isdir(dst): os.replace(old, dst)
            raise
    finally:
        if os.path.isdir(work): shutil.rmtree(work, ignore_errors=True)
        if os.path.isdir(stage): shutil.rmtree(stage, ignore_errors=True)
        if os.path.isdir(old): shutil.rmtree(old, ignore_errors=True)
    log(f"Installed isolated physics model {model['name']} at {dst}")
    return dst


def tunes_body_physics(model):
    """True for a model that tunes the body-physics container's own outfit assets (the bundled
    models): each costume keeps its character's and outfit's bodies, and only their motion changes."""
    return bool(model.get("tuning")) and os.path.normcase(os.path.abspath(model.get("utoc", ""))) == \
        os.path.normcase(os.path.abspath(os.path.join(BUNDLE, BASE + ".utoc")))


def prepare_for_tuned_model(utoc, out_dir, log=print, rig="standard"):
    """Before a tuned model is assigned: give the costume chest chains where its rig has none
    (bodies without them have nothing to move) and point its physics references at the
    body-physics assets the model tunes. Returns the container to retarget (utoc itself when
    nothing had to change)."""
    toc = iostore.Toc(utoc)
    try: meshes = costume_meshes(toc, rename.read_packages(toc))
    finally: toc.close()
    w = inject_container(utoc, meshes, out_dir, os.path.basename(utoc)[:-5], log, regions=("chest",), rig=rig)
    if w is None: return utoc
    log("Chest physics: chains checked (added where the body had none); physics references point at the tuned assets")
    return w


def retarget_container(utoc, model, out_dir):
    """Rewrite a costume container's physics-asset imports to a namespaced model."""
    asset_paths = _model_asset_paths(model)
    toc = iostore.Toc(utoc)
    try:
        packages = rename.read_packages(toc)
        redirects, import_ids, unmatched = {}, {}, set()
        for p in packages.values():
            for old, leaf in _model_bnm_refs(toc.read(p["chunk"])).items():
                target = _model_asset_path_for_reference(model, old, asset_paths)
                if target:
                    redirects[old.casefold()] = target
                    import_ids[cityhash.object_id(old, leaf)] = cityhash.object_id(target, leaf)
                else:
                    unmatched.add(_target_character_id(old) or old)
        if unmatched:
            raise RuntimeError("the model has no physics asset target for costume reference(s): "
                               + ", ".join(sorted(unmatched)))
        if not redirects:
            raise RuntimeError(f"the costume does not reference any physics targets in {model['name']}")

        owned = [p["name"] for p in packages.values() if p["name"].casefold() in redirects]
        original_rewrite = rename.rewrite_chunks
        rename.rewrite_chunks = functools.partial(original_rewrite, extra_imports=import_ids)
        try:
            if owned:
                original_refusal = rename._refuse_if_needed
                rename._refuse_if_needed = lambda *a: None
                try:
                    base = os.path.basename(utoc)[:-5]
                    with _AlignedMetas(toc, packages, owned):
                        written = rename.rename_container(
                            toc, redirects, toc.mount, _container_path_for(toc, packages),
                            out_dir, base, drop=owned, quiet=True,
                        )
                finally:
                    rename._refuse_if_needed = original_refusal
            else:
                base = os.path.basename(utoc)[:-5]
                written = rename.rename_container(
                    toc, redirects, toc.mount, _container_path_for(toc, packages),
                    out_dir, base, quiet=True,
                )
        finally:
            rename.rewrite_chunks = original_rewrite
    finally:
        toc.close()

    problems = rename.verify(written)
    if problems:
        raise RuntimeError("costume model selection failed package verification: "
                           + "; ".join(map(str, problems[:8])))
    result = iostore.Toc(written)
    try:
        refs = {path for p in rename.read_packages(result).values()
                for path in bnm_refs(result.read(p["chunk"]))}
    finally:
        result.close()
    missing = sorted(set(redirects.values()) - refs)
    if missing:
        raise RuntimeError("costume model selection did not preserve all new physics references: "
                           + ", ".join(missing))
    return written, sorted(set(redirects.values()))


def ensure_container(game, backups, log=print):
    """Install/update the shared physics container as one directory transaction.

    The complete bundle is staged and hash-checked before the live folder is moved. If the
    final directory swap fails, the previous folder is put back. A costume is never allowed
    to commit references before this function has completed successfully.
    """
    dst = os.path.join(game, "End", "Content", "Paks", "~mods", CONTAINER_DIR)
    st = container_status(game)
    if st == "unbundled": raise RuntimeError(f"the physics container is missing from {BUNDLE}")
    if st == "ok":
        ensure_cutscene_container(game, backups, log)
        return dst
    parent = os.path.dirname(dst)
    os.makedirs(parent, exist_ok=True)
    stage = os.path.join(parent, ".wardrobe-physics-stage-" + uuid.uuid4().hex)
    displaced = os.path.join(parent, ".wardrobe-physics-old-" + uuid.uuid4().hex)
    had_old = os.path.isdir(dst)
    try:
        shutil.copytree(BUNDLE, stage, ignore=shutil.ignore_patterns("__pycache__"))
        for ext in (".pak", ".ucas", ".utoc"):
            src = os.path.join(BUNDLE, BASE + ext)
            staged = os.path.join(stage, BASE + ext)
            if not os.path.isfile(staged) or _sha(src) != _sha(staged):
                raise RuntimeError(f"staged shared physics file failed SHA-256 verification: {BASE + ext}")
        if had_old:
            os.makedirs(backups, exist_ok=True)
            bk = os.path.join(backups, f"bodyphysics_before_update_{time.strftime('%Y%m%d_%H%M%S')}")
            if os.path.exists(bk): bk += "_" + uuid.uuid4().hex[:8]
            shutil.copytree(dst, bk)
            log(f"Backed up the previous shared physics container to {bk}")
            os.replace(dst, displaced)
        try:
            os.replace(stage, dst)
        except Exception:
            if had_old and os.path.isdir(displaced) and not os.path.exists(dst):
                os.replace(displaced, dst)
            raise
        if os.path.isdir(displaced): shutil.rmtree(displaced, ignore_errors=True)
    finally:
        if os.path.isdir(stage): shutil.rmtree(stage, ignore_errors=True)
        if os.path.isdir(displaced):
            # This should only remain if the new folder committed and cleanup was interrupted.
            if os.path.isdir(dst): shutil.rmtree(displaced, ignore_errors=True)
    log(f"Installed/updated the verified body physics container at {dst}")
    ensure_cutscene_container(game, backups, log)
    return dst


def mesh_export(raw):
    """Index of the mesh export. Converted mods keep it first; vanilla meshes and most
    replacers put EndCharacterConditionUserData before it, so take the largest export."""
    sizes = [e["size"] for e in zen.ZenPackage(raw).exports]
    return sizes.index(max(sizes))


def _edit_mesh(data, log, regions=None, overwrite_regions=(), preserve_regions=(), soften=False, rig="standard"):
    """Add the body chains to a mesh; with `soften`, also blend a hard upper edge of the
    costume's own breast weights into the chest (inject.soften_chest_edge)."""
    k = mesh_export(data)
    z, pay = export_payload(data, k); m = modmesh.parse(pay); build.split_template(m, pay)
    names = list(z.names)
    sub = lambda s: log("  " + s.strip())
    changed = inject.inject_mesh(m, names, log=sub, regions=regions,
                                 overwrite_regions=overwrite_regions, preserve_regions=preserve_regions, rig=rig)
    if soften: changed = inject.soften_chest_edge(m, names, log=sub) or changed
    if not changed: return data
    import pkgedit
    return splice_export(pkgedit.rewrite(data, names=names), build.serialise(m), k)


def _hard_chest_edge(raw):
    """True when the mesh's own breast weights end in a hard upper edge (a shelf in motion)."""
    z, pay = export_payload(raw, mesh_export(raw)); m = modmesh.parse(pay); build.split_template(m, pay)
    return any(v > inject.EDGE_SLOPE for v in inject.chest_edge_hardness(m, list(z.names)).values())


def _has_chain(raw, regions=None):
    """True when the rig has every chain it can take (a region whose parent bone the rig
    lacks is skipped, so it does not count)."""
    z, pay = export_payload(raw, mesh_export(raw))
    return not inject.addable_regions(modmesh.parse(pay), z.names, regions)


def _can_chain(raw, log=None, package_name=None):
    """True only when a parseable skeletal mesh has, or can accept, body chains.

    Some exports reference the same BNM as a character but are not skeletal meshes
    (weapons, props, helper assets), and some mesh layouts are not supported by this
    version of modmesh. Neither case should abort a full costume retrofit.
    """
    try:
        z, pay = export_payload(raw, mesh_export(raw))
        m = modmesh.parse(pay)
        have = {b["name"] for b in inject.bone_list(m, z.names)}
        return (any(v in have for v in inject.MARKERS.values())
                or bool(inject.addable_regions(m, z.names)))
    except (ValueError, AssertionError, IndexError, KeyError, struct.error) as exc:
        if log:
            label = package_name or "unidentified export"
            log(f"  {label} is not a supported skeletal mesh ({exc}); skipped")
        return False


def _is_mesh(raw):
    try:
        z, pay = export_payload(raw, mesh_export(raw)); modmesh.parse(pay); return True
    except Exception:
        return False


def _bundled_injected_regions():
    """Map each bundled BNM leaf to the regions Wardrobe VII added to that asset."""
    global _INJECTED_BNM_REGIONS
    if _INJECTED_BNM_REGIONS is not None: return _INJECTED_BNM_REGIONS
    u = os.path.join(BUNDLE, BASE + ".utoc")
    if not os.path.isfile(u): raise RuntimeError(f"the bundled physics container is missing: {u}")
    toc = iostore.Toc(u)
    found = {}
    try:
        for p in rename.read_packages(toc).values():
            if not p["name"].endswith("_BNM"): continue
            raw = toc.read(p["chunk"])
            found[p["name"].rsplit("/", 1)[-1]] = inject.bnm_injected_regions(raw)
    finally:
        toc.close()
    _INJECTED_BNM_REGIONS = found
    return found


def _overwrite_regions(mode, hit, regions=None):
    """Existing regions eligible for replacement; missing selected regions are still added."""
    selected = set(inject.REGION_KEYS if regions is None else regions)
    if mode in ("missing", "all", "body"):
        return inject.overwrite_region_keys(mode, selected)
    if mode == "wardrobe":
        bundled = _bundled_injected_regions()
        owned = set()
        for path, leaf in hit.items():
            if path.casefold().startswith("/game/wardrobevii/physics/"):
                owned.update(bundled.get(leaf, ()))
        return inject.overwrite_region_keys(mode, selected, owned)
    return inject.overwrite_region_keys(mode, selected)


def data_assets(toc, pk):
    """DressCode character data assets: PDA_ModData_Character, or any package (often
    named after the costume) holding a 'Character Data' array."""
    out = []
    for p in pk.values():
        if p["name"].endswith("/PDA_ModData_Character"):
            out.append(p); continue
        if toc.offlen[p["chunk"]][1] > (1 << 20): continue
        raw = toc.read(p["chunk"])
        if b"Character Data" in raw and b"SkeletalMeshData" in raw: out.append(p)
    return out


def costume_meshes(toc, pk):
    """Lower-cased package names of every mesh a DressCode mod's data assets list."""
    out = set()
    for p in data_assets(toc, pk):
        try: out |= {l[1].lower() for l in template_looks(toc.read(p["chunk"]))}
        except Exception: pass
    return out


def _cutscene_targets():
    return {
        target: shared for target, shared in TARGETS.items()
        if "/Model/" in target
        and target.rsplit("/Model/", 1)[1].startswith("PC7")
        and target.endswith("_BNM")
    }


def _asset_chunks_by_name(toc):
    assets = {}
    for index, path in toc.paths.items():
        name = os.path.splitext(path.replace("\\", "/").lstrip("/"))[0]
        if name.casefold().startswith("game/"):
            name = name[5:]
        assets["/game/" + name.casefold()] = index
    return assets


def _pakchunk_order(path):
    match = re.search(r"pakchunk(\d+)", os.path.basename(path), re.IGNORECASE)
    return (int(match.group(1)) if match else -1, os.path.basename(path).casefold())


def _cutscene_header(template, container_id, entries, block_size):
    header = bytearray(template[:0x20])
    if len(header) != 0x20 or struct.unpack_from("<II", header, 0x0C) != (0, 0):
        raise RuntimeError("the bundled physics header cannot be used for a cutscene overlay")
    struct.pack_into("<Q", header, 0, container_id)
    struct.pack_into("<I", header, 8, len(entries))
    store = bytearray()
    for entry in entries:
        if len(entry["store"]) != 32:
            raise RuntimeError("invalid package-store entry for cutscene overlay")
        store += entry["store"]
    for index, entry in enumerate(entries):
        view = index * 32 + 24
        dependencies = entry["dependencies"]
        if dependencies:
            struct.pack_into("<II", store, view, len(dependencies), len(store) - view)
            store += struct.pack(f"<{len(dependencies)}Q", *dependencies)
        else:
            struct.pack_into("<II", store, view, 0, 0)
    header += struct.pack("<I", len(entries))
    header += struct.pack(f"<{len(entries)}Q", *(entry["pid"] for entry in entries))
    header += struct.pack("<I", len(store)) + store
    header += b"\0" * (-len(header) % block_size)
    return bytes(header)


def _write_cutscene_overlay(toc, records, header_template, out_dir, base, container_name):
    container_id = cityhash.package_id(container_name)
    entries = []
    for record in sorted(records, key=lambda item: item["pid"]):
        entry = bytearray(record["store"])
        old_size = struct.unpack_from("<Q", entry, 0)[0]
        if len(record["data"]) > convert.conheader.SIZE_MASK:
            raise RuntimeError(f"cutscene package is too large: {record['name']}")
        struct.pack_into("<Q", entry, 0,
                         (old_size & ~convert.conheader.SIZE_MASK) | len(record["data"]))
        entries.append({
            "pid": record["pid"],
            "store": bytes(entry),
            "dependencies": record["dependencies"],
        })
    header_data = _cutscene_header(header_template, container_id, entries, toc.block_size)
    header_id = container_id.to_bytes(8, "little") + b"\0\0\0" + bytes([convert.conheader.HEADER_CHUNK])
    payloads = [(header_id, header_data)]
    package_ids = {record["pid"] for record in records}
    by_chunk = {record["chunk"]: record["data"] for record in records}
    paths = []
    found = set()
    for index, chunk_id in enumerate(toc.chunk_ids):
        pid = int.from_bytes(chunk_id[:8], "little")
        if pid not in package_ids or chunk_id[11] == convert.conheader.HEADER_CHUNK:
            continue
        payload = by_chunk.get(index)
        if payload is None:
            payload = toc.read(index)
        else:
            found.add(pid)
        payloads.append((chunk_id, payload))
        if index in toc.paths:
            paths.append((toc.paths[index], len(payloads) - 1))
    if found != package_ids:
        raise RuntimeError("cutscene overlay is missing a modified package chunk")
    comp_method = next((index for index, name in enumerate(toc.methods)
                        if name.lower() == "oodle"), None)
    chunks = [
        {"id": chunk_id, "blocks": rename.pack_blocks(payload, toc.block_size, comp_method),
         "size": len(payload)}
        for chunk_id, payload in payloads
    ]
    body, ucas, _offlen, block_table = convert.writer.build_container(
        toc, chunks, toc.block_size)
    directory = convert.dirindex.build_dir_index(toc.mount, paths)
    toc_header = bytearray(convert.writer.build_toc_header(
        toc, len(chunks), len(block_table), len(directory), toc.block_size))
    struct.pack_into("<Q", toc_header, 0x38, container_id)
    metas = b"".join(
        hashlib.sha1(payload).digest() + b"\0" * 12 + b"\x01"
        for _, payload in payloads
    )
    os.makedirs(out_dir, exist_ok=True)
    utoc = os.path.join(out_dir, base + ".utoc")
    with open(utoc, "wb") as stream:
        stream.write(bytes(toc_header) + body + directory + metas)
    with open(os.path.splitext(utoc)[0] + ".ucas", "wb") as stream:
        stream.write(ucas)
    problems = rename.verify(utoc)
    if problems:
        raise RuntimeError("cutscene physics overlay failed package verification: "
                           + "; ".join(map(str, problems[:8])))
    verify_toc = iostore.Toc(utoc)
    try:
        verified = rename.read_packages(verify_toc)
        by_name = {package["name"].casefold(): package for package in verified.values()}
        for record in records:
            package = by_name.get(record["name"].casefold())
            if package is None:
                raise RuntimeError(f"cutscene overlay is missing {record['name']}")
            data = verify_toc.read(package["chunk"])
            if record["kind"] == "mesh" and not _has_chain(data):
                raise RuntimeError(f"cutscene mesh physics chains did not verify: {record['name']}")
            if record["kind"] == "bnm" and "chest" not in inject.bnm_injected_regions(data):
                raise RuntimeError(f"cutscene BNM breast chain did not verify: {record['name']}")
    finally:
        verify_toc.close()
    return utoc


def _file_stamp(path):
    stat = os.stat(path)
    return {"name": os.path.basename(path), "size": stat.st_size, "mtime_ns": stat.st_mtime_ns}


def _cutscene_overlay_current(game, directory=None):
    directory = directory or os.path.join(
        game, "End", "Content", "Paks", "~mods", CUTSCENE_CONTAINER_DIR)
    manifest_path = os.path.join(directory, "manifest.json")
    try:
        with open(manifest_path, encoding="utf-8") as stream:
            manifest = json.load(stream)
        if manifest.get("revision") != CUTSCENE_REVISION:
            return False
        for item in manifest["inputs"]:
            root = (os.path.join(game, "End", "Content", "Paks")
                    if item["scope"] == "game" else BUNDLE)
            stamp = _file_stamp(os.path.join(root, item["name"]))
            if any(stamp[key] != item[key] for key in ("size", "mtime_ns")):
                return False
        for output in manifest["outputs"]:
            for extension, key in ((".utoc", "utoc_sha256"), (".ucas", "ucas_sha256")):
                path = os.path.join(directory, output["base"] + extension)
                if not os.path.isfile(path) or _sha(path) != output[key]:
                    return False
        return bool(manifest["outputs"])
    except (OSError, ValueError, KeyError, TypeError):
        return False


def ensure_cutscene_container(game, backups, log=print):
    """Build a shared overlay for cutscene rigs from the user's installed game assets."""
    targets = _cutscene_targets()
    if not targets:
        return None
    dst = os.path.join(game, "End", "Content", "Paks", "~mods", CUTSCENE_CONTAINER_DIR)
    if _cutscene_overlay_current(game, dst):
        return dst
    paks = os.path.join(game, "End", "Content", "Paks")
    source_paths = sorted(glob.glob(os.path.join(paks, "pakchunk*.utoc")), key=_pakchunk_order)
    if not source_paths:
        raise RuntimeError(f"no base-game IoStore containers were found under {paks}")
    log("Preparing costume-independent cutscene body physics")

    specs = {
        target: {"mesh": target[:-4], "shared": shared}
        for target, shared in targets.items()
    }
    found = {}
    for source in source_paths:
        toc = iostore.Toc(source)
        try:
            by_name = _asset_chunks_by_name(toc)
            for target, spec in specs.items():
                mesh_chunk = by_name.get(spec["mesh"].casefold())
                bnm_chunk = by_name.get(target.casefold())
                if mesh_chunk is not None and bnm_chunk is not None:
                    found[target.casefold()] = (
                        source, spec,
                        {"name": spec["mesh"], "chunk": mesh_chunk},
                        {"name": target, "chunk": bnm_chunk},
                    )
        finally:
            toc.close()
    missing = sorted(target for target in specs if target.casefold() not in found)
    if missing:
        raise RuntimeError("could not locate cutscene physics packages in the base game: "
                           + ", ".join(missing))

    bundle_toc = iostore.Toc(os.path.join(BUNDLE, BASE + ".utoc"))
    try:
        header_template = convert.conheader.read(bundle_toc)
        if not header_template:
            raise RuntimeError("the bundled physics container has no readable package-store header")
        bundle_packages = rename.read_packages(bundle_toc)
        bundle_by_name = {package["name"].casefold(): package for package in bundle_packages.values()}
        templates = {}
        tuning = _load_model_metadata(os.path.join(BUILTIN_MODEL_DIR, "bust_subtle"))["tuning"]
        for target, spec in specs.items():
            bundle_package = bundle_by_name.get(spec["shared"].casefold())
            if bundle_package is None:
                raise RuntimeError(f"bundled cutscene BNM is missing: {spec['shared']}")
            raw = bundle_toc.read(bundle_package["chunk"])
            rename_map = {spec["shared"].casefold(): target}
            maps = rename.build_maps(bundle_packages, rename_map)
            renamed = rename.rewrite_package(raw, spec["shared"], rename_map, maps)
            templates[target.casefold()] = _tune_package(renamed, tuning)
    finally:
        bundle_toc.close()

    grouped = {}
    for target, (source, spec, mesh, bnm) in found.items():
        group = grouped.setdefault(source, [])
        group.append((target, spec, mesh, bnm, templates[target]))

    stage_parent = os.path.dirname(dst)
    os.makedirs(stage_parent, exist_ok=True)
    stage = os.path.join(stage_parent, ".wardrobe-cutscene-stage-" + uuid.uuid4().hex)
    displaced = os.path.join(stage_parent, ".wardrobe-cutscene-old-" + uuid.uuid4().hex)
    had_old = os.path.isdir(dst)
    try:
        os.makedirs(stage)
        output_bases = []
        input_stamps = []
        for source, items in grouped.items():
            toc = iostore.Toc(source)
            try:
                header = convert.conheader.read(toc)
                info = convert.conheader.parse(header) if header else None
                if info is None:
                    raise RuntimeError(f"cannot read the package store in {source}")
                ids = convert.conheader.package_ids(header, info)
                records = []
                for target, spec, mesh, bnm, bnm_data in items:
                    mesh_raw = toc.read(mesh["chunk"])
                    if not any(path.casefold() == target.casefold()
                               for path in bnm_refs(mesh_raw)):
                        raise RuntimeError(f"{mesh['name']} does not reference its expected physics asset")
                    mesh_data = _edit_mesh(mesh_raw, log)
                    if not _has_chain(mesh_data):
                        raise RuntimeError(f"could not add body physics bones to {mesh['name']}")
                    for kind, package, data in (("mesh", mesh, mesh_data), ("bnm", bnm, bnm_data)):
                        pid = int.from_bytes(toc.chunk_ids[package["chunk"]][:8], "little")
                        if pid not in ids:
                            raise RuntimeError(f"package-store entry is missing for {package['name']}")
                        store_index = ids.index(pid)
                        start = info["store_off"] + store_index * 32
                        records.append({
                            "kind": kind, "pid": pid, "name": package["name"],
                            "chunk": package["chunk"], "data": data,
                            "store": header[start:start + 32],
                            "dependencies": convert.conheader.imported_packages(
                                header, info, store_index),
                        })
                suffix = hashlib.sha256(os.path.basename(source).encode("utf-8")).hexdigest()[:8]
                base = f"{CUTSCENE_CONTAINER_BASE}_{suffix}_P"
                container_name = f"WardrobeVII_CutsceneBodyPhysics_{suffix}"
                _write_cutscene_overlay(
                    toc, records, header_template, stage, base, container_name)
                output_bases.append(base)
            finally:
                toc.close()
            input_stamps.extend(
                {"scope": "game", **_file_stamp(os.path.splitext(source)[0] + extension)}
                for extension in (".utoc", ".ucas")
            )
        bundle_root = os.path.join(BUNDLE, BASE)
        input_stamps.extend(
            {"scope": "bundle", **_file_stamp(bundle_root + extension)}
            for extension in (".utoc", ".ucas")
        )
        for path in (os.path.join(BUNDLE, "targets.json"),
                     os.path.join(BUILTIN_MODEL_DIR, "bust_subtle", "model.json")):
            stamp = _file_stamp(path)
            stamp["name"] = os.path.relpath(path, BUNDLE)
            input_stamps.append({"scope": "bundle", **stamp})
        outputs = []
        for base in output_bases:
            outputs.append({
                "base": base,
                "utoc_sha256": _sha(os.path.join(stage, base + ".utoc")),
                "ucas_sha256": _sha(os.path.join(stage, base + ".ucas")),
            })
        manifest = {"revision": CUTSCENE_REVISION, "inputs": input_stamps, "outputs": outputs}
        with open(os.path.join(stage, "manifest.json"), "w", encoding="utf-8") as stream:
            json.dump(manifest, stream, indent=2)
        if not _cutscene_overlay_current(game, stage):
            raise RuntimeError("generated cutscene physics overlay failed its install checks")
        if had_old:
            os.makedirs(backups, exist_ok=True)
            backup = os.path.join(
                backups, f"cutscenephysics_before_update_{time.strftime('%Y%m%d_%H%M%S')}")
            if os.path.exists(backup):
                backup += "_" + uuid.uuid4().hex[:8]
            shutil.copytree(dst, backup)
            log(f"Backed up the previous cutscene physics overlay to {backup}")
            os.replace(dst, displaced)
        try:
            os.replace(stage, dst)
        except Exception:
            if had_old and os.path.isdir(displaced) and not os.path.exists(dst):
                os.replace(displaced, dst)
            raise
        if os.path.isdir(displaced):
            shutil.rmtree(displaced, ignore_errors=True)
    finally:
        if os.path.isdir(stage):
            shutil.rmtree(stage, ignore_errors=True)
        if os.path.isdir(displaced) and os.path.isdir(dst):
            shutil.rmtree(displaced, ignore_errors=True)
    log(f"Installed/updated the costume-independent cutscene physics overlay at {dst}")
    return dst


def inject_container(u, meshes, out_dir, base, log=print, container_name=None, regions=None, overwrite="missing",
                     rig="standard"):
    """Write out_dir/base.utoc+.ucas: the container `u` with physics chains added to `meshes`
    (lower-cased package names) and their physics asset pointed at the injected BNM.
    rig: the skin-weight profile for the added chains (inject.RIGS).
    Returns the written .utoc, or None when no listed mesh uses a supported BNM."""
    if overwrite == "body":
        selected = inject.REGION_KEYS if regions is None else regions
        regions = tuple(sorted(inject.overwrite_region_keys("body", selected)))
        if not regions: return None
    toc = iostore.Toc(u)
    try:
        pk = rename.read_packages(toc)
        mp, xi, todo, replace_by_mesh = {}, {}, set(), {}
        for p in pk.values():
            raw = toc.read(p["chunk"])
            hit = bnm_refs(raw)
            if not hit: continue
            # every mesh pointing at the physics asset gets bones too, not only the listed
            # ones: the rename repoints them all (e.g. a mod's _Condition variant)
            # Validate the export before parsing it, even when its package name is in
            # the costume mesh list. Props/helper exports must not abort the full retrofit.
            if not _is_mesh(raw):
                log(f"  {p['name'].rsplit('/', 1)[-1]} is not a supported skeletal mesh; skipped")
                continue
            # Every valid mesh pointing at the physics asset gets bones too, not only
            # explicitly listed meshes (e.g. a mod's _Condition variant).
            if not _can_chain(raw, log=log, package_name=p["name"]):
                log(f"  {p['name'].rsplit('/', 1)[-1]} has no compatible body rig; left unchanged")
                continue
            stale = {old: nm for old, nm in hit.items() if old != LEAF[nm]}
            replace = _overwrite_regions(overwrite, hit, regions)
            if not stale and _has_chain(raw, regions) and not replace and not _hard_chest_edge(raw): continue
            for old, nm in stale.items():
                mp[old.lower()] = LEAF[nm]
                xi[cityhash.object_id(old, nm)] = cityhash.object_id(LEAF[nm], nm)
            todo.add(p["name"].lower())
            replace_by_mesh[p["name"].lower()] = replace
        if not todo: return None
        pathof = {v["name"]: os.path.splitext(toc.paths[v["chunk"]])[0] for v in pk.values()}
        # a mod that ships its own physics asset has that package renamed to the injected
        # BNM path, which the container has no file path for yet: derive it from the mount
        # prefix the other packages use (/Game/X -> <prefix>X)
        pre = next((pth[:-len(n) + 6] for n, pth in pathof.items()
                    if n.startswith("/Game/") and pth.endswith(n[6:])), None)
        def path_for(n):
            if n in pathof: return pathof[n]
            if pre is not None and n.startswith("/Game/"): return pre + n[6:]
            raise RuntimeError(f"can't place {n} in this container (unexpected mount layout).")
        shutil.rmtree(out_dir, ignore_errors=True); os.makedirs(out_dir)
        # A mod that bundles its own copy of a game physics asset at the game's path: the
        # meshes move to the shared physics container's copy (the game's asset plus the body
        # chains), so the bundled copy is dropped instead of being renamed onto the shared
        # one's name, where two packages would claim the same id.
        own = [v["name"] for v in pk.values() if v["name"].lower() in mp]
        if own: log(f"  the mod bundles its own {', '.join(n.rsplit('/', 1)[-1] for n in own)}; "
                    "its meshes now use the shared physics copy")
        orig, orig_refuse = rename.rewrite_chunks, rename._refuse_if_needed
        rename.rewrite_chunks = functools.partial(orig, extra_imports=xi)
        rename._refuse_if_needed = lambda *a: None     # the meshes importing it are repointed
        try:
            with _AlignedMetas(toc, pk, own):
                w = rename.rename_container(toc, mp, toc.mount, path_for, out_dir, base, quiet=True,
                                          container_name=container_name, drop=own or None,
                                          post_edit={k: functools.partial(_edit_mesh, log=log, regions=regions,
                                                                         overwrite_regions=replace_by_mesh.get(k, ()),
                                                                         preserve_regions=("chest",) if overwrite == "body" else (),
                                                                         soften=True, rig=rig)
                                                     for k in todo})
        finally:
            rename.rewrite_chunks, rename._refuse_if_needed = orig, orig_refuse
        gone = {pathof[n] for n in own}
        t2 = iostore.Toc(w)
        try:
            p2 = rename.read_packages(t2)
            bad = sum(1 for p in p2.values() if p["name"].lower() in todo
                      and any(o != LEAF[n] for o, n in bnm_refs(t2.read(p["chunk"])).items()))
            chained = all(_has_chain(t2.read(p["chunk"]), regions) for p in p2.values() if p["name"].lower() in todo)
            same = sorted(x for x in toc.paths.values() if os.path.splitext(x)[0] not in gone) == sorted(t2.paths.values())
        finally:
            t2.close()
        ver = rename.verify(w)
    finally:
        toc.close()
    if not (same and not bad and chained and ver == []):
        shutil.rmtree(out_dir, ignore_errors=True)
        raise RuntimeError(f"body physics check failed (old refs {bad}, chain {chained}, paths {same}, verify {ver})")
    return w


def apply(mod_dir, log=print, regions=None, overwrite="missing"):
    """Add physics chains to a DressCode mod folder, in place. regions: region keys to add
    (default all of chest, hips, thighs, belly). Returns True if changed."""
    us = glob.glob(os.path.join(mod_dir, "Content", "Paks", "WindowsNoEditor", "*.utoc"))
    if not us: raise RuntimeError(f"no container in {mod_dir}")
    u = us[0]; src = os.path.dirname(u); base = os.path.basename(u)[:-5]
    toc = iostore.Toc(u)
    try: meshes = costume_meshes(toc, rename.read_packages(toc))
    finally: toc.close()
    tmp = os.path.join(os.path.dirname(mod_dir.rstrip("\\/")), "_physics_tmp")
    log("Body physics: adding physics bones and pointing the mesh at the matching physics asset")
    w = inject_container(u, meshes, tmp, base, log, regions=regions, overwrite=overwrite)
    if w is None:
        log("Body physics: nothing to add (unsupported character, or already up to date)"); return False
    for e in (".ucas", ".utoc"): shutil.copy2(os.path.join(tmp, base + e), src)
    shutil.rmtree(tmp, ignore_errors=True)
    which = ", ".join(inject.REGION_NAMES[k].lower() for k in (regions or inject.REGION_KEYS))
    log(f"Body physics: added ({which} where the rig allows)")
    return True
