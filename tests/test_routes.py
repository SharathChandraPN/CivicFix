import os
import sys
import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from app import create_app
from app.extensions import db
from app.models import Issue
from app.services.ai_service import enrich_report_fallback

@pytest.fixture
def app():
    app = create_app({
        'TESTING': True,
        'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
        'GROQ_API_KEY': '',
        'SECRET_KEY': 'test_secret'
    })
    
    with app.app_context():
        db.create_all()
        yield app
        db.drop_all()

@pytest.fixture
def client(app):
    return app.test_client()

def test_report_page_renders(client):
    res = client.get('/report')
    assert res.status_code == 200
    assert b"Report a Local Civic Issue" in res.data

def test_admin_dashboard_renders(client):
    with client.session_transaction() as sess:
        sess['user_id'] = 1
        sess['user_role'] = 'admin'
        sess['user_name'] = 'Officer Rajesh'
    res = client.get('/admin/')
    assert res.status_code == 200
    assert b"Municipal Dispatch Control Center" in res.data

def test_submit_report_and_database(client):
    res = client.post('/report', data={
        'description': 'Large pothole near Indiranagar metro station',
        'latitude': '12.9784',
        'longitude': '77.6408',
        'address': 'Indiranagar, Bengaluru'
    }, follow_redirects=True)
    
    assert res.status_code == 200
    assert b"submitted!" in res.data

    issue = Issue.query.first()
    assert issue is not None
    assert issue.category == "Roads & Potholes"
    assert issue.status == "New"

def test_admin_status_update(client, app):
    with app.app_context():
        issue = Issue(
            description="Broken streetlight",
            category="Street Lighting",
            priority="Medium",
            status="New",
            latitude=12.97,
            longitude=77.59
        )
        db.session.add(issue)
        db.session.commit()
        issue_id = issue.id

    with client.session_transaction() as sess:
        sess['user_id'] = 1
        sess['user_role'] = 'admin'
        sess['user_name'] = 'Officer Rajesh'

    res = client.post(f'/admin/issue/{issue_id}/status', data={'status': 'In Progress'}, follow_redirects=True)
    assert res.status_code == 200

    with app.app_context():
        updated = db.session.get(Issue, issue_id)
        assert updated.status == "In Progress"

def test_api_issues_endpoint(client, app):
    with app.app_context():
        issue = Issue(
            description="Garbage dump",
            category="Garbage & Sanitation",
            priority="High",
            status="New",
            latitude=12.97,
            longitude=77.59
        )
        db.session.add(issue)
        db.session.commit()

    res = client.get('/api/issues')
    assert res.status_code == 200
    data = res.get_json()
    assert len(data) == 1
    assert data[0]['category'] == "Garbage & Sanitation"

def test_hazard_keyword_escalation():
    result = enrich_report_fallback("Exposed live high voltage wire near school gate")
    assert result['priority'] == "Critical"
