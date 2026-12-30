"""Bring the stacks of two exams into one frame and measure what each adds.

Two exams of one person share no frame: the person lay down twice. A rigid
move can match one rigid part, such as the sacrum. It cannot match the whole
body. The steps here are a coarse search over rotations and shifts on blurred
volumes, then a refinement on intersection bars, which compare measured pixels
with measured pixels and never interpolate between planes. The same bars then
say where the two exams still disagree, and the fusion trusts the second exam
less there.

This is a lab model for pictures. It carries no clinical validation.
"""

from dataclasses import replace

import numpy as np
import ortho_core as oc
import ortho_cross as ox
from scipy.ndimage import gaussian_filter, map_coordinates

# --------------------------------------------------------------- resampling


def corners(stack):
    n = np.array(stack.data.shape) - 1
    index = np.array([[i, j, k] for i in (0, n[0]) for j in (0, n[1]) for k in (0, n[2])])
    return index @ stack.affine[:3, :3].T + stack.affine[:3, 3]


def box(stacks, pitch):
    """A lattice along the world axes that covers every stack. Its origin is a multiple of `pitch`."""
    points = np.concatenate([corners(s) for s in stacks])
    low = np.floor(points.min(axis=0) / pitch) * pitch
    shape = np.ceil((points.max(axis=0) - low) / pitch).astype(int) + 1
    affine = np.diag([pitch, pitch, pitch, 1.0])
    affine[:3, 3] = low
    return oc.Grid(tuple(int(v) for v in shape), affine)


def sampled(stack, grid, blur=0.0):
    """Linear interpolation of a stack on a lattice, and where the stack covers it.

    `blur` is an in-plane Gaussian width in millimetres, applied first.
    """
    data = np.nan_to_num(stack.data.astype("f"))
    if blur > 0:
        sp = stack.spacing
        data = gaussian_filter(data, (blur / sp[0], blur / sp[1], 0))
    to_stack = np.linalg.inv(stack.affine) @ grid.affine
    index = np.stack(np.meshgrid(*[np.arange(n) for n in grid.shape], indexing="ij"), -1)
    q = index.reshape(-1, 3) @ to_stack[:3, :3].T + to_stack[:3, 3]
    top = np.array(stack.data.shape) - 1
    inside = ((q >= 0) & (q <= top)).all(axis=1)
    values = map_coordinates(data, q.T, order=1, mode="nearest")
    return np.where(inside, values, 0).reshape(grid.shape), inside.reshape(grid.shape)


def reached(stack, grid):
    """Which lattice nodes lie between the first and last pixel centres of a stack."""
    to_stack = (np.linalg.inv(stack.affine) @ grid.affine).astype("f")
    steps = np.ogrid[: grid.shape[0], : grid.shape[1], : grid.shape[2]]
    out = np.ones(grid.shape, bool)
    for row, top in zip(to_stack[:3], np.array(stack.data.shape) - 1, strict=True):
        q = row[0] * steps[0] + row[1] * steps[1] + row[2] * steps[2] + row[3]
        out &= (q >= 0) & (q <= top)
    return out


def on_plane(moving, fixed, plane, blur=0.0):
    """What `moving` shows where plane `plane` of `fixed` lies, on that plane's pixels."""
    shift = np.eye(4)
    shift[2, 3] = plane
    grid = oc.Grid((*fixed.data.shape[:2], 1), fixed.affine @ shift)
    values, inside = sampled(moving, grid, blur)
    return values[:, :, 0], inside[:, :, 0]


# ------------------------------------------------------------ coarse search


def _correlate(a, b, shape):
    """sum over p of a[p + s] * b[p] for every shift s, by Fourier transform."""
    axes = (0, 1, 2)
    fa = np.fft.rfftn(a, shape, axes)
    fb = np.fft.rfftn(b, shape, axes)
    return np.fft.irfftn(fa * np.conj(fb), shape, axes)


