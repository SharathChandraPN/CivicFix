import os
import uuid
from datetime import datetime, timezone
from typing import Iterable, Optional, Tuple

from .ai_detector import detect_ai_generated_image
from .forensics import analyze_image_manipulation
from .hashing import detect_duplicate_image
from .location_verifier import verify_location
from .metadata_extractor import extract_metadata_and_check_freshness


def _ai_rejection_threshold() -> float:
    try:
        return float(os.getenv("AI_IMAGE_REJECT_THRESHOLD", "65"))
    except (TypeError, ValueError):
        return 65.0


def _ai_generation_policy(ai_result: Optional[dict]) -> dict:
    ai_result = ai_result or {}
    likelihood = ai_result.get("ai_likelihood_percent")
    try:
        likelihood_value = float(likelihood) if likelihood is not None else None
    except (TypeError, ValueError):
        likelihood_value = None

    tag_detected = bool(ai_result.get("ai_generator_tag_detected"))
    threshold = _ai_rejection_threshold()
    detected = tag_detected or (likelihood_value is not None and likelihood_value >= threshold)

    if detected:
        if tag_detected:
            reason = "EXIF/metadata explicitly identifies an AI image generator."
        else:
            reason = f"AI-generated image likelihood is {likelihood_value:.1f}% (rejection threshold {threshold:.1f}%)."
        if ai_result.get("explanation"):
            reason = f"{reason} {ai_result['explanation']}"
    else:
        reason = None

    return {
        "detected": detected,
        "reason": reason,
        "likelihood": likelihood_value,
        "threshold": threshold,
    }


def apply_ai_generation_policy(report: dict) -> dict:
    """Ensures AI-generated photo evidence is consistently marked as rejected."""
    policy = _ai_generation_policy(report.get("ai_detection"))
    detected = policy["detected"]

    report["ai_generated_detected"] = detected
    report["photo_evidence_status"] = "REJECTED" if detected else "PENDING REVIEW"
    report["photo_rejection_reason"] = policy["reason"] if detected else None

    if detected:
        report["overall_risk"] = "HIGH RISK"
        try:
            report["risk_score"] = max(int(report.get("risk_score") or 0), 90)
        except (TypeError, ValueError):
            report["risk_score"] = 90

        indicators = list(report.get("indicators") or [])
        marker = "AI-GENERATED PHOTO REJECTED"
        if not any(marker in str(item) for item in indicators):
            indicators.insert(0, f"{marker}: {policy['reason']}")
        report["indicators"] = indicators
        report["summary_explanation"] = (
            "AI-generated photo evidence was detected and automatically rejected. "
            "This image cannot be accepted as valid civic evidence; submit a real "
            "camera-captured photo or report the issue without a photo."
        )

    return report


def generate_evidence_id() -> str:
    """Generates a unique, traceable Evidence ID for each submitted photograph."""
    return f"EVD-{uuid.uuid4().hex[:12].upper()}"


