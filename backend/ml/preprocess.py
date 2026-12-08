"""
Local image validation, quality assessment, and preprocessing for DermaScan AI.

Performs 100% offline image validation, OpenCV-based quality inspection (blur,
brightness, contrast, resolution, aspect ratio), and EfficientNet-B0 input
normalization (224x224, ImageNet mean/std).
"""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
from typing import Any, Dict, List, Tuple, Union

from PIL import Image, ImageOps, UnidentifiedImageError

class _FloatTuple(tuple):
    """Lightweight float tuple with `.tolist()` compatibility (avoids eager numpy import)."""

    def tolist(self) -> List[float]:
        return list(self)


IMAGE_SIZE = 224
IMAGENET_MEAN = _FloatTuple((0.485, 0.456, 0.406))
IMAGENET_STD = _FloatTuple((0.229, 0.224, 0.225))


class InvalidImageError(ValueError):
    """Raised when an uploaded file is not a valid supported image."""


def load_and_validate_image(source: Union[bytes, str, Path]) -> Image.Image:
    """
    Safely decode an image from bytes or path, verify integrity, apply EXIF
    orientation, and convert to 3-channel RGB.
    """
    try:
        if isinstance(source, (str, Path)):
            img = Image.open(source)
        else:
            img = Image.open(BytesIO(source))
        img.verify()

        # Re-open after verify() because PIL closes/exhausts the file pointer
        if isinstance(source, (str, Path)):
            img = Image.open(source)
        else:
            img = Image.open(BytesIO(source))

        if img.format not in {"JPEG", "PNG", "JPG", "WEBP"}:
            raise InvalidImageError(
                f"Unsupported image format '{img.format}'. Only JPG, JPEG, PNG, and WEBP images are accepted."
            )

        img = ImageOps.exif_transpose(img)
        rgb = img.convert("RGB")
        return rgb
    except InvalidImageError:
        raise
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise InvalidImageError(
            "The uploaded file could not be decoded as a valid JPG or PNG image."
        ) from exc


def assess_image_quality(pil_image: Image.Image) -> Dict[str, Any]:
    """
    Evaluate uploaded skin image quality locally using OpenCV.

    Checks:
      - Spatial resolution (width x height)
      - Sharpness / blur via Laplacian variance on a standardized 256x256 grayscale map
      - Exposure / brightness (mean luminance)
      - Dynamic range / contrast (luminance standard deviation)
      - Extreme aspect ratios

    Returns a structured dict with:
      - status: "good" | "warning" | "unsuitable"
      - is_suitable: bool
      - warnings: list[str]
      - metrics: dict of quantitative measurements
    """
    import cv2
    import numpy as np

    width, height = pil_image.size
    rgb_np = np.array(pil_image, dtype=np.uint8)
    gray_full = cv2.cvtColor(rgb_np, cv2.COLOR_RGB2GRAY)

    # Standardize to 256x256 so blur variance threshold is resolution-independent
    gray_std = cv2.resize(gray_full, (256, 256), interpolation=cv2.INTER_AREA)
    laplacian_var = float(cv2.Laplacian(gray_std, cv2.CV_64F).var())

    brightness_mean = float(np.mean(gray_full))
    contrast_std = float(np.std(gray_full))
    aspect_ratio = float(max(width, height) / max(1, min(width, height)))

    # Overexposed/underexposed pixel fractions
    dark_fraction = float(np.mean(gray_full < 20))
    bright_fraction = float(np.mean(gray_full > 245))

    warnings: List[str] = []
    severe_issues = 0

    # 1. Resolution check
    if min(width, height) < 64:
        warnings.append(
            f"Image resolution is critically low ({width}x{height}px). Capture a clearer close-up image (>= 224x224px)."
        )
        severe_issues += 1
    elif min(width, height) < 150:
        warnings.append(
            f"Image resolution is low ({width}x{height}px), which may reduce fine-detail visibility."
        )

    # 2. Sharpness / blur check
    if laplacian_var < 12.0:
        warnings.append(
            f"Image is severely blurry or lacks texture detail (sharpness score: {laplacian_var:.1f}). Retake in sharper focus."
        )
        severe_issues += 1
    elif laplacian_var < 35.0:
        warnings.append(
            f"Image appears moderately blurry or softly focused (sharpness score: {laplacian_var:.1f})."
        )

    # 3. Brightness check
    if brightness_mean < 32.0:
        warnings.append(
            f"Image is too dark for reliable analysis (brightness: {brightness_mean:.1f}/255). Use bright, even lighting."
        )
        severe_issues += 1
    elif brightness_mean < 55.0:
        warnings.append(
            f"Image lighting is dim (brightness: {brightness_mean:.1f}/255). Better illumination is recommended."
        )
    elif brightness_mean > 235.0:
        warnings.append(
            f"Image is severely overexposed or washed out (brightness: {brightness_mean:.1f}/255). Avoid direct flash glare."
        )
        severe_issues += 1
    elif brightness_mean > 218.0:
        warnings.append(
            f"Image may be slightly overexposed (brightness: {brightness_mean:.1f}/255)."
        )

    # 4. Contrast / uniform image check
    if contrast_std < 8.0:
        warnings.append(
            f"Image has almost no visual contrast (std: {contrast_std:.1f}) and may be blank or occluded."
        )
        severe_issues += 1
    elif contrast_std < 18.0:
        warnings.append(
            f"Low image contrast detected (std: {contrast_std:.1f}), which can obscure lesion borders."
        )

    # 5. Aspect ratio check
    if aspect_ratio > 2.5:
        warnings.append(
            f"Unusual aspect ratio ({width}x{height}). Center and crop closely around the skin lesion."
        )

    if severe_issues > 0:
        status = "unsuitable"
        is_suitable = False
    elif warnings:
        status = "warning"
        is_suitable = True
    else:
        status = "good"
        is_suitable = True

    return {
        "status": status,
        "is_suitable": is_suitable,
        "warnings": warnings,
        "metrics": {
            "width": width,
            "height": height,
            "sharpness_laplacian_var": round(laplacian_var, 2),
            "brightness_mean": round(brightness_mean, 2),
            "contrast_std": round(contrast_std, 2),
            "aspect_ratio": round(aspect_ratio, 2),
            "dark_pixel_ratio": round(dark_fraction, 4),
            "bright_pixel_ratio": round(bright_fraction, 4),
        },
    }


