"""Gate 1 tolerances, with the reason for each. Starting values, not measured on many scanners.

They are chosen so that no accepted stack places a voxel more than about 0.2 mm away from where
its own header puts it. That is well below the 1.25 mm voxel limit of tier A and above the
rounding found in headers, where positions carry as few as one to three decimals.
"""

#: Largest distance between a slice origin and the regular grid fitted to the stack.
POSITION_MM = 0.2

#: For thin slices 0.2 mm would be a large part of the interval, so the limit along the slice axis
#: is this fraction of the spacing, but never below the next value or above POSITION_MM.
SPACING_FRACTION = 0.10

#: Positions rounded to one decimal can be this far from an even grid through the two end slices.
ROUNDED_POSITION_MM = 0.1

#: Two slices closer than this are the same position. The thinnest clinical slices are 0.2 mm.
SAME_POSITION_MM = 0.05

#: Echo times closer than this are one echo. Two echoes of a gradient-echo series are at least the
#: 1.1 ms apart that fat and water need to change from in phase to opposed at 3 T.
SAME_ECHO_MS = 1.0

#: An interval this many times the usual one means that slices are missing.
MISSING_SLICE_RATIO = 1.5

#: Turning a slice by this angle moves a point 230 mm from its corner by 0.2 mm. Direction cosines
#: rounded to four decimals stay below it.
ORIENTATION_DEG = 0.05

#: Allowed error in the length of a direction cosine vector and in the right angle between two.
AXES = 1e-3

#: Allowed in-plane drift over the width of the image when pixel spacing differs between slices.
IN_PLANE_SCALE_MM = 0.2

#: Two intervals are the minimum on which "evenly spaced" means anything.
MIN_SLICES = 3

#: Below this the stack is a thin slab. It is kept, with a warning.
FEW_SLICES = 10

#: Tier A needs every voxel side at or below this (docs/accuracy-and-verification.md).
TIER_A_VOXEL_MM = 1.25

#: Spacing larger than thickness by more than this fraction of the thickness is a gap.
GAP_FRACTION = 0.05

#: Largest distance between corner voxels as placed by our reader and by the second one.
READER_CORNER_MM = 0.2


def limits() -> dict[str, float]:
    """Every value above by its name, for the record of a run."""
    return {name.lower(): value for name, value in globals().items() if name.isupper()}
