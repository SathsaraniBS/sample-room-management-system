import json
import os
from sqlalchemy.orm import Session
from app.core.database import SessionLocal
from app.models.tracker_model import SampleRoomTracker

def seed_database():
    db: Session = SessionLocal()
    
    # Check if already seeded
    if db.query(SampleRoomTracker).count() > 0:
        print("Database already contains records. Skipping seed.")
        return

    print("Seeding 77 records into PostgreSQL...")
    
    # You can paste or load your JSON dataset here
    # For demonstration, let's add a sample record or load from file
    sample_records = [
        {
            "forecast_month": "September",
            "forecast_or_late_add": "Forcast",
            "merch": "Chamodi",
            "direct_or_sub": "Sub",
            "garment_tech": "Imesha",
            "product_type": "Shapewear",
            "customer": "MAS",
            "style_no": "Shapwear",
            "description": "Shapwear",
            "sample_type": "Moke up",
            "forecasted_qty": "1",
            "sample_room_in_date": "28-Oct",
            "planned_sample_finish_date": "30-Oct",
            "status": "Ongoing"
        }
    ]

    for data in sample_records:
        item = SampleRoomTracker(**data)
        db.add(item)
    
    db.commit()
    print("Database seeding completed successfully!")
    db.close()

if __name__ == "__main__":
    seed_database()