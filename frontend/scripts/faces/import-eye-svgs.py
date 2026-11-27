#!/usr/bin/env python3
"""
Writes the constants of the eyes (src/shared/components/face/human/eyes/eye-art.constants.ts)
from the hand-edited SVG files (scripts/faces/eyes-svg/variantXX.svg).

The workflow around the three scripts of this folder:

  render-eye-svgs.py   art -> SVG files to edit (run once per art update)
  (your editor)        take the eye apart in the files, save them back
  import-eye-svgs.py   the files -> the constants the web app reads (this script)

In each file, the layers the app needs are told apart by the shade of the fill (see
render-eye-svgs.py for the whole convention):

  red    the pupil - the round dark middle that a gaze moves
  black  the iris - the lines the pencil drew
  navy   the original art under yours - kept as a reference, ignored here
  white  the white of the eye
  green  the three squares that hold the drawing's place - used to put the drawing back,
         then dropped

Anything else (a guide layer, notes, the page's own cream) is ignored. The shapes may be
anywhere in the file, in any editor's wording (a fill attribute, an inline style, a named
color), carry transforms and nest in groups; each is read as a browser shows it, then put back
into the units of the eye part of the art - the same space the files were rendered in. The
curves the hand drew are kept whole in what the app paints; only what is measured (the spot of
a pupil, the shape that cuts it) is flattened into straight-edged shapes.

To adapt this to another part of the face: point FOLDER at its files, OUT at its constants
file, and write its entry builder (the fields it needs, its spots). The reading of the files -
the colors, the marks, the curves - stays as it is.

Run from the frontend folder, then format the result:

  /tmp/faces-venv/bin/python scripts/faces/import-eye-svgs.py
  pnpm exec prettier --write src/shared/components/face/human/eyes/eye-art.constants.ts
"""
import io
import math
import re
import sys
from pathlib import Path

import numpy as np
from shapely.affinity import affine_transform
from shapely.geometry import Polygon, box
from shapely.ops import unary_union
from svgelements import (
    Circle,
    Color,
    Ellipse,
    Path as SvgPath,
    Polygon as SvgPolygon,
    Polyline,
    Rect,
    SimpleLine,
    SVG,
)

# The files to read, and what to write.
FOLDER = Path('scripts/faces/eyes-svg')
OUT = Path('src/shared/components/face/human/eyes/eye-art.constants.ts')
# Where the left eye of the art ends and the right one begins (the art places them side by side).
MIDLINE = 185

# Where the three green squares sit in the rendered files: their middles, in the order the
# renderer places them (upper left, upper right, lower left). A drawing that an editor moved
# is carried back onto these, so everything lands in the units of the eye part again.
MARK_A = (3.0, -7.0)
MARK_B = (377.0, -7.0)
MARK_C = (3.0, 147.0)

# A shape smaller than this (in the units of the art) is dust, not a drawing.
LEAST_AREA = 2

# How far an iris may travel from its resting place, in the units of the eye part: sideways as
# far as a full gaze carries it, and down as far as a look down (see the constants of the web
# app, which read these to move it). The socket is swept by these, so that wherever the iris
# looks it stays within the eye.
SOCKET_SWEEP = dict(x=12, y=10)


# --- reading a file as a browser shows it ------------------------------------------------------


def is_pupil(color):
    """A red: red stands out on its own, whatever the shade (rgb(113,0,0), #ff0000, ...)."""
    if color is None or color.red is None or color.green is None or color.blue is None:
        return False
    return color.red > 60 and color.red > 1.5 * color.green and color.red > 1.5 * color.blue


def is_iris(color):
    """A dark that is not the navy original: black, a near-black, any dark the hand drew."""
    if color is None or color.red is None or color.green is None or color.blue is None:
        return False
    if color.blue > 100 and color.red < 100 and color.green < 100:
        return False   # the navy the renderer wrote the original art in - a reference, not yours
    return max(color.red, color.green, color.blue) <= 200


def is_eye_white(color):
    """Pure white; the page's own cream (#fdf6ec) is close but not it, so it falls through."""
    if color is None or color.red is None or color.green is None or color.blue is None:
        return False
    return min(color.red, color.green, color.blue) >= 250


