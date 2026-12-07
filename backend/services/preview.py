"""Register a single-item try-on to its reference pose and extract a transparent layer."""
from io import BytesIO

import cv2
import numpy as np
from PIL import Image

# Vertical windows on the fixed, front-facing full-body references. They overlap
# to retain long hems and cuffs. The actual mask follows the changed pixels.
WINDOWS = {'top': (.14, .74), 'bottom': (.39, .96), 'shoes': (.77, 1.)}


def registered(reference, worn, slot):
    height, width = reference.shape[:2]
    worn = cv2.resize(worn, (width, height), interpolation=cv2.INTER_AREA)
    start, end = WINDOWS[slot]
    anchor = np.full((height, width), 255, np.uint8)
    anchor[int(height*start):int(height*end)] = 0
    detector = cv2.SIFT_create(nfeatures=2400, contrastThreshold=.015)
    dest, ddesc = detector.detectAndCompute(cv2.cvtColor(reference, cv2.COLOR_RGB2GRAY), anchor)
    src, sdesc = detector.detectAndCompute(cv2.cvtColor(worn, cv2.COLOR_RGB2GRAY), None)
    error = ValueError('穿着图与模特姿势差异较大，无法可靠对齐。')
    if sdesc is None or ddesc is None or len(src) < 2:
        raise error
    matches = cv2.BFMatcher().knnMatch(ddesc, sdesc, k=2)
    good = [first for first, second in matches if first.distance < .77*second.distance]
    if len(good) < 6:
        raise error
    before = np.float32([src[m.trainIdx].pt for m in good])
    after = np.float32([dest[m.queryIdx].pt for m in good])
    transform, inliers = cv2.estimateAffine2D(before, after, ransacReprojThreshold=max(2.5, width*.006))
    if transform is None or inliers.sum() < 6:
        raise error
    scale = np.linalg.svd(transform[:, :2], compute_uv=False)
    if (min(scale) < .65 or max(scale) > 1.5 or np.linalg.det(transform[:, :2]) <= 0
            or abs(transform[0, 2]) > .30*width or abs(transform[1, 2]) > .30*height):
        raise error
    return cv2.warpAffine(worn, transform, (width, height), borderMode=cv2.BORDER_REPLICATE)


def refine_hem(mask, worn):
    """Remove the unchanged trousers from a top's lower edge while keeping long ties."""
    h, w = mask.shape
    # The central chest of both fixed frontal references supplies fabric colours.
    # Keep the upper changes (including uncovered skin); classify the overlap at the waist.
    seeds = np.zeros_like(mask)
    seeds[int(.26*h):int(.36*h), int(.46*w):int(.54*w)] = 1
    seeds &= (mask > 0).astype(np.uint8)
    if cv2.countNonZero(seeds) < 32:
        return mask
    labels = np.where(mask > 0, cv2.GC_PR_FGD, cv2.GC_BGD).astype(np.uint8)
    waist = round(.39*h)
    labels[waist:] = np.where(mask[waist:] > 0, cv2.GC_PR_BGD, cv2.GC_BGD)
    labels[seeds > 0] = cv2.GC_FGD
    cv2.grabCut(worn, labels, None, np.zeros((1, 65)), np.zeros((1, 65)), 3, cv2.GC_INIT_WITH_MASK)
    garment = np.isin(labels, [cv2.GC_FGD, cv2.GC_PR_FGD]).astype(np.uint8)*255
    mask[waist:] = garment[waist:]
    return mask


def make_layer(reference_bytes, worn_bytes, slot):
    with Image.open(BytesIO(reference_bytes)) as photo:
        reference = np.asarray(photo.convert('RGB'))
    with Image.open(BytesIO(worn_bytes)) as photo:
        worn = registered(reference, np.asarray(photo.convert('RGB')), slot)
    h, w = reference.shape[:2]
    start, end = WINDOWS[slot]
    base_lab = cv2.cvtColor(reference, cv2.COLOR_RGB2LAB)
    worn_lab = cv2.cvtColor(worn, cv2.COLOR_RGB2LAB)
    diff = cv2.absdiff(base_lab, worn_lab).max(axis=2)
    # Compensate for studio lighting differences using the background on each scanline.
    margin = max(1, w//10)
    noise = np.median(np.hstack((diff[:, :margin], diff[:, -margin:])), axis=1)
    mask = np.uint8(diff > np.maximum(18, noise[:, None]+12))*255
    mask[:int(start*h)] = mask[int(end*h):] = 0
    mask[:, :margin] = mask[:, -margin:] = 0
    radius = max(3, round(w*.012) | 1)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (radius, radius))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    mask.fill(0)
    for contour in contours:
        if cv2.contourArea(contour) >= w*h*.0008:
            cv2.drawContours(mask, [contour], -1, 255, cv2.FILLED)
    if slot == 'top':
        mask = refine_hem(mask, worn)
    if cv2.countNonZero(mask) < w*h*.002:
        raise ValueError('无法从穿着图中提取清晰的衣物区域。')
    rgba = Image.fromarray(worn)
    rgba.putalpha(Image.fromarray(cv2.GaussianBlur(mask, (3, 3), .65)))
    stream = BytesIO()
    rgba.paste((0, 0, 0, 0), mask=rgba.getchannel('A').point(lambda a: 255 if a == 0 else 0))
    rgba.save(stream, format='PNG')
    return stream.getvalue()