def masked_correlation(fixed, fixed_mask, moving, moving_mask, least):
    """Correlation coefficient over the overlap, for every whole-voxel shift.

    Returns the best shift of `moving` in voxels, its correlation and its
    overlap. Shifts with fewer than `least` shared voxels are not considered.
    """
    from scipy.fft import next_fast_len

    shape = [next_fast_len(int(a + b - 1)) for a, b in zip(fixed.shape, moving.shape, strict=True)]
    f = np.where(fixed_mask, fixed, 0).astype(float)
    m = np.where(moving_mask, moving, 0).astype(float)
    mf, mm = fixed_mask.astype(float), moving_mask.astype(float)
    count = np.maximum(_correlate(mf, mm, shape), 1e-9)
    sum_f, sum_m = _correlate(f, mm, shape), _correlate(mf, m, shape)
    cross = _correlate(f, m, shape) - sum_f * sum_m / count
    var_f = _correlate(f * f, mm, shape) - sum_f**2 / count
    var_m = _correlate(mf, m * m, shape) - sum_m**2 / count
    score = cross / np.sqrt(np.maximum(var_f * var_m, 1e-12))
    score[(count < least) | (var_f <= 1e-9) | (var_m <= 1e-9)] = -np.inf
    best = np.unravel_index(int(np.argmax(score)), score.shape)
    shift = np.array(
        [b - n if b >= f_n else b for b, n, f_n in zip(best, shape, fixed.shape, strict=True)]
    )
    return shift, float(score[best]), float(count[best])


def coarse(
    fixed, moving, pitch=3.0, tilts=(-15, -10, -5, 0, 5, 10, 15), turns=(-5, 0, 5), share=0.25
):
    """Rigid move of `moving` into the frame of `fixed`, to within a voxel or so.

    Try a small set of rotations about the centre of `moving`. For each, find
    the best shift by masked correlation. `tilts` are degrees about the
    left-right axis, where lying posture differs most. `turns` apply to the
    other two axes. At least `share` of the moving voxels must overlap.
    """
    target = box([fixed], pitch)
    f, f_mask = sampled(fixed, target, blur=pitch / 2)
    centre = corners(moving).mean(axis=0)
    best = (-np.inf, None, None)
    for tilt in tilts:
        for b in turns:
            for c in turns:
                turn = oc.rigid([*np.radians([tilt, b, c]), 0, 0, 0], centre)
                turned = moving.moved(turn)
                lattice = box([turned], pitch)
                m, m_mask = sampled(turned, lattice, blur=pitch / 2)
                shift, score, count = masked_correlation(f, f_mask, m, m_mask, share * m_mask.sum())
                if score > best[0]:
                    move = np.eye(4)
                    move[:3, 3] = target.affine[:3, 3] - lattice.affine[:3, 3] + pitch * shift
                    best = (score, move @ turn, count / m_mask.sum())
    return best[1], best[0], best[2]


# ----------------------------------------------------------- bars as a judge


def bar_table(fixed, moving, step=2.0, least=0.5):
    """Paired bars of every crossing pair, each scaled by its own stack's 99th percentile."""
    rows = []
    for f in fixed:
        for m in moving:
            if not ox.crosses(f, m, least):
                continue
            pairs = ox.bars(f, m, step=step)
            if len(pairs):
                pairs[:, 3] /= np.nanpercentile(f.data, 99)
                pairs[:, 4] /= np.nanpercentile(m.data, 99)
                rows.append(pairs)
    return np.concatenate(rows) if rows else np.zeros((0, 8))


def bar_score(pairs, where=None):
    """Correlation of the paired bars, and how many there are."""
    if where is not None:
        pairs = pairs[where(pairs[:, 5:8])]
    if len(pairs) < 50:
        return -1.0, len(pairs)
    return float(np.corrcoef(pairs[:, 3], pairs[:, 4])[0, 1]), len(pairs)


def refine(fixed, moving, start, step=2.0, where=None, reach=(0.03, 3.0), rounds=2, log=None):
    """Improve a rigid move by raising the correlation of the intersection bars.

    `fixed` and `moving` are lists of stacks. `where` may restrict the bars to
    a region of the fixed frame. The search is a pattern search in the six
    rigid parameters, about the centre of the bars found at the start. It
    refuses moves that lose more than a third of the bars.
    """
    first = bar_table(fixed, [m.moved(start) for m in moving], step)
    if where is not None:
        first = first[where(first[:, 5:8])]
    if len(first) < 50:
        raise ValueError("Too few intersection bars")
    centre = first[:, 5:8].mean(axis=0)
    floor = 2 * len(first) / 3

    def value(params):
        move = oc.rigid(params, centre) @ start
        score, count = bar_score(bar_table(fixed, [m.moved(move) for m in moving], step), where)
        return score if count >= floor else -1.0

    params = np.zeros(6)
    best = value(params)
    before = best
    spans = np.array([reach[0]] * 3 + [reach[1]] * 3)
    for _ in range(rounds):
        for scale in (1.0, 0.5, 0.25, 0.12):
            moved = True
            while moved:
                moved = False
                for axis in range(6):
                    for sign in (1, -1):
                        trial = params.copy()
                        trial[axis] += sign * scale * spans[axis]
                        score = value(trial)
                        if score > best + 1e-5:
                            best, params, moved = score, trial, True
                            break
            if log:
                log(f"    scale {scale} correlation {best:.4f}")
    return oc.rigid(params, centre) @ start, before, best