def is_mark(color):
    """A green: the squares that hold the drawing's place."""
    if color is None or color.red is None or color.green is None or color.blue is None:
        return False
    return color.green > 60 and color.green > 1.5 * color.red and color.green > 1.5 * color.blue


def honor_transform_origin(text):
    """Rewrite the CSS-transformed elements of a file into plain ones.

    Some editors write a rotation as `transform="matrix(...)"` together with
    `transform-box: fill-box; transform-origin: 50% 50%` in the style - turn the shape around
    its own middle, as a browser shows it. The SVG reader here does not read those style
    declarations: it turns every matrix around the origin of the page, which throws the shape
    far off. Each such matrix is rewritten here into the one that does the same turn around the
    page's origin: a turn (a, b, c, d, e, f) around the middle (Cx, Cy) of a shape is the turn
    (a, b, c, d, e', f') around the page's origin with e' = e + (1 - a) * Cx - c * Cy and
    f' = f + (1 - d) * Cy - b * Cx.
    """

    def fix(match):
        tag = match.group(0)
        matrix = re.search(r'transform="matrix\(([^)]+)\)"', tag)
        if matrix is None or 'transform-box: fill-box' not in tag:
            return tag
        a, b, c, d, e, f = (float(v) for v in matrix.group(1).split(','))
        if '<ellipse' in tag or '<circle' in tag:
            cx = float(re.search(r'cx="([\d.]+)"', tag).group(1))
            cy = float(re.search(r'cy="([\d.]+)"', tag).group(1))
        elif '<rect' in tag:
            cx = float(re.search(r'x="([\d.]+)"', tag).group(1)) + float(
                re.search(r'width="([\d.]+)"', tag).group(1)
            ) / 2
            cy = float(re.search(r'y="([\d.]+)"', tag).group(1)) + float(
                re.search(r'height="([\d.]+)"', tag).group(1)
            ) / 2
        else:
            return tag   # a path's middle is not on its face; none of our files do this
        # The same turn, told to the page's origin instead of the shape's own middle.
        tag = re.sub(
            r'transform="matrix\([^)]+\)"',
            f'transform="matrix({a}, {b}, {c}, {d}, {e + (1 - a) * cx - c * cy}, '
            f'{f + (1 - d) * cy - b * cx})"',
            tag,
            count=1,
        )
        tag = tag.replace('transform-box: fill-box; ', '').replace('transform-origin: 50% 50%;', '')
        return tag

    return re.sub(r'<(?:ellipse|circle|rect)[^>]*/>', fix, text)


def drawings_of(svg):
    """Every drawn thing of the file - a path, a rect, an ellipse, ... - with the transforms
    of its place in it applied (what it draws on the page)."""
    for element in svg.elements():
        if isinstance(element, (Rect, Circle, Ellipse, Polyline, SvgPolygon, SimpleLine, SvgPath)):
            if element.length() > 0:
                yield element


def pieces_of(element):
    """The filled shapes a drawing of the file holds, as a browser reads them.

    A path may hold several closed subpaths (both eyes of a pair), and a subpath may lie inside
    another (a hole the pencil drew): each closed subpath becomes a polygon of its own, and the
    rule of even and odd folds the ones inside others into holes. Taken one by one, a pair of
    pupils lands as two shapes - not one shape in the middle, which is what flattening the
    whole path at once would make.
    """
    data = getattr(element, 'd', lambda: None)
    data = data() if callable(data) else data
    if not data:
        return []
    shape = None
    for subpath in SvgPath(data).as_subpaths():
        points = []
        for segment in subpath.segments():
            if segment.__class__.__name__ == 'Move':
                continue
            # A straight segment is walked once; a curve, in small steps.
            steps = 1 if segment.__class__.__name__ in ('Line', 'Close') else 24
            for i in range(steps + 1):
                point = segment.point(i / steps)
                points.append((point.x, point.y))
        if len(points) < 3:
            continue   # a stray Move, not a shape
        piece = Polygon(points).buffer(0)
        shape = piece if shape is None else shape.symmetric_difference(piece)
    return polygons_of(shape)


