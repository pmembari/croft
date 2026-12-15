from pathlib import Path
import json

import pytest

from croft_python.aoi import AOIError, Bounds, inspect_geojson, inspect_path, intersecting_geojson_paths


def polygon(west: float, south: float, east: float, north: float):
    return {"type": "Polygon", "coordinates": [[
        [west, south], [east, south], [east, north], [west, north], [west, south]
    ]]}


def test_geojson_aoi_union_bbox_and_center():
    payload = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {}, "geometry": polygon(10, 20, 11, 21)},
        {"type": "Feature", "properties": {}, "geometry": polygon(12, 22, 13, 23)},
    ]}
    summary = inspect_geojson(payload)
    assert summary.bounds == Bounds(10, 20, 13, 23)
    assert summary.bounds.center == (11.5, 21.5)
    assert summary.feature_count == 2
    assert summary.vertex_count == 10


def test_invalid_polygon_rejected():
    with pytest.raises(AOIError, match="closed"):
        inspect_geojson({"type": "Polygon", "coordinates": [[
            [0, 0], [1, 0], [1, 1], [0, 1]
        ]]})


def test_local_bbox_candidate_search(tmp_path: Path):
    a = tmp_path / "a.geojson"
    b = tmp_path / "b.geojson"
    a.write_text(json.dumps(polygon(0, 0, 2, 2)))
    b.write_text(json.dumps(polygon(30, 30, 31, 31)))
    assert inspect_path(a).bounds.west == 0
    assert intersecting_geojson_paths(tmp_path, Bounds(1, 1, 3, 3)) == [a]
