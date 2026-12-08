from functools import wraps
from flask import Blueprint, render_template, request, redirect, url_for, flash, current_app, jsonify, session
from datetime import datetime, timezone
from app.extensions import db
from app.models import Issue, User

admin_bp = Blueprint('admin', __name__)

def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if session.get('user_role') != 'admin':
            flash('Municipal Administrator login and authorized ID authentication required.', 'error')
            return redirect(url_for('auth.admin_login'))
        return f(*args, **kwargs)
    return decorated_function

@admin_bp.route('/login', methods=['GET'])
def login_redirect():
    return redirect(url_for('auth.admin_login'))

@admin_bp.route('/', methods=['GET'])
@admin_bp.route('/dashboard', methods=['GET'])
@admin_required
def dashboard():
    status_filter = request.args.get('status', 'all')
    category_filter = request.args.get('category', 'all')
    priority_filter = request.args.get('priority', 'all')
    risk_filter = request.args.get('risk', 'all')
    search_query = request.args.get('search', '').strip()

    query = Issue.query

    if status_filter and status_filter != 'all':
        query = query.filter(Issue.status == status_filter)

    if category_filter and category_filter != 'all':
        query = query.filter(Issue.category == category_filter)

    if priority_filter and priority_filter != 'all':
        query = query.filter(Issue.priority == priority_filter)

    if risk_filter and risk_filter != 'all':
        query = query.filter(Issue.evidence_risk_level == risk_filter)

    if search_query:
        query = query.filter(
            (Issue.description.ilike(f"%{search_query}%")) |
            (Issue.summary.ilike(f"%{search_query}%")) |
            (Issue.address.ilike(f"%{search_query}%"))
        )

    issues = query.order_by(Issue.created_at.desc()).all()

    # Calculate summary metrics for dashboard cards
    total_count = Issue.query.count()
    new_count = Issue.query.filter_by(status='New').count()
    in_progress_count = Issue.query.filter(Issue.status.in_(['Acknowledged', 'In Progress'])).count()
    resolved_count = Issue.query.filter_by(status='Resolved').count()
    critical_count = Issue.query.filter_by(priority='Critical').count()
    high_risk_count = Issue.query.filter_by(evidence_risk_level='HIGH RISK').count()

    return render_template(
        'admin_dashboard.html',
        issues=issues,
        total_count=total_count,
        new_count=new_count,
        in_progress_count=in_progress_count,
        resolved_count=resolved_count,
        critical_count=critical_count,
        high_risk_count=high_risk_count,
        categories=current_app.config.get('CATEGORIES', []),
        priorities=current_app.config.get('PRIORITIES', []),
        statuses=current_app.config.get('STATUSES', []),
        selected_status=status_filter,
        selected_category=category_filter,
        selected_priority=priority_filter,
        selected_risk=risk_filter,
        search_query=search_query
    )

@admin_bp.route('/issue/<int:issue_id>', methods=['GET'])
@admin_required
def issue_detail(issue_id):
    issue = Issue.query.get_or_404(issue_id)
    return render_template(
        'admin_issue_detail.html',
        issue=issue,
        statuses=current_app.config.get('STATUSES', []),
        priorities=current_app.config.get('PRIORITIES', [])
    )

@admin_bp.route('/issue/<int:issue_id>/status', methods=['POST'])
@admin_required
def update_status(issue_id):
    issue = Issue.query.get_or_404(issue_id)
    new_status = request.form.get('status')
    valid_statuses = current_app.config.get('STATUSES', [])

    if new_status in valid_statuses:
        old_status = issue.status
        issue.status = new_status
        issue.updated_at = datetime.now(timezone.utc)

        coin_msg = ""
        if new_status == 'Resolved' and issue.user_id and not issue.coins_awarded:
            resident = db.session.get(User, issue.user_id)
            if resident and resident.role == 'resident':
                earned_coins = 75 if issue.image_filename else 50
                resident.civic_coins = (resident.civic_coins or 0) + earned_coins
                issue.coins_awarded = True
                issue.coins_awarded_amount = earned_coins
                issue.coins_awarded_at = datetime.now(timezone.utc)
                coin_msg = f' {resident.name} earned {earned_coins} Civic Coins after resolution.'

        db.session.commit()
        flash(f'Issue #{issue.id} status changed from "{old_status}" to "{new_status}".{coin_msg}', 'success')
    else:
        flash('Invalid status selection.', 'error')

    referrer = request.referrer
    if referrer and '/admin/issue/' in referrer:
        return redirect(url_for('admin.issue_detail', issue_id=issue.id))
    return redirect(url_for('admin.dashboard'))

@admin_bp.route('/issue/<int:issue_id>/priority', methods=['POST'])
@admin_required
def update_priority(issue_id):
    issue = Issue.query.get_or_404(issue_id)
    new_priority = request.form.get('priority')
    valid_priorities = current_app.config.get('PRIORITIES', [])

    if new_priority in valid_priorities:
        old_priority = issue.priority
        issue.priority = new_priority
        issue.updated_at = datetime.now(timezone.utc)
        db.session.commit()
        flash(f'Issue #{issue.id} priority changed from [{old_priority}] to [{new_priority}].', 'success')
    else:
        flash('Invalid priority selection.', 'error')

    referrer = request.referrer
    if referrer and '/admin/issue/' in referrer:
        return redirect(url_for('admin.issue_detail', issue_id=issue.id))
    return redirect(url_for('admin.dashboard'))

