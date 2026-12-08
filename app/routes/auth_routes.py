import os
import re
from flask import Blueprint, render_template, request, redirect, url_for, flash, session, current_app, jsonify
from app.extensions import db
from app.models import User, Issue
from app.services import otp_service

auth_bp = Blueprint('auth', __name__)

PHONE_REGEX = re.compile(r'^[6-9]\d{9}$')  # Indian mobile: 10 digits starting 6-9


def _normalize_phone(raw: str):
    digits = re.sub(r'\D', '', raw or '')
    if len(digits) == 12 and digits.startswith('91'):
        digits = digits[2:]
    return digits

@auth_bp.route('/', methods=['GET'])
def landing():
    if session.get('user_role') == 'admin':
        return redirect(url_for('admin.dashboard'))
    if session.get('user_role') == 'resident':
        return redirect(url_for('resident.dashboard'))
    return redirect(url_for('auth.resident_login'))

# --- RESIDENT AUTHENTICATION ---

@auth_bp.route('/login/resident', methods=['GET', 'POST'])
def resident_login():
    if session.get('user_role') == 'resident' and session.get('user_id'):
        user = db.session.get(User, session['user_id'])
        if user and user.role == 'resident':
            return redirect(url_for('resident.dashboard'))
        session.clear()
    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '').strip()

        user = User.query.filter_by(email=email, role='resident').first()
        if user and user.check_password(password):
            session.clear()
            session['user_id'] = user.id
            session['user_name'] = user.name
            session['user_email'] = user.email
            session['user_role'] = 'resident'
            session['user_coins'] = user.civic_coins or 0
            flash(f'Welcome back, {user.name}!', 'success')
            return redirect(url_for('resident.dashboard'))
        else:
            flash('Invalid resident email or password.', 'error')

    return render_template('login_resident.html')

@auth_bp.route('/register/resident/send-otp', methods=['POST'])
def resident_send_otp():
    """Generates a 6-digit OTP for the given phone number (JSON API)."""
    data = request.get_json(silent=True) or request.form
    phone = _normalize_phone(data.get('phone', ''))

    if not PHONE_REGEX.match(phone):
        return jsonify({"success": False, "message": "Enter a valid 10-digit Indian mobile number."}), 400

    otp, error, cooldown = otp_service.send_otp(phone)
    if error:
        return jsonify({"success": False, "message": error, "cooldown": cooldown}), 429

    # Log OTP to console ONLY outside production (SMS gateway integration point)
    if current_app.debug or os.getenv('FLASK_ENV', 'development') != 'production':
        print(f"\n{'='*50}\n[CivicFix OTP] Phone: {phone} | OTP: {otp}\n{'='*50}\n")

    return jsonify({
        "success": True,
        "message": "OTP sent successfully. Valid for 2 minutes.",
        "cooldown": otp_service.RESEND_COOLDOWN_SECONDS,
    })


@auth_bp.route('/register/resident/verify-otp', methods=['POST'])
def resident_verify_otp():
    """Verifies the OTP entered by the user (JSON API)."""
    data = request.get_json(silent=True) or request.form
    phone = _normalize_phone(data.get('phone', ''))
    code = (data.get('otp') or '').strip()

    if not PHONE_REGEX.match(phone):
        return jsonify({"success": False, "message": "Enter a valid 10-digit Indian mobile number."}), 400
    if not code:
        return jsonify({"success": False, "message": "Please enter the OTP."}), 400

    ok, message = otp_service.verify_otp(phone, code)
    if ok:
        session['otp_verified_phone'] = phone
        return jsonify({"success": True, "message": message})
    return jsonify({"success": False, "message": message}), 400


