import os
import sys
import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from app import create_app
from app.extensions import db
from app.models import Issue, User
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
    with client.session_transaction() as sess:
        sess['user_id'] = 2
        sess['user_role'] = 'resident'
        sess['user_name'] = 'Ananya'
    res = client.get('/report')
    assert res.status_code == 200
    assert b"Report a Local Civic Issue" in res.data
    assert b"Start voice input" in res.data
    assert b"voice-input-status" in res.data
    assert b"holiday-snowfall" in res.data

def test_admin_login_page_is_separate_from_resident_session(client):
    with client.session_transaction() as sess:
        sess['user_id'] = 2
        sess['user_role'] = 'resident'
        sess['user_name'] = 'Ananya'

    res = client.get('/login/admin')

    assert res.status_code == 200
    assert b'Municipal Administrator Portal' in res.data
    assert b'Ananya' not in res.data
    assert b'Log In as Administrator' in res.data

    admin_alias_res = client.get('/admin/login', follow_redirects=True)
    assert admin_alias_res.status_code == 200
    assert b'Log In as Administrator' in admin_alias_res.data

def test_admin_login_clears_previous_resident_session(client, app):
    with app.app_context():
        admin = User(name='Officer Asha', email='asha.admin@example.com', role='admin')
        admin.set_password('admin-pass')
        db.session.add(admin)
        db.session.commit()

    with client.session_transaction() as sess:
        sess['user_id'] = 2
        sess['user_role'] = 'resident'
        sess['user_name'] = 'Ananya'
        sess['user_coins'] = 100

    res = client.post('/login/admin', data={
        'email': 'asha.admin@example.com',
        'password': 'admin-pass'
    })

    assert res.status_code == 302
    assert res.headers['Location'].endswith('/admin/')
    with client.session_transaction() as sess:
        assert sess['user_role'] == 'admin'
        assert sess['user_name'] == 'Officer Asha'
        assert 'user_coins' not in sess

def test_admin_dashboard_renders(client):
    with client.session_transaction() as sess:
        sess['user_id'] = 1
        sess['user_role'] = 'admin'
        sess['user_name'] = 'Officer Rajesh'
    res = client.get('/admin/')
    assert res.status_code == 200
    assert b"Municipal Dispatch Control Center" in res.data

def test_submit_report_and_database(client, app):
    with app.app_context():
        user = User(name="Ananya", email="ananya_report@example.com", role="resident")
        user.set_password("pass123")
        db.session.add(user)
        db.session.commit()
        user_id = user.id

    with client.session_transaction() as sess:
        sess['user_id'] = user_id
        sess['user_role'] = 'resident'
        sess['user_name'] = 'Ananya'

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
    assert issue.user_id == user_id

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

    with client.session_transaction() as sess:
        sess['user_id'] = 1
        sess['user_role'] = 'admin'

    res = client.get('/api/issues')
    assert res.status_code == 200
    data = res.get_json()
    assert len(data) == 1
    assert data[0]['category'] == "Garbage & Sanitation"

def test_hazard_keyword_escalation():
    result = enrich_report_fallback("Exposed live high voltage wire near school gate")
    assert result['priority'] == "Critical"

def test_resident_dashboard_requires_login(client):
    res = client.get('/resident/dashboard', follow_redirects=False)
    assert res.status_code == 302
    assert '/login/resident' in res.location

def test_admin_cannot_access_resident_dashboard(client):
    with client.session_transaction() as sess:
        sess['user_id'] = 1
        sess['user_role'] = 'admin'
    res = client.get('/resident/dashboard', follow_redirects=False)
    assert res.status_code == 302
    assert '/login/resident' in res.location

def test_resident_cannot_access_admin_dashboard(client):
    with client.session_transaction() as sess:
        sess['user_id'] = 2
        sess['user_role'] = 'resident'
    res = client.get('/admin/dashboard', follow_redirects=False)
    assert res.status_code == 302
    assert '/login/admin' in res.location

def test_resident_dashboard_renders_own_issues(client, app):
    with app.app_context():
        res_user = User(name="Ananya", email="ananya@example.com", role="resident")
        res_user.set_password("pass123")
        other_user = User(name="Other", email="other@example.com", role="resident")
        other_user.set_password("pass123")
        db.session.add_all([res_user, other_user])
        db.session.commit()

        own_issue = Issue(
            user_id=res_user.id,
            description="Own resident streetlight issue",
            summary="Own streetlight summary",
            category="Street Lighting",
            priority="Medium",
            status="New",
            latitude=12.97,
            longitude=77.59
        )
        other_issue = Issue(
            user_id=other_user.id,
            description="Other resident pothole issue",
            summary="Other pothole summary",
            category="Roads & Potholes",
            priority="High",
            status="New",
            latitude=12.98,
            longitude=77.60
        )
        db.session.add_all([own_issue, other_issue])
        db.session.commit()

    login_res = client.post('/login/resident', data={
        'email': 'ananya@example.com',
        'password': 'pass123'
    }, follow_redirects=False)
    assert login_res.status_code == 302
    assert '/resident/dashboard' in login_res.location

    dash_res = client.get('/resident/dashboard')
    assert dash_res.status_code == 200
    assert b"Citizen Resident Dashboard" in dash_res.data
    assert b"Own streetlight summary" in dash_res.data
    assert b"Other pothole summary" not in dash_res.data

def test_unauthenticated_access_blocked(client):
    root_res = client.get('/', follow_redirects=False)
    assert root_res.status_code == 302
    assert '/login/resident' in root_res.location

    login_page = client.get('/login/resident')
    assert login_page.status_code == 200
    assert b"Switch Portal" not in login_page.data
    assert b"Community Feed" not in login_page.data

    assert client.get('/report', follow_redirects=False).status_code == 302
    assert client.get('/feed', follow_redirects=False).status_code == 302
    assert client.get('/api/issues').status_code == 401
    assert client.get('/api/users').status_code == 403
