from functools import wraps
from flask import Blueprint, render_template, request, redirect, url_for, flash, current_app, session
from app.extensions import db
from app.models import Issue, User
from app.services.ai_service import enrich_report
from app.services.file_service import save_upload_file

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
    return render_template(
        'resident_form.html',
        categories=current_app.config.get('CATEGORIES', []),
        service_bounds=current_app.config.get('SERVICE_BOUNDS', {})
    )

@resident_bp.route('/report', methods=['POST'])
@resident_required
def submit_report():
    description = request.form.get('description', '').strip()
    if not description:
        flash('Please describe the issue before submitting.', 'error')
        return redirect(url_for('resident.report_page'))

    # Parse location coordinates
    try:
        latitude = float(request.form.get('latitude', 12.9716))
        longitude = float(request.form.get('longitude', 77.5946))
    except (ValueError, TypeError):
        latitude = 12.9716
        longitude = 77.5946

    address = request.form.get('address', '').strip()
    photo_file = request.files.get('photo')

    # Handle image upload
    saved_filename = None
    if photo_file and photo_file.filename != '':
        saved_filename = save_upload_file(photo_file)
        if not saved_filename:
            flash('Invalid image file format. Allowed: PNG, JPG, JPEG, WEBP, GIF.', 'error')
            return redirect(url_for('resident.report_page'))

    # Perform AI Enrichment (with automatic fallback resilience)
    ai_result = enrich_report(description)

    user_id = session.get('user_id') if session.get('user_role') == 'resident' else None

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
        is_out_of_bounds=False
    )

    db.session.add(issue)

    # Award Civic Coins to Resident
    earned_coins = 75 if saved_filename else 50
    coin_msg = ""
    if user_id:
        user = db.session.get(User, user_id)
        if user:
            user.civic_coins = (user.civic_coins or 0) + earned_coins
            session['user_coins'] = user.civic_coins
            coin_msg = f" 🪙 You earned +{earned_coins} Civic Coins! Balance: {user.civic_coins} Coins."

    db.session.commit()

    flash(f'Report #{issue.id} submitted! Categorized as "{issue.category}" [{issue.priority}].{coin_msg}', 'success')
    return redirect(url_for('resident.report_page', submitted_id=issue.id))
