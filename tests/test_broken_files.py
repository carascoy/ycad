"""Broken or strange input: always a plain message, never a traceback."""

import sys

import pytest
from helpers import FIXTURES, write_zip

from ycad.cli import main
from ycad.fcstd import read_file, read_model
from ycad.output import show_changes


@pytest.mark.parametrize(
    ("make", "message"),
    [
        (lambda p: p.write_bytes(b""), "isn't a zip archive"),
        (lambda p: p.write_text("hello"), "isn't a zip archive"),
        (
            lambda p: p.write_bytes(
                (FIXTURES / "bracket-v1.FCStd").read_bytes()[:5000]
            ),
            "isn't a zip archive",
        ),
        (lambda p: write_zip(p, {"GuiDocument.xml": "<x/>"}), "no Document.xml inside"),
        (
            lambda p: write_zip(p, {"Document.xml": "<Document><Obj"}),
            "Document.xml is damaged",
        ),
        (
            lambda p: write_zip(p, {"Document.xml": bytes(range(256))}),
            "Document.xml is damaged",
        ),
    ],
)
def test_broken_files_get_a_plain_message(tmp_path, monkeypatch, make, message):
    bad = tmp_path / "bad.FCStd"
    make(bad)
    good = str(FIXTURES / "bracket-v1.FCStd")
    monkeypatch.setattr(sys, "argv", ["git-ycad", good, str(bad)])
    with pytest.raises(SystemExit, match=message):
        main()


def test_missing_file_and_folder(monkeypatch, tmp_path):
    good = str(FIXTURES / "bracket-v1.FCStd")
    monkeypatch.setattr(sys, "argv", ["git-ycad", good, "nope.FCStd"])
    with pytest.raises(SystemExit, match="no such file"):
        main()
    monkeypatch.setattr(sys, "argv", ["git-ycad", good, str(tmp_path)])
    with pytest.raises(SystemExit, match="is a folder"):
        main()


def test_strange_values_are_shown_not_crashed_on(tmp_path, capsys):
    doc = """<Document><Objects><Object type="PartDesign::Pad" name="Pad"/></Objects>
    <ObjectData><Object name="Pad"><Properties>
    <Property name="Type" type="App::PropertyEnumeration"><Integer value="99"/></Property>
    <Property name="Placement" type="App::PropertyPlacement">
        <PropertyPlacement Px="abc" A="zz"/></Property>
    <Property name="Geometry" type="Part::PropertyGeometryList"><GeometryList>
        <Geometry><Circle Radius="x"/></Geometry><Geometry/></GeometryList></Property>
    <Property name="Constraints" type="Sketcher::PropertyConstraintList"><ConstraintList>
        <Constrain Type="11" Value="q" First="7" Second="x"/><Constrain Type="999"/>
    </ConstraintList></Property>
    <Property name="NoValue" type="App::PropertyFloat"/>
    </Properties></Object></ObjectData></Document>"""
    show_changes(
        read_model([]),
        read_file(write_zip(tmp_path / "odd.FCStd", {"Document.xml": doc})),
    )
    printed = capsys.readouterr().out
    assert "Type: 99" in printed, "an unknown dropdown option shows its number"
    assert "+ Circle ?: radius x mm" in printed
    assert "+ Constraint type 999" in printed
