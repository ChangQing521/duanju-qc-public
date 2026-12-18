from unittest.mock import MagicMock, patch

from qc.video import check_video_specs


def _mock_cv2_with_capture(fps: float, width: int, height: int) -> MagicMock:
    mock_cv2 = MagicMock()
    mock_cv2.CAP_PROP_FPS = 5
    mock_cv2.CAP_PROP_FRAME_WIDTH = 3
    mock_cv2.CAP_PROP_FRAME_HEIGHT = 4
    capture = MagicMock()
    capture.isOpened.return_value = True
    capture.get.side_effect = lambda prop: {
        5: fps,
        3: float(width),
        4: float(height),
    }.get(prop, 0)
    mock_cv2.VideoCapture.return_value = capture
    return mock_cv2


@patch("qc.video._get_cv2")
def test_check_video_specs_pass(mock_import):
    mock_import.return_value = _mock_cv2_with_capture(25.0, 1080, 1920)

    result = check_video_specs("test.mp4")

    assert result["pass"] is True
    assert result["fps"] == 25.0
    assert result["width"] == 1080
    assert result["height"] == 1920
    assert result["issues"] == []


@patch("qc.video._get_cv2")
def test_check_video_specs_wrong_fps(mock_import):
    mock_import.return_value = _mock_cv2_with_capture(30.0, 1080, 1920)

    result = check_video_specs("test.mp4")

    assert result["pass"] is False
    assert result["fps"] == 30.0
    assert len(result["issues"]) == 1
    assert "帧率" in result["issues"][0]


@patch("qc.video._get_cv2")
def test_check_video_specs_wrong_resolution(mock_import):
    mock_import.return_value = _mock_cv2_with_capture(25.0, 720, 1280)

    result = check_video_specs("test.mp4")

    assert result["pass"] is False
    assert result["width"] == 720
    assert result["height"] == 1280
    assert len(result["issues"]) == 1
    assert "分辨率" in result["issues"][0]


@patch("qc.video._get_cv2")
def test_check_video_specs_landscape_passes(mock_import):
    mock_import.return_value = _mock_cv2_with_capture(25.0, 1920, 1080)

    result = check_video_specs("test.mp4")

    assert result["pass"] is True
    assert result["width"] == 1920
    assert result["height"] == 1080
    assert len(result["issues"]) == 0


@patch("qc.video._get_cv2")
def test_check_video_specs_both_wrong(mock_import):
    mock_import.return_value = _mock_cv2_with_capture(30.0, 720, 1280)

    result = check_video_specs("test.mp4")

    assert result["pass"] is False
    assert len(result["issues"]) == 2
