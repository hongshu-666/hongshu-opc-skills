"""hongshu-social-graphics procedural painting package 2.0 (numpy + Pillow, CPU offline).
Adapted from cloveric/claude-drawing-skill (MIT, commit 6af36dc717b63d6ddafb54d2eaa120cacd99ab4d).
"""
from .core import PALETTE, Region, hexc, spline, closed_spline, curve, blob_pts, smoothstep, noise2d, blur
from .editorial import Editorial
from .drybrush import Drybrush
from .watercolor import Watercolor
from .linocut import Linocut

__all__ = [
    "PALETTE", "Region", "hexc", "spline", "closed_spline", "curve", "blob_pts",
    "smoothstep", "noise2d", "blur", "Editorial", "Drybrush", "Watercolor", "Linocut",
]