def analyze_skin_surface(pil_image: Image.Image) -> Dict[str, Any]:
    """
    Evaluate whether an image shows uniform, unremarkable bare human skin
    (covering Fitzpatrick I–VI skin tones) with no visible focal pigmented
    lesion, dark spot, crust, or erythematous rash.

    Used to prevent clear close-up photos of normal healthy skin (e.g., arm,
    forearm, cheek, hand, leg) from being falsely rejected as blurry/low-contrast
    or out-of-distribution simply because healthy skin has smooth uniform texture.
    """
    import cv2
    import numpy as np

    width, height = pil_image.size
    rgb_224 = np.array(pil_image.resize((224, 224), Image.Resampling.BILINEAR), dtype=np.uint8)
    gray_224 = cv2.cvtColor(rgb_224, cv2.COLOR_RGB2GRAY)
    brightness_mean = float(np.mean(gray_224))
    contrast_std = float(np.std(gray_224))
    laplacian_var = float(cv2.Laplacian(gray_224, cv2.CV_64F).var())

    ycrcb = cv2.cvtColor(rgb_224, cv2.COLOR_RGB2YCrCb)
    Y, Cr, Cb = ycrcb[..., 0], ycrcb[..., 1], ycrcb[..., 2]
    # Broad Fitzpatrick I–VI skin gamut in YCrCb
    skin_mask = (Y >= 35) & (Y <= 245) & (Cr >= 130) & (Cr <= 180) & (Cb >= 75) & (Cb <= 135)
    skin_ratio = float(np.mean(skin_mask))

    lab = cv2.cvtColor(rgb_224, cv2.COLOR_RGB2LAB).astype(np.float32)
    if skin_ratio >= 0.45:
        sample_lab = lab[skin_mask]
    else:
        sample_lab = lab.reshape(-1, 3)

    med = np.median(sample_lab, axis=0)
    dist = np.linalg.norm(sample_lab - med, axis=1)
    p95_lab = float(np.percentile(dist, 95))
    p99_lab = float(np.percentile(dist, 99))

    a_ch = sample_lab[:, 1]
    a_spread = float(np.percentile(a_ch, 97) - np.percentile(a_ch, 50))
    L_ch = sample_lab[:, 0]
    dark_delta = float(np.percentile(L_ch, 50) - np.percentile(L_ch, 3))

    # Strict criteria so real lesions (high p99_lab / dark_delta / redness),
    # severely blurred images (lap < 3.5), blank canvases (std < 3.5), dark/bright
    # photos, and non-skin photos (low skin_ratio) NEVER satisfy this check.
    is_uniform_healthy_skin = bool(
        min(width, height) >= 96
        and 42.0 <= brightness_mean <= 232.0
        and laplacian_var >= 3.5
        and contrast_std >= 3.5
        and skin_ratio >= 0.60
        and p95_lab <= 22.0
        and p99_lab <= 30.0
        and a_spread <= 7.5
        and dark_delta <= 22.0
    )

    # Also evaluate the centered 58% square region (handles normal arm/hand/wrist photos
    # captured with room/wall background visible around the edges).
    # Real skin lesions sit in the center and show strong local color/darkness/redness contrast.
    c_side = int(min(width, height) * 0.58)
    cx, cy = width // 2, height // 2
    center_pil = pil_image.crop((
        max(0, cx - c_side // 2),
        max(0, cy - c_side // 2),
        min(width, cx + c_side // 2),
        min(height, cy + c_side // 2),
    ))
    c_rgb = np.array(center_pil.resize((160, 160), Image.Resampling.BILINEAR), dtype=np.uint8)
    c_gray = cv2.cvtColor(c_rgb, cv2.COLOR_RGB2GRAY)
    c_bright = float(np.mean(c_gray))
    c_std = float(np.std(c_gray))
    c_lap = float(cv2.Laplacian(c_gray, cv2.CV_64F).var())
    c_ycrcb = cv2.cvtColor(c_rgb, cv2.COLOR_RGB2YCrCb)
    cY, cCr, cCb = c_ycrcb[..., 0], c_ycrcb[..., 1], c_ycrcb[..., 2]
    c_mask = (cY >= 35) & (cY <= 245) & (cCr >= 130) & (cCr <= 180) & (cCb >= 75) & (cCb <= 135)
    c_skin_ratio = float(np.mean(c_mask))
    c_lab = cv2.cvtColor(c_rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    c_sample = c_lab[c_mask] if c_skin_ratio >= 0.70 else c_lab.reshape(-1, 3)
    c_med = np.median(c_sample, axis=0)
    c_dist = np.linalg.norm(c_sample - c_med, axis=1)
    c_p95 = float(np.percentile(c_dist, 95))
    c_p99 = float(np.percentile(c_dist, 99))
    c_a_spread = float(np.percentile(c_sample[:, 1], 97) - np.percentile(c_sample[:, 1], 50))
    c_dark_delta = float(np.percentile(c_sample[:, 0], 50) - np.percentile(c_sample[:, 0], 3))

    center_is_uniform_healthy_skin = bool(
        min(width, height) >= 96
        and 42.0 <= c_bright <= 232.0
        and c_lap >= 3.5
        and c_std >= 3.5
        and c_skin_ratio >= 0.85
        and c_p95 <= 20.0
        and c_p99 <= 28.0
        and c_a_spread <= 6.5
        and c_dark_delta <= 20.0
    )

    return {
        "is_uniform_healthy_skin": is_uniform_healthy_skin,
        "center_is_uniform_healthy_skin": center_is_uniform_healthy_skin,
        "skin_ratio": round(skin_ratio, 4),
        "center_skin_ratio": round(c_skin_ratio, 4),
        "p95_lab": round(p95_lab, 2),
        "p99_lab": round(p99_lab, 2),
        "center_p95_lab": round(c_p95, 2),
        "center_p99_lab": round(c_p99, 2),
        "a_spread": round(a_spread, 2),
        "dark_delta": round(dark_delta, 2),
        "laplacian_224": round(laplacian_var, 2),
    }


def preprocess_for_model(pil_image: Image.Image, image_size: int = IMAGE_SIZE) -> Tuple[Any, Any]:
    """
    Resize and normalize an RGB PIL image for EfficientNet-B0 inference.

    Returns:
      - input_tensor: float32 tensor of shape (1, 3, image_size, image_size)
      - resized_rgb: uint8 numpy array of shape (image_size, image_size, 3) for Grad-CAM overlay
    """
    import numpy as np
    import torch

    mean = np.array(IMAGENET_MEAN, dtype=np.float32)
    std = np.array(IMAGENET_STD, dtype=np.float32)

    resized = pil_image.resize((image_size, image_size), Image.Resampling.BILINEAR)
    resized_rgb = np.array(resized, dtype=np.uint8)

    img_float = resized_rgb.astype(np.float32) / 255.0
    normalized = (img_float - mean) / std
    chw = np.transpose(normalized, (2, 0, 1))
    tensor = torch.from_numpy(chw).unsqueeze(0).float()
    return tensor, resized_rgb
