import json
import os
from datetime import datetime, timezone
from functools import wraps
from flask import Blueprint, render_template, request, redirect, url_for, flash, current_app, session
from app.extensions import db
from app.models import Issue, User
from app.services.ai_service import enrich_report
from app.services.file_service import save_upload_file, delete_upload_file
from app.services.photo_verification import verify_photo_with_optional_fastapi

resident_bp = Blueprint('resident', __name__)

def resident_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if session.get('user_role') != 'resident':
            flash('Citizen Resident login required to access the Resident Dashboard.', 'error')
            return redirect(url_for('auth.resident_login'))
        return f(*args, **kwargs)
    return decorated_function

def check_out_of_bounds(lat: float, lng: float) -> bool:
    # All global locations are valid for reporting
    return False

@resident_bp.route('/resident/', methods=['GET'])
@resident_bp.route('/resident/dashboard', methods=['GET'])
@resident_required
def dashboard():
    user = db.session.get(User, session.get('user_id'))
    if not user:
        session.clear()
        flash('Session expired. Please log in again.', 'error')
        return redirect(url_for('auth.resident_login'))

    status_filter = request.args.get('status', 'all')
    category_filter = request.args.get('category', 'all')
    search_query = request.args.get('search', '').strip()

    base_query = Issue.query.filter_by(user_id=user.id)
    query = base_query

    if status_filter and status_filter != 'all':
        query = query.filter(Issue.status == status_filter)

    if category_filter and category_filter != 'all':
        query = query.filter(Issue.category == category_filter)

    if search_query:
        query = query.filter(
            (Issue.description.ilike(f"%{search_query}%")) |
            (Issue.summary.ilike(f"%{search_query}%")) |
            (Issue.address.ilike(f"%{search_query}%"))
        )

    issues = query.order_by(Issue.created_at.desc()).all()

    total_count = base_query.count()
    new_count = base_query.filter_by(status='New').count()
    in_progress_count = base_query.filter(Issue.status.in_(['Acknowledged', 'In Progress'])).count()
    resolved_count = base_query.filter_by(status='Resolved').count()

    session['user_coins'] = user.civic_coins or 0

    return render_template(
        'resident_dashboard.html',
        user=user,
        issues=issues,
        issues_data=[issue.to_dict() for issue in issues],
        total_count=total_count,
        new_count=new_count,
        in_progress_count=in_progress_count,
        resolved_count=resolved_count,
        categories=current_app.config.get('CATEGORIES', []),
        statuses=current_app.config.get('STATUSES', []),
        selected_status=status_filter,
        selected_category=category_filter,
        search_query=search_query
    )

@resident_bp.route('/report', methods=['GET'])
@resident_required
def report_page():
    submitted_issue = None
    submitted_id = request.args.get('submitted_id', type=int)
    if submitted_id:
        candidate = db.session.get(Issue, submitted_id)
        if candidate and candidate.user_id == session.get('user_id'):
            submitted_issue = candidate

    return render_template(
        'resident_form.html',
        categories=current_app.config.get('CATEGORIES', []),
        service_bounds=current_app.config.get('SERVICE_BOUNDS', {}),
        submitted_issue=submitted_issue
    )

