"""The fit must keep independent controls and the full L0 origin."""
from __future__ import annotations

import numpy as np
import pytest

pytestmark = pytest.mark.synthetic_contract


@pytest.fixture
def alignment():
    pytest.importorskip("PIL.Image")
    from scripts import calibrate_wiki_basemap

    return calibrate_wiki_basemap


@pytest.fixture
def sample(alignment):
    generator = np.random.default_rng(256)
    image = alignment.Image.fromarray(generator.integers(0, 256, (368, 426), dtype=np.uint8)).resize((1704, 1472))
    points = []
    for x in (432, 659, 907, 1126, 1257):
        for y in (437, 714, 916, 1041):
            crop = image.crop((x - 384, y - 384, x + 384, y + 384))
            points.append((x + 3035, y + 1864, crop.resize((512, 512))))
    return image, points


def test_crop_origin_is_recovered_at_full_resolution(alignment, sample) -> None:
    image, positions = sample
    frame, report = alignment.calibrate(image, positions)
    assert frame == {"origin_x": 3035, "origin_y": 1864, "scale": 1}
    assert report["fit_count"] == report["fit_agreement"] == 10
    assert report["holdout"] == report["same_pixel"] == 10


def test_inconsistent_reference_sets_do_not_produce_a_map(alignment, sample) -> None:
    image, positions = sample
    with pytest.raises(ValueError, match="insufficient"):
        alignment.calibrate(image, positions[:7])
    with pytest.raises(ValueError, match="translation"):
        alignment.calibrate(image, [(x + i * 5, y, ref) for i, (x, y, ref) in enumerate(positions)])


def test_fitted_centres_must_generalize_to_controls(alignment, sample) -> None:
    image, positions = sample
    order = sorted(positions, key=lambda p: -float(alignment._details(p[2].reduce(5)).std()))
    wrong = order[:10] + [(x, y + 31, crop) for x, y, crop in order[10:]]
    with pytest.raises(ValueError, match="held-out"):
        alignment.calibrate(image, wrong)
