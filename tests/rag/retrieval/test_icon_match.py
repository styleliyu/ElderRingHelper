"""Crop scoring must preserve candidate order without materializing the whole batch."""
from __future__ import annotations

import numpy as np
import pytest

from elden_rag.retrieval import icon_match


@pytest.mark.parametrize("size", [32, 30, 28, 26, 24, 22])
def test_window_scores_match_dense_reference_without_mutating_images(size: int) -> None:
    rng = np.random.default_rng(904)
    images = rng.uniform(0, 255, (4, 32, 32, 3)).astype(np.float32)
    images[0] = 34
    images[2] = images[1]
    images.flags.writeable = False
    query = icon_match._normalize(images[1, :size, :size])
    windows = np.lib.stride_tricks.sliding_window_view(images, (size, size), axis=(1, 2))
    windows = windows.transpose(0, 1, 2, 4, 5, 3)
    values = windows.astype(np.float32)
    values -= values.mean(axis=(-3, -2), keepdims=True)
    flat = values.reshape(*values.shape[:-3], -1)
    unit = flat / np.maximum(np.linalg.norm(flat, axis=-1, keepdims=True), 1)
    expected = np.einsum("nijd,d->nij", unit, query)

    actual = icon_match._window_scores(images, size, query)
    np.testing.assert_array_equal(actual, expected)
    assert not actual[0].any()
    np.testing.assert_array_equal(actual[1], actual[2])


def test_crop_ties_preserve_allowed_order_and_do_not_mutate_gallery() -> None:
    rng = np.random.default_rng(2052)
    icon = rng.integers(0, 256, (32, 32, 4), dtype=np.uint8)
    icon[..., 3] = 255
    gallery = np.repeat(icon[None], 16, axis=0)
    gallery.flags.writeable = False
    matcher = icon_match.IconMatcher(gallery)
    pixels = icon[..., :3].repeat(7, axis=0).repeat(7, axis=1).tobytes()
    allowed = list(range(15, 0, -1))
    first = matcher.scores(pixels, allowed)
    assert list(first) == allowed[:12]
    assert first == matcher.scores(pixels, allowed)
    assert matcher.scores(pixels, []) == {}
    assert matcher.scores(bytes(len(pixels)), allowed) == {}


def test_empty_window_batch_preserves_output_shape() -> None:
    images = np.empty((0, 32, 32, 3), dtype=np.float32)
    query = np.zeros(22 * 22 * 3, dtype=np.float32)
    assert icon_match._window_scores(images, 22, query).shape == (0, 11, 11)
