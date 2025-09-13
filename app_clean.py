import os
import re
import time
import smtplib
import bcrypt
import json
from datetime import datetime, timedelta
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from dotenv import load_dotenv
from flask import Flask, render_template, request, jsonify, session, make_response, redirect, url_for
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
import google.generativeai as genai
from PIL import Image, ImageEnhance, ImageFilter
import io
import base64
from werkzeug.utils import secure_filename
import tempfile
import shutil
from geopy.geocators import Nominatim
import cv2
import numpy as np
import wikipedia
import uuid

# Text analysis imports
from text_analyzer import get_text_extractor, get_text_analyzer
from upload_service import get_upload_service
from models import (
    SessionModel,
    SessionLocal,
    Profile,
    Upload,
    Message,
    UPLOAD_DIR,
    _get_or_create_client_id,
    is_email_blocked,
    get_blocked_email_reason,
    block_email,
    unblock_email,
    get_profile,
    upsert_profile,
    delete_user_data
)
from sqlalchemy import func
# Firebase Admin for token verification
from firebase_admin import auth as fb_auth, credentials as fb_credentials, initialize_app as fb_initialize_app
from services import (
    extract_title_from_context,
    is_specific_title,
    answer_from_context,
    extract_image_features,
    analyze_image_technical_detailed,
    get_historical_timeline,
    extract_locations_from_text,
    sanitize_non_english,
)


# Load environment variables from .env.example and then .env (if it exists)
# This ensures .env values override the example values.
example_dotenv_path = os.path.join(os.path.dirname(__file__), '.env.example')
dotenv_path = os.path.join(os.path.dirname(__file__), '.env')
if os.path.exists(example_dotenv_path):
    load_dotenv(dotenv_path=example_dotenv_path)
if os.path.exists(dotenv_path):
    load_dotenv(dotenv_path=dotenv_path, override=True)

app = Flask(__name__)

# App configuration
app.config['MAX_CONTENT_LENGTH'] = int(os.getenv('MAX_UPLOAD_MB', '16')) * 1024 * 1024

# Secret key for sessions and CSRF protection
secret_key = os.getenv('SECRET_KEY')
if not secret_key:
    secret_key = 'dev-key-change-in-production-' + str(uuid.uuid4())
    print("--- WARN: Using auto-generated SECRET_KEY. Set SECRET_KEY in .env for production.")
app.secret_key = secret_key

# Admin settings
ADMIN_TOKEN = os.getenv('ADMIN_TOKEN', '')
ADMIN_IP_ALLOWLIST = []
admin_ips = os.getenv('ADMIN_IP_ALLOWLIST', '')
if admin_ips:
    ADMIN_IP_ALLOWLIST = [ip.strip() for ip in admin_ips.split(',') if ip.strip()]

# Data retention
RETENTION_DAYS = int(os.getenv('RETENTION_DAYS', '0') or 0)

# Initialize SMTP and serializer after secret key is ready
SMTP_HOST = os.getenv('SMTP_HOST', '')
SMTP_PORT = int(os.getenv('SMTP_PORT', '587') or 587)
SMTP_USER = os.getenv('SMTP_USER', '')
SMTP_PASS = os.getenv('SMTP_PASS', '')
SMTP_FROM = os.getenv('SMTP_FROM', SMTP_USER or '')
APP_BASE_URL = os.getenv('APP_BASE_URL', '')
serializer = URLSafeTimedSerializer(app.secret_key)

# Initialize Firebase Admin using service account key
FIREBASE_CRED_PATH = os.path.join(os.path.dirname(__file__), 'firebase-private-key.json')
try:
    if os.path.exists(FIREBASE_CRED_PATH):
        fb_initialize_app(fb_credentials.Certificate(FIREBASE_CRED_PATH))
        print("--- INFO: Firebase Admin initialized.")
    else:
        print(f"--- WARN: Firebase key not found at {FIREBASE_CRED_PATH}. Auth will fail until provided.")
except Exception as e:
    print(f"--- WARN: Firebase Admin initialization failed: {e}")