@auth_bp.route('/register/resident', methods=['GET', 'POST'])
def resident_register():
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '').strip()
        phone = _normalize_phone(request.form.get('phone', ''))

        if not name or not email or not password or not phone:
            flash('Please fill in all required fields including mobile number.', 'error')
            return redirect(url_for('auth.resident_register'))

        if not PHONE_REGEX.match(phone):
            flash('Please enter a valid 10-digit Indian mobile number.', 'error')
            return redirect(url_for('auth.resident_register'))

        # Backend-enforced OTP verification: phone must be verified in this session
        if session.get('otp_verified_phone') != phone:
            flash('Please verify your mobile number with OTP before creating the account.', 'error')
            return redirect(url_for('auth.resident_register'))

        existing_user = User.query.filter_by(email=email).first()
        if existing_user:
            flash('Email already registered. Please log in.', 'warning')
            return redirect(url_for('auth.resident_login'))

        existing_phone = User.query.filter_by(phone=phone, role='resident').first()
        if existing_phone:
            flash('This mobile number is already registered. Please log in.', 'warning')
            return redirect(url_for('auth.resident_login'))

        new_user = User(name=name, email=email, role='resident', phone=phone)
        new_user.set_password(password)

        db.session.add(new_user)
        db.session.commit()

        session.pop('otp_verified_phone', None)
        flash('Resident account created successfully! Mobile number verified. Please log in.', 'success')
        return redirect(url_for('auth.resident_login'))

    # Clear stale verification if user re-opens the form
    session.pop('otp_verified_phone', None)
    return render_template('register_resident.html')

# --- ADMIN AUTHENTICATION ---

@auth_bp.route('/login/admin', methods=['GET', 'POST'])
def admin_login():
    if session.get('user_role') == 'admin' and session.get('user_id'):
        user = db.session.get(User, session['user_id'])
        if user and user.role == 'admin':
            return redirect(url_for('admin.dashboard'))
        session.clear()
    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '').strip()

        user = User.query.filter_by(email=email, role='admin').first()
        if user and user.check_password(password):
            session.clear()
            session['user_id'] = user.id
            session['user_name'] = user.name
            session['user_email'] = user.email
            session['user_role'] = 'admin'
            session['admin_id_proof'] = user.admin_id_proof
            flash(f'Admin Access Granted. Welcome, Officer {user.name}!', 'success')
            return redirect(url_for('admin.dashboard'))
        else:
            flash('Invalid administrator credentials or unauthorized ID.', 'error')

    return render_template('login_admin.html')

@auth_bp.route('/register/admin', methods=['GET', 'POST'])
def admin_register():
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '').strip()
        admin_id_proof = request.form.get('admin_id_proof', '').strip()

        if not name or not email or not password or not admin_id_proof:
            flash('Official ID Proof and all fields are strictly required for Admin registration.', 'error')
            return redirect(url_for('auth.admin_register'))

        existing_user = User.query.filter_by(email=email).first()
        if existing_user:
            flash('Email already registered. Please log in.', 'warning')
            return redirect(url_for('auth.admin_login'))

        new_admin = User(
            name=name,
            email=email,
            role='admin',
            admin_id_proof=admin_id_proof
        )
        new_admin.set_password(password)

        db.session.add(new_admin)
        db.session.commit()

        flash('Authorized Admin Account created successfully! Please log in with your credentials.', 'success')
        return redirect(url_for('auth.admin_login'))

    return render_template('register_admin.html')

# --- PROFILE & PASSWORD MANAGEMENT ---

@auth_bp.route('/profile', methods=['GET'])
def profile():
    if 'user_id' not in session:
        flash('Please log in to access your profile.', 'error')
        return redirect(url_for('auth.landing'))

    user = db.session.get(User, session['user_id'])
    if not user:
        session.clear()
        return redirect(url_for('auth.landing'))

    my_issues = []
    if user.role == 'resident':
        my_issues = Issue.query.filter_by(user_id=user.id).order_by(Issue.created_at.desc()).all()

    return render_template('profile.html', user=user, my_issues=my_issues)

