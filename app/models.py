from datetime import datetime, timezone
from werkzeug.security import generate_password_hash, check_password_hash
from app.extensions import db

class User(db.Model):
    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default='resident')  # 'resident' or 'admin'
    admin_id_proof = db.Column(db.String(100), nullable=True)  # Authorized Govt ID for admin users
    phone = db.Column(db.String(20), nullable=True)  # OTP-verified mobile number (residents)
    civic_coins = db.Column(db.Integer, nullable=False, default=0)  # Coins earned only via resolved reports/rewards
    claimed_rewards = db.Column(db.Text, nullable=True, default='')  # Comma-separated claimed reward titles
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))

    issues = db.relationship('Issue', backref='reporter', lazy=True)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    @property
    def civic_level(self):
        coins = self.civic_coins or 0
        if coins >= 500:
            return {"title": "Platinum Champion", "icon": "💎", "badge_class": "pill-priority-critical"}
        elif coins >= 300:
            return {"title": "Gold Civic Hero", "icon": "🥇", "badge_class": "pill-priority-high"}
        elif coins >= 150:
            return {"title": "Silver Guardian", "icon": "🥈", "badge_class": "pill-priority-medium"}
        return {"title": "Bronze Resident", "icon": "🥉", "badge_class": "pill-priority-low"}

    def to_dict(self):
        return {
            "id": self.id,
            "name": self.name,
            "email": self.email,
            "role": self.role,
            "admin_id_proof": self.admin_id_proof,
            "phone": self.phone,
            "civic_coins": self.civic_coins,
            "civic_level": self.civic_level["title"]
        }

class Issue(db.Model):
    __tablename__ = 'issues'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    description = db.Column(db.Text, nullable=False)
    category = db.Column(db.String(50), nullable=False, default="Uncategorized")
    priority = db.Column(db.String(20), nullable=False, default="Medium")
    status = db.Column(db.String(20), nullable=False, default="New")
    summary = db.Column(db.Text, nullable=True)
    
    latitude = db.Column(db.Float, nullable=False, default=12.9716)
    longitude = db.Column(db.Float, nullable=False, default=77.5946)
    address = db.Column(db.String(255), nullable=True)
    
    image_filename = db.Column(db.String(255), nullable=True)
    is_out_of_bounds = db.Column(db.Boolean, nullable=False, default=False)
    ai_fraud_analysis = db.Column(db.Text, nullable=True)  # Stores JSON analysis of fraud audit

    # AI-Powered Photo Verification System fields
    evidence_id = db.Column(db.String(64), nullable=True)
    photo_phash = db.Column(db.String(64), nullable=True)
    is_live_capture = db.Column(db.Boolean, nullable=False, default=False)
    gps_latitude = db.Column(db.Float, nullable=True)
    gps_longitude = db.Column(db.Float, nullable=True)
    photo_verification_json = db.Column(db.Text, nullable=True)
    evidence_risk_level = db.Column(db.String(20), nullable=True)  # LOW RISK, MEDIUM RISK, HIGH RISK
    evidence_review_status = db.Column(db.String(20), nullable=False, default="Pending Review")
    evidence_review_reason = db.Column(db.Text, nullable=True)
    evidence_reviewed_by = db.Column(db.String(100), nullable=True)
    evidence_reviewed_at = db.Column(db.DateTime, nullable=True)

    # Civic Coin reward tracking (awarded only after admin resolves the issue)
    coins_awarded = db.Column(db.Boolean, nullable=False, default=False)
    coins_awarded_amount = db.Column(db.Integer, nullable=True)
    coins_awarded_at = db.Column(db.DateTime, nullable=True)
    
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    def to_dict(self):
        import json
        fraud_data = None
        if self.ai_fraud_analysis:
            try:
                fraud_data = json.loads(self.ai_fraud_analysis)
            except Exception:
                fraud_data = None

        verification_data = None
        if self.photo_verification_json:
            try:
                verification_data = json.loads(self.photo_verification_json)
            except Exception:
                verification_data = None

        return {
            "id": self.id,
            "user_id": self.user_id,
            "reporter_name": self.reporter.name if self.reporter else "Anonymous Resident",
            "description": self.description,
            "category": self.category,
            "priority": self.priority,
            "status": self.status,
            "summary": self.summary or self.description[:100],
            "latitude": self.latitude,
            "longitude": self.longitude,
            "address": self.address or f"{self.latitude:.4f}, {self.longitude:.4f}",
            "image_filename": self.image_filename,
            "image_url": f"/static/uploads/{self.image_filename}" if self.image_filename else None,
            "is_out_of_bounds": self.is_out_of_bounds,
            "ai_fraud_analysis": fraud_data,
            "evidence_id": self.evidence_id,
            "photo_phash": self.photo_phash,
            "is_live_capture": self.is_live_capture,
            "gps_latitude": self.gps_latitude,
            "gps_longitude": self.gps_longitude,
            "photo_verification": verification_data,
            "evidence_risk_level": self.evidence_risk_level,
            "evidence_review_status": self.evidence_review_status,
            "evidence_review_reason": self.evidence_review_reason,
            "evidence_reviewed_by": self.evidence_reviewed_by,
            "evidence_reviewed_at": self.evidence_reviewed_at.strftime("%Y-%m-%d %H:%M:%S") if self.evidence_reviewed_at else None,
            "coins_awarded": self.coins_awarded,
            "coins_awarded_amount": self.coins_awarded_amount,
            "created_at": self.created_at.strftime("%Y-%m-%d %H:%M:%S") if self.created_at else "",
            "updated_at": self.updated_at.strftime("%Y-%m-%d %H:%M:%S") if self.updated_at else ""
        }

    def __repr__(self):
        return f"<Issue {self.id} - {self.category} [{self.priority}] ({self.status})>"
