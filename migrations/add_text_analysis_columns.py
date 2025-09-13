import os
import sys
from datetime import datetime
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

# Add parent directory to path to import models
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from models import Base, engine, SessionLocal

def run_migration():
    """Add text analysis columns to the uploads table."""
    print("Starting database migration...")
    
    # Create a session
    Session = sessionmaker(bind=engine)
    session = Session()
    
    try:
        # Check if the columns already exist
        connection = engine.connect()
        inspector = engine.dialect.inspector(engine)
        columns = [col['name'] for col in inspector.get_columns('uploads')]
        
        # Add new columns if they don't exist
        if 'extracted_text' not in columns:
            print("Adding 'extracted_text' column...")
            connection.execute(text("ALTER TABLE uploads ADD COLUMN extracted_text TEXT"))
        
        if 'text_language' not in columns:
            print("Adding 'text_language' column...")
            connection.execute(text("ALTER TABLE uploads ADD COLUMN text_language VARCHAR(8)"))
        
        if 'text_analysis' not in columns:
            print("Adding 'text_analysis' column...")
            connection.execute(text("ALTER TABLE uploads ADD COLUMN text_analysis TEXT"))
        
        if 'text_extracted_at' not in columns:
            print("Adding 'text_extracted_at' column...")
            connection.execute(text("ALTER TABLE uploads ADD COLUMN text_extracted_at DATETIME"))
        
        if 'text_analyzed_at' not in columns:
            print("Adding 'text_analyzed_at' column...")
            connection.execute(text("ALTER TABLE uploads ADD COLUMN text_analyzed_at DATETIME"))
        
        # Commit the changes
        session.commit()
        print("Database migration completed successfully!")
        
    except Exception as e:
        session.rollback()
        print(f"Error during migration: {e}")
        raise
    finally:
        session.close()
        connection.close()

if __name__ == "__main__":
    run_migration()
