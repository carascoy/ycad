import sys
import xml.etree.ElementTree as ET
import zipfile


#Checks to see if a attribute has a value or is null, returns a "?" if it is null
def ftm(value: str | None):
    if value is None:
        return "?"
    return f"{float(value):.2f}"


def main() -> None:
    path = sys.argv[1]

    with zipfile.ZipFile(path) as z:
        source = z.read("Document.xml").decode()

    root = ET.fromstring(source)  # used to turn the long text into a tree.

    # Iterates through each object and lists out the radius for every circle in them... an object is like a "sketch"
    for obj in root.iter("Object"):
        name = obj.get("name")
        circles = list(obj.iter("Circle"))
        if not circles:
            continue
        print(f"{name} >")
        for circle in circles:
            radius = circle.get("Radius")
            x = circle.get("CenterX")
            y = circle.get("CenterY")
            print(f"  Circle Radius: {ftm(radius)} mm")
            print(f"  Circle at: ({ftm(x)}, {ftm(y)})")