# Initialize Gemini API
GEMINI_API_KEY = os.getenv('GEMINI_API_KEY', '')
if GEMINI_API_KEY:
    try:
        genai.configure(api_key=GEMINI_API_KEY)
        print("--- INFO: Gemini API configured successfully.")
    except Exception as e:
        print(f"--- WARN: Gemini API configuration failed: {e}")
else:
    print("--- WARN: GEMINI_API_KEY not set. AI features will be disabled.")

# Helper functions
def _normalize_email(email: str) -> str:
    return (email or '').strip().lower()

def _is_gmail(email: str) -> bool:
    return email.endswith('@gmail.com')

def _app_base_url() -> str:
    return APP_BASE_URL or request.url_root.rstrip('/')

def _send_smtp_email(to_email: str, subject: str, html_body: str) -> bool:
    """Send email via SMTP. Returns True if successful."""
    if not SMTP_HOST or not SMTP_USER:
        return False
    try:
        msg = MIMEMultipart()
        msg['From'] = SMTP_FROM
        msg['To'] = to_email
        msg['Subject'] = subject
        msg.attach(MIMEText(html_body, 'html'))
        
        server = smtplib.SMTP(SMTP_HOST, SMTP_PORT)
        server.starttls()
        server.login(SMTP_USER, SMTP_PASS)
        server.send_message(msg)
        server.quit()
        return True
    except Exception as e:
        print(f"SMTP Error: {e}")
        return False

def _admin_authorized() -> bool:
    """Check token and optional IP allowlist."""
    if ADMIN_IP_ALLOWLIST:
        ip = request.headers.get('X-Forwarded-For', request.remote_addr or '')
        # If multiple forwarded, take first
        if ip and ',' in ip:
            ip = ip.split(',')[0].strip()
        if ip not in ADMIN_IP_ALLOWLIST:
            return False
    if ADMIN_TOKEN:
        token = request.args.get('token') if request.method == 'GET' else (request.form.get('token') or request.args.get('token'))
        if token != ADMIN_TOKEN:
            return False
    return True

def _require_admin():
    if not _admin_authorized():
        return False, ("Unauthorized. Provide ?token=...", 401)
    return True, None

def _db():
    return SessionLocal()

def _normalize_username(u: str) -> str:
    try:
        return re.sub(r"[^a-z0-9_\-\.]+", "", (u or '').strip().lower())[:64]
    except Exception:
        return (u or '').strip()[:64]

# ---------------------------
# Middleware to check user status on each request
# ---------------------------
@app.before_request
def check_user_status():
    """Check if the current user is blocked or deleted and log them out if necessary"""
    # Skip checks for static files, login page, and auth endpoints
    if (request.endpoint in ['static', 'login_page', 'auth_firebase_login', 'custom_send_verification', 'custom_verify_email'] or 
        request.path.startswith('/static/') or
        request.path.startswith('/auth/') or
        request.path == '/login' or
        request.path == '/favicon.ico'):
        return
    
    try:
        client_id = _get_or_create_client_id()
        if not client_id:
            return
            
        # Get user's email from session
        db = SessionLocal()
        try:
            sess = db.get(SessionModel, client_id)
            if not sess or not sess.email:
                return
                
            user_email = sess.email
            
            # Check if user is blocked
            if is_email_blocked(user_email):
                reason = get_blocked_email_reason(user_email)
                # Clear session data
                sess.email = None
                sess.email_verified = 0
                sess.firebase_uid = None
                sess.username = None
                db.commit()
                
                # Return blocked message
                return render_template('simple_message.html', 
                    title='Account Blocked', 
                    message=f'Your account has been blocked by an administrator. Reason: {reason}. Please contact support if you believe this is an error.')
            
            # Check if user still exists in Firebase (if they have a Firebase UID)
            if sess.firebase_uid:
                try:
                    fb_auth.get_user(sess.firebase_uid)
                except Exception:
                    # User doesn't exist in Firebase anymore (deleted)
                    # Clear session data
                    sess.email = None
                    sess.email_verified = 0
                    sess.firebase_uid = None
                    sess.username = None
                    db.commit()
                    
                    # Return deleted message
                    return render_template('simple_message.html', 
                        title='Account Deleted', 
                        message='Your account has been deleted by an administrator. All your data has been removed from our system. If you believe this is an error, please contact support.')
                        
        finally:
            db.close()
            
    except Exception as e:
        # Log error but don't block the request
        print(f"Error in user status check: {e}")
        pass

