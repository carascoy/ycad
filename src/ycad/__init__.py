import base64
import io
import math
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile

from ycad.materials import MATERIAL_NAMES

RED = "\033[31m"
GREEN = "\033[32m"
RESET = "\033[0m"
ARROW = "→"
INDENT = "    "  # one level of the tree: 4 spaces, easy to follow by eye
# How many decimals numbers show (and are compared at). main() sets it from
# --decimals N or `git config ycad.decimals N`; 2 matches FreeCAD's display.
DECIMALS = 2

# Unit for each kind of FreeCAD property. Inside the file, FreeCAD always
# stores lengths in mm and angles in degrees, whatever the app displays.
UNITS_BY_TYPE = {
    "App::PropertyLength": "mm",
    "App::PropertyDistance": "mm",
    "App::PropertyAngle": "°",
    "App::PropertyQuantityConstraint": "mm",  # a Fillet's Radius, for example
}

# Computed 3D results (stored in separate .brp files), and spreadsheet
# column widths / row heights: layout, not the design recipe.
SKIPPED_TYPES = {
    "Part::PropertyPartShape",
    "Spreadsheet::PropertyColumnWidths",
    "Spreadsheet::PropertyRowHeights",
}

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

# Dropdown choices, for dropdowns that don't save their own list in the file.
# Copied from FreeCAD 1.1.4's source (PartDesign/App/*.cpp, Part/App/Attacher.cpp).
# Keyed by (object type, property); type "" means any object.
ATTACH_MODES = [
    "Deactivated", "Translate", "ObjectXY", "ObjectXZ", "ObjectYZ", "FlatFace",
    "TangentPlane", "NormalToEdge", "FrenetNB", "FrenetTN", "FrenetTB",
    "Concentric", "SectionOfRevolution", "ThreePointsPlane", "ThreePointsNormal",
    "Folding", "ObjectX", "ObjectY", "ObjectZ", "AxisOfCurvature", "Directrix1",
    "Directrix2", "Asymptote1", "Asymptote2", "Tangent", "Normal", "Binormal",
    "TangentU", "TangentV", "TwoPointLine", "IntersectionLine", "ProximityLine",
    "ObjectOrigin", "Focus1", "Focus2", "OnEdge", "CenterOfCurvature",
    "CenterOfMass", "IntersectionPoint", "Vertex", "ProximityPoint1",
    "ProximityPoint2", "AxisOfInertia1", "AxisOfInertia2", "AxisOfInertia3",
    "InertialCS", "FaceNormal", "OZX", "OZY", "OXY", "OXZ", "OYZ", "OYX",
    "ParallelPlane", "MidPoint",
]  # fmt: skip
PAD_TYPES = ["Length", "UpToLast", "UpToFirst", "UpToFace", "TwoLengths", "UpToShape"]
POCKET_TYPES = [
    "Length",
    "ThroughAll",
    "UpToFirst",
    "UpToFace",
    "TwoLengths",
    "UpToShape",
]
SIDE_TYPES = ["One side", "Two sides", "Symmetric"]
ENUMS = {
    ("", "MapMode"): ATTACH_MODES,
    ("", "SideType"): SIDE_TYPES,
    ("Pad", "Type"): PAD_TYPES,
    ("Pad", "Type2"): PAD_TYPES,
    ("Pocket", "Type"): POCKET_TYPES,
    ("Pocket", "Type2"): POCKET_TYPES,
    ("Revolution", "Type"): ["Angle", "UpToLast", "UpToFirst", "UpToFace", "TwoAngles"],
    ("Revolution", "FuseOrder"): ["BaseFirst", "FeatureFirst"],
    ("Groove", "Type"): ["Angle", "ThroughAll", "UpToFirst", "UpToFace", "TwoAngles"],
    ("Hole", "DepthType"): ["Dimension", "ThroughAll"],
    ("Hole", "ThreadDepthType"): ["Hole Depth", "Dimension", "Tapped (DIN76)"],
    ("Hole", "DrillPoint"): ["Flat", "Angled"],
    ("Hole", "ThreadDirection"): ["Right", "Left"],
    ("Hole", "ThreadType"): [
        "None",
        "ISOMetricProfile",
        "ISOMetricFineProfile",
        "UNC",
        "UNF",
        "UNEF",
        "NPT",
        "BSP",
        "BSW",
        "BSF",
        "ISOTyre",
    ],
    ("Chamfer", "ChamferType"): [
        "Equal distance",
        "Two distances",
        "Distance and Angle",
    ],
    ("Thickness", "Mode"): ["Skin", "Pipe", "RectoVerso"],
    ("Thickness", "Join"): ["Arc", "Intersection"],
    ("Boolean", "Type"): ["Fuse", "Cut", "Common"],
    ("Pipe", "Type"): ["FullPath", "UpToFace"],
    ("Pipe", "Transition"): ["Transformed", "Right corner", "Round corner"],
    ("Pipe", "Mode"): ["Standard", "Fixed", "Frenet", "Auxiliary", "Binormal"],
    ("Plane", "ResizeMode"): ["Automatic", "Manual"],
    ("Line", "ResizeMode"): ["Automatic", "Manual"],
}


