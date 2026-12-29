"""Two synthetic reconstruction experiments on a shared, fixed pilot volume.

Empirical Bayes shrinkage background: https://pmc.ncbi.nlm.nih.gov/articles/PMC10751020/
Nonlocal regularization background: https://pmc.ncbi.nlm.nih.gov/articles/PMC3969882/
These recipes use different priors and solvers from the cited papers.
"""

from itertools import product

import numpy as np
from scipy.ndimage import uniform_filter
from scipy.special import softmax


def _responsibilities(z, log_mass, mean, variance):
    """Marginal component probabilities under additive Gaussian pseudo-noise."""
    logits = log_mass - 0.5 * (np.log(variance) + (z - mean) ** 2 / variance)
    return softmax(logits, axis=0)


def _fit(pilot, noise2):
    """Estimate four free means and marginal variances by constrained EM."""
    # Evenly spaced order statistics bound fit cost without a spatial sampling grid.
    z = np.sort(pilot.ravel())
    z = z[np.linspace(0, z.size - 1, min(z.size, 8192), dtype=int)].astype(float)
    low, high = np.quantile(z, [0.05, 0.95])
    mean = low + (high - low) * np.array([[0], [0.33], [0.67], [1]])
    variance = noise2 + ((high - low) * np.array([[0.04], [0.22], [0.22], [0.04]])) ** 2
    mass = np.full_like(mean, 0.25)
    for _ in range(10):
        weight = _responsibilities(z, np.log(mass), mean, variance)
        count = np.maximum(weight.sum(axis=1, keepdims=True), 1.0e-8)
        mean = (weight * z).sum(axis=1, keepdims=True) / count
        observed = (weight * (z - mean) ** 2).sum(axis=1, keepdims=True) / count
        variance = np.maximum(observed, noise2)
        mass = count / count.sum()
    return tuple(a.astype("f").reshape(-1, 1, 1, 1) for a in (mass, mean, variance))


def _posterior(z, log_prior, mean, variance, noise2):
    """Posterior mean and total variance of the latent scalar given a pseudo-observation."""
    responsibility = _responsibilities(z, log_prior, mean, variance)
    # variance = latent component variance + noise2.
    gain = noise2 / variance
    offset = gain * (mean - z)
    shift = (responsibility * offset).sum(axis=0)
    within = noise2 * (1 - gain)
    total = (responsibility * (within + (offset - shift) ** 2)).sum(axis=0)
    return z + shift, total


def mixture(p):
    """Alternate a data correction and damped local empirical Bayes shrinkage.

    Fit the mixture once. Pool soft memberships in a 3x3x3 window with a
    global fallback. Variance is conditional on the Gaussian surrogate and
    the fitted parameters, not calibrated uncertainty in a reconstruction.
    """
    # The pilot has already been denoised. Use a smaller surrogate noise
    # scale than the measured one and attenuate shrinkage near transitions.
    noise2 = max(0.005, 0.16 * float(p.sigma)) ** 2
    mass, mean, variance = _fit(p.pilot, noise2)
    soft = _responsibilities(p.pilot, np.log(mass), mean, variance)
    local = uniform_filter(soft, size=(1, 3, 3, 3))
    log_prior = np.log(0.9 * np.maximum(local, 0) + 0.1 * mass)
    x = p.pilot
    activity = np.maximum(0, uniform_filter(x * x, size=3) - uniform_filter(x, size=3) ** 2)
    damping = 0.8 / (1 + activity / 0.04**2)
    for _ in range(5):
        z = x - (0.04 / p.bound) * p.gradient(x)
        estimate, uncertainty = _posterior(z, log_prior, mean, variance, noise2)
        rate = damping / (1 + uncertainty / noise2)
        x = np.clip(z + rate * (estimate - z), -0.08, 1.08)
    return x


def _graph(p):
    """Undirected patch graph over face, diagonal and longer axial offsets."""
    offsets = [d for d in product((-1, 0, 1), repeat=3) if d > (0, 0, 0) and 0 in d]
    offsets.extend(tuple(k * v) for v in np.eye(3, dtype=int) for k in (2, 4))
    scale = max(0.025, 0.65 * float(p.sigma))
    degree = np.zeros_like(p.pilot)
    edges = []
    for delta in offsets:
        if any(abs(d) >= n for d, n in zip(delta, p.pilot.shape)):
            continue
        a = tuple(slice(max(0, -d), -d if d > 0 else None) for d in delta)
        b = tuple(slice(max(0, d), d if d < 0 else None) for d in delta)
        # Reflect the difference field only within valid overlap. Never wrap faces.
        difference2 = (p.pilot[a] - p.pilot[b]) ** 2
        patch = uniform_filter(difference2, size=3)
        distance = np.linalg.norm(np.multiply(delta, p.spacing)) / np.median(p.spacing)
        weight = np.exp(-(patch + 0.5 * difference2) / (2 * scale**2))
        weight *= np.exp(-(distance**2) / 18)
        degree[a] += weight
        degree[b] += weight
        edges.append((a, b, weight))
    # Symmetric normalization keeps all row sums <= 1, including at boundaries.
    for a, b, weight in edges:
        weight /= np.maximum(1, np.maximum(degree[a], degree[b]))
    return edges


def _laplacian(x, edges):
    gradient = np.zeros_like(x)
    for a, b, weight in edges:
        flow = weight * (x[a] - x[b])
        gradient[a] += flow
        gradient[b] -= flow
    return gradient


def nonlocal_graph(p):
    """Projected descent on data/bound + strength/2 times the graph Dirichlet sum."""
    edges = _graph(p)
    strength = 20
    # The graph Laplacian has spectral norm <= twice the maximum degree.
    step = 1 / (1 + 2 * strength)
    x = p.pilot
    for _ in range(6):
        gradient = p.gradient(x) / p.bound + strength * _laplacian(x, edges)
        x = np.clip(x - step * gradient, -0.08, 1.08)
    return x


MODELS = {"mixture": mixture, "nonlocal": nonlocal_graph}
