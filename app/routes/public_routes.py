from flask import Blueprint, render_template, request, current_app, session, redirect, url_for, flash
from app.models import Issue

public_bp = Blueprint('public', __name__)

@public_bp.route('/feed', methods=['GET'])
def community_feed():
    if 'user_id' not in session:
        flash('Please log in to view the Community Feed.', 'error')
        return redirect(url_for('auth.resident_login'))
    status_filter = request.args.get('status', 'all')
    category_filter = request.args.get('category', 'all')

    query = Issue.query

    if status_filter and status_filter != 'all':
        query = query.filter(Issue.status == status_filter)

    if category_filter and category_filter != 'all':
        query = query.filter(Issue.category == category_filter)

    issues = query.order_by(Issue.created_at.desc()).limit(50).all()

    return render_template(
        'community_feed.html',
        issues=issues,
        categories=current_app.config.get('CATEGORIES', []),
        selected_status=status_filter,
        selected_category=category_filter
    )
