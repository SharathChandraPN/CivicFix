import os
import sys
from datetime import datetime, timedelta, timezone

# Ensure project directory is in python path
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

from app import create_app
from app.extensions import db
from app.models import Issue, User

def create_sample_placeholder_images(upload_folder):
    """
    Creates lightweight SVG sample images in the static uploads folder
    so demo cards render realistic photo thumbnails immediately.
    """
    os.makedirs(upload_folder, exist_ok=True)
    
    samples = {
        "pothole_demo.svg": ("#ef4444", "Pothole Hazard", "Road Crater on 100ft Road"),
        "garbage_demo.svg": ("#f59e0b", "Garbage Dump", "Overflowing Bin Indiranagar"),
        "wire_demo.svg": ("#dc2626", "CRITICAL HAZARD", "Live Wire Hanging Low"),
        "streetlight_demo.svg": ("#38bdf8", "Streetlight Out", "Dark Corridor Koramangala"),
        "water_leak_demo.svg": ("#10b981", "Water Pipe Leak", "Main Supply Burst Jayanagar")
    }
    
    for filename, (bg_color, title, desc) in samples.items():
        file_path = os.path.join(upload_folder, filename)
        svg_content = f'''<svg xmlns="http://www.w3.org/2000/svg" width="600" height="400" viewBox="0 0 600 400">
  <rect width="600" height="400" fill="#131b2e"/>
  <rect x="20" y="20" width="560" height="360" rx="16" fill="none" stroke="{bg_color}" stroke-width="4"/>
  <circle cx="300" cy="160" r="60" fill="{bg_color}" opacity="0.2"/>
  <path d="M300 130 L300 170 M300 190 L300 195" stroke="{bg_color}" stroke-width="8" stroke-linecap="round"/>
  <text x="300" y="270" font-family="sans-serif" font-size="28" font-weight="bold" fill="#ffffff" text-anchor="middle">{title}</text>
  <text x="300" y="310" font-family="sans-serif" font-size="18" fill="#94a3b8" text-anchor="middle">{desc}</text>
</svg>'''
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(svg_content)

