import os
from typing import Optional
import numpy as np
from PIL import Image

AI_GENERATOR_SOFTWARE_KEYWORDS = [
    "midjourney", "dall-e", "dalle", "stable diffusion", "stablediffusion",
    "automatic1111", "comfyui", "firefly", "adobe firefly", "leonardo",
    "bing image", "imagen", "sdxl", "sd 1.5", "flux", "ideogram", "recraft",
    "playground", "playgroundai", "craiyon", "nightcafe", "artbreeder",
    "deepai", "dezgo", "starryai", "dreamstudio", "lexica", "openart",
    "getimg", "huggingface", "diffusers", "ai image", "ai-generated",
    "generated image", "ai art", "wombo", "boring", "canva ai",
]


def _has_ai_generator_software_tag(metadata_info: Optional[dict] = None) -> bool:
    if not metadata_info:
        return False
    software = (metadata_info.get("software") or "").lower()
    return any(keyword in software for keyword in AI_GENERATOR_SOFTWARE_KEYWORDS)

_CACHED_MODEL = None
_CACHED_PROCESSOR = None
_CACHED_MODEL_NAME = None


def _load_pretrained_detector(model_name: str, allow_download: bool = False):
    """
    Lazily loads a pretrained PyTorch AI-image-detection model from HuggingFace cache
    (or downloads if AI_DETECTOR_ALLOW_DOWNLOAD=true). Returns (processor, model) or (None, None).
    """
    global _CACHED_MODEL, _CACHED_PROCESSOR, _CACHED_MODEL_NAME
    if _CACHED_MODEL is not None and _CACHED_MODEL_NAME == model_name:
        return _CACHED_PROCESSOR, _CACHED_MODEL

    try:
        from transformers import AutoImageProcessor, AutoModelForImageClassification
        processor = AutoImageProcessor.from_pretrained(
            model_name, local_files_only=not allow_download
        )
        model = AutoModelForImageClassification.from_pretrained(
            model_name, local_files_only=not allow_download
        )
        model.eval()
        _CACHED_PROCESSOR = processor
        _CACHED_MODEL = model
        _CACHED_MODEL_NAME = model_name
        return processor, model
    except Exception:
        return None, None


