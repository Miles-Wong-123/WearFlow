from io import BytesIO

import cv2
import numpy as np
import pytest
from PIL import Image

from backend.services.preview import make_layer


def png(pixels):
    out = BytesIO()
    Image.fromarray(pixels).save(out, format='PNG')
    return out.getvalue()


def test_registration_preserves_reference_canvas_face_and_lower_body():
    rng = np.random.default_rng(5)
    base = rng.integers(55, 160, (500, 320, 3), dtype=np.uint8)
    worn = base.copy()
    worn[140:235, 95:225] = [30, 55, 210]
    moved = cv2.warpAffine(worn, np.float32([[1, 0, 7], [0, 1, 9]]), (320, 500))
    layer = np.asarray(Image.open(BytesIO(make_layer(png(base), png(moved), 'top'))))
    assert layer.shape == (500, 320, 4)
    assert layer[165, 110].tolist() == [30, 55, 210, 255]
    assert not layer[:65, :, 3].any()
    assert not layer[370:, :, 3].any()


def test_unusable_registration_fails_without_publishing_a_layer():
    blank = png(np.full((300, 200, 3), 255, np.uint8))
    with pytest.raises(ValueError, match='对齐'):
        make_layer(blank, blank, 'bottom')
