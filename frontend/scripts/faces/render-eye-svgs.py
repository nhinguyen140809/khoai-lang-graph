#!/usr/bin/env python3
"""
Renders each variant of the eyes of the art as one SVG file for taking apart by hand:

  scripts/faces/eyes-svg/variantXX.svg

The workflow around the three scripts of this folder:

  render-eye-svgs.py   art -> SVG files to edit (this script; run once per art update)
  (your editor)        take the eye apart in the files, save them back
  import-eye-svgs.py   the files -> the constants the web app reads

The convention the whole round trip shares - the color of a fill says what a shape is:

  red    (#ff0000, any red)   the pupil - the round dark middle that a gaze moves
  black  (#000000, dark)      the iris - the lines the pencil drew
  navy   (#0000aa)            the original art, drawn under yours as a reference (ignored)
  white  (#ffffff)            the white of the eye, as the art drew it
  green  (#00cc44)            the three squares that hold the drawing's place (ignored)

A guide layer comes with each file: a dashed egg where the pupil is thought to sit, and an
amber line for the inner edge of the iris. Both are ignored by the importer; delete them or
leave them as you like.

To adapt this to another part of the face (a mouth, a nose, ...): point STYLE at the art file
of that part, change `eyes` below to its component in that file, and write the guides (and the
egg of the recipe) that fit it. Everything else - the marks, the page, the layers, the recipe
- stays as it is.
"""
import json
import math
import re
import sys
from pathlib import Path

import numpy as np
from shapely.geometry import Point, Polygon

# The helpers of the old automatic splitter are reused here (the file name has a dash, so it
# cannot be imported the usual way).
import importlib.util

_spec = importlib.util.spec_from_file_location(
    'split_eyes', Path(__file__).resolve().parent / 'split-eyes.py'
)
_split = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_split)
PARAMS = _split.PARAMS
fitted_ellipse = _split.fitted_ellipse
path_data = _split.path_data
polygons = _split.polygons
shape_of = _split.shape_of
thick_middle = _split.thick_middle

# The art to render, and where the editable files go.
STYLE = Path('node_modules/@dicebear/styles/dist/lorelei.min.json')
PART = 'eyes'                                   # the component of the art these files are of
OUT = Path('scripts/faces/eyes-svg')
GUIDE = 'http://www.inkscape.org/namespaces/inkscape'

# The fill colors of the convention (see the module docstring).
PUPIL_FILL = '#ff0000'
IRIS_FILL = '#000000'
ORIGINAL_FILL = '#0000aa'
WHITE_FILL = '#ffffff'
MARK_FILL = '#00cc44'
PAGE_FILL = '#fdf6ec'

# The page every file is drawn on, and the three squares on it that tell the importer where the
# drawing sits (the middles of the squares, in the same order as MARK_A, MARK_B, MARK_C of the
# importer).
PAGE = dict(x0=0, y0=-10, w=380, h=160)
MARKS = [(1, -9), (375, -9), (1, 145)]
MARK_SIZE = 4

SVG = '''<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkscape="{guide}"
     viewBox="{x0} {y0} {w} {h}" width="{W}" height="{H}" version="1.1">
  <rect x="{x0}" y="{y0}" width="{w}" height="{h}" fill="{page}"/>
  <g inkscape:groupmode="layer" inkscape:label="art" fill-rule="evenodd">
{art}
  </g>
  <g inkscape:groupmode="layer" inkscape:label="marks" fill="{mark}">
    <!-- Keep these three squares: whatever moves the drawing, they tell the importer where it
         came back from. -->
{marks}
  </g>
  <g inkscape:groupmode="layer" inkscape:label="guide" fill="none">
{guides}
  </g>
  <!--
    To take the eye apart by hand, two things are enough:

    the iris  draw the lines (or keep a copy of the original below) and fill it black
    the pupil one line of your own, an egg:

    <ellipse cx="{cx}" cy="{cy}" rx="{rx}" ry="{ry}" fill="{pupil}"/>

    cx, cy: where the middle of the egg sits (the dashed guide above shows it)
    rx, ry: how wide and how tall the egg is

    The dashed red egg marks the pupil's place. The amber line marks the inner edge of the
    iris: the band between the eye's outer edge and it is what stays of the iris where the
    pupil sat. Want the pupil to carve its place out of the iris instead? Append the egg as a
    subpath to the end of the iris path's d, and give that path fill-rule="evenodd" - a
    subpath inside another becomes its hole.
  -->
</svg>
'''


def guide_egg(blob, params):
    """The pupil's place as a dashed ellipse: the fitted ellipse of the thick middle."""
    if blob is None:
        return ''
    # Sample the blob on a grid and fit an ellipse to the points inside it (the same fit the
    # old splitter used, so the guide and the automatic pupil agree).
    xs = np.linspace(blob.bounds[0], blob.bounds[2], 60)
    ys = np.linspace(blob.bounds[1], blob.bounds[3], 60)
    inside = np.array([[x, y] for x in xs for y in ys if blob.contains(Point(x, y))])
    center = inside.mean(axis=0)
    values, vectors = np.linalg.eigh(np.cov((inside - center).T))
    a, b = 2 * values[1] ** 0.5 * params['s'], 2 * values[0] ** 0.5 * params['s']
    angle = math.degrees(math.atan2(vectors[1, 1], vectors[0, 1]))
    return (
        f'    <ellipse cx="{center[0]:.1f}" cy="{center[1]:.1f}" rx="{a:.1f}" ry="{b:.1f}" '
        f'transform="rotate({angle:.1f} {center[0]:.1f} {center[1]:.1f})" '
        f'stroke="#cc0033" stroke-dasharray="4 3" stroke-width="1.5"/>'
    )


