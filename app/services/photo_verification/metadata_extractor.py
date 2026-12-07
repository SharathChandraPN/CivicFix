import json
import os
import shutil
import subprocess
from datetime import datetime, timezone
from typing import Optional, Tuple

from PIL import ExifTags, Image

AI_OR_EDITING_SOFTWARE_KEYWORDS = [
    "photoshop", "gimp", "lightroom", "canva", "snapseed", "picsart",
    "midjourney", "dall-e", "dalle", "stable diffusion", "stablediffusion",
    "automatic1111", "comfyui", "firefly", "adobe", "affinity", "pixlr",
    "faceapp", "remini", "ideogram", "recraft", "playground", "craiyon",
    "nightcafe", "artbreeder", "deepai", "dezgo", "starryai", "dreamstudio",
    "lexica", "openart", "getimg", "huggingface", "diffusers", "ai image",
    "ai-generated", "generated image", "ai art", "flux", "sdxl",
]


def _parse_exif_datetime(raw_value: Optional[str]) -> Optional[datetime]:
    if not raw_value:
        return None
    cleaned = str(raw_value).strip().split("+")[0].split("Z")[0].strip()
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M:%S", "%Y:%m:%d %H:%M"):
        try:
            dt = datetime.strptime(cleaned, fmt)
            return dt.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def _dms_to_decimal(dms_values, ref: str) -> Optional[float]:
    try:
        def _ratio_to_float(val) -> float:
            if hasattr(val, "num") and hasattr(val, "den"):
                return float(val.num) / float(val.den) if val.den else 0.0
            if isinstance(val, tuple) and len(val) == 2:
                return float(val[0]) / float(val[1]) if val[1] else 0.0
            return float(val)

        degrees = _ratio_to_float(dms_values[0])
        minutes = _ratio_to_float(dms_values[1])
        seconds = _ratio_to_float(dms_values[2])
        decimal = degrees + (minutes / 60.0) + (seconds / 3600.0)
        if str(ref).upper() in ("S", "W"):
            decimal = -abs(decimal)
        return round(decimal, 6)
    except Exception:
        return None