def to_degrees(value: str | None) -> str | None:
    """Radians (how FreeCAD stores some angles) to degrees, as text.

    A value that isn't a number is returned as-is: shown, never a crash.
    """
    try:
        return str(math.degrees(float(value or "")))
    except ValueError:
        return value


def ftm(value: str | None) -> str:
    """Format a value for display, the way CAD apps show numbers.

    Rounded to DECIMALS places (2 unless set) without trailing zeros, so
    "10.0000" and "10" both show as 10, and 6.5 stays 6.5 (never "-0"). true/false become
    yes/no, empty text is "(empty)", other text is shown as-is, and a
    missing value is "?".
    """
    if value is None:
        return "?"
    if value == "":
        return "(empty)"
    if value in ("true", "false"):  # checkboxes read better as yes / no
        return "yes" if value == "true" else "no"
    try:
        number = round(float(value), DECIMALS) + 0.0  # + 0.0 turns -0.0 into 0.0
    except ValueError:
        return value  # not a number (a name...): show it as-is
    if math.isinf(number) or math.isnan(number):
        return str(number)
    if abs(number) >= 1e15:  # beyond what a float holds exactly: e-notation
        return f"{number:.15g}"
    text = f"{number:.{DECIMALS}f}"
    if "." in text:  # 10.50 -> 10.5, 10.00 -> 10 (but never 10 -> 1)
        text = text.rstrip("0").rstrip(".")
    return text


class YcadError(Exception):
    """A problem to tell the user in one plain line (no Python traceback)."""


def load_objects(path: str | io.BytesIO, name: str = "") -> list[ET.Element]:
    """Open a .FCStd file (a path or an in-memory file) and return its objects.

    Raises YcadError with a plain explanation if it isn't a usable FreeCAD file.
    """
    name = name or (path if isinstance(path, str) else "file")
    try:
        with zipfile.ZipFile(path) as z:
            source = z.read("Document.xml")
        root = ET.fromstring(source)
    except FileNotFoundError:
        raise YcadError(f"{name}: no such file") from None
    except IsADirectoryError:
        raise YcadError(f"{name}: is a folder, not a .FCStd file") from None
    except zipfile.BadZipFile:
        raise YcadError(
            f"{name}: not a FreeCAD file (it isn't a zip archive; empty or cut short?)"
        ) from None
    except KeyError:
        raise YcadError(
            f"{name}: not a FreeCAD file (no Document.xml inside)"
        ) from None
    except ET.ParseError as error:
        raise YcadError(f"{name}: Document.xml is damaged ({error})") from None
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


