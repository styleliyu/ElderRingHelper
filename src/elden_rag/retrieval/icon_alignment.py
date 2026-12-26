"""Verify a crop against premultiplied gallery pixels in the gallery's coordinate system."""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from numpy import ndarray


def _box(values: ndarray, radius: int) -> ndarray:
    import numpy as np

    pad = ((0, 0), (radius + 1, radius), (radius + 1, radius), (0, 0))
    total = np.pad(values, pad).cumsum(axis=1).cumsum(axis=2)
    w = radius * 2 + 1
    return total[:, w:, w:] - total[:, w:, :-w] - total[:, :-w, w:] + total[:, :-w, :-w]


def suppress_shading(patch: ndarray, background: ndarray) -> ndarray:
    """Remove low-frequency lighting for small, faint foregrounds during recall."""
    return patch - _box(patch[None] - background, 4)[0] / 81


def foreground_anchor(observed: ndarray, rgba: ndarray, background: ndarray) -> ndarray | None:
    """Estimate a second alignment from foreground centroids and radial spread."""
    import numpy as np

    # A short segment of a thin blade can outscore the entire blade in a sliding
    # window. Integrating contrast over the full icon also accounts for its ends.
    reference = rgba[..., :3] - rgba[..., 3:4].astype(np.float32) / 255 * background
    weights = np.abs(np.stack((observed - background, reference))).sum(axis=-1)
    mass = weights.sum(axis=(1, 2))
    if np.any(mass < 1):
        return None
    axis = np.arange(32, dtype=np.float32) + 0.5
    profiles = np.stack((weights.sum(axis=2), weights.sum(axis=1)), axis=1) / mass[:, None, None]
    centers = profiles @ axis
    variances = (profiles * (axis - centers[..., None]) ** 2).sum(axis=(1, 2))
    if np.any(variances < 1):
        return None
    scale = np.sqrt(variances[1] / variances[0])
    side = 32 * scale
    if not 22 <= side <= 38:
        return None
    origin = centers[1] - centers[0] * scale
    # Allow one pixel of estimation error beyond the original probe grid.
    if np.any(origin < min(0, 32 - side) - 1) or np.any(origin > max(0, 32 - side) + 1):
        return None
    return np.array([*origin, side], dtype=np.float32)


def appearance_scores(
    gallery: ndarray, observed: ndarray, visible: ndarray, background: ndarray,
) -> ndarray:
    """Estimate slow background variation only through the transparent part of the template."""
    import numpy as np

    transparency = 1 - gallery[..., 3:4].astype(np.float32) / 255
    reference = gallery[..., :3] + transparency * background
    error = observed - reference
    weights = transparency * visible
    drift = _box(error * weights, 4) / (_box(weights * transparency, 4) + 1)
    error -= transparency * np.clip(drift, -42, 42)
    residual = (error * error).mean(axis=-1, keepdims=True) * visible
    contrast = reference - background
    signal = ((contrast * contrast) * visible).sum(axis=(1, 2, 3)) / 3
    # Stray high-contrast patches distinguish different emblems on near-identical silhouettes.
    patch_loss = _box(residual, 1).max(axis=(1, 2, 3)) / 9
    loss = (residual * (1 - 0.9 * transparency)).sum(axis=(1, 2, 3))
    coverage = ((1 - transparency) * visible).sum(axis=(1, 2, 3))
    relative = loss / np.maximum(2 * signal, 2 * coverage * 25 ** 2 + 1)
    absolute = loss / np.maximum(coverage * 5000, 1)
    penalty = np.maximum(np.maximum(relative, absolute), patch_loss / 8450)
    return np.where((coverage > 5) & (signal > 1000), 1 - penalty, -1)


def _project(integral: ndarray, offsets: ndarray) -> tuple[ndarray, ndarray]:
    """Integrate each complete reference pixel over the original selection, including fractional edges."""
    import numpy as np

    step = 224 / offsets[:, 2:]
    axis = np.arange(33, dtype=np.float32)
    y = (axis - offsets[:, :1]) * step
    x = (axis - offsets[:, 1:2]) * step
    valid = ((y[:, :-1] >= 0) & (y[:, 1:] <= 224))[:, :, None]
    valid = valid & ((x[:, :-1] >= 0) & (x[:, 1:] <= 224))[:, None, :]
    y = y.clip(0, 224)
    x = x.clip(0, 224)
    iy = y.astype(np.intp).clip(max=223)[:, :, None]
    ix = x.astype(np.intp).clip(max=223)[:, None, :]
    fy = (y[:, :, None] - iy)[..., None]
    fx = (x[:, None, :] - ix)[..., None]
    # Gather contiguous RGB triples once per corner, instead of broadcasting two index arrays.
    index = iy * integral.shape[1] + ix
    flat = integral.reshape(-1, 3)
    a = (1 - fx) * flat.take(index, axis=0) + fx * flat.take(index + 1, axis=0)
    index += integral.shape[1]
    b = (1 - fx) * flat.take(index, axis=0) + fx * flat.take(index + 1, axis=0)
    full = (1 - fy) * a + fy * b
    area = full[:, 1:, 1:] - full[:, :-1, 1:] - full[:, 1:, :-1] + full[:, :-1, :-1]
    return (area / (step ** 2)[:, :, None, None]).astype(np.float32), valid[..., None]


def refine_selection(
    integral: ndarray, rgba: ndarray, anchor: ndarray, background: ndarray,
) -> float:
    """Jointly refine origin and size, using only pixels supported by the selection."""
    import numpy as np

    predicted = rgba[..., :3] + (1 - rgba[..., 3:4].astype(np.float32) / 255) * background
    steps = np.vstack((np.zeros(3), np.eye(3), -np.eye(3))).astype(np.float32)
    current = anchor.astype(np.float32)
    for scale in (0.6, 0.35, 0.15, 0.08):
        observed, visible = _project(integral, current + steps * scale)
        mask = visible.all(axis=0)
        jacobian = ((observed[1:4] - observed[4:]) * mask).reshape(3, -1) / (2 * scale)
        residual = (predicted - observed[0]).ravel()
        gram = jacobian @ jacobian.T
        gram.flat[::4] += max(1.0, float(gram.trace()) * 1e-5)
        adjustment = np.linalg.solve(gram, jacobian @ residual).clip(-1, 1)
        current += adjustment
        if np.max(np.abs(adjustment)) < 0.015:
            break
    observed, visible = _project(integral, current[None])
    return float(appearance_scores(rgba[None], observed, visible, background)[0])