def guide_iris_edge(shape, ellipse):
    """The inner edge of the iris as a line: the eye's outer edge taken inward by the width
    the pencil drew (the middle way between the rim and the pupil's place)."""
    outer = Polygon(shape.exterior)
    edge = outer.exterior
    widths = [ellipse.distance(edge.interpolate(k / 72, normalized=True)) for k in range(72)]
    width = max(2.0, min(float(np.median(widths)), 15.0))
    inner = outer.buffer(-width)
    if inner.is_empty:
        return ''
    return f'    <path d="{path_data(inner)}" stroke="#cc8800" fill="none"/>'


def guides_of(shapes, params):
    """Every guide of one variant: an egg and an inner edge for each eye shape."""
    lines = []
    for shape in shapes:
        blob = thick_middle(shape, params)
        place = fitted_ellipse(blob, params['s']) if blob is not None else None
        if place is not None:
            lines.append(guide_egg(blob, params))
            lines.append(guide_iris_edge(shape, place))
    return lines


def egg_recipe(shapes, params):
    """The numbers for the recipe in the file: the largest eye's fitted egg, written out."""
    best = None
    for shape in shapes:
        blob = thick_middle(shape, params)
        if blob is None:
            continue
        place = fitted_ellipse(blob, params['s'])
        if best is None or place.area > best.area:
            best = place
    if best is None:
        return dict(cx='100.0', cy='60.0', rx='25.0', ry='20.0')
    bounds = best.bounds
    cx, cy = best.centroid.x, best.centroid.y
    rx, ry = (bounds[2] - bounds[0]) / 2, (bounds[3] - bounds[1]) / 2
    return dict(cx=f'{cx:.1f}', cy=f'{cy:.1f}', rx=f'{rx:.1f}', ry=f'{ry:.1f}')


# The fills this script itself writes out: the page, the original art, the white of the eye, the
# marks and the guides. A fill of any other shade in a file is a hand's work.
OWN_FILLS = {'none', '#0000aa', '#ffffff', '#00cc44', '#fdf6ec'}


def carries_hand_edits(file):
    """Whether a file already holds work taken apart by hand: a fill this script never wrote,
    or a path with no fill of its own (a copy of the art, black by default). Rendering over it
    would lose it, so such a file is kept as it is."""
    if not file.exists():
        return False
    text = file.read_text()
    if any('fill=' not in tag and 'fill:' not in tag for tag in re.findall(r'<path\b[^>]*>', text)):
        return True
    for pair in re.findall(r'fill="([^"]*)"|fill:\s*([^;"}]*)', text):
        color = (pair[0] or pair[1]).strip().lower()
        if color and color not in OWN_FILLS:
            return True
    return False


def main():
    style = json.loads(STYLE.read_text())
    OUT.mkdir(parents=True, exist_ok=True)
    for variant, definition in style['components'][PART]['variants'].items():
        if carries_hand_edits(OUT / f'{variant}.svg'):
            print(f'kept {variant}.svg: it already holds work taken apart by hand')
            continue
        # The art of the variant: every element with the fill the art gives it. The dark ones
        # carry the drawing; the string fills are the whites.
        art = []
        darks = []
        for element in definition['elements']:
            d = element['attributes']['d']
            if isinstance(element['attributes']['fill'], str):
                art.append(f'    <path d="{d}" fill="{WHITE_FILL}"/>')
            else:
                darks.append(d)
                art.append(f'    <path d="{d}" fill="{ORIGINAL_FILL}"/>')

        # The shapes of the dark paths (flattened, in drawing order), for the guides.
        shapes = []
        for d in darks:
            shapes += polygons(shape_of(d))
        shapes.sort(key=lambda s: s.centroid.x)
        params = dict(PARAMS['default'])

        marks = '\n'.join(
            f'    <rect x="{x}" y="{y}" width="{MARK_SIZE}" height="{MARK_SIZE}"/>' for x, y in MARKS
        )
        page = SVG.format(
            guide=GUIDE, W=570, H=240, page=PAGE_FILL, mark=MARK_FILL,
            x0=PAGE['x0'], y0=PAGE['y0'], w=PAGE['w'], h=PAGE['h'],
            pupil=PUPIL_FILL,
            art='\n'.join(art) or '    <!-- no dark paths -->',
            marks=marks,
            guides='\n'.join(guides_of(shapes, params)) or '    <!-- no guide -->',
            **egg_recipe(shapes, params),
        )
        (OUT / f'{variant}.svg').write_text(page)
    print(f'wrote {len(style["components"][PART]["variants"])} files to {OUT}')


if __name__ == '__main__':
    sys.exit(main())
