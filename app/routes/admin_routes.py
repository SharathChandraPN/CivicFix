from functools import wraps
from flask import Blueprint, render_template, request, redirect, url_for, flash, current_app, jsonify, session
from datetime import datetime, timezone
from app.extensions import db
from app.models import Issue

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
    search_query = request.args.get('search', '').strip()

    query = Issue.query

    if status_filter and status_filter != 'all':
        query = query.filter(Issue.status == status_filter)

    if category_filter and category_filter != 'all':
        query = query.filter(Issue.category == category_filter)

    if priority_filter and priority_filter != 'all':
        query = query.filter(Issue.priority == priority_filter)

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

    return render_template(
        'admin_dashboard.html',
        issues=issues,
        total_count=total_count,
        new_count=new_count,
        in_progress_count=in_progress_count,
        resolved_count=resolved_count,
        critical_count=critical_count,
        categories=current_app.config.get('CATEGORIES', []),
        priorities=current_app.config.get('PRIORITIES', []),
        statuses=current_app.config.get('STATUSES', []),
        selected_status=status_filter,
        selected_category=category_filter,
        selected_priority=priority_filter,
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
        db.session.commit()
        flash(f'Issue #{issue.id} status changed from "{old_status}" to "{new_status}".', 'success')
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