def bar_report(fixed, moving, step=1.0):
    """Agreement of two groups of stacks on their intersection bars."""
    out = {}
    for f in fixed:
        for m in moving:
            if not ox.crosses(f, m):
                continue
            scale = np.nanpercentile(f.data, 99)
            pairs = ox.bars(f, m, step=step)
            if len(pairs) < 50:
                continue
            pairs[:, 3:5] /= scale
            found = ox.agreement(pairs, floor=0.03)
            out[f"{f.name} x {m.name}"] = {
                k: found[k] for k in ("bars", "correlation", "robust_sd", "rms", "signal_sd")
            }
    return out


# ------------------------------------------------------------------- frames


def renamed(stacks, prefix, move=None, like=None):
    """Prefix stack names with an exam label, optionally moved and rescaled.

    `like` is a 99th percentile to match, so that gains start near one when two
    scanners use different number ranges.
    """
    out = {}
    for key, s in stacks.items():
        data = s.data
        if like is not None:
            data = data * (like / np.nanpercentile(s.data, 99))
        t = replace(s, name=f"{prefix}/{key}", data=data.astype("f"))
        out[t.name] = t if move is None else t.moved(move)
    return out


def tissue_window(stack, level=0.12):
    """In-plane index bounds of the rows and columns that hold tissue."""
    d = np.nan_to_num(stack.data)
    mean = d.mean(axis=2)
    keep = mean > level * np.percentile(d, 99)
    r, c = np.flatnonzero(keep.any(axis=1)), np.flatnonzero(keep.any(axis=0))
    return np.array([r.min(), c.min()]), np.array([r.max() + 1, c.max() + 1])


def covered(stack, planes, window, others, inset=0.0):
    """Which pixels of the given planes lie inside the slab of any other stack."""
    low, high = window
    index = np.stack(
        np.meshgrid(np.arange(low[0], high[0]), np.arange(low[1], high[1]), planes, indexing="ij"),
        -1,
    )
    world = index.reshape(-1, 3) @ stack.affine[:3, :3].T + stack.affine[:3, 3]
    out = np.zeros(len(world), bool)
    for other in others:
        inverse = np.linalg.inv(other.affine)
        q = world @ inverse[:3, :3].T + inverse[:3, 3]
        top = np.array(other.data.shape) - 1
        edge = inset / other.spacing
        out |= ((q >= edge) & (q <= top - edge)).all(axis=1)
    return out.reshape(index.shape[:3])


# -------------------------------------------------------------------- union


def extended(grid, stacks, steps_margin=2):
    """Lengthen a lattice along its last axis until it holds the given stacks."""
    inverse = np.linalg.inv(grid.affine)
    depth = np.concatenate([corners(s) @ inverse[:3, :3].T + inverse[:3, 3] for s in stacks])[:, 2]
    down = max(0, int(np.ceil(-depth.min())) + steps_margin)
    up = max(0, int(np.ceil(depth.max() - (grid.shape[2] - 1))) + steps_margin)
    shift = np.eye(4)
    shift[2, 3] = -down
    return oc.Grid(
        (grid.shape[0], grid.shape[1], grid.shape[2] + down + up), grid.affine @ shift
    ), down


def inside(stack, world, pad=0.5):
    """Whether world points fall in the slab a stack measured."""
    inverse = np.linalg.inv(stack.affine)
    q = world @ inverse[:3, :3].T + inverse[:3, 3]
    top = np.array(stack.data.shape) - 1
    reach = np.array([0.5, 0.5, pad * stack.thickness / stack.spacing[2]])
    return ((q >= -reach) & (q <= top + reach)).all(axis=1)


def _world(stack, index):
    return index @ stack.affine[:3, :3].T + stack.affine[:3, 3]


