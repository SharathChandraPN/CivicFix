import os
from flask import Flask
from app.config import Config
from app.extensions import db

def create_app(config_object=Config):
    app = Flask(__name__)
    app.config.from_object(Config)
    if isinstance(config_object, dict):
        app.config.update(config_object)
    elif config_object and config_object != Config:
        app.config.from_object(config_object)

    # Initialize extensions
    db.init_app(app)

    # Ensure instance and upload directories exist
    os.makedirs(os.path.join(app.config['BASE_DIR'], 'instance'), exist_ok=True)
    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

    # Register blueprints
    from app.routes.auth_routes import auth_bp
    from app.routes.resident_routes import resident_bp
    from app.routes.admin_routes import admin_bp
    from app.routes.api_routes import api_bp
    from app.routes.public_routes import public_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(resident_bp)
    app.register_blueprint(admin_bp, url_prefix='/admin')
    app.register_blueprint(api_bp, url_prefix='/api')
    app.register_blueprint(public_bp)

    # Create database tables automatically & auto-align missing columns
    with app.app_context():
        db.create_all()
        try:
            with db.engine.connect() as conn:
                user_cols = [row[1] for row in conn.execute(db.text("PRAGMA table_info(users)")).fetchall()]
                if 'civic_coins' not in user_cols:
                    conn.execute(db.text("ALTER TABLE users ADD COLUMN civic_coins INTEGER DEFAULT 100"))
                if 'claimed_rewards' not in user_cols:
                    conn.execute(db.text("ALTER TABLE users ADD COLUMN claimed_rewards TEXT DEFAULT ''"))

                issue_cols = [row[1] for row in conn.execute(db.text("PRAGMA table_info(issues)")).fetchall()]
                if 'ai_fraud_analysis' not in issue_cols:
                    conn.execute(db.text("ALTER TABLE issues ADD COLUMN ai_fraud_analysis TEXT"))
                conn.commit()
        except Exception:
            pass

    return app
