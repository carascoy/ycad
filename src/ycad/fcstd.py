"""Opening a .FCStd file: zip -> Document.xml -> objects, their properties,
and FreeCAD's model tree (which object sits inside which).
"""

import io
import re
import xml.etree.ElementTree as ET
import zipfile

from ycad.sketch import read_constraints, read_shapes
from ycad.values import (
    UNITS_BY_TYPE,
    read_cells,
    read_enum,
    read_formulas,
    read_placement,
    read_value,
)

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


# Properties that hold "what goes inside me", like FreeCAD's model tree.
CONTAINER_PROPS = {"Group", "OriginFeatures", "Origin"}


# The list-type ones: their item count is noise, the tree shows the items.
LIST_CONTAINERS = {"Group", "OriginFeatures"}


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
