import numpy as np


def analyze_image_manipulation(image_path: str, software_tag: str = None) -> dict:
    """
    Performs OpenCV-based image forensics to detect signs of potential
    editing, splicing, or localized manipulation:
      1. Error Level Analysis (ELA) via JPEG recompression residual variance
      2. Block-wise Laplacian noise/sharpness consistency
      3. Software metadata cross-check
    Returns explainable indicators and warnings without claiming definitive proof.
    """
    try:
        import cv2
    except ImportError:
        return {
            "status": "UNAVAILABLE",
            "manipulation_score": 0,
            "ela_mean": None,
            "ela_block_cv": None,
            "noise_inconsistency_ratio": None,
            "warnings": [],
            "explanation": "OpenCV forensics library unavailable; manipulation analysis skipped.",
            "risk_points": 0,
        }

    img = cv2.imread(image_path)
    if img is None:
        return {
            "status": "UNAVAILABLE",
            "manipulation_score": 0,
            "ela_mean": None,
            "ela_block_cv": None,
            "noise_inconsistency_ratio": None,
            "warnings": ["Image could not be decoded by OpenCV for pixel forensics."],
            "explanation": "Pixel forensic decoding unavailable for this image format.",
            "risk_points": 5,
        }

    h, w = img.shape[:2]
    warnings = []
    score = 0

    # 1. Error Level Analysis (ELA)
    ok, encoded = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
    ela_mean = 0.0
    ela_block_cv = 0.0
    if ok:
        recompressed = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
        diff = cv2.absdiff(img, recompressed).astype(np.float32)
        ela_gray = np.mean(diff, axis=2)
        ela_mean = float(np.mean(ela_gray))

        # Split ELA map into 4x4 blocks to inspect spatial inconsistency
        bh, bw = max(h // 4, 1), max(w // 4, 1)
        block_means = []
        for r in range(4):
            for c in range(4):
                patch = ela_gray[r * bh : (r + 1) * bh, c * bw : (c + 1) * bw]
                if patch.size > 0:
                    block_means.append(float(np.mean(patch)))
        if block_means and np.mean(block_means) > 0.2:
            ela_block_cv = float(np.std(block_means) / (np.mean(block_means) + 1e-6))

        if ela_block_cv > 0.75 and ela_mean > 2.0:
            score += 30
            warnings.append(
                f"Elevated spatial Error Level Analysis (ELA) variance ({ela_block_cv:.2f}), which can indicate localized image splicing or overlaid elements."
            )
        elif ela_mean > 12.0:
            score += 20
            warnings.append(
                f"High JPEG re-compression residual (ELA mean {ela_mean:.2f}), suggesting heavy re-saving or post-processing."
            )

    # 2. Block-wise Noise / Sharpness Consistency (Laplacian Variance)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    bh, bw = max(h // 4, 1), max(w // 4, 1)
    lap_vars = []
    for r in range(4):
        for c in range(4):
            patch = gray[r * bh : (r + 1) * bh, c * bw : (c + 1) * bw]
            if patch.size > 16:
                lap_vars.append(float(cv2.Laplacian(patch, cv2.CV_64F).var()))

    noise_ratio = 0.0
    if lap_vars:
        median_var = float(np.median(lap_vars))
        max_var = float(np.max(lap_vars))
        if median_var > 1.0:
            noise_ratio = max_var / median_var
        if noise_ratio > 12.0 and np.mean(lap_vars) > 5.0:
            score += 25
            warnings.append(
                f"Strong local sharpness/noise inconsistency across image regions (ratio {noise_ratio:.1f}x), consistent with selective blurring, cloning, or compositing."
            )

    # 3. Very small / ultra-low resolution check (thumbnail or heavily cropped/edited)
    if h < 180 or w < 180:
        score += 15
        warnings.append(
            f"Unusually low resolution ({w}x{h}px), limiting forensic reliability."
        )

    # 4. Editing software tag cross-check
    if software_tag:
        sw_lower = str(software_tag).lower()
        editing_tools = ["photoshop", "gimp", "lightroom", "canva", "snapseed", "picsart", "pixlr", "adobe"]
        if any(tool in sw_lower for tool in editing_tools):
            score += 25
            warnings.append(
                f"EXIF Software tag indicates image editing software ('{software_tag}')."
            )

    score = min(score, 100)
    if score >= 35:
        status = "SUSPICIOUS_PATTERNS"
        risk_points = 30
        explanation = " ".join(warnings)
    elif warnings:
        status = "MINOR_WARNINGS"
        risk_points = 15
        explanation = " ".join(warnings)
    else:
        status = "CLEAN"
        risk_points = 0
        explanation = (
            f"No strong manipulation anomalies detected (ELA mean: {ela_mean:.2f}, "
            f"ELA spatial CV: {ela_block_cv:.2f}, Laplacian noise ratio: {noise_ratio:.1f}x)."
        )

    return {
        "status": status,
        "manipulation_score": score,
        "ela_mean": round(ela_mean, 3),
        "ela_block_cv": round(ela_block_cv, 3),
        "noise_inconsistency_ratio": round(noise_ratio, 2),
        "resolution": f"{w}x{h}",
        "warnings": warnings,
        "explanation": explanation,
        "risk_points": risk_points,
    }
