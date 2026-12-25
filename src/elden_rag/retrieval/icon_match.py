"""Match the selected square to icon thumbnails at several scales and positions."""
from __future__ import annotations

from typing import TYPE_CHECKING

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


class IconMatcher:
    """Use a small fixed gallery for recall, then compare shifted crops of the best candidates."""

    def __init__(self, gallery: ndarray) -> None:
        import numpy as np

        self._gallery = gallery
        self._index = np.empty((len(gallery), 16 * 16 * 3), dtype=np.float32)
        for start in range(0, len(gallery), 128):
            batch = _compose(gallery[start:start + 128], 34).reshape(-1, 16, 2, 16, 2, 3)
            self._index[start:start + len(batch)] = _normalize(batch.mean(axis=(2, 4), dtype=np.float32))

    def scores(self, pixels: bytes, allowed: list[int]) -> dict[int, float]:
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
