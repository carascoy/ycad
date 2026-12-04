import io
import math
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile

RED = "\033[31m"
GREEN = "\033[32m"
RESET = "\033[0m"
ARROW = "→"
INDENT = "    "  # one level of the tree: 4 spaces, easy to follow by eye

# Unit for each kind of FreeCAD property. Inside the file, FreeCAD always
# stores lengths in mm and angles in degrees, whatever the app displays.
UNITS_BY_TYPE = {
    "App::PropertyLength": "mm",
    "App::PropertyDistance": "mm",
    "App::PropertyAngle": "°",
}

# Computed 3D results (stored in separate .brp files), not the design recipe.
SKIPPED_TYPES = {"Part::PropertyPartShape"}

# Settings FreeCAD changes on its own (AttacherEngine flipped from
# "Engine 3D" to "Engine Plane" on a re-save), or display-only settings
# (Visibility = the eye icon). Neither changes the design.
SKIPPED_NAMES = {"Visibility", "AttacherEngine"}


# Parts of a placement (position + rotation) worth showing, with their units.
# Q0-Q3 are skipped: they repeat the angle + axis in another form.
PLACEMENT_PARTS = {
    "Px": ("x", "mm"),
    "Py": ("y", "mm"),
    "Pz": ("z", "mm"),
    "A": ("angle", "°"),
    "Ox": ("axis x", ""),
    "Oy": ("axis y", ""),
    "Oz": ("axis z", ""),
}


# Properties that hold "what goes inside me", like FreeCAD's model tree.
CONTAINER_PROPS = {"Group", "OriginFeatures", "Origin"}
# The list-type ones: their item count is noise, the tree shows the items.
LIST_CONTAINERS = {"Group", "OriginFeatures"}


def ftm(value: str | None) -> str:
    """Format a value for display, the way CAD apps show numbers.

    Rounded to 2 decimals without trailing zeros, so "10.0000" and "10"
    both show as 10, and 6.5 stays 6.5 (never "-0"). true/false become
    yes/no, other text is shown as-is, and a missing value is "?".
    """
    if value is None:
        return "?"
    if value in ("true", "false"):  # checkboxes read better as yes / no
        return "yes" if value == "true" else "no"
    try:
        number = round(float(value), 2) + 0.0  # + 0.0 turns -0.0 into 0.0
    except ValueError:
        return value  # not a number (a name...): show it as-is
    if math.isinf(number) or math.isnan(number):
        return str(number)
    if abs(number) >= 1e9:  # absurdly large: short scientific form
        return f"{number:.3g}"
    return f"{number:.2f}".rstrip("0").rstrip(".")


def load_objects(path: str | io.BytesIO) -> list[ET.Element]:
    """Open a .FCStd file (a path or an in-memory file) and return its objects."""
    with zipfile.ZipFile(path) as z:
        source = z.read("Document.xml").decode()
    root = ET.fromstring(source)
    # Document.xml lists every object twice: names only in <Objects>, then
    # the real data in <ObjectData>. Only the data matters.
    data = root.find("ObjectData")
    if data is None:
        return []
    objects = data.findall("Object")
    # Each object's type (Pad, Pocket, Sketch...) is only written in the
    # names-only list, so copy it onto the data objects.
    listing = root.find("Objects")
    names_only = [] if listing is None else listing.findall("Object")
    types = {o.get("name"): o.get("type", "") for o in names_only}
    for obj in objects:
        obj.set("type", types.get(obj.get("name"), "") or obj.get("type", ""))
    return objects


def read_value(tag: ET.Element | None) -> str | None:
    """Return the value stored in a property's tag, as text."""
    if tag is None:
        return None
    if "value" in tag.attrib:  # most properties: <Float value="10.0"/>
        return tag.get("value")
    if "count" in tag.attrib:  # lists: how many constraints, shapes...
        return tag.get("count")
    # Anything else (vectors, placements...): all its numbers, formatted,
    # so a change still shows up instead of being hidden.
    return "(" + ", ".join(ftm(v) for v in tag.attrib.values()) + ")"