def polygons_of(geometry):
    """The filled shapes a geometry holds (one polygon, or the polygons of a collection)."""
    if geometry is None or geometry.is_empty:
        return []
    if geometry.geom_type == 'Polygon':
        return [geometry]
    return [g for g in geometry.geoms if g.geom_type == 'Polygon']


def read_file(file):
    """The layers of one edited file: the pupil, the iris, the white and the marks of it, in the
    units of the page the editor drew on. Each drawing is kept twice - as the curves the hand
    drew (what the app paints) and as the filled shapes those curves enclose (what is measured).
    """
    # Read the file as a browser would: the editor's transform-origin declarations first.
    svg = SVG.parse(io.StringIO(honor_transform_origin(file.read_text())), reify=True)
    pupils, irises, whites, marks = [], [], [], []
    for drawing in drawings_of(svg):
        color = None
        try:
            color = Color(getattr(drawing, 'fill', None))
        except (ValueError, AttributeError, TypeError):
            color = None
        pieces = [
            piece for piece in pieces_of(drawing) if not piece.is_empty and piece.area >= LEAST_AREA
        ]
        if not pieces:
            continue   # dust, or a stroke the pencil drew without filling
        data = getattr(drawing, 'd', lambda: None)
        data = data() if callable(data) else data
        entry = (data, unary_union(pieces))
        if is_pupil(color):
            pupils.append(entry)
        elif is_mark(color):
            marks.append(entry[1])
        elif is_eye_white(color):
            whites.append(entry)
        elif is_iris(color):
            irises.append(entry)
    return pupils, irises, whites, marks


# --- putting the drawing back where it was rendered ---------------------------------------------


def home_again(marks):
    """The turn (move, stretch) that carries a drawing back to the units of the eye part, told
    by its three green squares: the six numbers a turn is written with. None when they are not
    there (the drawing never moved, or an editor kept the page as it was)."""
    if len(marks) < 3:
        return None
    by_place = sorted(marks, key=lambda m: (m.bounds[1], m.bounds[0]))
    upper = sorted(by_place[:2], key=lambda m: m.bounds[0])
    a = (upper[0].centroid.x, upper[0].centroid.y)          # the upper left square
    b = (upper[1].centroid.x, upper[1].centroid.y)        # the upper right square
    c = (by_place[2].centroid.x, by_place[2].centroid.y)  # the lower left square
    if abs(a[0] - MARK_A[0]) < 1e-6 and abs(a[1] - MARK_A[1]) < 1e-6:
        return None   # already home
    # The three points they sit on now, and the three they belong to: the one affine that
    # carries the first onto the second.
    source = np.array([[a[0], a[1], 1.0], [b[0], b[1], 1.0], [c[0], c[1], 1.0]])
    targets = np.array([MARK_A, MARK_B, MARK_C])
    matrix, _, _, _ = np.linalg.lstsq(source, targets, rcond=None)
    return (
        matrix[0, 0], matrix[1, 0], matrix[0, 1], matrix[1, 1], matrix[2, 0], matrix[2, 1]
    )


# The turn that moves nothing, for the drawings that never left home.
IDENTITY = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def fmt(value):
    """A number of a path, as short as it reads: a whole number without a dot, the rest kept to
    a thousandth of a unit (an editor's round trip leaves noise far below that)."""
    text = f'{value:.3f}'.rstrip('0').rstrip('.')
    return '0' if text in ('', '-', '-0') else text


