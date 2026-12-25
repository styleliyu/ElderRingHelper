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


def _gallery() -> np.ndarray:
    gallery = np.zeros((4, 32, 32, 4), dtype=np.uint8)
    gallery[0, 3:21, 11:16] = (150, 128, 73, 255)
    gallery[0, 20:23, 6:21] = (209, 159, 120, 255)
    gallery[0, 23:29, 12:15] = (89, 74, 30, 255)
    gallery[1] = gallery[0, ::-1]
    gallery[2, 7:26, 9:22] = (95, 180, 120, 255)
    gallery[3] = gallery[0]
    gallery[3, :, :, :3] //= 2
    gallery.flags.writeable = False
    return gallery


@pytest.mark.parametrize("mode", ["padding", "border", "light_gradient", "offset"])
def test_verified_match_handles_menu_edges_without_promoting_wrong_color(mode: str) -> None:
    gallery = _gallery()
    y, x = np.indices((32, 32))
    background = np.full((32, 32, 3), 34, dtype=np.float32)
    if mode in {"light_gradient", "border"}:
        background += (1.3 * x + y - 22)[..., None]
    image = icon_match._compose(gallery[0], background).astype(np.uint8)
    if mode == "padding":
        image = np.pad(image, ((1, 3), (3, 1), (0, 0)), constant_values=34)
    elif mode == "border":
        image[[0, -1]] = (210, 180, 130)
        image[:, [0, -1]] = (210, 180, 130)
    elif mode == "offset":
        image = image[1:27, 4:30]
    ix = np.floor((np.arange(224) + 0.5) * len(image) / 224).astype(int)
    query = image[ix[:, None], ix].tobytes()
    matcher = icon_match.IconMatcher(gallery)
    hits = matcher.match(query, [2, 3, 1, 0], threshold=0.98)
    assert list(hits) == [0]
    assert matcher.match(query, [2, 3, 1], threshold=0.98) == {}


def test_verified_match_never_invents_a_candidate_on_empty_or_flat_queries() -> None:
    matcher = icon_match.IconMatcher(_gallery())
    assert matcher.match(bytes(224 * 224 * 3), [0, 1], threshold=0.98) == {}
    assert matcher.match(bytes(224 * 224 * 3), [], threshold=0.98) == {}