# ---------------------------
# Password Reset Functions
# ---------------------------

def send_password_reset_email():
    """Send password reset email with secure token"""
    try:
        data = request.get_json(silent=True) or request.form or {}
        email = _normalize_email(data.get('email', ''))
        if not email:
            return jsonify({'error': 'Missing email'}), 400
        
        # Check if email exists in our system
        db = SessionLocal()
        try:
            sess = db.query(SessionModel).filter(SessionModel.email == email).first()
            if not sess:
                # Don't reveal if email exists or not for security
                return jsonify({'ok': True, 'message': 'If this email is registered, you will receive reset instructions.'})
            
            # Check if email is blocked
            if is_email_blocked(email):
                return jsonify({'error': 'This email is blocked by admin.'}), 403
            
            # Generate secure reset token
            reset_token_payload = {'email': email, 'purpose': 'password_reset'}
            reset_token = serializer.dumps(reset_token_payload, salt='password-reset')
            
            # Store token in database with expiration
            sess.reset_token = reset_token
            sess.reset_token_sent_at = datetime.utcnow()
            sess.reset_token_expires_at = datetime.utcnow() + timedelta(hours=24)
            db.commit()
            
            # Send email
            reset_url = _app_base_url().rstrip('/') + url_for('reset_password_form') + f'?token={reset_token}'
            
            if SMTP_HOST and SMTP_USER:
                try:
                    msg = MIMEMultipart()
                    msg['From'] = SMTP_FROM
                    msg['To'] = email
                    msg['Subject'] = 'Password Reset Request'
                    
                    body = f"""
                    Hello,
                    
                    You requested a password reset for your Historical Image Analyzer account.
                    
                    Click the link below to reset your password:
                    {reset_url}
                    
                    This link will expire in 24 hours.
                    
                    If you didn't request this reset, please ignore this email.
                    
                    Best regards,
                    Historical Image Analyzer Team
                    """
                    
                    msg.attach(MIMEText(body, 'plain'))
                    
                    server = smtplib.SMTP(SMTP_HOST, SMTP_PORT)
                    server.starttls()
                    server.login(SMTP_USER, SMTP_PASS)
                    server.send_message(msg)
                    server.quit()
                    
                    return jsonify({'ok': True, 'message': 'Password reset email sent successfully.'})
                except Exception as e:
                    print(f"SMTP Error: {e}")
                    return jsonify({'ok': True, 'message': 'SMTP not configured. Development mode: Use the link below to reset your password.', 'preview_link': reset_url})
            else:
                print("SMTP not configured - showing preview link for development")
                return jsonify({'ok': True, 'message': 'SMTP not configured. Development mode: Use the link below to reset your password.', 'preview_link': reset_url})
                
        finally:
            db.close()
            
    except Exception as e:
        return jsonify({'error': f'Failed to send reset email: {str(e)}'}), 500

def reset_password_form():
    """Show password reset form"""
    token = request.args.get('token')
    if not token:
        return render_template('simple_message.html', title='Invalid Link', message='Password reset link is missing or invalid.'), 400
    
    try:
        # Verify token
        data = serializer.loads(token, salt='password-reset', max_age=86400)  # 24 hours
        email = data.get('email')
        
        # Check if token exists in database and hasn't expired
        db = SessionLocal()
        try:
            sess = db.query(SessionModel).filter(
                SessionModel.email == email,
                SessionModel.reset_token == token
            ).first()
            
            if not sess:
                return render_template('simple_message.html', title='Invalid Link', message='Password reset link is invalid or has been used.'), 400
            
            if sess.reset_token_expires_at and sess.reset_token_expires_at < datetime.utcnow():
                return render_template('simple_message.html', title='Link Expired', message='Password reset link has expired. Please request a new one.'), 400
            
            return render_template('reset_password.html', token=token, email=email)
            
        finally:
            db.close()
            
    except Exception as e:
        return render_template('simple_message.html', title='Invalid Link', message='Password reset link is invalid or has expired.'), 400

