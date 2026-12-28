# Mesh refinement and geometric verification

These are techniques to test. A smoother surface can move away from an acquired border. Keep the indexed baseline, compare on the original planes and label any change as experimental.

## G01 · Laplacian relaxation

Use a small fraction of the vector from each vertex to its connected neighbors’ mean as a simple comparison. Freeze open borders and flag large angles between adjacent face normals. Repeated averaging can shrink curved regions. The [VTK Laplacian filter](https://vtk.org/doc/nightly/html/classvtkSmoothPolyDataFilter.html) distinguishes free, edge and fixed vertices.

## G02 · Paired smoothing and expansion

[Taubin, Figure 1](https://www.cs.jhu.edu/~misha/Fall07/Papers/Taubin95.pdf#page=1) alternates a positive averaging step and a negative step. Reuse the same normalized adjacency and recompute offsets from the intermediate positions. Check drift after each pair. The second step can counter shrinkage without guaranteeing preservation of a narrow opening.

## G03 · HC correction toward a reference

[Vollmer, Mencl and Müller, section 4](https://informatikbuero.com/downloads/Improved_Laplacian_Smoothing_of_Noisy_Surface_Meshes.pdf#page=3) pull smoothed vertices back toward earlier positions. Compute each smoothed position’s residual relative to a blend of the frozen and previous positions. Subtract a blend of that residual and its neighbors’ mean residual. Keep the original reference throughout. Strong correction can also retain staircase artifacts.

## G04 · Bilateral displacement along the normal

[Fleishman, Drori and Cohen-Or](https://www.cs.ucf.edu/courses/cap6412/2003/bmd03.pdf#page=1) weight neighboring points by distance and height above the local tangent plane. Apply the weighted height along a reliable unit normal. Restrict neighborhoods to connected surface patches so an adjacent vertebra cannot pull on the current one. Leave the vertex fixed if its normal is unstable or the weights vanish.

## G05 · Filter normals before fitting vertices

[Feature-Preserving Mesh Denoising via Bilateral Normal Filtering](https://i.cs.hku.hk/~gfxgroup/publications/pdf/Feature-Preserving%20Mesh%20Denoising%20via%20Bilateral%20Normal%20Filtering.pdf#page=2) filters orientations and then updates positions by least squares. Inspect the filtered orientation field first. Keep a separate mesh if positions are subsequently fitted. A smooth shading preview can conceal a jagged geometric section.

## G06 · Guide normal filtering with coherent patches

[Guided Mesh Normal Filtering](https://orca.cardiff.ac.uk/id/eprint/98567/1/98567Guided%20Mesh%20Normal%20Filtering.pdf#page=2) chooses a nearby patch with consistent normal directions as a guide. Compare results across patch sizes around curved rims. A wide, flat neighboring face can overwhelm a thin ridge. Retain the baseline where the inferred direction changes substantially with radius.

## G07 · Scale-dependent fairing and constraints

[Desbrun and colleagues](https://www.cs.jhu.edu/~misha/Fall09/Desbrun99.pdf#page=1) combine implicit diffusion, mesh scale and positional constraints. For irregular triangle sizes, compare smoothing at a fixed physical scale. Pin confirmed landmarks and limit movement elsewhere. Even a numerically stable large step can erase detail, and a global volume constraint can hide opposite local errors.

## G08 · Separate artificial caps from anatomical edges

[Moench and colleagues](https://vc.cs.ovgu.de/assets/publications/2011/Moench_2011_CG.pdf#page=1) use acquisition context to locate staircase artifacts and flat caps in segmented surfaces. Compare repeated steps with the known slice axis. Flag cropped ends and pin them during fitting. Their CT and phantom experiments supply a method to test, while the MRI boundary still requires local evidence.

## G09 · Windowed sinc filtering

The [VTK windowed sinc filter](https://vtk.org/doc/nightly/html/classvtkWindowedSincPolyDataFilter.html) approximates a low-pass response with a polynomial. Record passband and polynomial degree separately. Use coordinate normalization and check centroid and extent after restoring physical units. A very low degree can introduce scale or translation errors even when the intended smoothing is weak.

## G10 · Check closed volume and surface area separately

[VTK mass properties](https://vtk.org/doc/nightly/html/classvtkMassProperties.html) estimate enclosed volume by a discrete divergence calculation on a closed triangle surface. Verify closure and consistent winding first. Compare each eligible component separately and record area as well. Artificially closing a cropped structure makes a computable volume, but its missing extent remains unknown.

## G11 · Detect local folds and collisions

Use the [CGAL intersection predicates](https://doc.cgal.org/latest/Polygon_mesh_processing/group__PMP__intersection__grp.html) as a reference for separate checks of triangle self-intersections and crossings between distinct surfaces. Keep the offending face indices for inspection in Blender. Compare with pre-existing crossings and check the intermediate shape if a slider interpolates between two endpoints. Equal face counts alone cannot exclude a fold.

## G12 · Compare both directions of surface distance

The [CGAL distance guide](https://doc.cgal.org/latest/Polygon_mesh_processing/) distinguishes one-sided, symmetric and sampled estimates. Evaluate candidate-to-reference and reference-to-candidate distances to catch both added protrusions and lost ridges. Track displacement of corresponding indexed vertices separately. Report sampling and error bounds explicitly. Agreement with a baseline describes geometric change and cannot establish MRI accuracy.
