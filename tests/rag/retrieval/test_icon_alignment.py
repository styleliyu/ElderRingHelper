"""Recover thin icons whose most correlated window contains only part of the blade."""
from __future__ import annotations

import numpy as np
import pytest

from elden_rag.retrieval.icon_alignment import foreground_anchor
from elden_rag.retrieval.icon_match import IconMatcher


def _blade(angle: int) -> np.ndarray:
    y, x = (np.indices((224, 224), dtype=np.float32) + 0.5) / 7 - 16
    theta = np.deg2rad(angle)
    along = np.cos(theta) * x - np.sin(theta) * y
    across = np.sin(theta) * x + np.cos(theta) * y
    rgba = np.zeros((224, 224, 4), dtype=np.uint8)
    rgba[(along > -9) & (along < 14) & (np.abs(across) < 0.7)] = [143, 124, 92, 255]
    rgba[(along > -14) & (along < -9) & (np.abs(across) < 0.55)] = [89, 65, 43, 255]
    rgba[(np.abs(along + 9) < 0.55) & (np.abs(across) < 2)] = [188, 130, 66, 255]
    return rgba


def _query(source: np.ndarray, side: int, x: int, y: int) -> bytes:
    axis = ((np.arange(224) + 0.5) * side / 224).astype(int)
    image = source[axis[:, None] + y, axis + x]
    return np.where(image[..., 3:] == 0, 34, image[..., :3]).astype(np.uint8).tobytes()


@pytest.mark.parametrize(
    ("angle", "side", "x", "y"),
    [(25, 213, 0, 0), (15, 209, 6, 9), (35, 199, 10, 20), (75, 200, 16, 4)],
)
def test_small_crops_recover_thin_blades_but_not_recolors(
    angle: int, side: int, x: int, y: int,
) -> None:
    source = _blade(angle)
    icon = source.reshape(32, 7, 32, 7, 4).mean(axis=(1, 3)).round().astype(np.uint8)
    recolored = icon.copy()
    recolored[..., :3] //= 2
    gallery = np.stack((recolored, icon[::-1], icon))
    gallery.flags.writeable = False
    matcher = IconMatcher(gallery)
    pixels = _query(source, side, x, y)
    assert list(matcher.match(pixels, [0, 1, 2], threshold=0.98)) == [2]
    assert matcher.match(pixels, [0, 1], threshold=0.98) == {}
    assert matcher.match(pixels, [0, 1, 2], threshold=1.0) == {}


def test_uninformative_or_incompatible_foregrounds_do_not_propose_an_alignment() -> None:
    background = np.full(3, 34, dtype=np.float32)
    observed = np.full((32, 32, 3), 34, dtype=np.float32)
    icon = np.zeros((32, 32, 4), dtype=np.uint8)
    icon[4:28, 12:16] = [180, 120, 40, 255]
    assert foreground_anchor(observed, icon, background) is None
    observed[10, 7] = 200
    assert foreground_anchor(observed, icon, background) is None
    observed[10:15, 7:10] = 200
    assert foreground_anchor(observed, icon, background) is None
