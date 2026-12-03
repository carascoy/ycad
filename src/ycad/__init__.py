import sys
import xml.etree.ElementTree as ET
import zipfile


def ftm(value: str | None) -> str:
    """Format a number as text with 2 decimals, or "?" if it's missing."""
    if value is None:
        return "?"
    return f"{float(value):.2f}"


def read_circles(path: str) -> dict:
    """Read every sketch circle from a .FCStd file.

    Returns a dict keyed by label (e.g. "Sketch001 > 1-Circle") using
    FreeCAD's permanent geometry id. Each value holds "radius", "x" and
    "y" as text, or None if missing.
    """
    with zipfile.ZipFile(path) as z:
        source = z.read("Document.xml").decode()
    root = ET.fromstring(source)  # used to turn the long text into a tree.

    found = {}
    for obj in root.iter("Object"):
        name = obj.get("name")
        # Goes through all the geometry: circles, lines, arcs, etc.
        for geom in obj.iter("Geometry"):
            circle = geom.find("Circle")
            if circle is None:  # a line has no radius, so skip it
                continue
            ext = geom.find(".//GeoExtension")
            # The circle's permanent id. If for some reason there is none, use "?"
            if ext is not None:
                geo_id = ext.get("id")
            else:
                geo_id = "?"
            label = f"{name} > {geo_id}-Circle"  # the object name and the id
            # Add its attributes to the dict under its label
            found[label] = {
                "radius": circle.get("Radius"),
                "x": circle.get("CenterX"),
                "y": circle.get("CenterY"),
            }
    return found


def main() -> None:
    path = sys.argv[1]

    circles = read_circles(path)
    print(circles)
