"""Match the selected square to icon thumbnails at several scales and positions."""
from __future__ import annotations

from typing import TYPE_CHECKING

from elden_rag.retrieval.icon_alignment import (
    appearance_scores,
    foreground_anchor,
    refine_selection,
    suppress_shading,
)

if TYPE_CHECKING:
    from numpy import ndarray


def _normalize(images: ndarray) -> ndarray:
    import numpy as np

    values = images.astype(np.float32, order="C")
    values -= values.mean(axis=(-3, -2), keepdims=True)
    flat = values.reshape(*values.shape[:-3], -1)
    flat /= np.maximum(np.linalg.norm(flat, axis=-1, keepdims=True), 1)
    return flat


def _window_scores(images: ndarray, size: int, query: ndarray) -> ndarray:
    """Score overlapping crops in bounded batches without changing reduction order."""
    import numpy as np

    windows = np.lib.stride_tricks.sliding_window_view(images, (size, size), axis=(1, 2))
    windows = windows.transpose(0, 1, 2, 4, 5, 3)
    scores = np.empty(windows.shape[:3], dtype=np.float32)
    # Limit the contiguous window copy to roughly 1 MiB per request.
    image_bytes = int(np.prod(windows.shape[1:])) * scores.itemsize
    batch_size = max(1, (1 << 20) // image_bytes)
    for start in range(0, len(images), batch_size):
        part = slice(start, start + batch_size)
        np.einsum("nijd,d->nij", _normalize(windows[part]), query, out=scores[part])
    return scores


def _compose(rgba: ndarray, background: ndarray | int) -> ndarray:
    rgb = rgba[..., :3].astype("float32")
    return rgb + (1 - rgba[..., 3:4].astype("float32") / 255) * background


def _top_allowed(scores: ndarray, allowed: list[int], limit: int) -> list[int]:
    import numpy as np

    ids = np.asarray(allowed, dtype=np.intp)
    return ids[np.argsort(-scores[ids], kind="stable")[:limit]].tolist()


def _luminance_probes(rgb: ndarray, level: float) -> tuple[dict[int, ndarray], ndarray]:
    """Probe off-centre crops and padded icons against the 8 by 8 luminance index."""
    import numpy as np

    crops: dict[int, ndarray] = {}
    probes = []
    for side in range(11, 20):
        axis = (np.arange(side)[:, None] + (np.arange(7) + 0.5) / 7) * (224 / side)
        ind = axis.astype(np.intp)
        patch = rgb[ind[:, :, None, None], ind[None, None, :, :]].mean(axis=(1, 3), dtype=np.float32)
        crops[side] = patch
        gray = patch.mean(axis=2)
        if side <= 16:
            edge = 16 - side
            gray = np.pad(gray, edge, constant_values=level)
        windows = np.lib.stride_tricks.sliding_window_view(gray, (16, 16))
        probes.append(windows.reshape(-1, 8, 2, 8, 2).mean(axis=(2, 4)).reshape(-1, 64))
    features = np.concatenate(probes)
    features -= features.mean(axis=1, keepdims=True)
    features /= np.maximum(np.linalg.norm(features, axis=1, keepdims=True), 1)
    return crops, features


def _coarse_anchors(batch: ndarray, crops: dict[int, ndarray]) -> tuple[ndarray, ndarray]:
    """Return full-resolution offsets, negative when the selection extends outside the icon."""
    import numpy as np

    best = np.full(len(batch), -1.0)
    anchors = np.zeros((len(batch), 3), dtype=np.intp)
    normalized = _normalize(batch)
    for size, patch in crops.items():
        if size <= 16:
            scores = _window_scores(batch, size, _normalize(patch))
        else:
            windows = np.lib.stride_tricks.sliding_window_view(patch, (16, 16), axis=(0, 1))
            scores = np.einsum("nd,ijd->nij", normalized, _normalize(windows.transpose(0, 1, 3, 4, 2)))
        top = scores.max(axis=(1, 2))
        y, x = np.unravel_index(scores.reshape(len(batch), -1).argmax(axis=1), scores.shape[1:])
        sign = 1 if size <= 16 else -1
        anchors[top > best] = np.column_stack((y * sign, x * sign, np.full_like(x, size)))[top > best] * 2
        best = np.maximum(best, top)
    return best, anchors


class IconMatcher:
    """Use a small fixed gallery for recall, then compare shifted crops of the best candidates."""

    def __init__(self, gallery: ndarray) -> None:
        import numpy as np

        self._gallery = gallery
        self._index = np.empty((len(gallery), 16 * 16 * 3), dtype=np.float32)
        self._luma = np.empty((len(gallery), 2, 64), dtype=np.float32)
        for start in range(0, len(gallery), 128):
            rgba = gallery[start:start + 128]
            mono = rgba.reshape(-1, 8, 4, 8, 4, 4).mean(axis=(2, 4), dtype=np.float32)
            index = self._luma[start:start + len(mono)]
            index[:, 0] = mono[..., :3].mean(axis=-1).reshape(-1, 64)
            index[:, 1] = mono[..., 3].reshape(-1, 64) / 255
            index -= index.mean(axis=2, keepdims=True)
            batch = _compose(rgba, 34).reshape(-1, 16, 2, 16, 2, 3)
            self._index[start:start + len(batch)] = _normalize(batch.mean(axis=(2, 4), dtype=np.float32))

    def match(self, pixels: bytes, allowed: list[int], *, threshold: float) -> dict[int, float]:
        """Check unscaled icons first; only ambiguous crops need geometric alignment."""
        import numpy as np

        if not allowed:
            return {}
        rgb = np.frombuffer(pixels, dtype=np.uint8).reshape(224, 224, 3)
        small = rgb.reshape(32, 7, 32, 7, 3).mean(axis=(1, 3), dtype=np.float32)
        if not np.ptp(small, axis=(0, 1)).any():
            return {}
        edge = np.concatenate((small[1], small[-2], small[2:-2, 1], small[2:-2, -2]))
        background = np.median(edge, axis=0).astype(np.float32)
        if np.mean(np.max(np.abs(edge - background), axis=1) < 20) < 0.35:
            background.fill(34)
        center = small.copy()
        center[[0, -1]] = background
        center[:, [0, -1]] = background
        visible = np.ones((1, 32, 32, 1), dtype=bool)
        visible[:, [0, -1]] = False
        visible[:, :, [0, -1]] = False
        extra: list[int] = []
        for pass_number in range(2):
            patch = center if pass_number == 0 else suppress_shading(center, background)
            probe = _normalize(patch.reshape(16, 2, 16, 2, 3).mean(axis=(1, 3)))
            coarse = np.einsum("nd,d->n", self._index, probe)
            selected = _top_allowed(coarse, allowed, 12)
            full = appearance_scores(self._gallery[selected], small[None], visible, background)
            if full.max() >= threshold:
                return {i: float(s) for i, s in zip(selected, full, strict=True) if s >= threshold}
            extra.extend(selected[:4])
        return self._aligned(rgb, small, background, allowed, threshold, extra)

    def _aligned(
        self, rgb: ndarray, small: ndarray, background: ndarray, allowed: list[int], threshold: float,
        extra: list[int],
    ) -> dict[int, float]:
        import numpy as np

        level = float(background.mean())
        crops, features = _luminance_probes(rgb, level)
        index = self._luma[:, 0] - self._luma[:, 1] * level
        index /= np.maximum(np.linalg.norm(index, axis=1, keepdims=True), 1)
        coarse = (index @ features.T).max(axis=1)
        selected = list(dict.fromkeys(_top_allowed(coarse, allowed, 32) + extra))
        batch = _compose(self._gallery[selected], background)
        batch = batch.reshape(-1, 16, 2, 16, 2, 3).mean(axis=(2, 4))
        best, anchors = _coarse_anchors(batch, crops)
        integral = rgb.astype(np.float32).cumsum(axis=0).cumsum(axis=1)
        integral = np.pad(integral, ((1, 0), (1, 0), (0, 0)))
        results = {}
        for rank, offset in enumerate(np.argsort(-best, kind="stable")[:5]):
            if best[offset] < 0.65:
                continue
            index = selected[offset]
            score = refine_selection(integral, self._gallery[index], anchors[offset], background)
            # Only retry strong candidates. Keep the same pixel-level verification
            # and acceptance threshold regardless of which estimate led to a match.
            if score < threshold and rank < 2 and best[offset] >= 0.85:
                alternate = foreground_anchor(small, self._gallery[index], background)
                if alternate is not None:
                    score = refine_selection(integral, self._gallery[index], alternate, background)
            if score >= threshold:
                results[index] = score
        return results

    def scores(self, pixels: bytes, allowed: list[int]) -> dict[int, float]:
        """Raw cosine diagnostic, retained for comparisons with the original crop algorithm."""
        import numpy as np

        if not allowed:
            return {}
        rgb = np.frombuffer(pixels, dtype=np.uint8).reshape(224, 224, 3)
        if np.all(rgb == rgb[0, 0]):
            return {}
        # Estimate uniform menu backgrounds from the perimeter only.
        border = np.concatenate((rgb[0], rgb[-1], rgb[1:-1, 0], rgb[1:-1, -1]))
        background = np.median(border, axis=0).astype(np.float32)
        if np.mean(np.max(np.abs(border - background), axis=1) < 5) < 0.35:
            background.fill(34)
        # Try several positions for an icon that was cropped off-centre.
        probes = []
        crops = {}
        for size in (32, 30, 28, 26, 24, 22):
            step = 224 / size
            axis = np.arange(size)[:, None]
            offsets = (np.arange(7) + 0.5) / 7
            indices = ((axis + offsets) * step).astype(np.intp)
            patch = rgb[indices[:, :, None, None], indices[None, None, :, :]].mean(axis=(1, 3), dtype=np.float32)
            crops[size] = _normalize(patch)
            if size in (32, 28, 24):
                side = size // 2
                small = patch.reshape(side, 2, side, 2, 3).mean(axis=(1, 3))
                for y in range(0, 17 - side, 2):
                    for x in range(0, 17 - side, 2):
                        probe = np.empty((16, 16, 3), dtype=np.float32)
                        probe[:] = background
                        probe[y:y + side, x:x + side] = small
                        probes.append(probe)
        features = _normalize(np.stack(probes))
        coarse = np.einsum("nd,kd->nk", self._index, features).max(axis=1)
        selected = sorted(allowed, key=coarse.__getitem__, reverse=True)[:12]
        batch = _compose(self._gallery[selected], background)
        return _match_crops(batch, selected, crops, features[0])


def _match_crops(
    batch: ndarray, selected: list[int], crops: dict[int, ndarray], full_query: ndarray,
) -> dict[int, float]:
    import numpy as np

    best = np.full(len(batch), -1.0)
    anchors = np.zeros((len(batch), 3), dtype=np.intp)
    for size, query in crops.items():
        scores = _window_scores(batch, size, query)
        top = scores.max(axis=(1, 2))
        y, x = np.unravel_index(scores.reshape(len(batch), -1).argmax(axis=1), scores.shape[1:])
        anchors[top > best] = np.column_stack((y, x, np.full_like(x, size)))[top > best]
        best = np.maximum(best, top)
    # Recheck subpixel shifts near the best integer windows.
    for i in best.argsort()[-3:]:
        best[i] = max(best[i], _refine(batch[i], anchors[i], full_query))
    return dict(zip(selected, best.tolist(), strict=True))


def _refine(image: ndarray, anchor: ndarray, query: ndarray) -> float:
    import numpy as np

    offsets = np.arange(-1, 1.01, 0.5, dtype=np.float32)
    y, x, size = np.meshgrid(anchor[0] + offsets, anchor[1] + offsets, anchor[2] + offsets, indexing="ij")
    valid = (y >= 0) & (x >= 0) & (x + size <= 32) & (y + size <= 32)
    axis = (np.arange(16, dtype=np.float32) + 0.5) / 16
    steps = axis * size[valid, None] - 0.5
    row = y[valid, None] + steps
    col = x[valid, None] + steps
    iy = row.astype(np.intp)[:, :, None]
    ix = col.astype(np.intp)[:, None, :]
    fy = (row % 1)[:, :, None, None]
    fx = (col % 1)[:, None, :, None]
    a = (1 - fx) * image[iy, ix] + fx * image[iy, ix + 1]
    b = (1 - fx) * image[iy + 1, ix] + fx * image[iy + 1, ix + 1]
    return float(np.einsum("nd,d->n", _normalize((1 - fy) * a + fy * b), query).max())
