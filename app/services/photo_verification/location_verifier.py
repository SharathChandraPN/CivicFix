import math
from typing import Optional


def haversine_distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """
    Calculates the great-circle distance in kilometers between two GPS points
    on Earth using the Haversine formula.
    """
    earth_radius_km = 6371.0

    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return round(earth_radius_km * c, 3)


def verify_location(
    reported_lat: float,
    reported_lng: float,
    exif_lat: Optional[float] = None,
    exif_lng: Optional[float] = None,
    app_gps_lat: Optional[float] = None,
    app_gps_lng: Optional[float] = None,
) -> dict:
    """
    Verifies geographical consistency between:
    1. EXIF GPS coordinates embedded in the photograph (if available)
    2. Application-captured browser GPS coordinates (if user permitted)
    3. Reported complaint map pin coordinates
    """
    exif_to_reported_km = None
    app_gps_to_reported_km = None
    exif_to_app_gps_km = None
    indicators = []
    risk_points = 0
    status = "CONSISTENT"

    has_exif_gps = exif_lat is not None and exif_lng is not None
    has_app_gps = app_gps_lat is not None and app_gps_lng is not None

    if has_exif_gps:
        exif_to_reported_km = haversine_distance_km(
            exif_lat, exif_lng, reported_lat, reported_lng
        )
        if exif_to_reported_km <= 0.5:
            indicators.append(
                f"Photo EXIF GPS ({exif_lat:.4f}, {exif_lng:.4f}) matches reported pin within {exif_to_reported_km} km."
            )
        elif exif_to_reported_km <= 5.0:
            status = "MINOR_VARIANCE"
            risk_points += 15
            indicators.append(
                f"Photo EXIF GPS is {exif_to_reported_km} km away from the reported map pin (minor variance)."
            )
        else:
            status = "MISMATCH_WARNING"
            risk_points += 35
            indicators.append(
                f"Location mismatch: Photo EXIF GPS is {exif_to_reported_km} km away from the reported complaint location."
            )
    else:
        indicators.append(
            "EXIF GPS metadata is missing from the uploaded image (common on web-compressed or social-media photos)."
        )

    if has_app_gps:
        app_gps_to_reported_km = haversine_distance_km(
            app_gps_lat, app_gps_lng, reported_lat, reported_lng
        )
        if app_gps_to_reported_km <= 1.0:
            indicators.append(
                f"Device-captured GPS matches reported pin within {app_gps_to_reported_km} km."
            )
        elif app_gps_to_reported_km <= 10.0:
            if status == "CONSISTENT":
                status = "MINOR_VARIANCE"
            risk_points += 10
            indicators.append(
                f"Reported pin is {app_gps_to_reported_km} km away from device-captured GPS."
            )
        else:
            status = "MISMATCH_WARNING"
            risk_points += 25
            indicators.append(
                f"Reported pin is {app_gps_to_reported_km} km away from the device's live GPS location."
            )

    if has_exif_gps and has_app_gps:
        exif_to_app_gps_km = haversine_distance_km(
            exif_lat, exif_lng, app_gps_lat, app_gps_lng
        )
        if exif_to_app_gps_km > 5.0:
            status = "MISMATCH_WARNING"
            risk_points += 20
            indicators.append(
                f"Photo EXIF GPS differs from live device GPS by {exif_to_app_gps_km} km."
            )

    if not has_exif_gps and not has_app_gps:
        status = "UNVERIFIED_GPS"
        risk_points += 10
        indicators.append(
            "Neither EXIF GPS nor browser GPS was available; only the manual map pin was recorded."
        )

    return {
        "status": status,
        "has_exif_gps": has_exif_gps,
        "has_app_gps": has_app_gps,
        "exif_gps": {"latitude": exif_lat, "longitude": exif_lng} if has_exif_gps else None,
        "app_gps": {"latitude": app_gps_lat, "longitude": app_gps_lng} if has_app_gps else None,
        "reported_location": {"latitude": reported_lat, "longitude": reported_lng},
        "exif_to_reported_km": exif_to_reported_km,
        "app_gps_to_reported_km": app_gps_to_reported_km,
        "exif_to_app_gps_km": exif_to_app_gps_km,
        "indicators": indicators,
        "explanation": " ".join(indicators),
        "risk_points": min(risk_points, 45),
    }
