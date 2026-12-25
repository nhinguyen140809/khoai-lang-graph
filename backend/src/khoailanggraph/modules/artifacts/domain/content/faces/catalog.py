"""The catalog of the faces of people, read from the package's copy of the docs.

`docs/faces/faces.catalog.json` is the source of the copy (`scripts/sync_from_docs.py` writes
it). A face spec names a variant of a part and a token of a color role by key, never a value: the
keys are the vocabulary that this module hands out, and the README of the docs holds the rules that
keep the catalog in agreement with the web app that draws it.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from importlib import resources
from typing import TYPE_CHECKING, NewType, NotRequired, TypedDict

if TYPE_CHECKING:
    from collections.abc import Mapping

_PACKAGE = "khoailanggraph.modules.artifacts.domain.content.faces"

# The age of a person as the catalog tags it, by the first number of their age range: a child of
# seven to ten, a teen of eleven to nineteen, an adult, and an elder from sixty-five on.
_AGE_BOUNDS = (
    (11, "child"),
    (20, "teen"),
    (65, "adult"),
)
_AGE_RANGE_NUMBER = re.compile(r"\d+")

# The tags of a choice: for each tag category, the values that the choice fits.
type FaceTags = dict[str, list[str]]


class FaceStyle(TypedDict):
    """A way of drawing a human face, and where its art lives."""

    key: str
    title: str
    package: str
    license: str


class TagCategory(TypedDict):
    """A kind of tag, and the exact list of the values it may take."""

    key: str
    values: list[str]


class PartVariant(TypedDict):
    """One drawing of a part: its semantic key, the id of its art, and whom it fits."""

    key: str
    art: str
    title: str
    tags: FaceTags


class FacePart(TypedDict):
    """A part of a face of a style, and whether a face may go without it."""

    key: str
    style: str
    optional: bool
    variants: list[PartVariant]


class ColorToken(TypedDict):
    """A color of a role, by key; one without tags fits every person."""

    key: str
    title: str
    tags: NotRequired[FaceTags]


# The name of a color role of the art, such as `skin` or `hair`; the catalog lists them.
ColorRoleName = NewType("ColorRoleName", str)
# The expression that a variant of the eyes, the mouth or the eyebrows shows, such as `open`,
# `smile` or `raised`; the catalog lists them for each part under `eyeKinds`, `mouthKinds` and
# `eyebrowKinds`.
FacialExpression = NewType("FacialExpression", str)


class ColorRole(TypedDict):
    """A color role of the art, its tokens, and whether a face takes it by its seed."""

    role: ColorRoleName
    tokens: list[ColorToken]
    fromSeed: NotRequired[bool]


class FamilyMember(TypedDict):
    """A variant of a family, the expression it shows, and whether it is drawn upside down."""

    variant: str
    kind: FacialExpression
    isFlipped: NotRequired[bool]


class PartFamily(TypedDict):
    """Variants of a part so near that one fades into another."""

    key: str
    title: str
    members: list[FamilyMember]


class Palette(TypedDict):
    """Colors that go together: a token for every role that is not taken by the seed."""

    key: str
    title: str
    tags: FaceTags
    tokens: dict[ColorRoleName, str]
    lips: NotRequired[list[str]]
    fromSeed: NotRequired[bool]


class FaceCatalog(TypedDict):
    """The catalog of the faces: styles, tag categories, parts, colors, palettes and the families
    of the eyes, the mouths and the eyebrows."""

    description: str
    styles: list[FaceStyle]
    tagCategories: list[TagCategory]
    parts: list[FacePart]
    colors: list[ColorRole]
    palettes: list[Palette]
    eyeKinds: list[FacialExpression]
    eyeFamilies: list[PartFamily]
    mouthKinds: list[FacialExpression]
    mouthFamilies: list[PartFamily]
    eyebrowKinds: list[FacialExpression]
    eyebrowFamilies: list[PartFamily]


@lru_cache(maxsize=1)
def face_catalog() -> FaceCatalog:
    """The catalog of the faces, parsed: styles, tag categories, parts, colors, palettes."""
    raw = (resources.files(_PACKAGE) / "faces.catalog.json").read_text(encoding="utf-8")
    catalog: FaceCatalog = json.loads(raw)
    return catalog


def styles() -> list[str]:
    """The keys of the styles of drawing a face."""
    return [entry["key"] for entry in face_catalog()["styles"]]


def parts() -> list[FacePart]:
    """The parts of a face of the first style, each with its variants and whether it is optional."""
    return [entry.copy() for entry in face_catalog()["parts"]]


def part_of(key: str) -> FacePart | None:
    """The part with this key, if the catalog has one."""
    return next((entry for entry in face_catalog()["parts"] if entry["key"] == key), None)


def variant_of(part: str, key: str) -> PartVariant | None:
    """The variant of a part with this key, if the part has one."""
    found = part_of(part)
    if found is None:
        return None
    return next((entry for entry in found["variants"] if entry["key"] == key), None)


def color_roles() -> list[ColorRoleName]:
    """The roles of the colors of the art, by key."""
    return [entry["role"] for entry in face_catalog()["colors"]]


def palette_of(key: str) -> Palette | None:
    """The palette with this key, if the catalog has one."""
    return next(
        (entry for entry in face_catalog()["palettes"] if entry["key"] == key),
        None,
    )


def token_of(role: str, key: str) -> ColorToken | None:
    """The token of a color role with this key, if the role has one."""
    return next(
        (
            token
            for entry in face_catalog()["colors"]
            if entry["role"] == role
            for token in entry.get("tokens", [])
            if token["key"] == key
        ),
        None,
    )


def age_tag_of(age_range: str) -> str | None:
    """The age tag that a person's age range fits, as the catalog tags its variants.

    The first number of the range stands for the person ("20-22" is twenty); a range that names no
    number fits every age, so None says the check does not apply.
    """
    match = _AGE_RANGE_NUMBER.search(str(age_range or ""))
    if match is None:
        return None
    age = int(match.group())
    for bound, tag in _AGE_BOUNDS:
        if age < bound:
            return tag
    return "elder"


def _tag_line(tags: Mapping[str, list[str]]) -> str:
    return " ".join(
        f"{category}={','.join(str(value) for value in values)}"
        for category, values in sorted(tags.items())
        if values
    )


def catalog_view_lines() -> list[str]:
    """The catalog as one line per choice, for a prompt that picks a face from it.

    Every variant of every part and every palette is a line, with the tags that say whom it fits;
    a part that a face may go without says so. The one style of the catalog is named once: a spec
    names it, and only its parts and palettes are listed here.
    """
    catalog = face_catalog()
    lines = [f"style {entry['key']} ({entry['title']})" for entry in catalog["styles"]]
    lines.append(
        "tags "
        + " ".join(
            f"{entry['key']}={','.join(str(value) for value in entry['values'])}"
            for entry in catalog["tagCategories"]
        )
    )
    for part in catalog["parts"]:
        title = str(part["key"]) + (" (optional)" if part.get("optional") else "")
        lines.append(f"part {title}")
        for variant in part["variants"]:
            line = f"  {variant['key']} ({variant['title']})"
            tagged = _tag_line(variant.get("tags", {}))
            lines.append(f"{line} [{tagged}]" if tagged else line)
    for palette in catalog["palettes"]:
        line = f"palette {palette['key']} ({palette['title']})"
        tagged = _tag_line(palette.get("tags", {}))
        if tagged:
            line = f"{line} [{tagged}]"
        lips = palette.get("lips")
        if lips:
            line = f"{line} lips={','.join(str(token) for token in lips)}"
        lines.append(line)
    return lines