@admin_bp.route('/issue/<int:issue_id>/analyze-fraud', methods=['POST'])
@admin_required
def run_fraud_analysis(issue_id):
    import json
    from app.services.ai_service import analyze_report_authenticity
    issue = Issue.query.get_or_404(issue_id)

    analysis = analyze_report_authenticity(issue.to_dict())
    issue.ai_fraud_analysis = json.dumps(analysis)
    db.session.commit()

    if request.is_json or request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return jsonify(analysis)

    flash(f"AI Fraud Audit complete: {analysis.get('status_label')} ({analysis.get('confidence_score')}% Confidence).", "success" if analysis.get('is_authentic') else "warning")
    return redirect(url_for('admin.issue_detail', issue_id=issue.id))


@admin_bp.route('/issue/<int:issue_id>/verify-photo', methods=['POST'])
@admin_required
def verify_issue_photo(issue_id):
    import json
    import os
    from app.services.photo_verification import verify_photo_with_optional_fastapi

    issue = Issue.query.get_or_404(issue_id)
    if not issue.image_filename:
        flash('No photograph attached to this report to verify.', 'warning')
        return redirect(url_for('admin.issue_detail', issue_id=issue.id))

    image_path = os.path.join(current_app.config['UPLOAD_FOLDER'], issue.image_filename)
    existing_hashes = (
        db.session.query(Issue.id, Issue.photo_phash)
        .filter(Issue.photo_phash.isnot(None), Issue.id != issue.id)
        .all()
    )
    report = verify_photo_with_optional_fastapi(
        image_path=image_path,
        reported_lat=issue.latitude,
        reported_lng=issue.longitude,
        existing_hashes=existing_hashes,
        app_gps_lat=issue.gps_latitude,
        app_gps_lng=issue.gps_longitude,
        is_live_capture=bool(issue.is_live_capture),
        evidence_id=issue.evidence_id,
        uploaded_at=issue.created_at.replace(tzinfo=timezone.utc) if issue.created_at and issue.created_at.tzinfo is None else issue.created_at,
    )

    issue.evidence_id = report.get('evidence_id')
    issue.photo_phash = report.get('duplicate_detection', {}).get('phash')
    issue.photo_verification_json = json.dumps(report)
    issue.evidence_risk_level = report.get('overall_risk')
    issue.updated_at = datetime.now(timezone.utc)

    ai_generated_detected = bool(report.get('ai_generated_detected'))
    if ai_generated_detected:
        issue.evidence_review_status = 'Rejected'
        issue.evidence_review_reason = report.get('photo_rejection_reason') or 'AI-generated image detected.'
        issue.evidence_reviewed_by = 'CivicFix AI Verification'
        issue.evidence_reviewed_at = datetime.now(timezone.utc)

    db.session.commit()

    if ai_generated_detected:
        flash('Photo Verification complete: HIGH RISK — AI-generated image rejected and cannot be accepted as evidence.', 'warning')
    else:
        flash(f"Photo Verification complete: {issue.evidence_risk_level} (Score: {report.get('risk_score')}/100).", 'success' if issue.evidence_risk_level == 'LOW RISK' else 'warning')
    return redirect(url_for('admin.issue_detail', issue_id=issue.id))


@admin_bp.route('/issue/<int:issue_id>/evidence-review', methods=['POST'])
@admin_required
def review_evidence(issue_id):
    issue = Issue.query.get_or_404(issue_id)
    decision = request.form.get('decision', '').strip()
    reason = request.form.get('reason', '').strip()

    if decision not in ('Accepted', 'Rejected'):
        flash('Invalid evidence review decision.', 'error')
        return redirect(url_for('admin.issue_detail', issue_id=issue.id))

    if decision == 'Accepted':
        verification = issue.to_dict().get('photo_verification') or {}
        if verification.get('ai_generated_detected') or verification.get('photo_evidence_status') == 'REJECTED':
            flash('AI-generated photo evidence cannot be accepted. Reject it or request a real camera-captured photo.', 'error')
            return redirect(url_for('admin.issue_detail', issue_id=issue.id))

    if not reason:
        flash('Please provide a reason when accepting or rejecting photo evidence.', 'error')
        return redirect(url_for('admin.issue_detail', issue_id=issue.id))

    issue.evidence_review_status = decision
    issue.evidence_review_reason = reason
    issue.evidence_reviewed_by = session.get('user_name', 'Municipal Administrator')
    issue.evidence_reviewed_at = datetime.now(timezone.utc)
    issue.updated_at = datetime.now(timezone.utc)
    db.session.commit()

    flash(f'Photo evidence for Issue #{issue.id} marked as {decision}.', 'success' if decision == 'Accepted' else 'warning')
    return redirect(url_for('admin.issue_detail', issue_id=issue.id))


@admin_bp.route('/database', methods=['GET'])
@admin_required
def database_viewer():
    users = User.query.order_by(User.id.asc()).all()
    issues = Issue.query.order_by(Issue.id.asc()).all()
    return render_template(
        'admin_database.html',
        users=users,
        issues=issues
    )
