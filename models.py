import os
import uuid
import sqlite3
from datetime import datetime
from flask import request, session
from sqlalchemy import create_engine, Column, Integer, String, Text, DateTime, ForeignKey
from sqlalchemy.orm import declarative_base, sessionmaker

# Database setup
DB_PATH = os.path.join(os.path.dirname(__file__), 'app.db')
engine = create_engine(f"sqlite:///{DB_PATH}", future=True, echo=False)
Base = declarative_base()

class SessionModel(Base):
    __tablename__ = 'sessions'
    client_id = Column(String(64), primary_key=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    last_seen = Column(DateTime, default=datetime.utcnow)
    # Optional auth fields (added via lightweight migration if absent)
    username = Column(String(64), nullable=True, index=True)
    email = Column(String(255), nullable=True, index=True)
    email_verified = Column(Integer, default=0)  # 0/1
    password_hash = Column(Text, nullable=True)
    verification_token = Column(String(128), nullable=True, index=True)
    verification_sent_at = Column(DateTime, nullable=True)
    verified_at = Column(DateTime, nullable=True)
    firebase_uid = Column(String(128), nullable=True, index=True)
    # Password reset fields
    reset_token = Column(String(128), nullable=True, index=True)
    reset_token_sent_at = Column(DateTime, nullable=True)
    reset_token_expires_at = Column(DateTime, nullable=True)

class Upload(Base):
    __tablename__ = 'uploads'
    id = Column(Integer, primary_key=True, autoincrement=True)
    client_id = Column(String(64), ForeignKey('sessions.client_id'), index=True)
    title = Column(String(255))
    file_path = Column(String(512))
    language = Column(String(8))
    analysis_json = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    
    # Text extraction and analysis fields
    extracted_text = Column(Text, nullable=True)
    text_language = Column(String(8), nullable=True)
    text_analysis = Column(Text, nullable=True)  # JSON string with analysis results
    text_extracted_at = Column(DateTime, nullable=True)
    text_analyzed_at = Column(DateTime, nullable=True)
    
    # Indexes for text search
    __table_args__ = (
        # Add full-text search index if using SQLite with FTS5 or PostgreSQL
        # For SQLite, you'll need to create a virtual table for full-text search
        # This is just a placeholder for the index
        # Index('idx_upload_extracted_text', 'extracted_text', postgresql_using='gin')
    )

class Message(Base):
    __tablename__ = 'messages'
    id = Column(Integer, primary_key=True, autoincrement=True)
    client_id = Column(String(64), ForeignKey('sessions.client_id'), index=True)
    upload_id = Column(Integer, ForeignKey('uploads.id'), nullable=True, index=True)
    role = Column(String(16))  # 'user' or 'assistant'
    message_text = Column(Text)
    response_text = Column(Text)
    language = Column(String(8))
    created_at = Column(DateTime, default=datetime.utcnow, index=True)

class BlockedEmail(Base):
    __tablename__ = 'blocked_emails'
    # Store unique blocked emails; admin-managed
    id = Column(Integer, primary_key=True, autoincrement=True)
    email = Column(String(255), unique=True, index=True)
    reason = Column(Text, nullable=True)
    blocked_at = Column(DateTime, default=datetime.utcnow, index=True)

class Profile(Base):
    __tablename__ = 'profiles'
    # 1:1 with sessions via client_id
    client_id = Column(String(64), ForeignKey('sessions.client_id'), primary_key=True)
    # Display fields
    name = Column(String(128), nullable=True)
    username = Column(String(64), nullable=True, index=True)
    age = Column(Integer, nullable=True)
    sex = Column(String(16), nullable=True)  # male/female/other
    interests = Column(Text, nullable=True)  # CSV or JSON text
    bio = Column(Text, nullable=True)
    avatar_path = Column(String(512), nullable=True)
    # Privacy: when 1, user allows admin to view their data in admin dashboard (default allow)
    admin_share_opt_in = Column(Integer, default=1)
    updated_at = Column(DateTime, default=datetime.utcnow)

SessionLocal = sessionmaker(bind=engine, future=True)
Base.metadata.create_all(engine)

# Lightweight SQLite migration to add new columns if they don't exist
def _ensure_auth_columns():
    try:
        con = sqlite3.connect(DB_PATH)
        cur = con.cursor()
        cur.execute("PRAGMA table_info(sessions)")
        cols = {row[1] for row in cur.fetchall()}  # row[1] = name
        # Define missing columns and ALTER statements
        alters = []
        if 'username' not in cols:
            alters.append("ALTER TABLE sessions ADD COLUMN username TEXT")
        if 'email' not in cols:
            alters.append("ALTER TABLE sessions ADD COLUMN email TEXT")
        if 'email_verified' not in cols:
            alters.append("ALTER TABLE sessions ADD COLUMN email_verified INTEGER DEFAULT 0")
        if 'password_hash' not in cols:
            alters.append("ALTER TABLE sessions ADD COLUMN password_hash TEXT")
        if 'verification_token' not in cols:
            alters.append("ALTER TABLE sessions ADD COLUMN verification_token TEXT")
        if 'verification_sent_at' not in cols:
            alters.append("ALTER TABLE sessions ADD COLUMN verification_sent_at TEXT")
        if 'verified_at' not in cols:
            alters.append("ALTER TABLE sessions ADD COLUMN verified_at TEXT")
        if 'firebase_uid' not in cols:
            alters.append("ALTER TABLE sessions ADD COLUMN firebase_uid TEXT")
        if 'reset_token' not in cols:
            alters.append("ALTER TABLE sessions ADD COLUMN reset_token TEXT")
        if 'reset_token_sent_at' not in cols:
            alters.append("ALTER TABLE sessions ADD COLUMN reset_token_sent_at TEXT")
        if 'reset_token_expires_at' not in cols:
            alters.append("ALTER TABLE sessions ADD COLUMN reset_token_expires_at TEXT")
        for sql in alters:
            try:
                cur.execute(sql)
            except Exception:
                pass
        con.commit()
    except Exception:
        pass
    finally:
        try:
            con.close()
        except Exception:
            pass

_ensure_auth_columns()

# Lightweight migration for profiles table
def _ensure_profile_columns():
    try:
        con = sqlite3.connect(DB_PATH)
        cur = con.cursor()
        cur.execute("PRAGMA table_info(profiles)")
        cols = {row[1] for row in cur.fetchall()}
        alters = []
        if 'admin_share_opt_in' not in cols:
            alters.append("ALTER TABLE profiles ADD COLUMN admin_share_opt_in INTEGER DEFAULT 1")
        for sql in alters:
            try:
                cur.execute(sql)
            except Exception:
                pass
        con.commit()
    except Exception:
        pass
    finally:
        try:
            con.close()
        except Exception:
            pass

_ensure_profile_columns()

# Directory to store uploaded images for history
UPLOAD_DIR = os.path.join(os.path.dirname(__file__), 'uploads')
os.makedirs(UPLOAD_DIR, exist_ok=True)

def _get_or_create_client_id():
    # Prefer server-side session-bound client_id (set on auth)
    cid = session.get('client_id') or request.cookies.get('client_id')
    if not cid:
        cid = uuid.uuid4().hex
    # Touch session row
    try:
        db = SessionLocal()
        sess = db.get(SessionModel, cid)
        if not sess:
            sess = SessionModel(client_id=cid)
            db.add(sess)
        else:
            sess.last_seen = datetime.utcnow()
        db.commit()
    except Exception:
        pass
    finally:
        try:
            db.close()
        except Exception:
            pass
    return cid

# ---------------------------
# Destructive delete helpers (use with care)
# ---------------------------
def delete_user_data(client_id: str = None, email: str = None) -> dict:
    """Delete all data for a user identified by client_id or email.
    Returns a summary dict with counts of deleted items.
    Also removes uploaded files from disk when paths are under UPLOAD_DIR.
    """
    if not client_id and not email:
        return { 'error': 'client_id or email required' }
    db = None
    summary = { 'sessions': 0, 'profiles': 0, 'uploads': 0, 'messages': 0, 'files_removed': 0 }
    try:
        db = SessionLocal()
        # Resolve client_ids set
        client_ids = set()
        if client_id:
            client_ids.add(str(client_id))
        if email:
            for s in db.query(SessionModel).filter(SessionModel.email == email).all():
                client_ids.add(s.client_id)
        if not client_ids:
            return { **summary, 'note': 'no matching users' }

        # Collect upload file paths to delete on disk after DB delete
        file_paths = []
        for cid in list(client_ids):
            for u in db.query(Upload).filter(Upload.client_id == cid).all():
                if u.file_path:
                    file_paths.append(u.file_path)

        # Delete rows per table
        for cid in list(client_ids):
            summary['messages'] += db.query(Message).filter(Message.client_id == cid).delete()
            summary['uploads'] += db.query(Upload).filter(Upload.client_id == cid).delete()
            summary['profiles'] += db.query(Profile).filter(Profile.client_id == cid).delete()
            summary['sessions'] += db.query(SessionModel).filter(SessionModel.client_id == cid).delete()
        db.commit()

        # Remove files from disk if under UPLOAD_DIR
        for p in file_paths:
            try:
                rel = p.replace('\\', '/')
                if rel.startswith('/'):
                    rel = rel[1:]
                candidate = os.path.join(os.path.dirname(__file__), rel)
                if not os.path.isabs(candidate):
                    candidate = os.path.join(UPLOAD_DIR, os.path.basename(p))
                # Only remove if inside project folder
                base = os.path.dirname(__file__)
                if os.path.exists(candidate) and os.path.commonpath([base, candidate]) == base:
                    os.remove(candidate)
                    summary['files_removed'] += 1
            except Exception:
                pass
        return summary
    except Exception as e:
        return { 'error': str(e), **summary }
    finally:
        try:
            if db is not None:
                db.close()
        except Exception:
            pass

# ---------------------------
# Blocked email helpers (SQLite-safe)
# ---------------------------
def is_email_blocked(email: str) -> bool:
    if not email:
        return False
    try:
        db = SessionLocal()
        try:
            row = db.query(BlockedEmail).filter(BlockedEmail.email == email).first()
            return row is not None
        finally:
            try:
                db.close()
            except Exception:
                pass
    except Exception:
        return False

def get_blocked_email_reason(email: str) -> str:
    """Get the reason why an email was blocked"""
    if not email:
        return ""
    try:
        db = SessionLocal()
        try:
            row = db.query(BlockedEmail).filter(BlockedEmail.email == email).first()
            return row.reason if row and row.reason else "No reason provided"
        finally:
            try:
                db.close()
            except Exception:
                pass
    except Exception:
        return "Unable to retrieve reason"

# ---------------------------
# Profile helpers
# ---------------------------
def get_profile(client_id: str):
    try:
        db = SessionLocal()
        try:
            row = db.query(Profile).filter(Profile.client_id == client_id).first()
            return row
        finally:
            try:
                db.close()
            except Exception:
                pass
    except Exception:
        return None

def upsert_profile(client_id: str, **fields) -> bool:
    try:
        db = SessionLocal()
        try:
            row = db.query(Profile).filter(Profile.client_id == client_id).first()
            now = datetime.utcnow()
            if not row:
                row = Profile(client_id=client_id)
                db.add(row)
            for k, v in fields.items():
                if hasattr(row, k):
                    setattr(row, k, v)
            row.updated_at = now
            # Also mirror username to sessions if provided
            if 'username' in fields and fields.get('username'):
                sess = db.get(SessionModel, client_id)
                if sess:
                    sess.username = fields.get('username')
            db.commit()
            return True
        finally:
            try:
                db.close()
            except Exception:
                pass
    except Exception:
        return False

def block_email(email: str, reason: str = None) -> bool:
    if not email:
        return False
    try:
        db = SessionLocal()
        try:
            # If already blocked, update reason optionally
            row = db.query(BlockedEmail).filter(BlockedEmail.email == email).first()
            if row:
                if reason:
                    row.reason = reason
                db.commit()
                return True
            row = BlockedEmail(email=email, reason=reason)
            db.add(row)
            db.commit()
            return True
        finally:
            try:
                db.close()
            except Exception:
                pass
    except Exception:
        return False

def unblock_email(email: str) -> bool:
    if not email:
        return False
    try:
        db = SessionLocal()
        try:
            row = db.query(BlockedEmail).filter(BlockedEmail.email == email).first()
            if not row:
                return True
            db.delete(row)
            db.commit()
            return True
        finally:
            try:
                db.close()
            except Exception:
                pass
    except Exception:
        return False
