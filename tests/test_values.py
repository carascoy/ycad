"""Turning stored values into text: numbers, decimals, units, colours,
scripted objects, links and lists.
"""

import xml.etree.ElementTree as ET

from helpers import FIXTURES, make_sketch

from ycad import values
from ycad.fcstd import read_file, read_properties
from ycad.values import ftm, read_color, read_link, read_python, read_value


def test_ftm_formats_values():
    assert ftm(None) == "?"
    assert ftm("3") == "3"
    assert ftm("10.0000000000000000") == "10", "same as CAD apps: no .00"
    assert ftm("10") == ftm("10.0"), "one number, one way of writing it"
    assert ftm("6.5000") == "6.5"
    assert ftm("11.0876859999999997") == "11.09"
    assert ftm("-0.0000000000000000") == "0", "minus zero is noise"
    assert ftm("true") == "yes"
    assert ftm("Pad") == "Pad"


def test_reads_pad_length_with_its_unit():
    props = read_file(str(FIXTURES / "bracket-v1.FCStd"))

    value, unit = props["props"]["Pad"]["Length"]

    assert ftm(value) == "10"
    assert unit == "mm"


def test_placement_angle_is_shown_in_degrees():
    props = read_properties(make_sketch("0.0", angle="2.0943951023931953"))
    value, unit = props["Sketch001"]["Placement angle"]
    assert ftm(value) == "120"
    assert unit == "°"


def test_more_decimals_show_more_detail(monkeypatch):
    monkeypatch.setattr(values, "DECIMALS", 4)
    assert ftm("11.0876859999999997") == "11.0877"
    assert ftm("10.0000") == "10"


def test_zero_decimals_keeps_whole_numbers():
    values.DECIMALS = 0
    assert ftm("10.0") == "10", "10 must not lose its zero"
    assert ftm("6.5") == "6", "rounds like Python: half to even"


def test_colours_show_as_hex_and_small_changes_count():
    assert read_color("2462569727") == "#92C7D4"
    assert read_color("2462569600") == "#92C7D480", "not opaque: alpha shown"
    assert ftm("2462569727") != ftm("2462569728"), "big numbers keep every digit"


def test_python_objects_show_what_they_are():
    tag = ET.fromstring(
        '<Python value="Ik1hdGVyaWFsIg==" encoded="yes" module="ArchMaterial" '
        'class="_ArchMaterial"/>'
    )
    assert read_python(tag) == "ArchMaterial._ArchMaterial: Material"


def test_cross_file_links_show_their_target():
    tag = ET.fromstring(
        '<XLink file="" stamp="" name="Assembly" count="1"><Sub value="Boom.Edge53"/></XLink>'
    )
    assert read_link(tag) == "Assembly (Boom.Edge53)"


def test_text_lists_and_maps_show_their_items():
    texts = ET.fromstring(
        '<StringList count="2"><String value="Kitchen"/><String value="2.50"/></StringList>'
    )
    assert read_value(texts) == "[Kitchen, 2.5]"
    table = ET.fromstring(
        '<Map count="1"><Item key="Density" value="2700 kg/m^3"/></Map>'
    )
    assert read_value(table) == "[Density: 2700 kg/m^3]"
    empty = ET.fromstring('<StringList count="0"></StringList>')
    assert read_value(empty) == "0"
