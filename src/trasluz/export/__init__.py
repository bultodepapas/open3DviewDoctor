"""Stage 6: delivery formats. Every structure stays a separate named object."""

from .glb import GlbNode, GlbStructure, read_glb, write_glb

__all__ = ["GlbNode", "GlbStructure", "read_glb", "write_glb"]