def read_link(tag: ET.Element) -> str | None:
    """Describe what a link property points at, e.g. 'Revolution (Edge1, Edge2)'.

    Links pick other objects, and often parts of them (faces, edges). Uses
    FreeCAD's internal names, which never change, so a rename elsewhere is
    not mistaken for a change here.
    """
    if tag.tag == "LinkSub":
        subs = [s.get("value", "") for s in tag.findall("Sub") if s.get("value")]
        target = tag.get("value", "")
        return f"{target} ({', '.join(subs)})" if subs else target
    if tag.tag == "LinkSubList":
        picks: dict[str, list[str]] = {}  # object -> its picked parts, in order
        for link in tag.findall("Link"):
            picks.setdefault(link.get("obj", ""), [])
            if link.get("sub"):
                picks[link.get("obj", "")].append(link.get("sub", ""))
        return ", ".join(
            f"{obj} ({', '.join(subs)})" if subs else obj for obj, subs in picks.items()
        )
    if tag.tag == "LinkList":
        return ", ".join(link.get("value", "") for link in tag.findall("Link"))
    if tag.tag == "XLink":  # can point into another file (assemblies do)
        subs = [s.get("value", "") for s in tag.findall("Sub") if s.get("value")]
        target = tag.get("name", "")
        if tag.get("file"):
            target = f"{tag.get('file')}#{target}"
        return f"{target} ({', '.join(subs)})" if subs else target
    return None


def read_color(value: str) -> str:
    """FreeCAD packs a colour into one number (0xRRGGBBAA): show it as hex.

    2462569727 -> '#92C7D4'. The last pair is opacity, only shown when the
    colour isn't fully opaque.
    """
    if not value.isdigit():
        return value
    rgba = f"{int(value):08X}"
    return f"#{rgba[:6]}" if rgba.endswith("FF") else f"#{rgba}"


def read_python(tag: ET.Element) -> str:
    """A Python-scripted object (Arch, Draft, Assembly...): what it is + its state.

    Saved as module + class, plus its state, often base64-encoded.
    """
    kind = ".".join(part for part in (tag.get("module"), tag.get("class")) if part)
    state = tag.get("value", "")
    if tag.get("encoded") == "yes":
        try:
            state = base64.b64decode(state).decode()
        except ValueError:  # bad base64 or not text (both are ValueErrors)
            pass  # not decodable: compare the raw text, never hide it
    state = state.strip('"')
    if state in ("", "null"):
        return kind
    return f"{kind}: {state}" if kind else state


def read_enum(prop: ET.Element, kind: str, name: str) -> str | None:
    """A dropdown's chosen option as its name ("ThroughAll"), not its number."""
    tag = prop.find("Integer")
    index = "" if tag is None else tag.get("value", "")
    if not index.isdigit():
        return index or None
    # Some dropdowns save their option list right next to the number.
    custom = [e.get("value", "") for e in prop.iter("Enum")]
    choices = custom or ENUMS.get((kind, name)) or ENUMS.get(("", name)) or []
    if int(index) < len(choices):
        return choices[int(index)].lstrip("?")  # "?TwoLengths": hidden option
    return index  # an option ycad doesn't know: show the number, never hide it


def read_value(tag: ET.Element | None) -> str | None:
    """Return the value stored in a property's tag, as text."""
    if tag is None:
        return None
    link = read_link(tag)
    if link is not None:
        return link
    if tag.tag == "PropertyMaterial":  # a material ID: show its name
        uuid = tag.get("uuid", "")
        return MATERIAL_NAMES.get(uuid, uuid)
    if tag.tag == "PropertyColor":
        return read_color(tag.get("value", ""))
    if tag.tag == "Python":
        return read_python(tag)
    if "value" in tag.attrib:  # most properties: <Float value="10.0"/>
        return tag.get("value")
    items = read_list(tag)
    if items is not None:
        return items
    if "count" in tag.attrib:  # an empty list, or one ycad can't spell out
        return tag.get("count")
    # Anything else (vectors, placements...): all its numbers, formatted,
    # so a change still shows up instead of being hidden.
    return "(" + ", ".join(ftm(v) for v in tag.attrib.values()) + ")"


