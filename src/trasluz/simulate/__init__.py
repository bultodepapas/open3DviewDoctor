"""Images simulated from a model, to be compared with the images it was made from.

    section   the model cut at an original slice: contours, a simulated slice, distances
    edges     where the image's own edge lies near a contour
    project   the model or a CT projected onto a detector: "an X-ray of the model"
    register  the pose of a real radiograph, or a refusal
    picture   the drawings that a person or an agent looks at
    study     the slices of every series of a finished run
    looks     the ready pictures: slice, montage, surface before and after, projection

Every number here is a comparison and says with what. None of them makes a surface "measured":
that is decided in ``trasluz.modeler.rules``, by the label map on the scan's slices.
"""