def guest_order(stacks, reference, names):
    """Put first the guest stack that crosses the home reference with the most planes."""
    crossing = [n for n in names if ox.crosses(stacks[reference], stacks[n])]
    if not crossing:
        raise ValueError("No guest stack crosses the home reference")
    first = max(crossing, key=lambda n: stacks[n].data.shape[2])
    return first, [n for n in names if n != first]


def prepare(
    stacks, home, guests, steps=4, hidden=(), window=None, margin=4, extend=True, doubt=1.0
):
    """Blocks of a union model: one home exam and guest exams already moved into its frame.

    `home` is (reference name, other names of the same exam). `guests` maps an
    exam label to (inner reference name, other names). The home reference fixes
    the lattice and the number range. With `extend` the lattice grows along its
    last axis to hold the guests.

    A guest exam is tied to the home reference by one number, the robust slope
    of their shared bars. Inside the guest exam every other stack is tied to
    the inner reference by its own bars, as in the single-exam model. The error
    of a guest pixel adds three terms: thermal noise, the bar error inside its
    own exam and, only where the home reference measured, the local bar error
    between the two exams times `doubt`. Where only the guest measured, nothing
    contradicts it and it is trusted as in its own exam.

    `hidden` lists withheld planes of the home reference, or maps stack names
    to their withheld planes.

    The bar error between exams comes from a posture that differs smoothly, so
    neighbouring guest pixels are wrong together and a sum of independent
    errors understates it. `doubt` above one makes up for that. A very large
    value leaves the home exam alone wherever its reference measured.
    """
    reference, own = home
    ref = stacks[reference]
    window = tissue_window(ref) if window is None else window
    low, high = window
    names = [reference, *own, *[n for g in guests.values() for n in (g[0], *g[1])]]
    masked = {k: stacks[k] for k in names}
    for k, planes in (hidden if isinstance(hidden, dict) else {reference: hidden}).items():
        if len(planes):
            data = stacks[k].data.copy()
            data[:, :, list(planes)] = np.nan
            masked[k] = replace(stacks[k], data=data)
    retained = masked[reference].data[low[0] : high[0], low[1] : high[1]]
    retained = retained[:, :, np.isfinite(retained).all(axis=(0, 1))]
    lo, hi = np.percentile(retained, [0.25, 99.8])
    unit = float(hi - lo)
    small = {}
    for k, s in masked.items():
        d = oc.deinterpolate(s, oc.acquired_matrix(stacks[k].data))
        small[k] = replace(d, data=d.data / unit)
    sref = small[reference]
    ratio = np.array(sref.data.shape[:2]) / np.array(ref.data.shape[:2])
    top = np.array(sref.data.shape[:2]) - 1
    g_low = np.maximum(0, np.floor(low * ratio).astype(int) - margin)
    g_high = np.minimum(top, np.ceil((high - 1) * ratio).astype(int) + margin)
    inner = oc.grid_on(sref, g_low, g_high, steps)
    grid, down = inner, 0
    if extend and guests:
        grid, down = extended(inner, [small[n] for g in guests.values() for n in (g[0], *g[1])])

    blocks = [oc.observe(sref, grid, degree=0)]
    for k in own:
        b = oc.observe(small[k], grid)
        pairs = ox.bars(sref, small[k], step=1.0)
        b.coefficient, at_bars = ox.shading(pairs, small[k])
        b.gain = np.clip(b.basis @ b.coefficient, 0.2, 5).astype("f")
        b.frozen = True
        local = ox.disagreement(pairs, at_bars)(_world(small[k], b.index)) * b.gain
        b.sigma = np.sqrt(b.sigma**2 + local**2).astype("f")
        blocks.append(b)

    start = np.zeros(grid.shape, "f")
    filled = np.zeros(grid.shape, bool)
    start[:, :, down : down + inner.shape[2]] = oc.linear_start(sref, inner)
    edge = int(np.ceil(0.5 * sref.thickness / sref.spacing[2] * steps))
    filled[:, :, down + edge : down + inner.shape[2] - edge] = True
    # The prior is stiff along the plane normal of the stack that leads at each node:
    # the home reference on its own lattice, elsewhere the first guest stack that measured.
    lead = np.full(grid.shape, 2, np.int8)
    leader, leaders = np.full(grid.shape, -1, np.int8), []
    led = np.zeros(grid.shape, bool)
    led[:, :, down : down + inner.shape[2]] = True
    notes = {}
    for label, (first, others) in guests.items():
        g0 = small[first]
        slope = ox.agreement(ox.bars(sref, g0, step=1.0))["slope"]
        # Bars between the home reference and every crossing guest stack, in home units.
        points, residual, shade, within = [], [], {}, {}
        for k in (first, *others):
            s = small[k]
            if k != first:
                pairs = ox.bars(g0, s, step=1.0)
                shade[k], at_bars = ox.shading(pairs, s)
                within[k] = ox.disagreement(pairs, at_bars)
            if not ox.crosses(sref, s):
                continue
            pairs = ox.bars(sref, s, step=1.0)
            if not len(pairs):
                continue
            gain = slope
            if k != first:
                index = (pairs[:, 5:8] - s.affine[:3, 3]) @ np.linalg.inv(s.affine[:3, :3]).T
                gain = slope * np.clip(oc.polynomial(index, s.data.shape, 2) @ shade[k], 0.2, 5)
            points.append(pairs[:, 5:8])
            residual.append(pairs[:, 4] / gain - pairs[:, 3])
        points, residual = np.concatenate(points), np.concatenate(residual)
        between = ox.scale_field(points, residual)
        notes[label] = {
            "slope": float(slope),
            "bars": len(residual),
            "between_exams_sd": float(1.4826 * np.median(np.abs(residual - np.median(residual)))),
        }
        for k in (first, *others):
            s = small[k]
            b = oc.observe(s, grid, degree=0 if k == first else 2)
            world = _world(s, b.index)
            cross = doubt * np.where(inside(ref, world), between(world), 0.0)
            if k == first:
                b.gain = np.full(len(b.y), slope, "f")
                b.sigma = np.sqrt(b.sigma**2 + (slope * cross) ** 2).astype("f")
            else:
                b.coefficient = shade[k] * slope
                shading = np.clip(b.basis @ shade[k], 0.2, 5)
                b.gain = (slope * shading).astype("f")
                b.sigma = np.sqrt(
                    b.sigma**2 + (shading * within[k](world)) ** 2 + (b.gain * cross) ** 2
                ).astype("f")
            b.frozen = True
            blocks.append(b)
        # Where the home reference did not measure, start from the guest's inner reference.
        values, there = sampled(filled_in(g0), grid)
        use = there & ~filled
        start[use] = values[use] / slope
        filled |= there
        for k in (first, *others):
            there = reached(small[k], grid)
            normal = np.linalg.inv(grid.affine[:3, :3]) @ small[k].affine[:3, 2]
            lead[there & ~led] = int(np.argmax(np.abs(normal * grid.spacing)))
            leader[there & ~led] = len(leaders)
            leaders.append(k)
            led |= there
    return {
        "small": small,
        "grid": grid,
        "blocks": blocks,
        "unit": unit,
        "start": start,
        "notes": notes,
        "down": down,
        "lead": lead,
        "leader": leader,
        "leaders": leaders,
        "home": slice(down, down + inner.shape[2]),
    }