def read_list(tag: ET.Element) -> str | None:
    """Spell out a list property, so changing one item shows (not just a count).

    Text and number lists: [Kitchen, Bathroom]. Maps: [Density: 2700 kg/m^3].
    Lists of points: [(0, 0, 0), (10, 0, 0)].
    """
    parts = []
    for item in tag:
        if "key" in item.attrib:  # a map: key -> value
            parts.append(f"{item.get('key')}: {item.get('value', '')}")
        elif "value" in item.attrib:
            parts.append(ftm(item.get("value")))
        elif item.attrib:  # a point or other small group of numbers
            parts.append("(" + ", ".join(ftm(v) for v in item.attrib.values()) + ")")
    return f"[{', '.join(parts)}]" if parts else None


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
            value = to_degrees(value)
        parts[f"{name} {part}"] = (value, unit)
    return parts


def read_formulas(tag: ET.Element) -> dict:
    """Formulas (expressions) that drive properties, e.g. Length = Params.plate_t."""
    return {
        f"{e.get('path', '?')} (formula)": (e.get("expression"), "")
        for e in tag.findall("Expression")
    }


def read_cells(tag: ET.Element) -> dict:
    """Spreadsheet cells, keyed by address and alias: "B1 (plate_t)": "12 mm"."""
    cells = {}
    for cell in tag.findall("Cell"):
        key = f"Cell {cell.get('address')}"
        if cell.get("alias"):
            key += f" ({cell.get('alias')})"
        content = cell.get("content", "")
        # Drop FreeCAD's mark for plain text ('plate_t), and the "=" in front
        # of a plain number ("=12 mm" is just 12 mm).
        if content.startswith("'") or re.fullmatch(r"=-?[\d.]+ *[a-zA-Z°]*", content):
            content = content[1:]
        cells[key] = (content, "")
    return cells


# Properties listed item by item instead (see read_shapes / read_constraints),
# so their raw counts would only repeat what's shown.
LISTED_ELSEWHERE = {
    ("Geometry", "Part::PropertyGeometryList"),
    ("Constraints", "Sketcher::PropertyConstraintList"),
}


def read_properties(objects: list[ET.Element]) -> dict:
    """Read every property of every object.

    Returns e.g. {"Pad": {"Length": ("10.0", "mm"), "Reversed": ("false", "")}}.
    """
    found = {}
    for obj in objects:
        props = {}
        kind = type_name(obj.get("type", ""))
        for prop in obj.findall("Properties/Property"):
            name = prop.get("name", "")
            ptype = prop.get("type", "")  # "" if missing, so it is always text
            skip = name in SKIPPED_NAMES or name in LIST_CONTAINERS
            if ptype in SKIPPED_TYPES or (name, ptype) in LISTED_ELSEWHERE or skip:
                continue
            tag = prop.find("*")  # "*" = its first child tag
            if tag is not None and tag.tag == "PropertyPlacement":
                props |= read_placement(name, tag)
            elif tag is not None and tag.tag == "ExpressionEngine":
                props |= read_formulas(tag)
            elif tag is not None and tag.tag == "Cells":
                props |= read_cells(tag)
            elif tag is not None and ptype == "App::PropertyEnumeration":
                props[name] = (read_enum(prop, kind, name), "")
            else:
                props[name] = (read_value(tag), UNITS_BY_TYPE.get(ptype, ""))
        found[obj.get("name")] = props
    return found


