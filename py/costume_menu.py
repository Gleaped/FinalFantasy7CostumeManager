"""What the Costumes page's right-click menu offers for a selection of costumes.

Kept free of tkinter so the rules can be tested: given the selected costumes, the game the list
shows and a little context, menu() returns a list of entries the window turns into a menu.

Entry shapes:
  ("action", key, label, enabled)                  run action `key` on the selection
  ("submenu", label, [entries], enabled)
  ("separator",)
"""

OLD_FORMAT = "1.004"
READY, HAS, NATIVE, DONE = "ready", "has physics", "native", "retrofitted"

REGION_CHOICES = (
    ("all", "All regions"),
    ("chest", "Chest only"),
    ("lower", "Hips, thighs and belly"),
)
REBUILD_CHOICES = (
    ("wardrobe", "Rebuild Wardrobe VII physics"),
    ("all", "Replace every supported chain"),
    ("body", "Replace body chains, keep chest"),
)


def _sep():
    return ("separator",)


def _act(key, label, enabled=True):
    return ("action", key, label, bool(enabled))


def _sub(label, entries, enabled=True):
    return ("submenu", label, entries, bool(enabled and entries))


def _tidy(entries):
    """Drop leading, trailing and doubled separators."""
    out = []
    for e in entries:
        if e[0] == "separator" and (not out or out[-1][0] == "separator"): continue
        out.append(e)
    while out and out[-1][0] == "separator": out.pop()
    return out


def menu(sel, game="Rebirth", ctx=None):
    """Menu entries for the selected costumes.

    ctx keys (all optional):
      records: {utoc: dict(installed=name|None, patches=[...], model=name|None)} from wardrobe.records_for
      models:  [dict(id, label, enabled)] physics models that fit every selected costume
      presets: [names] body presets for the selection's gender
      defaults: {character: model label} saved character defaults
      lustful: {costume names} marked as Lustful bodies
      busy: True while a job runs (everything that writes is disabled)
    """
    ctx = ctx or {}
    if not sel: return []
    busy = bool(ctx.get("busy"))
    w = not busy                                    # write actions allowed
    one = len(sel) == 1
    offs = [c for c in sel if c.get("enabled") is False]
    ons = [c for c in sel if c.get("enabled", True)]
    mixed = bool(offs) and bool(ons)
    records = ctx.get("records") or {}
    rec = lambda c: records.get(c.get("utoc"), {})
    patched = [c for c in sel if rec(c).get("patches") or rec(c).get("model")]
    entries = []

    if game == "Remake":
        entries += [_act("turn_on" if offs and not ons else "turn_off",
                         "Turn on" if offs and not ons else "Turn off", w and not mixed),
                    _sep(),
                    _act("to_rebirth", "Convert to Rebirth (DressCode)…",
                         w and one and ons and sel[0].get("kind") == "remake" and sel[0].get("models")),
                    _sep(),
                    _act("open", "Open folder", one),
                    _act("remove", "Uninstall…", w)]
        return _tidy(entries)

    old = [c for c in sel if c.get("format") == OLD_FORMAT]
    entries.append(_act("turn_on" if offs and not ons else "turn_off",
                        "Turn on" if offs and not ons else "Turn off", w and not mixed))
    entries.append(_act("check", "Check stability"))
    if old:
        entries.append(_act("update", f"Update to 1.005 ({len(old)})" if not one else "Update to 1.005", w and not offs))
    entries.append(_sep())

    # costumes with their own physics can take the regions they lack (their own chains are kept)
    can_add = [c for c in sel if c.get("status") in (READY, DONE, HAS)]
    can_rebuild = [c for c in sel if c.get("status") in (READY, DONE, HAS)]
    phys = [_act("physics:" + k, label, w and can_add and not offs) for k, label in REGION_CHOICES]
    phys.append(_sep())
    phys += [_act("rebuild:" + k, label, w and can_rebuild and not offs) for k, label in REBUILD_CHOICES]
    entries.append(_sub("Body physics", phys, not offs))

    models = ctx.get("models")
    mm = [_act("model:default", "Original physics", w and not offs and any(rec(c).get("model") for c in sel)),
          _act("model:inherit", "Character default", w and not offs and not old)]
    if models:
        mm.append(_sep())
        mm += [_act("model:" + m["id"], m["label"] + ("  (on for every costume)" if m.get("enabled") else ""),
                    w and not offs and not old) for m in models]
    chars = {c.get("character") for c in sel}
    if len(chars) == 1 and None not in chars and models:
        ch = next(iter(chars))
        mm.append(_sep())
        mm.append(_sub(f"Make default for {ch}",
                       [_act("default:" + m["id"], m["label"], w and not m.get("enabled")) for m in models], w))
    mm.append(_sep())
    mm.append(_act("import_model", "Import a physics model…", w))
    entries.append(_sub("Physics model", mm, models is not None or True))

    # Lustful bodies: their own category, with a fuller rig and their own default model
    lustful = set(ctx.get("lustful") or ())
    marked = [c for c in sel if c.get("name") in lustful]
    unmarked = [c for c in sel if c.get("name") not in lustful and c.get("status") in (READY, DONE, HAS)]
    lb = [_act("lustful:on", "Make Lustful body", w and unmarked and not offs and not old),
          _act("lustful:off", "Back to a standard body", w and marked and not offs)]
    if models:
        lb.append(_sep())
        lb.append(_sub("Make default for Lustful bodies",
                       [_act("lustdefault:" + m["id"], m["label"], w and not m.get("enabled")) for m in models], w))
    entries.append(_sub("Lustful body", lb))

    presets = ctx.get("presets") or []
    if presets:
        with_mesh = [c for c in sel if c.get("models") and c.get("character")]
        entries.append(_sub("Body preset", [_act("preset:" + p, p, w and with_mesh and not offs) for p in presets]))

    entries.append(_sep())
    entries.append(_act("to_remake", "Convert to Remake…", w and one and ons and not old and sel[0].get("models")))
    entries.append(_sep())
    entries.append(_act("open", "Open folder", one))
    if patched:
        entries.append(_act("restore", "Restore original files", w))
    entries.append(_act("remove", "Uninstall…", w))
    return _tidy(entries)
