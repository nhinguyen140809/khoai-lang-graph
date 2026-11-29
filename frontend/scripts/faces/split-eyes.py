#!/usr/bin/env python3
"""
The helpers of the eyes of the faces: what the art reads as, and the geometry the render and
the import scripts share. This was once the automatic splitter of an eye into its pupil and its
iris; the eyes are taken apart by hand now (see render-eye-svgs.py), and only the reading of
the art and the measuring of its shapes still serve.

- polygon, shape_of, polygons, path_data: reading the art and writing geometry
- widest_circle, fitted_ellipse, thick_middle: measuring an eye shape
- PARAMS: how much of an eye the thick middle is taken as

Run from the frontend folder: import it, or run it to see the parts it holds.
"""
import json
import math
import sys
from pathlib import Path

import numpy as np
from shapely import affinity
from shapely.geometry import Point, Polygon
from svgelements import Move, Path as SvgPath

STYLE = Path('node_modules/@dicebear/styles/dist/lorelei.min.json')

# f: how much of the widest circle of the shape the thick middle is taken as
#    (more: a rounder, smaller pupil)
# s: the size of the pupil's ellipse, as a multiple of the fitted one (1: as fitted)
# dx, dy: where the ellipse is moved, in the units of the art
PARAMS = {
    'default': {'f': 0.6, 's': 1.0, 'dx': 0, 'dy': 0},
}


def polygon(contour):
    """One contour of a path as a filled shape: every segment walked in small steps."""
    points = []
    for segment in SvgPath(contour).segments():
        if isinstance(segment, Move):
            continue
        steps = 1 if segment.__class__.__name__ in ('Line', 'Close') else 24
        for i in range(steps + 1):
            p = segment.point(i / steps)
            points.append((p.x, p.y))
    return Polygon(points).buffer(0)


def shape_of(path_data):
    """A path as a shape, by the rule of even and odd: a contour inside another is a hole."""
    shape = None
    for contour in SvgPath(path_data).as_subpaths():
        piece = polygon(contour)
        shape = piece if shape is None else shape.symmetric_difference(piece)
    return shape


def polygons(geometry):
    """The filled shapes a geometry holds (one polygon, or the polygons of a collection)."""
    if geometry.is_empty:
        return []
    if geometry.geom_type == 'Polygon':
        return [geometry]
    return [g for g in geometry.geoms if g.geom_type == 'Polygon']


def widest_circle(shape):
    """The radius of the largest circle the shape holds whole inside itself."""
    low, high = 0, 60
    for _ in range(14):
        middle = (low + high) / 2
        if shape.buffer(-middle).is_empty:
            high = middle
        else:
            low = middle
    return low


def fitted_ellipse(blob, scale):
    """The ellipse with the center, the axes and the spread of a blob, grown by a scale."""
    xs = np.linspace(blob.bounds[0], blob.bounds[2], 80)
    ys = np.linspace(blob.bounds[1], blob.bounds[3], 80)
    inside = np.array([[x, y] for x in xs for y in ys if blob.contains(Point(x, y))])
    center = inside.mean(axis=0)
    values, vectors = np.linalg.eigh(np.cov((inside - center).T))
    a, b = 2 * math.sqrt(values[1]) * scale, 2 * math.sqrt(values[0]) * scale
    angle = math.degrees(math.atan2(vectors[1, 1], vectors[0, 1]))
    ellipse = affinity.scale(Point(0, 0).buffer(1, 64), a, b)
    ellipse = affinity.rotate(ellipse, angle, origin=(0, 0))
    return affinity.translate(ellipse, center[0], center[1])


def thick_middle(shape, params):
    """The thick middle of a shape: the shape with its thin parts (the strokes) taken off.

    f says how much of the widest circle to take off (a larger part for a rounder, smaller
    middle)."""
    radius = widest_circle(shape)
    blob = shape.buffer(-radius * params['f']).buffer(radius * params['f'])
    blob = blob.intersection(shape)
    pieces = polygons(blob)
    return max(pieces, key=lambda p: p.area) if pieces else None


def path_data(geometry):
    """A geometry as the data of a path: every ring a closed polygon of straight segments,
    its points rounded to a tenth of a unit, the rule of even and odd reading the holes."""
    result = ''
    for p in polygons(geometry):
        for ring in [p.exterior, *p.interiors]:
            coords = list(ring.simplify(0.3).coords)[:-1]   # the last point repeats the first
            if not coords:
                continue
            result += 'M' + 'L'.join(f'{x:.1f} {y:.1f}' for x, y in coords) + 'Z'
    return result


def main():
    style = json.loads(STYLE.read_text())
    for variant, definition in sorted(style['components']['eyes']['variants'].items()):
        count = sum(
            1 for element in definition['elements']
            if not isinstance(element['attributes']['fill'], str)
        )
        print(f"{variant}: {count} dark paths")


if __name__ == '__main__':
    sys.exit(main())
