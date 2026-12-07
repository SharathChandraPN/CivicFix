import io
import os
import sys
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from app import create_app
from app.extensions import db
from app.models import Issue, User
from app.services.photo_verification import verify_photo_evidence
from app.services.photo_verification.location_verifier import haversine_distance_km


def _build_realistic_noise_image(path: str, size=(400, 300), seed: int = 42, exif_bytes: bytes = None):
    rng = np.random.default_rng(seed)
    base = np.zeros((size[1], size[0], 3), dtype=np.uint8)
    # Create textured street-like gradient + sensor noise
    for y in range(size[1]):
        base[y, :, 0] = int(60 + (y / size[1]) * 100)
        base[y, :, 1] = int(70 + (y / size[1]) * 90)
        base[y, :, 2] = int(80 + (y / size[1]) * 70)
    noise = rng.integers(-18, 19, size=(size[1], size[0], 3))
    arr = np.clip(base.astype(np.int16) + noise, 0, 255).astype(np.uint8)
    img = Image.fromarray(arr, mode="RGB")
    draw = ImageDraw.Draw(img)
    draw.rectangle([100, 90, 280, 210], fill=(95, 85, 80), outline=(40, 40, 40), width=4)
    if exif_bytes:
        img.save(path, format="JPEG", quality=92, exif=exif_bytes)
    else:
        img.save(path, format="JPEG", quality=92)


def _create_exif_bytes(dt_str: str, make: str = "Samsung", model: str = "Galaxy S24", software: str = None, lat=None, lng=None) -> bytes:
    from PIL.TiffImagePlugin import IFDRational
    exif = Image.Exif()
    exif[0x010F] = make  # Make
    exif[0x0110] = model  # Model
    if software:
        exif[0x0131] = software  # Software
    exif[0x9003] = dt_str  # DateTimeOriginal
    exif[0x0132] = dt_str  # DateTime
    if lat is not None and lng is not None:
        def _to_dms(val):
            v = abs(val)
            d = int(v)
            m = int((v - d) * 60)
            s = round((v - d - m / 60.0) * 3600.0, 2)
            return (IFDRational(d, 1), IFDRational(m, 1), IFDRational(int(s * 100), 100))

        exif[0x8825] = {
            1: "N" if lat >= 0 else "S",
            2: _to_dms(lat),
            3: "E" if lng >= 0 else "W",
            4: _to_dms(lng),
        }
    return exif.tobytes()


@pytest.fixture
def app(tmp_path):
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    app = create_app({
        'TESTING': True,
        'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
        'GROQ_API_KEY': '',
        'SECRET_KEY': 'test_secret',
        'UPLOAD_FOLDER': str(upload_dir),
    })
    with app.app_context():
        db.create_all()
        yield app
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


def test_haversine_distance_accuracy():
    # Bengaluru MG Road to Indiranagar (~4 km)
    d = haversine_distance_km(12.9756, 77.6067, 12.9784, 77.6408)
    assert 3.0 < d < 4.5
    assert haversine_distance_km(12.9716, 77.5946, 12.9716, 77.5946) == 0.0


def test_genuine_fresh_photo_low_risk(tmp_path):
    now = datetime.now(timezone.utc)
    img_path = str(tmp_path / "genuine.jpg")
    exif = _create_exif_bytes(
        dt_str=(now - timedelta(minutes=15)).strftime("%Y:%m:%d %H:%M:%S"),
        make="Google",
        model="Pixel 9",
        lat=12.9716,
        lng=77.5946,
    )
    _build_realistic_noise_image(img_path, exif_bytes=exif)

    result = verify_photo_evidence(
        image_path=img_path,
        reported_lat=12.9716,
        reported_lng=77.5946,
        app_gps_lat=12.9717,
        app_gps_lng=77.5945,
        is_live_capture=False,
        uploaded_at=now,
    )
    assert result["overall_risk"] == "LOW RISK"
    assert result["metadata_freshness"]["freshness_status"] == "FRESH"
    assert result["location_verification"]["status"] == "CONSISTENT"
    assert result["duplicate_detection"]["is_duplicate"] is False