# Each kind of sketch geometry: the name shown, and which of its attributes
# to compare (attribute in the file -> (name shown, unit)). "rad" angles are
# stored in radians and turned into degrees.
CENTER = {"CenterX": ("center x", "mm"), "CenterY": ("center y", "mm")}
ARC_ENDS = {"StartAngle": ("start angle", "rad"), "EndAngle": ("end angle", "rad")}
ELLIPSE = {
    **CENTER,
    "MajorRadius": ("major radius", "mm"),
    "MinorRadius": ("minor radius", "mm"),
    "AngleXU": ("rotation", "rad"),
}
GEOMETRY_KINDS = {
    "Circle": ("Circle", {"Radius": ("radius", "mm"), **CENTER}),
    "ArcOfCircle": ("Arc", {"Radius": ("radius", "mm"), **CENTER, **ARC_ENDS}),
    "Ellipse": ("Ellipse", ELLIPSE),
    "ArcOfEllipse": ("Elliptical arc", {**ELLIPSE, **ARC_ENDS}),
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
    "BSplineCurve": (
        "B-spline",
        {"Degree": ("degree", ""), "IsPeriodic": ("closed", "")},
    ),
}


def read_shape(tag: ET.Element) -> tuple[str, dict]:
    """Return a shape's kind ("Circle", "Line"...) and its values with units."""
    kind, attrs = GEOMETRY_KINDS.get(tag.tag, (friendly(tag.tag), {}))
    if tag.tag not in GEOMETRY_KINDS:  # a kind ycad doesn't know yet: compare all
        attrs = {attr: (attr, "") for attr in tag.attrib}
    values = {}
    for attr, (shown, unit) in attrs.items():
        value = tag.get(attr)
        if unit == "rad" and value is not None:
            value, unit = to_degrees(value), "°"
        if attr == "IsPeriodic" and value is not None:
            value = "true" if value == "1" else "false"
        values[shown] = (value, unit)
    # A B-spline is shaped by its control points ("poles"): compare each one.
    for i, pole in enumerate(tag.findall("Pole"), start=1):
        values[f"point {i} x"] = (pole.get("X"), "mm")
        values[f"point {i} y"] = (pole.get("Y"), "mm")
    return kind, values


def sketch_geometry(obj: ET.Element) -> list[ET.Element]:
    """A sketch's geometry, in the order FreeCAD numbers it (0, 1, 2...)."""
    geoms = obj.find("Properties/Property[@name='Geometry']/GeometryList")
    return [] if geoms is None else geoms.findall("Geometry")


def shape_parts(geom: ET.Element) -> tuple[ET.Element | None, str]:
    """A geometry's own tag (<Circle>, <LineSegment>...) and its permanent id."""
    tag = next(
        (c for c in geom if c.tag not in ("GeoExtensions", "Construction")), None
    )
    ext = geom.find(".//GeoExtension")
    return tag, (ext.get("id", "?") if ext is not None else "?")


def read_shapes(objects: list[ET.Element]) -> dict:
    """Read every shape in every sketch, grouped by the sketch it belongs to.

    Returns e.g. {"Sketch001": {"Circle 1": {"radius": ("11.09", "mm"), ...}}}.
    The number is FreeCAD's permanent geometry id, so a shape keeps its name
    even when other geometry is deleted.
    """
    found = {}
    for obj in objects:
        if obj.find("Properties/Property[@name='Geometry']/GeometryList") is None:
            continue  # not a sketch
        shapes = {}
        for geom in sketch_geometry(obj):
            tag, geo_id = shape_parts(geom)
            if tag is None:
                continue
            kind, values = read_shape(tag)
            construction = geom.find("Construction")
            if construction is not None:  # dashed helper geometry or real
                flag = "true" if construction.get("value") == "1" else "false"
                values["construction"] = (flag, "")
            shapes[f"{kind} {geo_id}"] = values
        found[obj.get("name", "")] = shapes
    return found


# Sketcher constraint types, numbered as in FreeCAD 1.1.4 (Sketcher/App/Constraint.h).
CONSTRAINT_TYPES = [
    "None", "Coincident", "Horizontal", "Vertical", "Parallel", "Tangent",
    "Distance", "Horizontal distance", "Vertical distance", "Angle",
    "Perpendicular", "Radius", "Equal", "Point on object", "Symmetric",
    "Internal alignment", "Snell's law", "Block", "Diameter", "Weight",
]  # fmt: skip
# Constraints that hold a number (a dimension), and that number's unit.
DIMENSION_UNITS = {
    "Distance": "mm",
    "Horizontal distance": "mm",
    "Vertical distance": "mm",
    "Radius": "mm",
    "Diameter": "mm",
    "Angle": "rad",
    "Snell's law": "",
    "Weight": "",
}
POINT_NAMES = {"1": "start", "2": "end", "3": "center"}


