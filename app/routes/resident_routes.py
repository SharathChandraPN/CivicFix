from flask import Blueprint, render_template, request, redirect, url_for, flash, current_app
from app.extensions import db
from app.models import Issue
from app.services.ai_service import enrich_report
from app.services.file_service import save_upload_file

resident_bp = Blueprint('resident', __name__)

def check_out_of_bounds(lat: float, lng: float) -> bool:
    # All global locations are valid for reporting
    return False

@resident_bp.route('/')
@resident_bp.route('/report', methods=['GET'])
def report_page():
    return render_template(
        'resident_form.html',
        categories=current_app.config.get('CATEGORIES', []),
        service_bounds=current_app.config.get('SERVICE_BOUNDS', {})
    )

@resident_bp.route('/report', methods=['POST'])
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

    from flask import session
    from app.models import User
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
