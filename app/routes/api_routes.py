from flask import Blueprint, jsonify, request
from app.models import Issue

api_bp = Blueprint('api', __name__)

@api_bp.route('/issues', methods=['GET'])
def get_issues():
    status = request.args.get('status')
    category = request.args.get('category')
    priority = request.args.get('priority')

    query = Issue.query

    if status and status != 'all':
        query = query.filter(Issue.status == status)

    if category and category != 'all':
        query = query.filter(Issue.category == category)

    if priority and priority != 'all':
        query = query.filter(Issue.priority == priority)

    issues = query.order_by(Issue.created_at.desc()).all()
    return jsonify([issue.to_dict() for issue in issues])

@api_bp.route('/issue/<int:issue_id>', methods=['GET'])
def get_issue(issue_id):
    issue = Issue.query.get_or_404(issue_id)
    return jsonify(issue.to_dict())

@api_bp.route('/stats', methods=['GET'])
def get_stats():
    total = Issue.query.count()
    new_count = Issue.query.filter_by(status='New').count()
    ack_count = Issue.query.filter_by(status='Acknowledged').count()
    in_prog_count = Issue.query.filter_by(status='In Progress').count()
    resolved_count = Issue.query.filter_by(status='Resolved').count()
    critical_count = Issue.query.filter_by(priority='Critical').count()

    return jsonify({
        "total": total,
        "new": new_count,
        "acknowledged": ack_count,
        "in_progress": in_prog_count,
        "resolved": resolved_count,
        "critical": critical_count
    })

@api_bp.route('/users', methods=['GET'])
def get_users():
    from app.models import User
    users = User.query.order_by(User.created_at.desc()).all()
    return jsonify([user.to_dict() for user in users])

@api_bp.route('/database', methods=['GET'])
def get_database():
    from app.models import User
    users = User.query.all()
    issues = Issue.query.all()
    return jsonify({
        "total_users": len(users),
        "total_issues": len(issues),
        "users": [user.to_dict() for user in users],
        "issues": [issue.to_dict() for issue in issues]
    })
