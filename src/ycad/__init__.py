import sys
import xml.etree.ElementTree as ET
import zipfile


def main() -> None:
    path = sys.argv[1]

    with zipfile.ZipFile(path) as z:
        source = z.read("Document.xml").decode()

    root = ET.fromstring(source)  # used to turn the long text into a tree.

    # Iterates through the tree and collects the radius to print... parsed into a float becuase all attributes are springs
    # .2f to round to two decimal places
    for circle in root.iter("Circle"):
        radius = circle.get("Radius")
        if radius is None:
            continue
        print(f"Circle Radius: {float(radius):.2f} mm")