def seed_database():
    app = create_app()
    with app.app_context():
        # Re-create database schema cleanly
        db.drop_all()
        db.create_all()

        upload_folder = app.config['UPLOAD_FOLDER']
        create_sample_placeholder_images(upload_folder)

        # Seed Pre-built Demo Admin Account
        admin_user = User(
            name="Officer Rajesh Kumar",
            email="admin@civicfix.gov",
            role="admin",
            admin_id_proof="GOVT-ADM-2026-001"
        )
        admin_user.set_password("admin123")
        db.session.add(admin_user)

        # Seed Pre-built Demo Resident Account
        resident_user = User(
            name="Ananya Sharma",
            email="resident@civicfix.com",
            role="resident"
        )
        resident_user.set_password("resident123")
        db.session.add(resident_user)

        db.session.commit()

        now = datetime.now(timezone.utc)

        synthetic_issues = [
            {
                "description": "DANGEROUS HAZARD: Exposed live high-voltage electric wire snapped and hanging low right next to the primary school entry gate. Immediate risk of electrocution!",
                "category": "Public Safety",
                "priority": "Critical",
                "status": "New",
                "summary": "CRITICAL HAZARD: Snapped high-voltage live wire hanging near school gate.",
                "latitude": 12.9784,
                "longitude": 77.6408,
                "address": "100 Feet Road, Indiranagar, Bengaluru",
                "image_filename": "wire_demo.svg",
                "is_out_of_bounds": False,
                "created_at": now - timedelta(hours=1)
            },
            {
                "description": "Massive deep pothole crater in the center lane of 80 Feet Road. Multiple two-wheelers have skidded and damaged suspensions. Needs immediate asphalt patching.",
                "category": "Roads & Potholes",
                "priority": "High",
                "status": "In Progress",
                "summary": "Deep asphalt crater on 80 Feet Road causing vehicle skids.",
                "latitude": 12.9345,
                "longitude": 77.6101,
                "address": "4th Block, Koramangala, Bengaluru",
                "image_filename": "pothole_demo.svg",
                "is_out_of_bounds": False,
                "created_at": now - timedelta(hours=3)
            },
            {
                "description": "Severe garbage dump buildup spilling onto pedestrian sidewalk outside Metro station. Unbearable stench and breeding ground for mosquitoes.",
                "category": "Garbage & Sanitation",
                "priority": "High",
                "status": "New",
                "summary": "Uncollected commercial waste overflow spilling onto sidewalk.",
                "latitude": 12.9756,
                "longitude": 77.6067,
                "address": "MG Road Metro Station Exit 2, Bengaluru",
                "image_filename": "garbage_demo.svg",
                "is_out_of_bounds": False,
                "created_at": now - timedelta(hours=5)
            },
            {
                "description": "Main drinking water pipeline burst creating heavy street flooding and severe loss of clean drinking water for past 12 hours.",
                "category": "Water & Drainage",
                "priority": "Critical",
                "status": "Acknowledged",
                "summary": "Main water pipeline burst flooding 11th Main road.",
                "latitude": 12.9250,
                "longitude": 77.5938,
                "address": "11th Main, 4th T Block, Jayanagar, Bengaluru",
                "image_filename": "water_leak_demo.svg",
                "is_out_of_bounds": False,
                "created_at": now - timedelta(hours=7)
            },
            {
                "description": "Four consecutive street lights non-functional along the residential stretch. Entire street is pitch dark creating safety risk for night commuters.",
                "category": "Street Lighting",
                "priority": "Medium",
                "status": "New",
                "summary": "Four broken LED streetlights resulting in dark residential corridor.",
                "latitude": 12.9116,
                "longitude": 77.6389,
                "address": "27th Main Road, Sector 1, HSR Layout, Bengaluru",
                "image_filename": "streetlight_demo.svg",
                "is_out_of_bounds": False,
                "created_at": now - timedelta(hours=10)
            },
            {
                "description": "Large fallen tree branch blocking the left lane of ITPB Main Road near SAP labs entrance following last night's heavy wind storm.",
                "category": "Parks & Environment",
                "priority": "High",
                "status": "In Progress",
                "summary": "Storm-damaged tree branch obstructing traffic near ITPL.",
                "latitude": 12.9852,
                "longitude": 77.7289,
                "address": "ITPB Main Road, Whitefield, Bengaluru",
                "image_filename": "pothole_demo.svg",
                "is_out_of_bounds": False,
                "created_at": now - timedelta(hours=14)
            },
            {
                "description": "Stormwater drain cover broken leaving a 2-foot open hole on the walkway near the bus shelter. High risk for pedestrians at night.",
                "category": "Water & Drainage",
                "priority": "Critical",
                "status": "Acknowledged",
                "summary": "Broken stormwater drain concrete slab creating pedestrian hazard.",
                "latitude": 13.0358,
                "longitude": 77.5970,
                "address": "Hebbal Flyover Bus Stop, Bengaluru",
                "image_filename": "wire_demo.svg",
                "is_out_of_bounds": False,
                "created_at": now - timedelta(hours=18)
            },
            {
                "description": "Overflowing public park dustbin. Plastics and food wrappers scattered across the green lawn after weekend crowd.",
                "category": "Parks & Environment",
                "priority": "Low",
                "status": "Resolved",
                "summary": "Litter clearance required at neighborhood park.",
                "latitude": 12.9280,
                "longitude": 77.5830,
                "address": "Madhavan Park, Jayanagar 3rd Block, Bengaluru",
                "image_filename": "garbage_demo.svg",
                "is_out_of_bounds": False,
                "created_at": now - timedelta(days=1)
            },
            {
                "description": "Damaged speed breaker with protruding iron rebar. Vehicles hitting it suffer tire punctures.",
                "category": "Roads & Potholes",
                "priority": "High",
                "status": "Resolved",
                "summary": "Protruding steel rebar on damaged speed breaker.",
                "latitude": 12.9698,
                "longitude": 77.7500,
                "address": "Inner Ring Road, Domlur, Bengaluru",
                "image_filename": "pothole_demo.svg",
                "is_out_of_bounds": False,
                "created_at": now - timedelta(days=2)
            },
            {
                "description": "Public park bench broken and wooden slats splintered.",
                "category": "Parks & Environment",
                "priority": "Low",
                "status": "New",
                "summary": "Damaged park bench requiring timber replacement.",
                "latitude": 12.9600,
                "longitude": 77.6400,
                "address": "Indiranagar Defence Colony Park, Bengaluru",
                "image_filename": None,
                "is_out_of_bounds": False,
                "created_at": now - timedelta(days=2, hours=4)
            },
            {
                "description": "Out of jurisdiction report test: Road crack reported near Electronic City phase 2 border.",
                "category": "Roads & Potholes",
                "priority": "Medium",
                "status": "New",
                "summary": "Minor road crack out of central municipal service zone.",
                "latitude": 12.7200, # Outside service boundary
                "longitude": 77.8500,
                "address": "Hosur Road Junction, Border Zone",
                "image_filename": None,
                "is_out_of_bounds": True,
                "created_at": now - timedelta(days=3)
            }
        ]

        for item in synthetic_issues:
            issue = Issue(
                description=item["description"],
                category=item["category"],
                priority=item["priority"],
                status=item["status"],
                summary=item["summary"],
                latitude=item["latitude"],
                longitude=item["longitude"],
                address=item["address"],
                image_filename=item["image_filename"],
                is_out_of_bounds=item["is_out_of_bounds"],
                created_at=item["created_at"],
                updated_at=item["created_at"]
            )
            db.session.add(issue)

        db.session.commit()
        print(f"Successfully seeded database with {len(synthetic_issues)} synthetic civic issues and sample SVG images!")

if __name__ == "__main__":
    seed_database()
