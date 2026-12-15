"""Local GeoJSON area-of-interest inspection for Croft's geospatial workbench.

Coordinates are WGS84 longitude/latitude. The module deliberately implements
bbox *prefiltering*, not a precise spatial-intersection/overlay engine; edges,
holes and the antimeridian require GEOS/Shapely for exact calculations.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any


class AOIError(ValueError):
    """Invalid or unsupported GeoJSON area of interest."""


@dataclass(frozen=True)
class Bounds:
    west: float
    south: float
    east: float
    north: float

    @property
    def center(self) -> tuple[float, float]:
        return ((self.west + self.east) / 2, (self.south + self.north) / 2)

    def intersects(self, other: "Bounds") -> bool:
        return not (
            self.east < other.west or self.west > other.east
            or self.north < other.south or self.south > other.north
        )


@dataclass(frozen=True)
class AOISummary:
    bounds: Bounds
    feature_count: int
    vertex_count: int


def _positions(geometry: dict[str, Any]) -> list[tuple[float, float]]:
    kind = geometry.get("type")
    coords = geometry.get("coordinates")
    if kind not in {"Polygon", "MultiPolygon"} or not isinstance(coords, list):
        raise AOIError("AOI must contain Polygon or MultiPolygon geometry")
    polygons = [coords] if kind == "Polygon" else coords
    points: list[tuple[float, float]] = []
    if not polygons:
        raise AOIError("AOI polygon contains no coordinates")
    for polygon in polygons:
        if not isinstance(polygon, list) or not polygon:
            raise AOIError("Polygon rings are missing")
        for ring in polygon:
            if not isinstance(ring, list) or len(ring) < 4:
                raise AOIError("Polygon rings need at least four positions")
            if ring[0] != ring[-1]:
                raise AOIError("Polygon rings must be closed")
            for position in ring:
                if not isinstance(position, list) or len(position) < 2:
                    raise AOIError("Invalid coordinate position")
                lon, lat = position[:2]
                if isinstance(lon, bool) or isinstance(lat, bool):
                    raise AOIError("Coordinates must be numbers")
                if not isinstance(lon, (float, int)) or not isinstance(lat, (float, int)):
                    raise AOIError("Coordinates must be numbers")
                lon, lat = float(lon), float(lat)
                if not (-180 <= lon <= 180 and -90 <= lat <= 90):
                    raise AOIError("Coordinates are outside WGS84 longitude/latitude range")
                points.append((lon, lat))
    return points


def inspect_geojson(document: dict[str, Any]) -> AOISummary:
    if not isinstance(document, dict):
        raise AOIError("GeoJSON root must be an object")
    typ = document.get("type")
    if typ == "FeatureCollection":
        features = document.get("features")
        if not isinstance(features, list):
            raise AOIError("FeatureCollection requires features")
        geometries = [
            feature.get("geometry")
            for feature in features
            if isinstance(feature, dict) and isinstance(feature.get("geometry"), dict)
            and feature["geometry"].get("type") in {"Polygon", "MultiPolygon"}
        ]
    elif typ == "Feature":
        geometries = [document.get("geometry")]
    else:
        geometries = [document]
    points: list[tuple[float, float]] = []
    for geometry in geometries:
        if not isinstance(geometry, dict):
            raise AOIError("Expected Polygon or MultiPolygon geometry")
        points.extend(_positions(geometry))
    if not points:
        raise AOIError("No polygon geometries in GeoJSON")
    xs, ys = zip(*points)
    return AOISummary(
        bounds=Bounds(min(xs), min(ys), max(xs), max(ys)),
        feature_count=len(geometries),
        vertex_count=len(points),
    )


def inspect_path(path: Path, max_bytes: int = 4_000_000) -> AOISummary:
    if path.stat().st_size > max_bytes:
        raise AOIError("GeoJSON file exceeds the AOI size limit")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise AOIError(f"Unable to read GeoJSON: {exc}") from exc
    return inspect_geojson(payload)


def intersecting_geojson_paths(
    root: Path, area: Bounds, limit: int = 100
) -> list[Path]:
    """Find local polygon GeoJSON candidates by bbox overlap (not exact)."""
    from .navigation import file_candidates

    matches: list[Path] = []
    for path in file_candidates(root, limit=5000):
        if path.suffix.casefold() not in {".geojson", ".json"}:
            continue
        try:
            if inspect_path(path).bounds.intersects(area):
                matches.append(path)
                if len(matches) >= limit:
                    break
        except (AOIError, OSError):
            continue
    return matches