def read_placement(name: str, tag: ET.Element) -> dict:
    """Split a placement into separate parts, so only the part that moved shows.

    Returns e.g. {"Placement z": ("10.0", "mm"), "Placement angle": ("90.0", "°")}.
    """
    parts = {}
    for attr, (part, unit) in PLACEMENT_PARTS.items():
        value = tag.get(attr)
        # The placement angle is stored in radians (unlike angle properties),
        # so convert it to degrees to match everything else.
        if attr == "A" and value is not None:
            value = str(math.degrees(float(value)))
        parts[f"{name} {part}"] = (value, unit)
    return parts


def read_properties(objects: list[ET.Element]) -> dict:
    """Read every property of every object.

    Returns e.g. {"Pad": {"Length": ("10.0", "mm"), "Reversed": ("false", "")}}.
    """
    found = {}
    for obj in objects:
        props = {}
        for prop in obj.findall("Properties/Property"):
            name = prop.get("name", "")
            kind = prop.get("type", "")  # "" if missing, so it is always text
            # The sketch's Geometry list is read shape by shape in read_shapes.
            # Container lists (a Body's Group...) are shown as the tree itself.
            listed = name in LIST_CONTAINERS or (
                name == "Geometry" and kind == "Part::PropertyGeometryList"
            )
            if kind in SKIPPED_TYPES or name in SKIPPED_NAMES or listed:
                continue
            tag = prop.find("*")  # "*" = its first child tag
            if tag is not None and tag.tag == "PropertyPlacement":
                props |= read_placement(name, tag)
                continue
            value = read_value(tag)
            props[name] = (value, UNITS_BY_TYPE.get(kind, ""))
        found[obj.get("name")] = props
    return found


# Each kind of sketch geometry: the name shown, and which of its attributes
# to compare (attribute in the file -> (name shown, unit)). "rad" angles are
# stored in radians and turned into degrees.
GEOMETRY_KINDS = {
    "Circle": (
        "Circle",
        {
            "Radius": ("radius", "mm"),
            "CenterX": ("center x", "mm"),
            "CenterY": ("center y", "mm"),
        },
    ),
    "ArcOfCircle": (
        "Arc",
        {
            "Radius": ("radius", "mm"),
            "CenterX": ("center x", "mm"),
            "CenterY": ("center y", "mm"),
            "StartAngle": ("start angle", "rad"),
            "EndAngle": ("end angle", "rad"),
        },
    ),
    "LineSegment": (
        "Line",
        {
            "StartX": ("start x", "mm"),
            "StartY": ("start y", "mm"),
            "EndX": ("end x", "mm"),
            "EndY": ("end y", "mm"),
        },
    ),
    "GeomPoint": ("Point", {"X": ("x", "mm"), "Y": ("y", "mm")}),
}


def read_shape(tag: ET.Element) -> tuple[str, dict]:
    """Return a shape's kind ("Circle", "Line"...) and its values with units."""
    kind, attrs = GEOMETRY_KINDS.get(tag.tag, (tag.tag, {}))
    if not attrs:  # a kind ycad doesn't know yet: compare every attribute
        attrs = {attr: (attr, "") for attr in tag.attrib}
    values = {}
    for attr, (shown, unit) in attrs.items():
        value = tag.get(attr)
        if unit == "rad" and value is not None:
            value, unit = str(math.degrees(float(value))), "°"
        values[shown] = (value, unit)
    return kind, values