@resident_bp.route('/report', methods=['POST'])
@resident_required
def submit_report():
    description = request.form.get('description', '').strip()
    if not description:
        flash('Please describe the issue before submitting.', 'error')
        return redirect(url_for('resident.report_page'))

    if len(description) <= 10:
        flash('Issue description must be more than 10 characters so officials can understand the problem.', 'error')
        return redirect(url_for('resident.report_page'))

    # Parse location coordinates
    try:
        latitude = float(request.form.get('latitude', 12.9716))
        longitude = float(request.form.get('longitude', 77.5946))
    except (ValueError, TypeError):
        latitude = 12.9716
        longitude = 77.5946

    # Parse app-captured device GPS coordinates (if user permitted geolocation)
    gps_lat = None
    gps_lng = None
    try:
        raw_gps_lat = request.form.get('gps_latitude', '').strip()
        raw_gps_lng = request.form.get('gps_longitude', '').strip()
        if raw_gps_lat and raw_gps_lng:
            gps_lat = float(raw_gps_lat)
            gps_lng = float(raw_gps_lng)
    except (ValueError, TypeError):
        gps_lat = None
        gps_lng = None

    is_live_capture = request.form.get('is_live_capture', 'false').lower() == 'true'
    address = request.form.get('address', '').strip()
    photo_file = request.files.get('photo')

    if photo_file and photo_file.filename != '' and not is_live_capture:
        flash('Only live camera capture is allowed for photo evidence. Please use "Capture Live Evidence".', 'error')
        return redirect(url_for('resident.report_page'))

    # Handle image upload using existing file service
    saved_filename = None
    if photo_file and photo_file.filename != '':
        saved_filename = save_upload_file(photo_file)
        if not saved_filename:
            flash('Invalid image file format. Allowed: PNG, JPG, JPEG, WEBP, GIF.', 'error')
            return redirect(url_for('resident.report_page'))

    user_id = session.get('user_id') if session.get('user_role') == 'resident' else None
    server_upload_time = datetime.now(timezone.utc)

    # Run AI-Powered Photo Verification first; AI-generated photos are rejected before saving
    verification_report = None
    evidence_id = None
    photo_phash = None
    evidence_risk_level = None
    verification_json = None

    if saved_filename:
        image_path = os.path.join(current_app.config['UPLOAD_FOLDER'], saved_filename)
        existing_hashes = (
            db.session.query(Issue.id, Issue.photo_phash)
            .filter(Issue.photo_phash.isnot(None))
            .all()
        )
        verification_report = verify_photo_with_optional_fastapi(
            image_path=image_path,
            reported_lat=latitude,
            reported_lng=longitude,
            existing_hashes=existing_hashes,
            app_gps_lat=gps_lat,
            app_gps_lng=gps_lng,
            is_live_capture=is_live_capture,
            uploaded_at=server_upload_time,
        )
        evidence_id = verification_report.get('evidence_id')
        photo_phash = verification_report.get('duplicate_detection', {}).get('phash')
        evidence_risk_level = verification_report.get('overall_risk')
        verification_json = json.dumps(verification_report)

        if verification_report.get('ai_generated_detected'):
            delete_upload_file(saved_filename)
            flash('AI-generated photo detected. Please upload a real camera-captured photo or submit the report without a photo.', 'error')
            return redirect(url_for('resident.report_page'))

    # Perform AI Enrichment only after the photo passes verification
    ai_result = enrich_report(description)

    # Save Issue to database
    issue = Issue(
        user_id=user_id,
        description=description,
        category=ai_result.get('category', 'Uncategorized'),
        priority=ai_result.get('priority', 'Medium'),
        summary=ai_result.get('summary', description[:100]),
        status="New",
        latitude=latitude,
        longitude=longitude,
        address=address or f"{latitude:.4f}, {longitude:.4f}",
        image_filename=saved_filename,
        is_out_of_bounds=False,
        evidence_id=evidence_id,
        photo_phash=photo_phash,
        is_live_capture=is_live_capture if saved_filename else False,
        gps_latitude=gps_lat,
        gps_longitude=gps_lng,
        photo_verification_json=verification_json,
        evidence_risk_level=evidence_risk_level,
        evidence_review_status="Pending Review" if saved_filename else "No Photo",
        created_at=server_upload_time,
        updated_at=server_upload_time,
    )

    db.session.add(issue)
    db.session.commit()

    flash(f'Report #{issue.id} submitted! Categorized as "{issue.category}" [{issue.priority}]. Civic Coins will be awarded after admin verification.', 'success')
    return redirect(url_for('resident.report_page', submitted_id=issue.id))