@auth_bp.route('/profile/update-info', methods=['POST'])
def update_profile_info():
    if 'user_id' not in session:
        flash('Session expired. Please log in.', 'error')
        return redirect(url_for('auth.landing'))

    user = db.session.get(User, session['user_id'])
    if not user:
        return redirect(url_for('auth.landing'))

    new_name = request.form.get('name', '').strip()
    new_email = request.form.get('email', '').strip().lower()

    if not new_name or not new_email:
        flash('Name and Email cannot be empty.', 'error')
        return redirect(url_for('auth.profile'))

    # Check if email is taken by another user
    existing = User.query.filter(User.email == new_email, User.id != user.id).first()
    if existing:
        flash('This email address is already used by another account.', 'error')
        return redirect(url_for('auth.profile'))

    user.name = new_name
    user.email = new_email
    db.session.commit()

    # Update active session info
    session['user_name'] = user.name
    session['user_email'] = user.email

    flash('Profile details updated successfully!', 'success')
    return redirect(url_for('auth.profile'))

@auth_bp.route('/profile/change-password', methods=['POST'])
def change_password():
    if 'user_id' not in session:
        flash('Session expired. Please log in.', 'error')
        return redirect(url_for('auth.landing'))

    user = db.session.get(User, session['user_id'])
    if not user:
        return redirect(url_for('auth.landing'))

    current_password = request.form.get('current_password', '').strip()
    new_password = request.form.get('new_password', '').strip()
    confirm_password = request.form.get('confirm_password', '').strip()

    if not current_password or not new_password or not confirm_password:
        flash('Please fill in all password fields.', 'error')
        return redirect(url_for('auth.profile'))

    if not user.check_password(current_password):
        flash('Current password is incorrect.', 'error')
        return redirect(url_for('auth.profile'))

    if new_password != confirm_password:
        flash('New password and confirm password do not match.', 'error')
        return redirect(url_for('auth.profile'))

    if len(new_password) < 4:
        flash('Password must be at least 4 characters long.', 'error')
        return redirect(url_for('auth.profile'))

    user.set_password(new_password)
    db.session.commit()

    flash('Password changed successfully!', 'success')
    return redirect(url_for('auth.profile'))

@auth_bp.route('/rewards/claim', methods=['POST'])
def claim_reward():
    if 'user_id' not in session:
        flash('Please log in to claim rewards.', 'error')
        return redirect(url_for('auth.landing'))

    user = db.session.get(User, session['user_id'])
    if not user or user.role != 'resident':
        flash('Only citizen residents can claim rewards.', 'error')
        return redirect(url_for('auth.profile'))

    reward_id = request.form.get('reward_id', '').strip()
    
    rewards_catalog = {
        'reward_1': {'title': '1-Day Municipal Bus Pass', 'cost': 100, 'icon': '🚌'},
        'reward_2': {'title': 'Eco-Park & Botanical Garden Pass', 'cost': 250, 'icon': '🌳'},
        'reward_3': {'title': 'Civic Hero Certificate & Tax Rebate', 'cost': 500, 'icon': '🏆'}
    }

    if reward_id not in rewards_catalog:
        flash('Invalid reward selection.', 'error')
        return redirect(url_for('auth.profile'))

    reward = rewards_catalog[reward_id]
    cost = reward['cost']

    if (user.civic_coins or 0) < cost:
        flash(f'Insufficient Civic Coins. You need {cost} coins for this reward.', 'error')
        return redirect(url_for('auth.profile'))

    import uuid
    voucher_code = f"CIVIC-{uuid.uuid4().hex[:6].upper()}"
    claimed_entry = f"{reward['icon']} {reward['title']} (Code: {voucher_code})"

    user.civic_coins -= cost
    current_claimed = user.claimed_rewards.split("|||") if user.claimed_rewards else []
    current_claimed.append(claimed_entry)
    user.claimed_rewards = "|||".join(current_claimed)

    session['user_coins'] = user.civic_coins
    db.session.commit()

    flash(f'🎉 Claimed {reward["title"]}! Voucher Code: {voucher_code}. Remaining Balance: {user.civic_coins} Coins.', 'success')
    return redirect(url_for('auth.profile'))

# --- LOGOUT ---

@auth_bp.route('/logout')
def logout():
    role = session.get('user_role')
    session.clear()
    flash('Logged out successfully.', 'info')
    if role == 'admin':
        return redirect(url_for('auth.admin_login'))
    return redirect(url_for('auth.resident_login'))