def update_password():
    """Update user password"""
    try:
        data = request.get_json(silent=True) or request.form or {}
        token = data.get('token')
        new_password = data.get('password')
        confirm_password = data.get('confirm_password')
        
        if not token or not new_password or not confirm_password:
            return jsonify({'error': 'Missing required fields'}), 400
        
        if new_password != confirm_password:
            return jsonify({'error': 'Passwords do not match'}), 400
        
        if len(new_password) < 6:
            return jsonify({'error': 'Password must be at least 6 characters'}), 400
        
        # Verify token
        try:
            data = serializer.loads(token, salt='password-reset', max_age=86400)
            email = data.get('email')
        except BadSignature:
            return jsonify({'error': 'Invalid reset link'}), 400
        
        db = SessionLocal()
        try:
            # Find user session
            sess = db.query(SessionModel).filter(
                SessionModel.email == email,
                SessionModel.reset_token == token
            ).first()
            
            if not sess:
                return jsonify({'error': 'Invalid reset link or link has been used'}), 400
            
            if sess.reset_token_expires_at and sess.reset_token_expires_at < datetime.utcnow():
                return jsonify({'error': 'Reset link has expired'}), 400
            
            # Update password in Firebase if user has Firebase UID
            if sess.firebase_uid:
                try:
                    fb_auth.update_user(sess.firebase_uid, password=new_password)
                except Exception as e:
                    return jsonify({'error': f'Failed to update Firebase password: {str(e)}'}), 500
            
            # Update password hash in local database
            password_hash = bcrypt.hashpw(new_password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')
            sess.password_hash = password_hash
            
            # Clear reset token
            sess.reset_token = None
            sess.reset_token_sent_at = None
            sess.reset_token_expires_at = None
            
            db.commit()
            
            return jsonify({'ok': True, 'message': 'Password updated successfully'})
            
        finally:
            db.close()
            
    except Exception as e:
        return jsonify({'error': f'Failed to update password: {str(e)}'}), 500

# ---------------------------
# Custom Email Verification Functions
# ---------------------------

def custom_send_verification():
    """Send custom email verification"""
    try:
        data = request.get_json(silent=True) or request.form or {}
        email = _normalize_email(data.get('email', ''))
        if not email:
            return jsonify({'error': 'Missing email'}), 400

        # Check if email is blocked
        if is_email_blocked(email):
            return jsonify({'error': 'This email is blocked by admin.'}), 403

        client_id = _get_or_create_client_id()
        token = serializer.dumps({'email': email, 'client_id': client_id}, salt='email-confirm')
        verify_url = _app_base_url().rstrip('/') + url_for('custom_verify_email', _external=False) + f"?token={token}"

        # Store token + email on session row
        db = SessionLocal()
        try:
            sess = db.get(SessionModel, client_id)
            if not sess:
                sess = SessionModel(client_id=client_id, created_at=datetime.utcnow())
                db.add(sess)
            sess.email = email
            sess.verification_token = token
            db.commit()
        finally:
            db.close()

        # Send email if SMTP is configured
        if SMTP_HOST and SMTP_USER:
            try:
                msg = MIMEMultipart()
                msg['From'] = SMTP_FROM
                msg['To'] = email
                msg['Subject'] = 'Verify Your Email'
                body = f"Click here to verify your email: {verify_url}"
                msg.attach(MIMEText(body, 'plain'))
                server = smtplib.SMTP(SMTP_HOST, SMTP_PORT)
                server.starttls()
                server.login(SMTP_USER, SMTP_PASS)
                server.send_message(msg)
                server.quit()
                return jsonify({'ok': True, 'message': 'Verification email sent.'})
            except Exception as e:
                print(f"SMTP Error: {e}")
                return jsonify({'ok': True, 'message': 'Verification link generated.', 'preview_link': verify_url})
        else:
            return jsonify({'ok': True, 'message': 'Verification link generated.', 'preview_link': verify_url})
    except Exception as e:
        return jsonify({'error': f'Failed to send verification: {str(e)}'}), 500

def custom_verify_email():
    """Verify email with custom token"""
    token = request.args.get('token')
    if not token:
        return render_template('simple_message.html', title='Missing token', message='Verification link is missing.'), 400
    try:
        data = serializer.loads(token, salt='email-confirm', max_age=3600)
        email = data.get('email')
        client_id = data.get('client_id')
    except BadSignature:
        return render_template('simple_message.html', title='Invalid link', message='Verification link is invalid.'), 400
    try:
        db = SessionLocal()
        try:
            sess = db.get(SessionModel, client_id)
            if not sess or sess.verification_token != token:
                return render_template('simple_message.html', title='Invalid link', message='Verification link is invalid or expired.'), 400
            sess.email_verified = 1
            sess.verification_token = None
            db.commit()
        finally:
            db.close()
    except Exception:
        return render_template('simple_message.html', title='Error', message='Could not verify email due to a server error.'), 500

    # Redirect back to login with a flag so frontend can advance to step 3
    redirect_url = url_for('login_page') + '?custom_verified=1'
    return redirect(redirect_url)

# Text Analysis Endpoints

@app.route('/api/analyze-text/<int:upload_id>', methods=['POST'])
def analyze_text(upload_id):
    """Initiate text analysis for an uploaded image."""
    try:
        # Verify user is authenticated
        client_id = _get_or_create_client_id()
        if not client_id:
            return jsonify({"success": False, "error": "Authentication required"}), 401
        
        # Check if the upload belongs to the user
        db = SessionLocal()
        upload = db.query(Upload).filter_by(id=upload_id, client_id=client_id).first()
        if not upload:
            db.close()
            return jsonify({"success": False, "error": "Upload not found or access denied"}), 404
        
        # Process the upload for text extraction
        upload_service = get_upload_service(db)
        result = upload_service.process_upload(upload_id)
        
        if not result['success']:
            db.close()
            return jsonify(result), 400
        
        return jsonify(result)
        
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500
    finally:
        if 'db' in locals() and db:
            db.close()

@app.route('/api/text-analysis/<int:upload_id>', methods=['GET'])
def get_text_analysis(upload_id):
    """Get the text analysis for an uploaded image."""
    try:
        # Verify user is authenticated
        client_id = _get_or_create_client_id()
        if not client_id:
            return jsonify({"success": False, "error": "Authentication required"}), 401
        
        # Check if the upload belongs to the user
        db = SessionLocal()
        upload = db.query(Upload).filter_by(id=upload_id, client_id=client_id).first()
        if not upload:
            db.close()
            return jsonify({"success": False, "error": "Upload not found or access denied"}), 404
        
        # Get the analysis
        upload_service = get_upload_service(db)
        result = upload_service.get_text_analysis(upload_id)
        
        if not result['success']:
            return jsonify(result), 400
        
        return jsonify(result)
        
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 500
    finally:
        if 'db' in locals() and db:
            db.close()

# Register routes that were defined before app existed
app.add_url_rule('/auth/custom_send_verification', 'custom_send_verification', custom_send_verification, methods=['POST'])
app.add_url_rule('/auth/custom_verify', 'custom_verify_email', custom_verify_email, methods=['GET'])
app.add_url_rule('/auth/request_password_reset', 'send_password_reset_email', send_password_reset_email, methods=['POST'])
app.add_url_rule('/auth/reset_password', 'reset_password_form', reset_password_form, methods=['GET'])
app.add_url_rule('/auth/update_password', 'update_password', update_password, methods=['POST'])

# Continue with the rest of the app routes...
# (The rest of the original app.py content would go here, but I'll focus on the auth parts for now)

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)