def _spectral_torch_analysis(img: Image.Image, metadata_info: Optional[dict] = None) -> dict:
    """
    PyTorch tensor & 2D-FFT frequency-domain analysis combined with metadata signals.
    Evaluates:
      - High-frequency vs mid-frequency energy ratio (via torch.fft.fft2)
      - Local pixel-gradient smoothness / synthetic uniformity
      - Camera EXIF presence & AI generator software tags
    """
    import torch

    rgb = img.convert("RGB").resize((256, 256))
    arr = np.asarray(rgb, dtype=np.float32) / 255.0
    tensor = torch.from_numpy(arr).permute(2, 0, 1)  # (3, 256, 256)
    gray = tensor.mean(dim=0)  # (256, 256)

    # 2D FFT spectral energy distribution
    fft = torch.fft.fftshift(torch.fft.fft2(gray))
    mag = torch.log1p(torch.abs(fft))
    h, w = mag.shape
    cy, cx = h // 2, w // 2
    yy, xx = torch.meshgrid(
        torch.arange(h, dtype=torch.float32) - cy,
        torch.arange(w, dtype=torch.float32) - cx,
        indexing="ij",
    )
    radius = torch.sqrt(yy ** 2 + xx ** 2)

    mid_band = mag[(radius >= 16) & (radius < 64)].mean().item()
    high_band = mag[radius >= 64].mean().item()
    hf_ratio = high_band / (mid_band + 1e-6)

    # Local sensor-noise residual via 3x3 smoothing difference
    smooth = torch.nn.functional.avg_pool2d(
        gray.unsqueeze(0).unsqueeze(0), kernel_size=3, stride=1, padding=1
    ).squeeze()
    noise_residual_std = torch.std(gray - smooth).item()

    # Color channel correlation & opponent colorfulness (synthetic graphics often decorrelate channels)
    r_flat = tensor[0].flatten()
    g_flat = tensor[1].flatten()
    b_flat = tensor[2].flatten()

    def _corr(a, b):
        val = float(torch.corrcoef(torch.stack([a, b]))[0, 1].item())
        return 0.0 if np.isnan(val) else val

    rg_corr = _corr(r_flat, g_flat)
    rb_corr = _corr(r_flat, b_flat)
    gb_corr = _corr(g_flat, b_flat)
    min_channel_corr = min(rg_corr, rb_corr, gb_corr)

    rg_opponent = tensor[0] - tensor[1]
    yb_opponent = 0.5 * (tensor[0] + tensor[1]) - tensor[2]
    colorfulness = float(torch.sqrt(
        rg_opponent.std() ** 2
        + yb_opponent.std() ** 2
        + (rg_opponent.mean() ** 2 + yb_opponent.mean() ** 2) * 0.3
    ).item())

    # Compute probabilistic AI-generation likelihood score (0-100)
    ai_score = 18.0
    reasons = []

    if noise_residual_std < 0.008:
        ai_score += 28.0
        reasons.append(
            f"Unusually smooth pixel noise residual ({noise_residual_std:.4f}), lacking natural camera sensor grain."
        )
    elif noise_residual_std > 0.015:
        reasons.append(
            f"Natural high-frequency sensor noise residual detected ({noise_residual_std:.4f})."
        )

    if hf_ratio < 0.42:
        ai_score += 20.0
        reasons.append(
            f"Steep high-frequency spectral drop-off in 2D FFT (ratio {hf_ratio:.2f}), sometimes seen in diffusion-generated textures."
        )
    else:
        reasons.append(
            f"Balanced 2D FFT high-frequency spectrum (ratio {hf_ratio:.2f})."
        )

    if min_channel_corr < 0.80 and colorfulness > 0.12:
        ai_score += 32.0
        reasons.append(
            f"Low RGB channel correlation (min {min_channel_corr:.2f}) with elevated colorfulness ({colorfulness:.2f}), typical of AI-rendered or synthetic graphics."
        )
    elif min_channel_corr < 0.88 and colorfulness > 0.12:
        ai_score += 20.0
        reasons.append(
            f"Reduced RGB channel correlation (min {min_channel_corr:.2f}) with elevated colorfulness ({colorfulness:.2f}), sometimes seen in generated images."
        )
    elif colorfulness > 0.22 and min_channel_corr < 0.94:
        ai_score += 12.0
        reasons.append(
            f"High colorfulness ({colorfulness:.2f}) with weaker channel correlation ({min_channel_corr:.2f}), a possible synthetic-image cue."
        )
    else:
        reasons.append(
            f"Natural RGB channel correlation (min {min_channel_corr:.2f}) and colorfulness ({colorfulness:.2f})."
        )

    ai_generator_tag_detected = False
    if metadata_info:
        sw = (metadata_info.get("software") or "").lower()
        ai_generator_tag_detected = any(k in sw for k in AI_GENERATOR_SOFTWARE_KEYWORDS)
        if ai_generator_tag_detected:
            ai_score += 40.0
            reasons.append(
                f"Metadata software tag explicitly references an AI generator ('{metadata_info.get('software')}')."
            )
        elif metadata_info.get("camera_make") or metadata_info.get("camera_model"):
            ai_score -= 8.0
            reasons.append(
                f"Camera hardware metadata present ({metadata_info.get('camera_make') or ''} {metadata_info.get('camera_model') or ''}).".strip()
            )
        elif metadata_info.get("metadata_status") == "missing":
            ai_score += 10.0
            reasons.append("Camera EXIF metadata is absent.")

    ai_score = float(max(2.0, min(95.0, round(ai_score, 1))))
    return {
        "ai_likelihood_percent": ai_score,
        "ai_generator_tag_detected": ai_generator_tag_detected,
        "model_used": "PyTorch 2D-FFT Spectral & Sensor Noise Analyzer",
        "reasons": reasons,
    }


