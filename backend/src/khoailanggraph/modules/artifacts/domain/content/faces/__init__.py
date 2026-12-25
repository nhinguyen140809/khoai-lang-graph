"""The domain of the faces: the catalog that names what a face may be, and a spec checked by it."""

from khoailanggraph.modules.artifacts.domain.content.faces.catalog import (
    age_tag_of,
    catalog_view_lines,
    color_roles,
    face_catalog,
    parts,
)
from khoailanggraph.modules.artifacts.domain.content.faces.spec import FaceSpec, sanitize_face

__all__ = [
    "FaceSpec",
    "age_tag_of",
    "catalog_view_lines",
    "color_roles",
    "face_catalog",
    "parts",
    "sanitize_face",
]