def _extract_via_exiftool(image_path: str) -> Optional[dict]:
    exiftool_bin = shutil.which("exiftool")
    if not exiftool_bin:
        return None
    try:
        proc = subprocess.run(
            [exiftool_bin, "-j", "-n", image_path],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            parsed = json.loads(proc.stdout)
            if isinstance(parsed, list) and parsed:
                return parsed[0]
    except Exception:
        pass
    return None


def _extract_via_exifread(image_path: str) -> dict:
    data = {}
    try:
        import exifread
        with open(image_path, "rb") as f:
            tags = exifread.process_file(f, details=False)
        for key, val in tags.items():
            data[key] = val
    except Exception:
        pass
    return data


def _extract_via_pillow(image_path: str) -> Tuple[dict, dict]:
    readable = {}
    gps_info = {}
    try:
        with Image.open(image_path) as img:
            raw_exif = img.getexif()
            if raw_exif:
                for tag_id, value in raw_exif.items():
                    tag_name = ExifTags.TAGS.get(tag_id, str(tag_id))
                    readable[tag_name] = value
                # Sub-IFDs for DateTimeOriginal and GPSInfo
                try:
                    exif_ifd = raw_exif.get_ifd(ExifTags.IFD.Exif)
                    for tag_id, value in exif_ifd.items():
                        tag_name = ExifTags.TAGS.get(tag_id, str(tag_id))
                        readable[tag_name] = value
                except Exception:
                    pass
                try:
                    gps_ifd = raw_exif.get_ifd(ExifTags.IFD.GPSInfo)
                    for tag_id, value in gps_ifd.items():
                        gps_name = ExifTags.GPSTAGS.get(tag_id, str(tag_id))
                        gps_info[gps_name] = value
                except Exception:
                    pass
    except Exception:
        pass
    return readable, gps_info


def extract_metadata_and_check_freshness(
    image_path: str,
    uploaded_at: datetime,
    is_live_capture: bool = False,
) -> dict:
    """
    Extracts EXIF metadata (via ExifTool if available, ExifRead, and Pillow)
    and checks photograph freshness against the server-side upload timestamp.
    """
    if not os.path.exists(image_path):
        return {
            "metadata_status": "missing",
            "extractor": "none",
            "original_capture_date": None,
            "upload_timestamp": uploaded_at.strftime("%Y-%m-%d %H:%M:%S UTC"),
            "age_hours": None,
            "is_old_photo": False,
            "freshness_status": "FILE_MISSING",
            "camera_make": None,
            "camera_model": None,
            "software": None,
            "exif_latitude": None,
            "exif_longitude": None,
            "suspicious_flags": ["Uploaded image file could not be read on disk."],
            "explanation": "Image file missing during metadata inspection.",
            "risk_points": 20,
        }

    exiftool_data = _extract_via_exiftool(image_path)
    pillow_data, pillow_gps = _extract_via_pillow(image_path)
    exifread_data = _extract_via_exifread(image_path)

    extractor_used = "ExifTool" if exiftool_data else ("ExifRead + Pillow" if exifread_data else "Pillow EXIF")

    # Resolve fields across extractors
    raw_date = None
    camera_make = None
    camera_model = None
    software = None
    exif_lat = None
    exif_lng = None

    if exiftool_data:
        raw_date = (
            exiftool_data.get("DateTimeOriginal")
            or exiftool_data.get("CreateDate")
            or exiftool_data.get("ModifyDate")
        )
        camera_make = exiftool_data.get("Make")
        camera_model = exiftool_data.get("Model")
        software = exiftool_data.get("Software")
        if exiftool_data.get("GPSLatitude") is not None and exiftool_data.get("GPSLongitude") is not None:
            try:
                exif_lat = round(float(exiftool_data["GPSLatitude"]), 6)
                exif_lng = round(float(exiftool_data["GPSLongitude"]), 6)
            except (TypeError, ValueError):
                pass

    if not raw_date:
        raw_date = (
            pillow_data.get("DateTimeOriginal")
            or pillow_data.get("DateTimeDigitized")
            or pillow_data.get("DateTime")
            or (str(exifread_data.get("EXIF DateTimeOriginal")) if exifread_data.get("EXIF DateTimeOriginal") else None)
            or (str(exifread_data.get("Image DateTime")) if exifread_data.get("Image DateTime") else None)
        )

    if not camera_make:
        camera_make = pillow_data.get("Make") or (
            str(exifread_data.get("Image Make")).strip() if exifread_data.get("Image Make") else None
        )
    if not camera_model:
        camera_model = pillow_data.get("Model") or (
            str(exifread_data.get("Image Model")).strip() if exifread_data.get("Image Model") else None
        )
    if not software:
        software = pillow_data.get("Software") or (
            str(exifread_data.get("Image Software")).strip() if exifread_data.get("Image Software") else None
        )

    if exif_lat is None or exif_lng is None:
        if "GPSLatitude" in pillow_gps and "GPSLongitude" in pillow_gps:
            exif_lat = _dms_to_decimal(pillow_gps["GPSLatitude"], pillow_gps.get("GPSLatitudeRef", "N"))
            exif_lng = _dms_to_decimal(pillow_gps["GPSLongitude"], pillow_gps.get("GPSLongitudeRef", "E"))
        elif "GPS GPSLatitude" in exifread_data and "GPS GPSLongitude" in exifread_data:
            exif_lat = _dms_to_decimal(
                exifread_data["GPS GPSLatitude"].values,
                str(exifread_data.get("GPS GPSLatitudeRef", "N")),
            )
            exif_lng = _dms_to_decimal(
                exifread_data["GPS GPSLongitude"].values,
                str(exifread_data.get("GPS GPSLongitudeRef", "E")),
            )

    capture_dt = _parse_exif_datetime(raw_date)
    has_any_metadata = bool(raw_date or camera_make or camera_model or software or exif_lat is not None)
    metadata_status = "present" if (raw_date and (camera_make or camera_model)) else ("partial" if has_any_metadata else "missing")

    suspicious_flags = []
    risk_points = 0
    is_old_photo = False
    age_hours = None
    freshness_status = "FRESH"

    if software:
        sw_lower = str(software).lower()
        for kw in AI_OR_EDITING_SOFTWARE_KEYWORDS:
            if kw in sw_lower:
                suspicious_flags.append(f"Image metadata contains editing/generation software tag: '{software}'.")
                risk_points += 20
                break

    if is_live_capture:
        freshness_status = "LIVE_CAPTURED"
        explanation_parts = [
            f"Captured directly via Live Evidence camera at upload time ({uploaded_at.strftime('%Y-%m-%d %H:%M:%S UTC')})."
        ]
    elif capture_dt:
        delta = uploaded_at - capture_dt
        age_hours = round(delta.total_seconds() / 3600.0, 2)
        if age_hours < -2.0:
            freshness_status = "SUSPICIOUS_TIMESTAMP"
            suspicious_flags.append("EXIF capture timestamp is significantly in the future compared to server time.")
            risk_points += 20
            explanation_parts = [
                f"Capture date ({capture_dt.strftime('%Y-%m-%d %H:%M:%S UTC')}) is ahead of server upload time ({uploaded_at.strftime('%Y-%m-%d %H:%M:%S UTC')})."
            ]
        elif age_hours > 24 * 30:
            is_old_photo = True
            freshness_status = "OLD_PHOTO_HIGH"
            suspicious_flags.append(f"Photograph was captured {int(age_hours // 24)} days ago (>30 days).")
            risk_points += 35
            explanation_parts = [
                f"Stale evidence warning: EXIF DateTimeOriginal is {capture_dt.strftime('%Y-%m-%d %H:%M:%S UTC')} ({int(age_hours // 24)} days before upload)."
            ]
        elif age_hours > 24 * 7:
            is_old_photo = True
            freshness_status = "OLD_PHOTO_MEDIUM"
            suspicious_flags.append(f"Photograph was captured {int(age_hours // 24)} days ago (>7 days).")
            risk_points += 22
            explanation_parts = [
                f"Potentially old photograph: captured {int(age_hours // 24)} days before submission."
            ]
        elif age_hours > 24:
            is_old_photo = True
            freshness_status = "AGED_PHOTO_NOTICE"
            suspicious_flags.append(f"Photograph is {int(age_hours)} hours old (>24 hours).")
            risk_points += 10
            explanation_parts = [
                f"Photograph was taken {age_hours} hours before upload ({capture_dt.strftime('%Y-%m-%d %H:%M:%S UTC')})."
            ]
        else:
            freshness_status = "FRESH"
            explanation_parts = [
                f"Photograph capture date ({capture_dt.strftime('%Y-%m-%d %H:%M:%S UTC')}) is recent (within {max(age_hours, 0)} hours of upload)."
            ]
    else:
        freshness_status = "MISSING_TIMESTAMP"
        suspicious_flags.append("Original capture date/time is missing from EXIF metadata (metadata stripped or non-camera source).")
        risk_points += 12
        explanation_parts = [
            "EXIF capture timestamp not present; original photo age could not be verified from metadata."
        ]

    if metadata_status == "missing" and not is_live_capture:
        suspicious_flags.append("No camera EXIF metadata found (often stripped by screenshots, messaging apps, or AI generators).")
        risk_points += 8

    if camera_make or camera_model:
        explanation_parts.append(f"Device recorded: {camera_make or ''} {camera_model or ''}".strip() + ".")

    return {
        "metadata_status": metadata_status,
        "extractor": extractor_used,
        "original_capture_date": capture_dt.strftime("%Y-%m-%d %H:%M:%S UTC") if capture_dt else None,
        "upload_timestamp": uploaded_at.strftime("%Y-%m-%d %H:%M:%S UTC"),
        "age_hours": age_hours,
        "is_old_photo": is_old_photo,
        "freshness_status": freshness_status,
        "camera_make": str(camera_make).strip() if camera_make else None,
        "camera_model": str(camera_model).strip() if camera_model else None,
        "software": str(software).strip() if software else None,
        "exif_latitude": exif_lat,
        "exif_longitude": exif_lng,
        "suspicious_flags": suspicious_flags,
        "explanation": " ".join(explanation_parts),
        "risk_points": min(risk_points, 45),
    }
