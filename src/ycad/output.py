"""Printing the diff: an indented tree in FreeCAD's build order, with your
names, red -> green values and one-line summaries of added things.
"""

import re

from ycad.values import friendly, ftm

RED = "\033[31m"


GREEN = "\033[32m"


RESET = "\033[0m"


ARROW = "→"


INDENT = "    "  # one level of the tree: 4 spaces, easy to follow by eye


def label_of(name: str, model: dict) -> str | None:
    """The name the user gave an object in FreeCAD (its Label)."""
    props = model["props"].get(name)
    if props is None:
        return None
    return props.get("Label", (name, ""))[0] or name


def title_of(name: str, old: dict, new: dict) -> str:
    """How an object is named in the output: its label, noting a rename.

    If two objects share a label, FreeCAD's own name is added to tell them
    apart, e.g. "Body (Body001)".
    """
    before, after = label_of(name, old), label_of(name, new)
    label = after or before or name
    model = new if after else old
    twins = [n for n in model["props"] if n != name and label_of(n, model) == label]
    if twins and label != name:  # the original keeps its plain name
        label = f"{label} ({name})"
    # Your name first, then what it is in brackets: Base plate [Pad].
    # Skipped when the name already says it (Pad, Sketch001...).
    kind = model.get("types", {}).get(name, "")
    if kind and not label.lower().startswith(kind.lower()):
        label = f"{label} [{kind}]"
    if before and after and before != after:
        return f"{label} (renamed from {before})"
    return label


def summary(values: dict) -> str:
    """Describe a whole shape or constraint in one line, when added or removed."""

    def v(key: str) -> str:
        return ftm(values.get(key, (None, ""))[0])

    def flag(key: str) -> bool:
        return values.get(key, (None, ""))[0] == "true"

    if "value" in values:  # a dimension constraint
        text = f"{v('value')} {values['value'][1]}".rstrip()
    elif "driving" in values:  # a constraint without a number
        text = ""
    elif "major radius" in values:
        text = f"{v('major radius')} × {v('minor radius')} mm"
        text += f" at ({v('center x')}, {v('center y')})"
        if v("rotation") != "0":
            text += f", turned {v('rotation')}°"
    elif "radius" in values:
        text = f"radius {v('radius')} mm at ({v('center x')}, {v('center y')})"
    elif "start x" in values:
        text = f"from ({v('start x')}, {v('start y')}) to ({v('end x')}, {v('end y')})"
    elif "degree" in values:
        points = sum(1 for k in values if k.endswith(" x") and k.startswith("point"))
        text = f"{points} control points, degree {v('degree')}"
    elif "x" in values:
        text = f"at ({v('x')}, {v('y')})"
    else:
        skip = {"construction", "driving", "active"}
        text = ", ".join(
            f"{friendly(k)} {ftm(val)}"
            for k, (val, _) in values.items()
            if k not in skip
        )
    if "start angle" in values:
        text += f", from {v('start angle')}° to {v('end angle')}°"
    notes = [
        note
        for note, on in [
            ("construction", flag("construction")),
            ("reference", "driving" in values and not flag("driving")),
            ("off", "active" in values and not flag("active")),
        ]
        if on
    ]
    if notes:
        text += f" ({', '.join(notes)})"
    return text.strip()


def plain(value: str | None, unit: str, labels: dict) -> str:
    """A value ready to print: formatted, with object names shown as labels."""
    text = ftm(value)
    for name, label in labels.items():  # links use internal names: show yours
        if name != label:
            text = re.sub(rf"\b{re.escape(name)}\b", lambda _, lab=label: lab, text)
    return f"{text} {unit}".rstrip()


def changed_lines(
    before: dict,
    after: dict,
    depth: int,
    keep_order: bool = False,
    labels: dict | None = None,
    inherited: dict | None = None,
) -> list[str]:
    """One line per value that changed, indented to the given depth.

    Properties are sorted by name; shapes keep their natural order
    (start before end) when keep_order is True. A value that didn't
    exist on one side shows as "(none)". Changes already shown on a
    parent (like a material set on the Body) are not repeated.
    """
    labels = labels or {}
    inherited = inherited or {}
    lines = []
    keys = [*before, *(k for k in after if k not in before)]
    for key in keys if keep_order else sorted(keys):
        if key == "Label":  # renames are shown on the object's own line
            continue
        old_value, unit = before.get(key, (None, ""))
        new_value, new_unit = after.get(key, (None, ""))
        if ftm(old_value) == ftm(new_value):  # compare as displayed: no noise
            continue
        if inherited.get(key) == (ftm(old_value), ftm(new_value)):
            continue
        # The unit goes once, at the end: "10 → 12 mm". If the new side is
        # gone, the old side keeps it: "5 mm → (none)".
        old_text = plain(old_value, "" if key in after else unit, labels)
        new_text = plain(new_value, "", labels)
        tail = new_unit or unit  # printed after the colors, like "→ 12 mm"
        if key not in before:
            old_text = "(none)"
        if key not in after:
            new_text, tail = "(none)", ""
        line = (
            f"{INDENT * depth}{friendly(key)}: {RED}{old_text}{RESET} "
            f"{ARROW} {GREEN}{new_text}{RESET} {tail}"
        )
        lines.append(line.rstrip())
    return lines


