import os
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

BASE_DIR = os.path.abspath(os.path.dirname(os.path.dirname(__file__)))

class Config:
    BASE_DIR = BASE_DIR
    SECRET_KEY = os.getenv('SECRET_KEY', 'civicfix_secret_key_demo_2026')
    SQLALCHEMY_DATABASE_URI = os.getenv('DATABASE_URL', f'sqlite:///{os.path.join(BASE_DIR, "instance", "civicfix.db")}')
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    UPLOAD_FOLDER = os.path.join(BASE_DIR, 'app', 'static', 'uploads')
    MAX_CONTENT_LENGTH = 10 * 1024 * 1024  # 10MB limit
    ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'webp', 'gif'}
    GROQ_API_KEY = os.getenv('GROQ_API_KEY', '')

    # Service Constants
    CATEGORIES = [
        "Roads & Potholes",
        "Garbage & Sanitation",
        "Street Lighting",
        "Water & Drainage",
        "Public Safety",
        "Parks & Environment",
        "Uncategorized"
    ]

    PRIORITIES = [
        "Critical",
        "High",
        "Medium",
        "Low"
    ]

    STATUSES = [
        "New",
        "Acknowledged",
        "In Progress",
        "Resolved"
    ]

    # Service Boundary (Tier 2 feature: Bengaluru bounding box demo)
    SERVICE_BOUNDS = {
        "min_lat": 12.7500,
        "max_lat": 13.1500,
        "min_lng": 77.4000,
        "max_lng": 77.8000
    }