def verify_photo_evidence(
    image_path: str,
    reported_lat: float,
    reported_lng: float,
    existing_hashes: Iterable[Tuple[int, str]] = (),
    app_gps_lat: Optional[float] = None,
    app_gps_lng: Optional[float] = None,
    is_live_capture: bool = False,
    evidence_id: Optional[str] = None,
    uploaded_at: Optional[datetime] = None,
) -> dict:
    """
    Runs the full 6-stage AI-Powered Photo Verification Pipeline:
      1. Metadata & Freshness Check (Old Photo Detection)
      2. Pretrained / PyTorch Spectral AI-Generated Image Detection
      3. Perceptual Hash (pHash) Duplicate Detection
      4. OpenCV Image Manipulation Forensics
      5. Haversine GPS Location Consistency Verification
      6. Live Evidence Capture & Server Timestamp Audit

    Returns an explainable verification report with overall_risk in:
      ['LOW RISK', 'MEDIUM RISK', 'HIGH RISK']
    """
    server_time = uploaded_at or datetime.now(timezone.utc)
    ev_id = evidence_id or generate_evidence_id()

    # Stage 1: EXIF Metadata & Freshness
    metadata_result = extract_metadata_and_check_freshness(
        image_path=image_path,
        uploaded_at=server_time,
        is_live_capture=is_live_capture,
    )

    # Stage 2: AI-Generated Image Detection
    ai_result = detect_ai_generated_image(
        image_path=image_path,
        metadata_info=metadata_result,
    )
    ai_policy = _ai_generation_policy(ai_result)

    # Stage 3: Duplicate Image Detection (pHash)
    duplicate_result = detect_duplicate_image(
        image_path=image_path,
        existing_hashes=existing_hashes,
    )

    # Stage 4: OpenCV Manipulation Forensics
    forensics_result = analyze_image_manipulation(
        image_path=image_path,
        software_tag=metadata_result.get("software"),
    )

    # Stage 5: Haversine Location Verification
    location_result = verify_location(
        reported_lat=reported_lat,
        reported_lng=reported_lng,
        exif_lat=metadata_result.get("exif_latitude"),
        exif_lng=metadata_result.get("exif_longitude"),
        app_gps_lat=app_gps_lat,
        app_gps_lng=app_gps_lng,
    )

    # Stage 6: Aggregate Indicators & Risk Assessment
    total_risk_score = (
        metadata_result.get("risk_points", 0)
        + ai_result.get("risk_points", 0)
        + duplicate_result.get("risk_points", 0)
        + forensics_result.get("risk_points", 0)
        + location_result.get("risk_points", 0)
    )

    # Live capture with verified device GPS reduces uncertainty risk slightly
    if is_live_capture:
        total_risk_score = max(0, total_risk_score - 12)

    risk_score = int(max(0, min(100, total_risk_score)))

    if (
        risk_score >= 55
        or duplicate_result.get("match_type") == "EXACT_DUPLICATE"
        or ai_policy["detected"]
        or (ai_result.get("ai_likelihood_percent") or 0) >= 75
    ):
        overall_risk = "HIGH RISK"
    elif risk_score >= 25 or duplicate_result.get("is_duplicate"):
        overall_risk = "MEDIUM RISK"
    else:
        overall_risk = "LOW RISK"

    indicators = []
    if is_live_capture:
        indicators.append(
            f"Live Evidence Mode: Captured directly from citizen camera (Evidence ID {ev_id}) at {server_time.strftime('%Y-%m-%d %H:%M:%S UTC')}."
        )
    else:
        indicators.append(
            f"Uploaded File Evidence (Evidence ID {ev_id}) received at {server_time.strftime('%Y-%m-%d %H:%M:%S UTC')}."
        )

    indicators.append(
        f"AI Detection ({ai_result.get('status_label')}): {ai_result.get('ai_likelihood_percent')}% AI likelihood — {ai_result.get('explanation')}"
    )
    indicators.append(
        f"Freshness & Metadata ({metadata_result.get('freshness_status')}): {metadata_result.get('explanation')}"
    )
    indicators.append(
        f"Duplicate Check ({duplicate_result.get('match_type')}): {duplicate_result.get('explanation')}"
    )
    indicators.append(
        f"Manipulation Forensics ({forensics_result.get('status')}): {forensics_result.get('explanation')}"
    )
    indicators.append(
        f"Location Check ({location_result.get('status')}): {location_result.get('explanation')}"
    )

    for flag in metadata_result.get("suspicious_flags", []):
        indicators.append(f"Metadata Notice: {flag}")

    if overall_risk == "HIGH RISK":
        summary_explanation = (
            "Multiple high-risk indicators detected (such as duplicate evidence, stale capture date, "
            "location mismatch, editing anomalies, or elevated AI likelihood). Administrator manual review is strongly advised."
        )
    elif overall_risk == "MEDIUM RISK":
        summary_explanation = (
            "Some verification checks raised moderate warnings or missing metadata/GPS signals. "
            "Administrators should inspect the photo and metadata details before approving."
        )
    else:
        summary_explanation = (
            "Photo evidence appears consistent across freshness, uniqueness, pixel forensics, and location checks."
        )

    return apply_ai_generation_policy({
        "evidence_id": ev_id,
        "upload_timestamp": server_time.strftime("%Y-%m-%d %H:%M:%S UTC"),
        "is_live_capture": is_live_capture,
        "overall_risk": overall_risk,
        "risk_score": risk_score,
        "summary_explanation": summary_explanation,
        "indicators": indicators,
        "ai_detection": ai_result,
        "metadata_freshness": metadata_result,
        "duplicate_detection": duplicate_result,
        "manipulation_forensics": forensics_result,
        "location_verification": location_result,
    })


def verify_photo_with_optional_fastapi(
    image_path: str,
    reported_lat: float,
    reported_lng: float,
    existing_hashes: Iterable[Tuple[int, str]] = (),
    app_gps_lat: Optional[float] = None,
    app_gps_lng: Optional[float] = None,
    is_live_capture: bool = False,
    evidence_id: Optional[str] = None,
    uploaded_at: Optional[datetime] = None,
) -> dict:
    """
    Calls an external FastAPI verification microservice if PHOTO_VERIFIER_URL is set,
    otherwise executes the pipeline directly in-process.
    """
    service_url = os.getenv("PHOTO_VERIFIER_URL", "").strip()
    if service_url:
        try:
            import httpx
            payload = {
                "image_path": image_path,
                "reported_lat": reported_lat,
                "reported_lng": reported_lng,
                "existing_hashes": [[int(i), str(h)] for i, h in existing_hashes if h],
                "app_gps_lat": app_gps_lat,
                "app_gps_lng": app_gps_lng,
                "is_live_capture": is_live_capture,
                "evidence_id": evidence_id,
            }
            resp = httpx.post(f"{service_url.rstrip('/')}/verify-photo", json=payload, timeout=8.0)
            if resp.status_code == 200:
                data = resp.json()
                if isinstance(data, dict):
                    return apply_ai_generation_policy(data)
                return data
        except Exception:
            pass

    return verify_photo_evidence(
        image_path=image_path,
        reported_lat=reported_lat,
        reported_lng=reported_lng,
        existing_hashes=existing_hashes,
        app_gps_lat=app_gps_lat,
        app_gps_lng=app_gps_lng,
        is_live_capture=is_live_capture,
        evidence_id=evidence_id,
        uploaded_at=uploaded_at,
    )