def shape_name(index: str, pos: str, names: list[str]) -> str | None:
    """Name the shape a constraint points at: 'Line 2 end', 'X axis'..."""
    try:
        i = int(index)
    except ValueError:
        return f"Shape {index!r}"  # unreadable reference: show it, don't crash
    if i == -2000:  # FreeCAD's "nothing here"
        return None
    if i == -1 and pos == "1":  # the start of the X axis is the sketch's origin
        return "Origin"
    if i == -1:
        base = "X axis"
    elif i == -2:
        base = "Y axis"
    elif i < -2:
        base = f"External {-i - 2}"  # edges borrowed from other features
    else:
        base = names[i] if i < len(names) else f"Shape #{i}"
    point = POINT_NAMES.get(pos)
    return f"{base} {point}" if point else base


def read_constraints(objects: list[ET.Element]) -> dict:
    """Read every sketch constraint, grouped by sketch.

    Constraints have no permanent id, so each is named by what it is and
    what it holds together: "Radius (Circle 1)", "Coincident (Line 1 end,
    Line 2 start)". Adding or deleting one doesn't rename the others.
    """
    found = {}
    for obj in objects:
        constraints = obj.find(
            "Properties/Property[@name='Constraints']/ConstraintList"
        )
        if constraints is None:
            continue
        names = []  # geometry index -> "Circle 1", as constraints count them
        for geom in sketch_geometry(obj):
            tag, geo_id = shape_parts(geom)
            kind = read_shape(tag)[0] if tag is not None else "Shape"
            names.append(f"{kind} {geo_id}")
        items: dict[str, dict] = {}
        for c in constraints.findall("Constrain"):
            text = c.get("Type", "0")
            number = int(text) if text.isdigit() else len(CONSTRAINT_TYPES)
            if number < len(CONSTRAINT_TYPES):
                kind = CONSTRAINT_TYPES[number]
            else:  # a type this FreeCAD version doesn't have: say so
                kind = f"Constraint type {text}"
            if kind == "Internal alignment":
                continue  # FreeCAD manages these itself (an ellipse's axes)
            refs = [
                shape_name(c.get(which, "-2000"), c.get(which + "Pos", "0"), names)
                for which in ("First", "Second", "Third")
            ]
            shown = [r for r in refs if r]
            key = f"{kind} ({', '.join(shown)})" if shown else kind
            if c.get("Name"):
                key = f'"{c.get("Name")}" {key}'
            base, n = key, 2
            while key in items:  # the same constraint twice: number the copies
                key, n = f"{base} #{n}", n + 1
            values = {}
            if kind in DIMENSION_UNITS:
                value, unit = c.get("Value"), DIMENSION_UNITS[kind]
                if unit == "rad" and value is not None:
                    value, unit = to_degrees(value), "°"
                values["value"] = (value, unit)
            values["driving"] = ("true" if c.get("IsDriving") != "0" else "false", "")
            values["active"] = ("true" if c.get("IsActive") != "0" else "false", "")
            items[key] = values
        found[obj.get("name", "")] = items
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


def read_file(path: str | io.BytesIO, name: str = "") -> dict:
    """Read everything ycad compares from a .FCStd file."""
    return read_model(load_objects(path, name))


