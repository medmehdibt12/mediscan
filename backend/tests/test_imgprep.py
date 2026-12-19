import cv2
import numpy as np

from app.imgprep import deskew, estimate_skew


def test_deskew_redresse_une_image_inclinee():
    img = np.full((400, 600, 3), 255, np.uint8)
    for i, y in enumerate(range(60, 360, 50)):
        cv2.putText(img, f"Doliprane 1000mg {i} comprimes", (20, y),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 0), 2)
    M = cv2.getRotationMatrix2D((300, 200), 3, 1.0)
    tilted = cv2.warpAffine(img, M, (600, 400), borderValue=(255, 255, 255))
    assert abs(estimate_skew(tilted)) > 1.5
    assert abs(estimate_skew(deskew(tilted))) <= 0.5