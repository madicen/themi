"""SN2: the land dots on Santa's globe, from Natural Earth's 110m land (public domain).

    python tools/make_land_dots.py land-110m.json

The file is world-atlas's `land-110m.json` (TopoJSON made from Natural Earth's shapefile),
already downloaded: this fetches nothing. It writes `static/santa-land.json`: a row for each
2.25 degrees of latitude, `[latitude, dots around, sea, land, sea, ...]`, run-length coded from
longitude -180, with the dots about as far apart in every row.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

OUT = Path(__file__).parents[1] / "src/themi_home/web/static/santa-land.json"
APART = 2.25  # degrees
SOUTH, NORTH = -56.25, 83.0  # Antarctica is left out: he doesn't stop there

Ring = list[tuple[float, float]]


def rings(topology: dict[str, Any]) -> list[Ring]:
    sx, sy = topology["transform"]["scale"]
    tx, ty = topology["transform"]["translate"]
    arcs: list[Ring] = []
    for arc in topology["arcs"]:
        x = y = 0
        points = []
        for dx, dy in arc:
            x, y = x + dx, y + dy
            points.append((x * sx + tx, y * sy + ty))
        arcs.append(points)

    def ring(indexes: list[int]) -> Ring:
        out: Ring = []
        for i in indexes:
            points = arcs[i] if i >= 0 else arcs[~i][::-1]
            out += points if not out else points[1:]
        return out

    land = topology["objects"]["land"]
    found = []
    for shape in land.get("geometries", [land]):
        many = shape["arcs"] if shape["type"] == "MultiPolygon" else [shape["arcs"]]
        found += [ring(r) for polygon in many for r in polygon]
    return found


def inside(shapes: list[Ring], x: float, y: float) -> bool:
    odd = False
    for ring in shapes:
        for (a, b), (c, d) in zip(ring, ring[1:] + ring[:1], strict=True):
            if (b > y) != (d > y) and x < (c - a) * (y - b) / (d - b) + a:
                odd = not odd
    return odd


def rows(shapes: list[Ring]) -> list[list[float]]:
    out: list[list[float]] = []
    lat = SOUTH
    while lat <= NORTH:
        around = max(1, round(360 * math.cos(math.radians(lat)) / APART))
        runs, land, count = [], False, 0
        for i in range(around):
            if inside(shapes, -180 + 360 * (i + 0.5) / around, lat) == land:
                count += 1
            else:
                runs.append(count)
                land, count = not land, 1
        out.append([lat, around, *runs, count])
        lat += APART
    return out


if __name__ == "__main__":
    made = rows(rings(json.loads(Path(sys.argv[1]).read_text())))
    OUT.write_text(json.dumps(made, separators=(",", ":")) + "\n")
    print(f"{OUT}: {OUT.stat().st_size} bytes")
