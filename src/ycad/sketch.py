"""What is inside a sketch: its shapes (lines, arcs, circles...) and its
constraints (dimensions and geometric rules).
"""

import xml.etree.ElementTree as ET

from ycad.freecad_lists import CONSTRAINT_TYPES
from ycad.values import friendly, to_degrees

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
