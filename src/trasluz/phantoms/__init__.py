"""Generated phantoms (test set G0): images whose exact geometry is known."""

from .broken import SliceStack, drop_slice, duplicate_slice, mirror_without_affine, slice_positions
from .generate import (
    LABEL_RULE,
    Phantom,
    chiral_block,
    cube,
    nested_shells,
    render,
    sphere,
    thin_plates,
    tubes,
)
from .grids import make_grid, rotation_xyz
from .shapes import Box, BoxUnion, Cylinder, Shell, Sphere

__all__ = [
    "LABEL_RULE",
    "Box",
    "BoxUnion",
    "Cylinder",
    "Phantom",
    "Shell",
    "SliceStack",
    "Sphere",
    "chiral_block",
    "cube",
    "drop_slice",
    "duplicate_slice",
    "make_grid",
    "mirror_without_affine",
    "nested_shells",
    "render",
    "rotation_xyz",
    "slice_positions",
    "sphere",
    "thin_plates",
    "tubes",
]