def read_shapes(objects: list[ET.Element]) -> dict:
    """Read every shape in every sketch, grouped by the sketch it belongs to.

    Returns e.g. {"Sketch001": {"Circle 1": {"radius": ("11.09", "mm"), ...}}}.
    The number is FreeCAD's permanent geometry id, so a shape keeps its name
    even when other geometry is deleted.
    """
    found = {}
    for obj in objects:
        geoms = obj.find("Properties/Property[@name='Geometry']/GeometryList")
        if geoms is None:  # not a sketch
            continue
        shapes = {}
        for geom in geoms.findall("Geometry"):
            # The shape's own tag is the child that isn't bookkeeping.
            tag = next(
                (c for c in geom if c.tag not in ("GeoExtensions", "Construction")),
                None,
            )
            if tag is None:
                continue
            kind, values = read_shape(tag)
            construction = geom.find("Construction")
            if construction is not None:  # dashed helper geometry or real
                flag = "true" if construction.get("value") == "1" else "false"
                values["construction"] = (flag, "")
            ext = geom.find(".//GeoExtension")
            geo_id = ext.get("id", "?") if ext is not None else "?"
            shapes[f"{kind} {geo_id}"] = values
        found[obj.get("name", "")] = shapes
    return found


def read_tree(objects: list[ET.Element]) -> dict:
    """Work out FreeCAD's model tree: which object sits inside which.

    Returns {parent: [children]} in build order. The key "" holds the
    top-level objects. A Pad or Pocket holds the sketch it is built from
    (its Profile), just like in FreeCAD's tree panel.
    """
    names = [obj.get("name", "") for obj in objects]
    parent = {}
    for obj in objects:
        for prop in obj.findall("Properties/Property"):
            tag = prop.find("*")
            if tag is None:
                continue
            links = [tag.get("value")] + [x.get("value") for x in tag.iter("Link")]
            links = [link for link in links if link]  # drop None and ""
            if prop.get("name") in CONTAINER_PROPS:
                for link in links:
                    parent.setdefault(link, obj.get("name", ""))
            elif prop.get("name") == "Profile" and links:
                # The sketch moves under the feature built from it.
                parent[links[0]] = obj.get("name", "")
    tree = {name: [] for name in [*names, ""]}
    for name in names:  # build order = the order objects appear in the file
        tree[parent.get(name, "") if parent.get(name) in tree else ""].append(name)
    return tree


def read_file(path: str | io.BytesIO) -> dict:
    """Read everything ycad compares from a .FCStd file."""
    return read_model(load_objects(path))


def read_model(objects: list[ET.Element]) -> dict:
    """Combine properties, circles and the tree into one model.

    Returns {"props": {...}, "shapes": {...}, "tree": {...}}.
    """
    return {
        "props": read_properties(objects),
        "shapes": read_shapes(objects),
        "tree": read_tree(objects),
        "types": {o.get("name", ""): type_name(o.get("type", "")) for o in objects},
    }


def type_name(kind: str) -> str:
    """'PartDesign::Pad' -> 'Pad', 'Sketcher::SketchObject' -> 'Sketch'."""
    short = kind.split("::")[-1]
    if short.endswith("Object") and short != "Object":
        short = short[: -len("Object")]
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", short)


# A few property names that read badly even after splitting the words.
FRIENDLY_NAMES = {"Label2": "Description"}


def friendly(key: str) -> str:
    """Name a property the way FreeCAD's property panel shows it.

    'AttachmentOffset z' -> 'Attachment Offset z', 'radius' -> 'Radius'.
    """
    key = FRIENDLY_NAMES.get(key, key)
    words = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", key)  # space before each capital
    return words[:1].upper() + words[1:]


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
    """Describe a whole shape in one line, for shapes added or removed."""

    def v(key: str) -> str:
        return ftm(values.get(key, (None, ""))[0])

    if "radius" in values:
        text = f"radius {v('radius')} mm at ({v('center x')}, {v('center y')})"
        if "start angle" in values:
            text += f", from {v('start angle')}° to {v('end angle')}°"
        return text
    if "start x" in values:
        return f"from ({v('start x')}, {v('start y')}) to ({v('end x')}, {v('end y')})"
    if "x" in values:
        return f"at ({v('x')}, {v('y')})"
    return ", ".join(f"{friendly(k)} {ftm(val)}" for k, (val, _) in values.items())