# Settings worth showing when a feature is added, by FreeCAD type. Anything
# else about a new feature can be seen in FreeCAD itself.
KEY_SETTINGS = {
    "Pad": ["Type", "Length", "Reversed", "Midplane"],
    "Pocket": ["Type", "Length", "Reversed", "Midplane"],
    "Revolution": ["Type", "Angle", "ReferenceAxis"],
    "Groove": ["Type", "Angle", "ReferenceAxis"],
    "Hole": ["Threaded", "ThreadType", "ThreadSize", "Diameter", "DepthType", "Depth"],
    "Fillet": ["Radius", "Base"],
    "Chamfer": ["ChamferType", "Size", "Base"],
    "Draft": ["Angle", "Base"],
    "Thickness": ["Value", "Mode", "Base"],
    "Mirrored": ["Originals", "MirrorPlane"],
    "Linear Pattern": ["Originals", "Direction", "Length", "Occurrences"],
    "Polar Pattern": ["Originals", "Axis", "Angle", "Occurrences"],
    "Sketch": ["AttachmentSupport", "MapMode"],
    "Plane": ["AttachmentSupport", "MapMode"],
    "Line": ["AttachmentSupport", "MapMode"],
}


# Shown for any new feature when they say something: off, or described.
ALWAYS_SETTINGS = {"Suppressed": "true", "Label2": None}


def new_settings(name: str, model: dict, depth: int, labels: dict) -> list[str]:
    """Key settings of a feature that was just added, one line each."""
    props = model["props"].get(name, {})
    kind = model["types"].get(name, "")
    keys = list(KEY_SETTINGS.get(kind, []))
    # Where it sits: position and angle offsets that aren't zero (a datum
    # plane 20 mm up...). The rotation axis alone means nothing.
    keys += [
        f"AttachmentOffset {part}"
        for part in ("x", "y", "z", "angle")
        if ftm(props.get(f"AttachmentOffset {part}", ("0", ""))[0]) != "0"
    ]
    if kind == "Sheet":
        keys += [k for k in props if k.startswith("Cell ")]
    keys += [k for k in props if k.endswith(" (formula)")]
    lines = []
    for key in keys:
        if key in props:
            value, unit = props[key]
            lines.append(
                f"{INDENT * depth}{GREEN}{friendly(key)}: {plain(value, unit, labels)}{RESET}"
            )
    for key, shown_when in ALWAYS_SETTINGS.items():
        value = props.get(key, (None, ""))[0]
        if value and (shown_when is None or value == shown_when):
            lines.append(
                f"{INDENT * depth}{GREEN}{friendly(key)}: {plain(value, '', labels)}{RESET}"
            )
    return lines


def item_lines(old_items: dict, new_items: dict, depth: int) -> list[str]:
    """Shapes or constraints of a sketch that were added, removed or changed."""
    inner = INDENT * depth
    lines = []
    for item in [*new_items, *(k for k in old_items if k not in new_items)]:
        if item not in new_items:
            text = f"- {item}: {summary(old_items[item])}".rstrip(": ")
            lines.append(f"{inner}{RED}{text}{RESET}")
        elif item not in old_items:
            text = f"+ {item}: {summary(new_items[item])}".rstrip(": ")
            lines.append(f"{inner}{GREEN}{text}{RESET}")
        else:
            moved = changed_lines(old_items[item], new_items[item], depth + 1, True)
            if moved:
                lines += [f"{inner}{item}", *moved]
    return lines


def children_of(name: str, old: dict, new: dict) -> list[str]:
    """Children in the new tree, plus any that were removed (from the old tree)."""
    kids = list(new["tree"].get(name, []))
    for kid in old["tree"].get(name, []):
        if kid not in new["props"]:  # removed in the new version
            kids.append(kid)
    return kids


# Settings a feature takes over from its Body: shown once, on the Body.
INHERITED_PROPS = {"ShapeMaterial"}


def render(
    name: str, old: dict, new: dict, depth: int, inherited: dict | None = None
) -> list[str]:
    """Lines for one object and everything inside it, or [] if nothing changed.

    Calls itself for each child: the same idea as walking folders in Java.
    """
    pad = INDENT * depth
    title = title_of(name, old, new)
    labels = {n: label_of(n, new) or n for n in new["props"]}
    if name not in new["props"]:
        return [f"{pad}{RED}- {title}{RESET}"]
    if name not in old["props"]:
        # Show its key settings and what came with it (a Pad brings its sketch).
        lines = [f"{pad}{GREEN}+ {title}{RESET}"]
        lines += new_settings(name, new, depth + 1, labels)
        lines += item_lines({}, new["shapes"].get(name, {}), depth + 1)
        lines += item_lines({}, new["constraints"].get(name, {}), depth + 1)
        for child in new["tree"].get(name, []):
            lines += render(child, old, new, depth + 1)
        return lines

    before, after = old["props"][name], new["props"][name]
    lines = changed_lines(before, after, depth + 1, labels=labels, inherited=inherited)
    # Pass this object's inherited changes down, so children don't repeat them.
    passed = dict(inherited or {})
    for key in INHERITED_PROPS:
        old_value = ftm(before.get(key, (None, ""))[0])
        new_value = ftm(after.get(key, (None, ""))[0])
        if old_value != new_value:
            passed[key] = (old_value, new_value)

    for kind in ("shapes", "constraints"):
        lines += item_lines(old[kind].get(name, {}), new[kind].get(name, {}), depth + 1)

    for child in children_of(name, old, new):
        block = render(child, old, new, depth + 1, passed)
        # Inside a top-level object (like a Body), leave an empty line
        # between features so each one stands on its own.
        if block and lines and depth == 0:
            lines.append("")
        lines += block

    renamed = label_of(name, old) != label_of(name, new)
    # Only show this object if something in it (or below it) changed.
    return [f"{pad}{title}", *lines] if lines or renamed else []


def show_changes(old: dict, new: dict) -> None:
    """Print what changed as an indented tree, in FreeCAD's build order.

    Top-level objects (like each Body) are separated by a blank line.
    """
    blocks = []
    for name in children_of("", old, new):
        lines = render(name, old, new, 0)
        if lines:
            blocks.append("\n".join(lines))
    if blocks:
        print("\n\n".join(blocks))
