from typing import List, Optional, Tuple
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from .pipeline import verify_photo_evidence

app = FastAPI(
    title="CivicFix AI-Powered Photo Verification Service",
    description="FastAPI microservice for AI-generated image detection, EXIF freshness, pHash deduplication, OpenCV forensics, and Haversine GPS consistency.",
    version="1.0.0",
)


class PhotoVerificationRequest(BaseModel):
    image_path: str
    reported_lat: float
    reported_lng: float
    existing_hashes: List[Tuple[int, str]] = []
    app_gps_lat: Optional[float] = None
    app_gps_lng: Optional[float] = None
    is_live_capture: bool = False
    evidence_id: Optional[str] = None


@app.get("/health")
def health_check():
    return {"status": "ok", "service": "photo_verification"}


@app.post("/verify-photo")
def verify_photo_endpoint(payload: PhotoVerificationRequest):
    try:
        return verify_photo_evidence(
            image_path=payload.image_path,
            reported_lat=payload.reported_lat,
            reported_lng=payload.reported_lng,
            existing_hashes=payload.existing_hashes,
            app_gps_lat=payload.app_gps_lat,
            app_gps_lng=payload.app_gps_lng,
            is_live_capture=payload.is_live_capture,
            evidence_id=payload.evidence_id,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