def read_model(objects: list[ET.Element]) -> dict:
    """Combine properties, shapes, constraints and the tree into one model."""
    return {
        "props": read_properties(objects),
        "shapes": read_shapes(objects),
        "constraints": read_constraints(objects),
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


def git_version(path: str, commit: str = "HEAD") -> io.BytesIO | None:
    """Return a file as it was in a git commit, ready for zipfile.

    None means the file isn't in that commit yet (a new file).
    """
    try:
        result = subprocess.run(
            ["git", "show", f"{commit}:./{path}"],
            capture_output=True,
            check=True,
        )
    except FileNotFoundError:
        raise YcadError("git isn't installed (or not on PATH)") from None
    except subprocess.CalledProcessError as error:
        message = error.stderr.decode(errors="replace").lower()
        if "not a git repository" in message:
            raise YcadError(
                "not inside a git repository. "
                "To compare two files directly: git ycad old.FCStd new.FCStd"
            ) from None
        new_file = ("does not exist", "exists on disk, but not in")
        no_commits_yet = f"invalid object name '{commit.lower()}'"  # a fresh repo
        if any(text in message for text in new_file) or no_commits_yet in message:
            return None
        raise YcadError(f"git couldn't read {path}: {message.strip()}") from None
    return io.BytesIO(result.stdout)


MAX_DECIMALS = 10


def decimals_setting(args: list[str]) -> int:
    """How many decimals to show: --decimals N, else git config, else 2.

    `git config ycad.decimals 3` sets it for one repo, and with --global
    for every repo; git itself picks the repo setting over the global one.
    The flag is removed from args, so only the file names are left.
    """
    if "--decimals" in args:
        i = args.index("--decimals")
        text = args[i + 1] if i + 1 < len(args) else ""
        del args[i : i + 2]
        where = "--decimals"
    else:
        try:
            result = subprocess.run(
                ["git", "config", "--get", "ycad.decimals"],
                capture_output=True,
                text=True,
                check=False,  # "not set" is a normal answer, not an error
            )
        except FileNotFoundError:  # git isn't installed: use the default
            return 2
        text = result.stdout.strip()
        if not text:
            return 2
        where = "git config ycad.decimals"
    if not text.isdigit() or int(text) > MAX_DECIMALS:
        sys.exit(
            f"ycad: {where} needs a whole number from 0 to {MAX_DECIMALS}, got {text!r}"
        )
    return int(text)


USAGE = """usage:
  git ycad diff file.FCStd          what changed since the last commit
  git ycad old.FCStd new.FCStd      compare two files
options:
  --decimals N                      decimals to show (or: git config ycad.decimals N)"""


def compare(args: list[str]) -> None:
    """Read the two versions the arguments name, and print what changed."""
    if len(args) == 1:
        committed = git_version(args[0])
        if committed is None:  # like git: a brand-new file is all additions
            print(
                f"ycad: {args[0]} isn't in the last commit yet: all of it is new",
                file=sys.stderr,
            )
            old = read_model([])
        else:
            old = read_file(committed, f"{args[0]} (last commit)")
        if committed is not None and not os.path.exists(args[0]):
            print(f"ycad: {args[0]} was deleted: all of it is removed", file=sys.stderr)
            new = read_model([])
        else:
            new = read_file(args[0])
    elif len(args) == 2:
        old = read_file(args[0])
        new = read_file(args[1])
    else:
        raise YcadError(f"expected one or two files, got {len(args)}\n{USAGE}")
    show_changes(old, new)


def main() -> None:
    global DECIMALS  # change the module-level setting, not a local copy
    args = sys.argv[1:]
    if args and args[0] == "diff":
        args = args[1:]
    if not args or args[0] in ("-h", "--help"):
        print(USAGE)
        return
    DECIMALS = decimals_setting(args)
    try:
        compare(args)
    except YcadError as error:
        sys.exit(f"ycad: {error}")
    except Exception as error:  # a bug in ycad: say so plainly, not a traceback
        if os.environ.get("YCAD_DEBUG"):
            raise
        sys.exit(
            f"ycad: unexpected problem ({type(error).__name__}: {error}).\n"
            "Please report it with the file; run with YCAD_DEBUG=1 for details."
        )