def filled_in(stack):
    """Withheld planes replaced by the mean of their finite neighbours, for a starting field."""
    gone = np.flatnonzero(~np.isfinite(stack.data).all(axis=(0, 1)))
    if not len(gone):
        return stack
    kept = np.flatnonzero(np.isfinite(stack.data).all(axis=(0, 1)))
    data = stack.data.copy()
    for k in gone:
        near = [kept[kept < k][-1:], kept[kept > k][:1]]
        data[:, :, k] = np.mean([stack.data[:, :, n[0]] for n in near if len(n)], axis=0)
    return replace(stack, data=data)


def prior_weights(lead, scale, axes):
    """Edge precisions of a Gaussian prior whose stiff lattice axis changes from node to node.

    `axes` is the single-exam metric, whose largest entry belongs to the plane
    normal of the reference. Each node gives that entry to its own leading axis.
    """
    low, high = min(axes) / scale**2, max(axes) / scale**2
    weights = np.full((3, *lead.shape), low, "f")
    for axis in range(3):
        weights[axis][lead == axis] = high
    return weights


def support(blocks, grid, exams):
    """One bit per exam: which lattice nodes each exam's pixels touch."""
    seen = np.zeros(grid.size, np.uint8)
    for b in blocks:
        bit = exams.index(b.name.split("/")[0])
        seen |= ((b.at @ np.ones(b.a.shape[0], "f")) > 1e-3).astype(np.uint8) << bit
    return seen.reshape(grid.shape)