def detect_ai_generated_image(image_path: str, metadata_info: Optional[dict] = None) -> dict:
    """
    Analyzes an uploaded photograph to estimate the likelihood that it was
    AI-generated vs. camera-captured, using a pretrained PyTorch Vision
    Transformer when available and falling back gracefully to PyTorch
    2D-FFT spectral & sensor-noise analysis.
    """
    disclaimer = (
        "Probabilistic indicator only — AI detection models are not definitive proof "
        "and should be reviewed alongside metadata, location, and context."
    )

    try:
        with Image.open(image_path) as img:
            rgb_img = img.convert("RGB")

            model_name = os.getenv("AI_IMAGE_DETECTOR_MODEL", "umm-maybe/AI-image-detector")
            allow_download = os.getenv("AI_DETECTOR_ALLOW_DOWNLOAD", "false").lower() == "true"
            processor, model = _load_pretrained_detector(model_name, allow_download=allow_download)

            if processor is not None and model is not None:
                import torch
                inputs = processor(images=rgb_img, return_tensors="pt")
                with torch.no_grad():
                    outputs = model(**inputs)
                    probs = torch.softmax(outputs.logits, dim=-1)[0]

                id2label = getattr(model.config, "id2label", {0: "artificial", 1: "human"})
                ai_prob = 0.0
                for idx, prob in enumerate(probs.tolist()):
                    lbl = str(id2label.get(idx, "")).lower()
                    if any(k in lbl for k in ("ai", "fake", "artificial", "synthetic", "generated")):
                        ai_prob += prob
                if ai_prob == 0.0 and len(probs) == 2:
                    ai_prob = float(probs[0].item())

                ai_likelihood = round(ai_prob * 100.0, 1)
                model_used = f"PyTorch Pretrained Model ({model_name})"
                reasons = [
                    f"Pretrained Vision Transformer classified the visual patterns with {ai_likelihood}% AI-generated likelihood."
                ]
            else:
                spectral = _spectral_torch_analysis(rgb_img, metadata_info=metadata_info)
                ai_likelihood = spectral["ai_likelihood_percent"]
                model_used = spectral["model_used"]
                reasons = spectral["reasons"]

    except Exception as exc:
        ai_generator_tag_detected = _has_ai_generator_software_tag(metadata_info)
        return {
            "ai_likelihood_percent": None,
            "ai_generator_tag_detected": ai_generator_tag_detected,
            "status_label": "AI GENERATOR METADATA DETECTED" if ai_generator_tag_detected else "ANALYSIS_UNAVAILABLE",
            "model_used": "unavailable",
            "explanation": (
                f"Metadata software tag explicitly references an AI generator ('{metadata_info.get('software')}'). "
                if ai_generator_tag_detected else ""
            ) + f"AI image analysis could not process this file ({exc}).",
            "disclaimer": disclaimer,
            "risk_points": 45 if ai_generator_tag_detected else 0,
        }

    ai_generator_tag_detected = _has_ai_generator_software_tag(metadata_info)
    if ai_generator_tag_detected and not any("AI generator" in reason for reason in reasons):
        reasons.append(
            f"Metadata software tag explicitly references an AI generator ('{metadata_info.get('software')}')."
        )

    image_ext = os.path.splitext(image_path)[1].lower()
    lossless_no_metadata = (
        metadata_info
        and metadata_info.get("metadata_status") == "missing"
        and image_ext in {".png", ".webp", ".bmp", ".tif", ".tiff"}
    )
    if lossless_no_metadata and isinstance(ai_likelihood, (int, float)) and ai_likelihood >= 50.0:
        ai_likelihood = round(min(95.0, ai_likelihood + 8.0), 1)
        reasons.append(
            "Lossless PNG/WebP image has no camera metadata, a common AI-generator export pattern."
        )

    if ai_generator_tag_detected:
        status_label = "AI GENERATOR METADATA DETECTED"
        risk_points = 45
    elif ai_likelihood >= 65.0:
        status_label = "HIGH AI-GENERATED LIKELIHOOD"
        risk_points = 35
    elif ai_likelihood >= 40.0:
        status_label = "MODERATE / UNCERTAIN"
        risk_points = 18
    else:
        status_label = "LIKELY CAMERA-CAPTURED"
        risk_points = 0

    return {
        "ai_likelihood_percent": ai_likelihood,
        "ai_generator_tag_detected": ai_generator_tag_detected,
        "status_label": status_label,
        "model_used": model_used,
        "explanation": " ".join(reasons),
        "disclaimer": disclaimer,
        "risk_points": risk_points,
    }