def carried(data, coefs):
    """The curves of one drawing, carried back home: every segment kept as the hand drew it -
    straight stays straight, a curve stays a curve - each of its points moved by the same turn
    that carries the shapes of the file. An arc is told again as curves, which a turn other
    than a plain move would otherwise bend wrong."""
    def moved(point):
        return (
            fmt(coefs[0] * point.x + coefs[1] * point.y + coefs[4])
            + ' '
            + fmt(coefs[2] * point.x + coefs[3] * point.y + coefs[5])
        )

    parts = []
    for segment in SvgPath(data).segments():
        kind = segment.__class__.__name__
        if kind == 'Close':
            parts.append('Z')
        elif kind == 'Line':
            parts.append('L' + moved(segment.end))
        elif kind == 'QuadraticBezier':
            parts.append('Q' + moved(segment.control) + ' ' + moved(segment.end))
        elif kind == 'CubicBezier':
            parts.append(
                'C' + moved(segment.control1) + ' ' + moved(segment.control2) + ' ' + moved(segment.end)
            )
        elif kind == 'Arc':
            for curve in segment.as_cubic_curves():
                parts.append(
                    'C' + moved(curve.control1) + ' ' + moved(curve.control2) + ' ' + moved(curve.end)
                )
        else:   # a Move: where the pencil was set down
            parts.append('M' + moved(segment.end))
    return ''.join(parts)


# --- writing the constants -----------------------------------------------------------------------


def spots_of(pupils):
    """Where each eye's pupil sits: its middle and its size, by the side of the face it is on.
    A hand may draw the two pupils of a pair as one path, so the midline between the eyes of
    the art cuts them apart. The largest pupil of a side wins (two shapes of one pupil may
    overlap)."""
    spots = {'left': None, 'right': None}
    right_of_midline = box(MIDLINE, -10000, 10000, 10000)
    for _, shape in pupils:
        for side, part in (
            ('left', shape.difference(right_of_midline)),
            ('right', shape.intersection(right_of_midline)),
        ):
            if part.is_empty or part.area < LEAST_AREA:
                continue
            if spots[side] is None or part.area > spots[side][2] ** 2:
                spots[side] = (
                    round(part.centroid.x),
                    round(part.centroid.y),
                    round(math.sqrt(part.area)),
                )
    return spots


def fields_of(pupils, irises, whites, variant):
    """The fields one variant is written with.

    A white that lies inside the pupil is a gleam: it moves with it. One that the pupil lies
    inside is the eye's own white: the pupil moves over it, cut by its shape (the socket).
    """
    pupil = unary_union([shape for _, shape in pupils]) if pupils else Polygon()
    iris = unary_union([shape for _, shape in irises]) if irises else Polygon()
    gleams, eye_whites = [], []
    for data, shape in whites:
        # A little room around the pupil, so a gleam touching its rim still counts as inside.
        outside = shape.difference(pupil.buffer(2)).area if not shape.is_empty else 0.0
        (gleams if outside < 0.25 * shape.area else eye_whites).append((data, shape))
    eye_white = unary_union([shape for _, shape in eye_whites]) if eye_whites else Polygon()
    return {
        'white': layer_data(eye_whites, f'{variant} white'),
        'shine': layer_data(gleams, f'{variant} shine'),
        'iris': layer_data(pupils, f'{variant} iris'),
        'lid': layer_data(irises, f'{variant} lid'),
        'socket': path_data(socket_of(pupil, iris, eye_white)),
    }


def socket_of(pupil, iris, eye_white):
    """The shape of the whole eye, which a moving iris is cut by wherever it looks.

    The eyeline is filled in where it opens into the inside of the eye (the iris crosses there),
    and the resting place of the pupil is swept as far as it may look (see `SOCKET_SWEEP`), for
    an eye whose eyeline is an arc above alone has nothing drawn below to hold it. An eye with
    no pupil moves nothing, and needs no shape to hold it.
    """
    if pupil.is_empty:
        return Polygon()
    parts = [pupil]
    for dx, dy in ((-SOCKET_SWEEP['x'], 0), (SOCKET_SWEEP['x'], 0), (0, SOCKET_SWEEP['y'])):
        parts.append(affine_transform(pupil, (1.0, 0.0, 0.0, 1.0, dx, dy)))
    if not iris.is_empty:
        # The eyeline with its holes filled: the ring it draws around the inside of the eye.
        parts += [Polygon(piece.exterior) for piece in polygons_of(iris)]
    if not eye_white.is_empty:
        parts.append(eye_white)
    return unary_union(parts)


