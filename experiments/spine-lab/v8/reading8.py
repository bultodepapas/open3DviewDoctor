"""Match each frozen V7 mesh to a brief cue and relevant V8 field guide topics."""

import re

MUSCLE = {
    "510": ("M02 M06 M08 M10", "Check the medial fascial border."),
    "511": ("M03 M06 M07 M10", "Check the lateral envelope."),
    "512": ("M04 M07 M09 M10 N10", "Exclude vessels and renal edges."),
    "513": ("M05 M06 M09 M10", "Follow the taper between slices."),
}
STRUCTURE = {
    "spinal_cord": ("N02 N03 N06", "Check the taper and coverage."),
    "spinal_canal": ("N01 N03 N04 N05", "Separate canal, sac and fluid."),
    "sacrum": ("B01 B07", "Check level and joint margins."),
    "aorta": ("N07 N09 N10", "Check continuity at the split."),
    "inferior_vena_cava": ("N08 N09 N10", "Check side and continuity."),
}


def reading(name):
    if name.startswith("vertebrae_"):
        return "B01 B02 B03 B04 B05 B06 B10", "Follow rim and arch separately."
    if name.startswith("intervertebral_disc_"):
        return "B07 B08 B09 B10 N05", "Check the full disc footprint."
    if re.fullmatch(r"ax\d+_51[0-3][12]", name):
        return MUSCLE[name.split("_")[1][:3]]
    return STRUCTURE[name]