def test_ai_generated_photo_flagged(tmp_path):
    now = datetime.now(timezone.utc)
    img_path = str(tmp_path / "ai_gen.jpg")
    # Smooth synthetic gradient image + AI generator software tag
    arr = np.zeros((300, 400, 3), dtype=np.uint8)
    for x in range(400):
        arr[:, x, 0] = int(x * 255 / 400)
        arr[:, x, 2] = 200
    exif = _create_exif_bytes(
        dt_str=now.strftime("%Y:%m:%d %H:%M:%S"),
        make="",
        model="",
        software="Midjourney v6",
    )
    Image.fromarray(arr, mode="RGB").save(img_path, format="JPEG", quality=95, exif=exif)

    result = verify_photo_evidence(
        image_path=img_path,
        reported_lat=12.9716,
        reported_lng=77.5946,
        uploaded_at=now,
    )
    assert result["ai_detection"]["ai_likelihood_percent"] >= 65.0
    assert result["ai_detection"]["ai_generator_tag_detected"] is True
    assert result["ai_generated_detected"] is True
    assert result["photo_evidence_status"] == "REJECTED"
    assert result["photo_rejection_reason"]
    assert result["overall_risk"] == "HIGH RISK"
    assert result["risk_score"] >= 90
    assert any("AI-GENERATED PHOTO REJECTED" in item for item in result["indicators"])
    assert "not definitive proof" in result["ai_detection"]["disclaimer"].lower()


def test_ai_generated_photo_submission_rejected_without_report_or_coins(client, app, tmp_path):
    with app.app_context():
        res_user = User(name="Resident AI", email="resident_ai@example.com", role="resident")
        res_user.set_password("pass123")
        adm_user = User(name="Officer AI", email="admin_ai@example.com", role="admin", admin_id_proof="GOVT-02")
        adm_user.set_password("admin123")
        db.session.add_all([res_user, adm_user])
        db.session.commit()
        res_id, adm_id = res_user.id, adm_user.id

    with client.session_transaction() as sess:
        sess['user_id'] = res_id
        sess['user_role'] = 'resident'
        sess['user_name'] = 'Resident AI'

    now = datetime.now(timezone.utc)
    img_path = str(tmp_path / "ai_submit.jpg")
    arr = np.zeros((300, 400, 3), dtype=np.uint8)
    for x in range(400):
        arr[:, x, 0] = int(x * 255 / 400)
        arr[:, x, 2] = 200
    exif = _create_exif_bytes(
        dt_str=now.strftime("%Y:%m:%d %H:%M:%S"),
        make="",
        model="",
        software="Midjourney v6",
    )
    Image.fromarray(arr, mode="RGB").save(img_path, format="JPEG", quality=95, exif=exif)

    with open(img_path, "rb") as f:
        img_bytes = io.BytesIO(f.read())

    res = client.post('/report', data={
        'description': 'Suspicious AI generated photo attached to a pothole report.',
        'latitude': '12.9716',
        'longitude': '77.5946',
        'gps_latitude': '12.9716',
        'gps_longitude': '77.5946',
        'is_live_capture': 'true',
        'address': 'Test Road',
        'photo': (img_bytes, 'ai_generated.jpg'),
    }, content_type='multipart/form-data', follow_redirects=True)

    assert res.status_code == 200
    assert b"AI-generated photo detected" in res.data
    assert b"AI-powered photo verification report" not in res.data.lower()

    with app.app_context():
        assert Issue.query.count() == 0
        resident = db.session.get(User, res_id)
        assert resident.civic_coins == 100

    # Admin still cannot accept evidence explicitly marked as AI-generated.
    with app.app_context():
        issue = Issue(
            user_id=res_id,
            description="Existing issue with AI evidence",
            category="Public Safety",
            priority="Medium",
            status="New",
            latitude=12.9716,
            longitude=77.5946,
            image_filename=None,
            photo_verification_json='{"ai_generated_detected": true, "photo_evidence_status": "REJECTED"}',
            evidence_risk_level="HIGH RISK",
            evidence_review_status="Rejected",
            evidence_review_reason="AI-generated image detected.",
        )
        db.session.add(issue)
        db.session.commit()
        issue_id = issue.id

    with client.session_transaction() as sess:
        sess['user_id'] = adm_id
        sess['user_role'] = 'admin'
        sess['user_name'] = 'Officer AI'

    accept_res = client.post(f'/admin/issue/{issue_id}/evidence-review', data={
        'decision': 'Accepted',
        'reason': 'Attempting to accept AI evidence',
    }, follow_redirects=True)
    assert accept_res.status_code == 200
    assert b"cannot be accepted" in accept_res.data

    with app.app_context():
        reviewed = db.session.get(Issue, issue_id)
        assert reviewed.evidence_review_status == "Rejected"


