"""Place names from an Overpass answer: kinds, ranks, lines for lifts and runs."""

from terrain_pipeline import labels


def test_features_kinds_ranks_and_lines():
    def node(tags: dict[str, str], lat: float = 46.0, lon: float = 7.7) -> dict[str, object]:
        return {"type": "node", "lat": lat, "lon": lon, "tags": tags}

    town = {"place": "village", "name": "Town A"}
    osm = {
        "elements": [
            node({"natural": "peak", "name": "Big", "ele": "4478"}),
            node({"natural": "peak", "name": "Small", "ele": "3100 m"}),
            node(town),
            node(town),
            {"type": "way", "tags": {"aerialway": "gondola", "name": "Lift 1"},
             "geometry": [{"lat": 46.0, "lon": 7.7}, {"lat": 46.01, "lon": 7.71}]},
            {"type": "way", "tags": {"aerialway": "pylon", "name": "Pylon"}, "geometry": []},
            {"type": "relation", "center": {"lat": 46.0, "lon": 7.72},
             "tags": {"site": "piste", "name": "Run 7", "piste:difficulty": "easy"}},
            node({"natural": "peak"}),  # no name
        ]
    }  # fmt: skip
    feats = labels.features(osm)
    by_name = {f["properties"]["name"]: f for f in feats}
    assert set(by_name) == {"Big", "Small", "Town A", "Lift 1", "Run 7"}
    assert sum(f["properties"]["name"] == "Town A" for f in feats) == 1  # deduplicated
    assert by_name["Big"]["properties"] == {"kind": "peak", "name": "Big", "rank": 0, "ele": 4478}
    assert by_name["Small"]["properties"]["ele"] == 3100
    assert by_name["Lift 1"]["geometry"]["type"] == "LineString"
    run = by_name["Run 7"]
    assert run["geometry"]["type"] == "Point"  # piste relation: name at its centre
    assert run["properties"]["kind"] == "run"
    assert run["properties"]["difficulty"] == "easy"


def test_query_covers_the_bbox_in_overpass_order():
    q = labels.query((7.6, 45.9, 7.9, 46.1))
    assert "(45.9,7.6,46.1,7.9)" in q


def test_clip_line_stops_at_the_region_edge():
    bbox = (0.0, 0.0, 1.0, 1.0)
    # in, out across the east edge, back in
    pieces = labels.clip_line([[0.5, 0.5], [1.5, 0.5], [1.5, 0.8], [0.5, 0.8]], bbox)
    assert pieces == [[[0.5, 0.5], [1.0, 0.5]], [[1.0, 0.8], [0.5, 0.8]]]
    assert labels.clip_line([[2.0, 2.0], [3.0, 3.0]], bbox) == []
    assert labels.clip_line([[0.1, 0.1], [0.2, 0.2], [0.3, 0.1]], bbox) == [
        [[0.1, 0.1], [0.2, 0.2], [0.3, 0.1]]
    ]
