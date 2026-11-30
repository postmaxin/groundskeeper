"""The map colours each area by the heads it is for: geo.map_to_geojson gives an area feature `heads` (its valid head
labels, sorted) and `head` ("mower", "snow", "blower", "cover", "multi" or "none"), which web/app.js colours by
(lawn mower green, snow blower ice blue) and Live dims for other heads. Synthetic maps only."""
import pytest

from app import geo
from tests.test_mapstudio import REF, sample_map


@pytest.mark.parametrize("labels, heads, head", [
    ([3], [3], "mower"), ([1], [1], "snow"), ([2], [2], "blower"), ([4], [4], "cover"),
    ([3, 1], [1, 3], "multi"), ([], [], "none"), (None, [], "none"),
    ([5], [], "none"), ([3, 3], [], "none"), (["3"], [], "none"), ([True], [], "none"), ("3", [], "none"),
])
def test_an_areas_heads_and_its_colour_key(labels, heads, head):
    assert geo.area_head_props(labels) == {"heads": heads, "head": head}


def test_area_features_carry_their_heads_and_other_kinds_do_not():
    m = sample_map()
    m["areas"][0]["labels"] = [1]
    fc = geo.map_to_geojson(m, REF)
    props = {(f["properties"]["kind"], f["properties"]["id"]): f["properties"] for f in fc["features"]}
    assert props[("areas", 1)]["head"] == "snow" and props[("areas", 1)]["heads"] == [1]
    assert props[("areas", 11)]["head"] == "none"                 # no labels on the robot's map
    assert "head" not in props[("nogozones", 45)]