def test_device_photo_upload_rejected_requires_live_capture(client, app, tmp_path):
    with app.app_context():
        res_user = User(name="Resident Upload", email="resident_upload@example.com", role="resident")
        res_user.set_password("pass123")
        db.session.add(res_user)
        db.session.commit()
        res_id = res_user.id

    with client.session_transaction() as sess:
        sess['user_id'] = res_id
        sess['user_role'] = 'resident'
        sess['user_name'] = 'Resident Upload'

    img_path = str(tmp_path / "device_upload.jpg")
    _build_realistic_noise_image(img_path, seed=7)
    with open(img_path, "rb") as f:
        img_bytes = io.BytesIO(f.read())

    res = client.post('/report', data={
        'description': 'Trying to upload a photo from device storage.',
        'latitude': '12.9716',
        'longitude': '77.5946',
        'address': 'Test Road',
        'photo': (img_bytes, 'device_upload.jpg'),
    }, content_type='multipart/form-data', follow_redirects=True)

    assert res.status_code == 200
    assert b"Only live camera capture is allowed" in res.data

    with app.app_context():
        assert Issue.query.count() == 0
        resident = db.session.get(User, res_id)
        assert resident.civic_coins == 100


def test_old_photo_detection(tmp_path):
    now = datetime.now(timezone.utc)
    old_dt = now - timedelta(days=45)
    img_path = str(tmp_path / "old_photo.jpg")
    exif = _create_exif_bytes(
        dt_str=old_dt.strftime("%Y:%m:%d %H:%M:%S"),
        make="Apple",
        model="iPhone 14",
        lat=12.9716,
        lng=77.5946,
    )
    _build_realistic_noise_image(img_path, exif_bytes=exif)

    result = verify_photo_evidence(
        image_path=img_path,
        reported_lat=12.9716,
        reported_lng=77.5946,
        uploaded_at=now,
    )
    assert result["metadata_freshness"]["is_old_photo"] is True
    assert result["metadata_freshness"]["freshness_status"] == "OLD_PHOTO_HIGH"
    assert result["overall_risk"] in ("MEDIUM RISK", "HIGH RISK")


def test_modified_edited_photo_detection(tmp_path):
    now = datetime.now(timezone.utc)
    img_path = str(tmp_path / "edited.jpg")
    exif = _create_exif_bytes(
        dt_str=now.strftime("%Y:%m:%d %H:%M:%S"),
        make="Canon",
        model="EOS",
        software="Adobe Photoshop 2025",
    )
    _build_realistic_noise_image(img_path, exif_bytes=exif)

    result = verify_photo_evidence(
        image_path=img_path,
        reported_lat=12.9716,
        reported_lng=77.5946,
        uploaded_at=now,
    )
    assert result["manipulation_forensics"]["status"] in ("MINOR_WARNINGS", "SUSPICIOUS_PATTERNS")
    assert any("Photoshop" in w for w in result["manipulation_forensics"]["warnings"])


def test_duplicate_and_resized_photo_detection(tmp_path):
    now = datetime.now(timezone.utc)
    orig_path = str(tmp_path / "orig.jpg")
    resized_path = str(tmp_path / "resized.jpg")
    _build_realistic_noise_image(orig_path, size=(500, 380), seed=99)

    with Image.open(orig_path) as im:
        im.resize((250, 190)).save(resized_path, format="JPEG", quality=75)

    first = verify_photo_evidence(orig_path, 12.9716, 77.5946, uploaded_at=now)
    first_phash = first["duplicate_detection"]["phash"]
    assert first_phash is not None

    # Exact duplicate check
    dup_exact = verify_photo_evidence(
        orig_path, 12.9716, 77.5946, existing_hashes=[(10, first_phash)], uploaded_at=now
    )
    assert dup_exact["duplicate_detection"]["is_duplicate"] is True
    assert dup_exact["duplicate_detection"]["match_type"] == "EXACT_DUPLICATE"
    assert dup_exact["overall_risk"] == "HIGH RISK"

    # Resized & recompressed duplicate check
    dup_resized = verify_photo_evidence(
        resized_path, 12.9716, 77.5946, existing_hashes=[(10, first_phash)], uploaded_at=now
    )
    assert dup_resized["duplicate_detection"]["is_duplicate"] is True
    assert dup_resized["duplicate_detection"]["matched_issues"][0]["issue_id"] == 10


