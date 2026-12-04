"""Shared helpers for the tests: the fixtures folder, a throwaway git repo,
and small fake FreeCAD documents built from XML snippets.
"""

import io
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from ycad.fcstd import read_file
from ycad.output import show_changes

FIXTURES = Path(__file__).parent / "fixtures"


def make_repo(folder: Path) -> None:
    """Make a throwaway git repo: bracket v1 committed, v2 on disk (uncommitted)."""

    def git(*args: str) -> None:
        subprocess.run(["git", *args], cwd=folder, check=True, capture_output=True)

    git("init")
    shutil.copy(FIXTURES / "bracket-v1.FCStd", folder / "bracket.FCStd")
    git("add", "bracket.FCStd")
    git(
        "-c",
        "user.name=test",
        "-c",
        "user.email=test@example.com",
        "commit",
        "-m",
        "v1",
    )
    shutil.copy(FIXTURES / "bracket-v2.FCStd", folder / "bracket.FCStd")


def make_sketch(z: str, angle: str = "0.0") -> list[ET.Element]:
    """Build a tiny fake object with just a Placement, for placement tests."""
    xml = (
        '<Object name="Sketch001"><Properties>'
        '<Property name="Placement" type="App::PropertyPlacement">'
        f'<PropertyPlacement Px="0.0" Py="0.0" Pz="{z}" Q0="0.0" Q1="0.0"'
        f' Q2="0.0" Q3="1.0" A="{angle}" Ox="0.0" Oy="0.0" Oz="1.0"/>'
        "</Property></Properties></Object>"
    )
    return [ET.fromstring(xml)]


def make_doc(*objects: str) -> list[ET.Element]:
    """Build fake objects from short XML snippets, for tree tests."""
    return [ET.fromstring(xml) for xml in objects]


def obj(name: str, label: str, extra: str = "") -> str:
    return (
        f'<Object name="{name}"><Properties>'
        f'<Property name="Label" type="App::PropertyString"><String value="{label}"/>'
        f"</Property>{extra}</Properties></Object>"
    )


def make_sketch_with(*shapes: str) -> list[ET.Element]:
    """A fake sketch holding the given shape tags (with ids 1, 2, ...)."""
    geoms = "".join(
        f'<Geometry><GeoExtensions count="1"><GeoExtension id="{i}"/>'
        f'</GeoExtensions>{shape}<Construction value="0"/></Geometry>'
        for i, shape in enumerate(shapes, start=1)
    )
    return make_doc(
        obj(
            "Sketch",
            "Sketch",
            '<Property name="Geometry" type="Part::PropertyGeometryList">'
            f"<GeometryList>{geoms}</GeometryList></Property>",
        )
    )


LINE = '<LineSegment StartX="0" StartY="0" EndX="{x}" EndY="0"/>'


ARC = '<ArcOfCircle CenterX="0" CenterY="0" Radius="5" StartAngle="0" EndAngle="{a}"/>'


NICHE = FIXTURES / "bracket-v3-niche.FCStd"


def niche_with(edit) -> dict:
    """Read the niche file after changing its Document.xml in memory."""
    with zipfile.ZipFile(NICHE) as z:
        root = ET.fromstring(z.read("Document.xml"))
    edit(root.find("ObjectData"))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("Document.xml", ET.tostring(root))
    out.seek(0)
    return read_file(out)


def tag_of(data: ET.Element, obj: str, prop: str) -> ET.Element:
    found = data.find(f"Object[@name='{obj}']/Properties/Property[@name='{prop}']/*")
    assert found is not None, f"{obj}.{prop} not in the fixture"
    return found


def diff_niche(capsys, edit) -> str:
    show_changes(read_file(str(NICHE)), niche_with(edit))
    return capsys.readouterr().out


def write_zip(path: Path, files: dict[str, str | bytes]) -> str:
    with zipfile.ZipFile(path, "w") as z:
        for name, content in files.items():
            z.writestr(name, content)
    return str(path)
