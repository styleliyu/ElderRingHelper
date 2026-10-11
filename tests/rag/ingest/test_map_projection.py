import pytest

from elden_rag.ingest.map_projection import project_landmark


def anchor(gz=39, z=0):
    return dict(srcAreaNo=32, srcGridXNo=7, srcGridZNo=0, isBasePoint=1,
                srcPosX=0, srcPosY=0, srcPosZ=0, dstAreaNo=60,
                dstGridXNo=46, dstGridZNo=gz, dstPosX=0, dstPosY=0, dstPosZ=z)


def test_equivalent_anchors_preserve_landmark_and_layer():
    result = project_landmark(32, 7, 0, dict(x=62.05, y=150.63, z=48.65), [anchor(), anchor(40, -256)])
    assert result["pixel_x"] == pytest.approx(4798.05)
    assert result["pixel_y"] == pytest.approx(6479.35)
    assert result["area"] == 60
    assert project_landmark(61, 48, 41, dict(x=0, y=0, z=0), [])["area"] == 61


def test_ambiguous_or_missing_anchors_do_not_guess():
    xyz = dict(x=0, y=0, z=0)
    assert project_landmark(32, 7, 0, xyz, []) is None
    assert project_landmark(32, 7, 0, xyz, [anchor(), anchor(40, 0)]) is None
    with pytest.raises(ValueError, match="non-finite"):
        project_landmark(60, 40, 40, dict(x=float("nan"), y=0, z=0), [])