def changed_lines(
    before: dict, after: dict, depth: int, keep_order: bool = False
) -> list[str]:
    """One line per value that changed, indented to the given depth.

    Properties are sorted by name; shapes keep their natural order
    (start before end) when keep_order is True.
    """
    lines = []
    keys = [*before, *(k for k in after if k not in before)]
    for key in keys if keep_order else sorted(keys):
        if key == "Label":  # renames are shown on the object's own line
            continue
        old_value, unit = before.get(key, (None, ""))
        new_value, new_unit = after.get(key, (None, ""))
        if ftm(old_value) != ftm(new_value):  # compare as displayed: no noise
            line = (
                f"{INDENT * depth}{friendly(key)}: {RED}{ftm(old_value)}{RESET} "
                f"{ARROW} {GREEN}{ftm(new_value)}{RESET} {unit or new_unit}"
            )
            lines.append(line.rstrip())
    return lines


def shape_order(key: str) -> tuple:
    """Sort shapes by id number: "Line 2" before "Circle 10"."""
    number = key.rsplit(" ", 1)[-1]
    return (int(number) if number.isdigit() else 10**9, key)


def children_of(name: str, old: dict, new: dict) -> list[str]:
    """Children in the new tree, plus any that were removed (from the old tree)."""
    kids = list(new["tree"].get(name, []))
    for kid in old["tree"].get(name, []):
        if kid not in new["props"]:  # removed in the new version
            kids.append(kid)
    return kids


def render(name: str, old: dict, new: dict, depth: int) -> list[str]:
    """Lines for one object and everything inside it, or [] if nothing changed.

    Calls itself for each child: the same idea as walking folders in Java.
    """
    pad = INDENT * depth
    title = title_of(name, old, new)
    if name not in new["props"]:
        return [f"{pad}{RED}- {title}{RESET}"]
    if name not in old["props"]:
        # Show what came with it too (a new Pad brings its new sketch).
        lines = [f"{pad}{GREEN}+ {title}{RESET}"]
        for shape, values in new["shapes"].get(name, {}).items():
            text = f"+ {shape}: {summary(values)}"
            lines.append(f"{pad}{INDENT}{GREEN}{text}{RESET}")
        for child in new["tree"].get(name, []):
            lines += render(child, old, new, depth + 1)
        return lines

    lines = changed_lines(old["props"][name], new["props"][name], depth + 1)

    old_shapes = old["shapes"].get(name, {})
    new_shapes = new["shapes"].get(name, {})
    inner = INDENT * (depth + 1)
    for shape in sorted(old_shapes.keys() | new_shapes.keys(), key=shape_order):
        if shape not in new_shapes:
            lines.append(f"{inner}{RED}- {shape}: {summary(old_shapes[shape])}{RESET}")
        elif shape not in old_shapes:
            text = f"+ {shape}: {summary(new_shapes[shape])}"
            lines.append(f"{inner}{GREEN}{text}{RESET}")
        else:
            moved = changed_lines(
                old_shapes[shape], new_shapes[shape], depth + 2, keep_order=True
            )
            if moved:
                lines += [f"{inner}{shape}", *moved]

    for child in children_of(name, old, new):
        block = render(child, old, new, depth + 1)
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


def git_version(path: str, commit: str = "HEAD") -> io.BytesIO:
    """Return a file as it was in a git commit, ready for zipfile."""
    result = subprocess.run(
        ["git", "show", f"{commit}:./{path}"],
        capture_output=True,
        check=True,
    )
    return io.BytesIO(result.stdout)


def main() -> None:
    args = sys.argv[1:]
    if args and args[0] == "diff":
        args = args[1:]

    if len(args) == 1:
        old = read_file(git_version(args[0]))
        new = read_file(args[0])
    else:
        old = read_file(args[0])
        new = read_file(args[1])

    show_changes(old, new)
