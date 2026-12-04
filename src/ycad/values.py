"""Turning one stored property value into readable text: numbers, colours,
links, lists, dropdowns, placements, formulas and spreadsheet cells.
"""

import base64
import math
import re
import xml.etree.ElementTree as ET

from ycad.freecad_lists import ENUMS
from ycad.materials import MATERIAL_NAMES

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


# A few property names that read badly even after splitting the words.
FRIENDLY_NAMES = {"Label2": "Description"}


def friendly(key: str) -> str:
    """Name a property the way FreeCAD's property panel shows it.

    'AttachmentOffset z' -> 'Attachment Offset z', 'radius' -> 'Radius'.
    """
    key = FRIENDLY_NAMES.get(key, key)
    words = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", key)  # space before each capital
    return words[:1].upper() + words[1:]