def test_location_mismatch_flagged(tmp_path):
    now = datetime.now(timezone.utc)
    img_path = str(tmp_path / "far_gps.jpg")
    # EXIF GPS in Mumbai (19.0760, 72.8777) while complaint is in Bengaluru (12.9716, 77.5946)
    exif = _create_exif_bytes(
        dt_str=now.strftime("%Y:%m:%d %H:%M:%S"),
        lat=19.0760,
        lng=72.8777,
    )
    _build_realistic_noise_image(img_path, exif_bytes=exif)

    result = verify_photo_evidence(
        image_path=img_path,
        reported_lat=12.9716,
        reported_lng=77.5946,
        uploaded_at=now,
    )
    assert result["location_verification"]["status"] == "MISMATCH_WARNING"
    assert result["location_verification"]["exif_to_reported_km"] > 800


def test_description_validation_and_end_to_end_submission_and_admin_review(client, app, tmp_path):
    with app.app_context():
        res_user = User(name="Swamy", email="swamy@example.com", role="resident")
        res_user.set_password("pass123")
        adm_user = User(name="Officer Kumar", email="kumar@civicfix.gov", role="admin", admin_id_proof="GOVT-01")
        adm_user.set_password("admin123")
        db.session.add_all([res_user, adm_user])
        db.session.commit()
        res_id, adm_id = res_user.id, adm_user.id

    with client.session_transaction() as sess:
        sess['user_id'] = res_id
        sess['user_role'] = 'resident'
        sess['user_name'] = 'Swamy'

    # 1. Description <= 10 letters must be rejected
    short_res = client.post('/report', data={
        'description': 'hi there',  # 8 chars
        'latitude': '12.9716',
        'longitude': '77.5946',
    }, follow_redirects=True)
    assert short_res.status_code == 200
    assert b"more than 10 characters" in short_res.data
    assert Issue.query.count() == 0

    # 2. Submit report with live photo + GPS (genuine photo is accepted)
    img_bytes = io.BytesIO()
    img_path = str(tmp_path / "live.jpg")
    _build_realistic_noise_image(img_path, seed=12)
    with open(img_path, "rb") as f:
        img_bytes.write(f.read())
    img_bytes.seek(0)

    ok_res = client.post('/report', data={
        'description': 'Broken water pipe flooding the main intersection near market.',
        'latitude': '12.9716',
        'longitude': '77.5946',
        'gps_latitude': '12.9716',
        'gps_longitude': '77.5946',
        'is_live_capture': 'true',
        'address': 'Market Road',
        'photo': (img_bytes, 'live_evidence.jpg'),
    }, content_type='multipart/form-data', follow_redirects=True)
    assert ok_res.status_code == 200
    assert b"submitted!" in ok_res.data
    assert b"AI-Powered Photo Verification Report" not in ok_res.data

    with app.app_context():
        issue = Issue.query.first()
        assert issue is not None
        assert issue.is_live_capture is True
        assert issue.evidence_id.startswith("EVD-")
        assert issue.photo_phash is not None
        assert issue.evidence_risk_level in ("LOW RISK", "MEDIUM RISK", "HIGH RISK")
        issue_id = issue.id

    # 3. Admin views detail & accepts/rejects evidence with reason
    with client.session_transaction() as sess:
        sess['user_id'] = adm_id
        sess['user_role'] = 'admin'
        sess['user_name'] = 'Officer Kumar'

    detail_res = client.get(f'/admin/issue/{issue_id}')
    assert detail_res.status_code == 200
    assert b"AI-Powered Photo Verification" in detail_res.data

    review_res = client.post(f'/admin/issue/{issue_id}/evidence-review', data={
        'decision': 'Accepted',
        'reason': 'Live capture verified against GPS coordinates.',
    }, follow_redirects=True)
    assert review_res.status_code == 200

    with app.app_context():
        reviewed = db.session.get(Issue, issue_id)
        assert reviewed.evidence_review_status == "Accepted"
        assert "Live capture verified" in reviewed.evidence_review_reason
        assert reviewed.coins_awarded is False
        assert db.session.get(User, res_id).civic_coins == 100

    # 4. Coins are awarded only after admin marks the issue Resolved, and only once
    resolve_res = client.post(f'/admin/issue/{issue_id}/status', data={'status': 'Resolved'}, follow_redirects=True)
    assert resolve_res.status_code == 200

    with app.app_context():
        reviewed = db.session.get(Issue, issue_id)
        resident = db.session.get(User, res_id)
        assert reviewed.coins_awarded is True
        assert reviewed.coins_awarded_amount == 75
        assert resident.civic_coins == 175

    client.post(f'/admin/issue/{issue_id}/status', data={'status': 'In Progress'}, follow_redirects=True)
    client.post(f'/admin/issue/{issue_id}/status', data={'status': 'Resolved'}, follow_redirects=True)

    with app.app_context():
        resident = db.session.get(User, res_id)
        assert resident.civic_coins == 175