def layer_data(drawings, where):
    """The path of one layer: the curves of its drawings, joined under one fill.

    Drawings that sit on each other (or inside each other's holes) would fold into holes when
    joined - that is what the rule of even and odd does - so there the layer falls back to its
    flattened shapes, which merging has already folded the right way, and says so.
    """
    if not drawings:
        return ''
    shapes = [shape for _, shape in drawings]
    union = unary_union(shapes)
    folded = shapes[0]
    for shape in shapes[1:]:
        folded = folded.symmetric_difference(shape)
    if abs(folded.area - union.area) > LEAST_AREA:
        print(f'note: {where} flattened - its drawings sit on each other')
        return path_data(union)
    return ''.join(data for data, _ in drawings)


def path_data(geometry):
    """A geometry as the data of a path: every ring a closed polygon of straight segments,
    its points rounded to a tenth of a unit, the rule of even and odd reading the holes."""
    result = ''
    for p in polygons_of(geometry):
        for ring in [p.exterior, *p.interiors]:
            coords = list(ring.simplify(0.3).coords)[:-1]   # the last point repeats the first
            if not coords:
                continue
            result += 'M' + 'L'.join(f'{x:.1f} {y:.1f}' for x, y in coords) + 'Z'
    return result


HEADER = '''/**
 * The eyes of the faces of people, one entry for each variant of the eyes in the catalog, in the
 * units of the eye part of the art (placed at the same corner as the art places it). The art
 * draws an eye as one dark shape, but as two things on top of each other: the pupil, the round
 * dark middle that a gaze moves, and the iris, one or two strokes of the pencil. The entries
 * hold the two taken apart, by hand in the editor (the way each eye reads), then written by
 * scripts/faces/import-eye-svgs.py. Each eye has the spot of its pupil too (its middle and its
 * size), so that the pupil of one eye can move and grow into the pupil of another. A closed or
 * squinting eye has an iris only. Where the art draws white on the dark, it is the white of the
 * eye or a gleam. The paths of the white, the pupil, the lid and the gleam keep the curves of
 * the hand that drew them; the socket, the shape that keeps a moving pupil in the eye, is
 * flattened polygons. Both read with the rule of even and odd, which tells a ring inside
 * another as a hole.
 *
 * Made by hand and by scripts/faces/import-eye-svgs.py: change the SVG files, not this file.
 */
import type { HumanEyeArt } from './human-face.types'

export const humanEyeArt: Readonly<Record<string, HumanEyeArt>> = {
'''


def main():
    entries = {}
    for file in sorted(FOLDER.glob('variant*.svg')):
        variant = file.stem
        pupils, irises, whites, marks = read_file(file)
        # Back into the units of the eye part, where the drawing never left: the curves for the
        # app to paint, the shapes for what is measured.
        coefs = home_again(marks) or IDENTITY
        for drawings in (pupils, irises, whites):
            for i, (data, shape) in enumerate(drawings):
                drawings[i] = (carried(data, coefs), affine_transform(shape, coefs))
        entries[variant] = (pupils, irises, whites)
        # What a variant is missing is said out loud: an eye without a pupil will not move, an
        # eye without an iris keeps only its pupil (the solid eyes of the art are like that).
        if not pupils and not irises:
            print(f'skipped {variant}: no red or dark paths')
        elif not pupils:
            print(f'note: {variant} has no pupil (red) - that eye will not move')
        elif not irises:
            print(f'note: {variant} has no iris (dark) - that eye keeps only its pupil')

    out = [HEADER]
    for variant, (pupils, irises, whites) in entries.items():
        spots = spots_of(pupils)
        out.append(f'  {variant}: {{\n')
        out.append(
            '    spots: { '
            + ', '.join(
                f"{side}: "
                + ('null' if spot is None else f'{{ x: {spot[0]}, y: {spot[1]}, size: {spot[2]} }}')
                for side, spot in spots.items()
            )
            + ' },\n'
        )
        for key, value in fields_of(pupils, irises, whites, variant).items():
            out.append(f"    {key}: '{value}',\n")
        out.append('  },\n')
    out.append('}\n')
    OUT.write_text(''.join(out))
    print(f'wrote {OUT}')


if __name__ == '__main__':
    sys.exit(main())
