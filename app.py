# SMTP / App URL config placeholders (real values set after env load below)
SMTP_HOST = ''
SMTP_PORT = 587
SMTP_USER = ''
SMTP_PASS = ''
SMTP_FROM = ''
APP_BASE_URL = ''  # e.g., https://yourdomain.com

# Serializer placeholder; initialized after app.secret_key is set
serializer = None

def _app_base_url():
    if APP_BASE_URL:
        return APP_BASE_URL.rstrip('/') + '/'
    try:
        # Fallback to request.host_url when available
        return request.host_url
    except Exception:
        return 'http://127.0.0.1:5000/'

def _send_smtp_email(to_email: str, subject: str, html: str) -> bool:
    if not (SMTP_HOST and SMTP_FROM):
        return False
    msg = EmailMessage()
    msg['Subject'] = subject
    msg['From'] = SMTP_FROM
    msg['To'] = to_email
    msg.set_content('Please view this email in an HTML-capable client.')
    msg.add_alternative(html, subtype='html')
    try:
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
            server.starttls()
            if SMTP_USER and SMTP_PASS:
                server.login(SMTP_USER, SMTP_PASS)
            server.send_message(msg)
        return True
    except Exception as e:
        print(f"--- WARN: SMTP send failed: {e}")
        return False

def _normalize_email(email: str) -> str:
    return (email or '').strip().lower()

def _is_gmail(email: str) -> bool:
    return email.endswith('@gmail.com')

# ---------------------------
# Custom email verification functions will be defined after imports
# ---------------------------
from flask import Flask, request, render_template, jsonify, redirect, url_for, make_response, session, send_from_directory
import os
import smtplib
from email.message import EmailMessage
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
import time
from dotenv import load_dotenv
import google.generativeai as genai
from PIL import Image
import io
import json
import base64
from datetime import datetime, timedelta
from datetime import datetime as _dt
import re
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import simpleSplit, ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from geopy.geocoders import Nominatim
import cv2
import numpy as np
import wikipedia
import uuid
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

# Simple in-memory cache for analyses by image hash
ANALYSIS_CACHE = {}

# Configure Gemini API
GEMINI_API_KEY = os.getenv('GEMINI_API_KEY')
GEMINI_MODEL = os.getenv('GEMINI_MODEL', 'gemini-1.5-flash')
USE_WIKI_FALLBACK = os.getenv('USE_WIKI_FALLBACK', 'false').lower() in ('1', 'true', 'yes')
RETENTION_DAYS = int(os.getenv('RETENTION_DAYS', '0') or '0')
ADMIN_TOKEN = os.getenv('ADMIN_TOKEN', '')
ADMIN_IP_ALLOWLIST = [ip.strip() for ip in os.getenv('ADMIN_IP_ALLOWLIST', '').split(',') if ip.strip()]

# Ensure a secret key for session/CSRF
app.secret_key = os.getenv('SECRET_KEY', app.config.get('SECRET_KEY') or os.urandom(24))

# Initialize SMTP and serializer after secret key is ready
SMTP_HOST = os.getenv('SMTP_HOST', '')
SMTP_PORT = int(os.getenv('SMTP_PORT', '587') or 587)
SMTP_USER = os.getenv('SMTP_USER', '')
SMTP_PASS = os.getenv('SMTP_PASS', '')
SMTP_FROM = os.getenv('SMTP_FROM', SMTP_USER or '')
APP_BASE_URL = os.getenv('APP_BASE_URL', '')
serializer = URLSafeTimedSerializer(app.secret_key)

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
            from datetime import timedelta
            reset_token_payload = {'email': email, 'purpose': 'password_reset'}
            reset_token = serializer.dumps(reset_token_payload, salt='password-reset')
            
            # Set token expiration (24 hours)
            expires_at = _dt.utcnow() + timedelta(hours=24)
            
            # Store reset token in database
            sess.reset_token = reset_token
            sess.reset_token_sent_at = _dt.utcnow()
            sess.reset_token_expires_at = expires_at
            db.commit()
            
            # Create reset URL
            reset_url = _app_base_url().rstrip('/') + url_for('reset_password_form', _external=False) + f"?token={reset_token}"
            
            # Send email
            html = f"""
            <div style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto;">
                <h2 style="color: #333;">Password Reset Request</h2>
                <p>You have requested to reset your password for Historical Image Analyzer.</p>
                <p>Click the button below to reset your password:</p>
                <div style="text-align: center; margin: 30px 0;">
                    <a href="{reset_url}" style="background-color: #007bff; color: white; padding: 12px 24px; text-decoration: none; border-radius: 5px; display: inline-block;">Reset Password</a>
                </div>
                <p>If the button doesn't work, copy and paste this URL into your browser:</p>
                <p style="word-break: break-all; color: #666;">{reset_url}</p>
                <p style="color: #666; font-size: 14px;">This link will expire in 24 hours. If you didn't request this reset, please ignore this email.</p>
            </div>
            """
            
            sent = _send_smtp_email(email, 'Password Reset - Historical Image Analyzer', html)
            if not sent:
                return jsonify({'ok': True, 'preview_link': reset_url, 'notice': 'SMTP not configured; use preview_link for testing.'})
            
            return jsonify({'ok': True, 'message': 'If this email is registered, you will receive reset instructions.'})
            
        finally:
            db.close()
            
    except Exception as e:
        return jsonify({'error': f'Failed to send reset email: {e}'}), 500

def reset_password_form():
    """Display password reset form"""
    token = request.args.get('token', '')
    if not token:
        return render_template('simple_message.html', title='Invalid Link', message='Password reset link is missing or invalid.'), 400
    
    try:
        # Verify token
        data = serializer.loads(token, salt='password-reset', max_age=60*60*24)  # 24 hours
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
            
            # Check if token has expired
            if sess.reset_token_expires_at and sess.reset_token_expires_at < _dt.utcnow():
                return render_template('simple_message.html', title='Link Expired', message='Password reset link has expired. Please request a new one.'), 400
            
        finally:
            db.close()
            
        # Render password reset form
        return render_template('reset_password.html', token=token, email=email)
        
    except SignatureExpired:
        return render_template('simple_message.html', title='Link Expired', message='Password reset link has expired. Please request a new one.'), 400
    except BadSignature:
        return render_template('simple_message.html', title='Invalid Link', message='Password reset link is invalid.'), 400

def update_password():
    """Update user password"""
    try:
        data = request.get_json(silent=True) or request.form or {}
        token = data.get('token', '')
        new_password = data.get('new_password', '')
        confirm_password = data.get('confirm_password', '')
        
        if not token or not new_password or not confirm_password:
            return jsonify({'error': 'Missing required fields'}), 400
        
        if new_password != confirm_password:
            return jsonify({'error': 'Passwords do not match'}), 400
        
        if len(new_password) < 6:
            return jsonify({'error': 'Password must be at least 6 characters long'}), 400
        
        # Verify token
        try:
            data = serializer.loads(token, salt='password-reset', max_age=60*60*24)
            email = data.get('email')
        except SignatureExpired:
            return jsonify({'error': 'Reset link has expired'}), 400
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
                return jsonify({'error': 'Invalid or expired reset token'}), 400
            
            # Check token expiration
            if sess.reset_token_expires_at and sess.reset_token_expires_at < _dt.utcnow():
                return jsonify({'error': 'Reset link has expired'}), 400
            
            # Update password in Firebase if user has Firebase UID
            if sess.firebase_uid:
                try:
                    fb_auth.update_user(sess.firebase_uid, password=new_password)
                except Exception as e:
                    print(f"Failed to update Firebase password: {e}")
                    # Continue with local update even if Firebase fails
            
            # Clear reset token fields
            sess.reset_token = None
            sess.reset_token_sent_at = None
            sess.reset_token_expires_at = None
            
            db.commit()
            
            return jsonify({'ok': True, 'message': 'Password updated successfully. You can now login with your new password.'})
            
        finally:
            db.close()
            
    except Exception as e:
        return jsonify({'error': f'Failed to update password: {e}'}), 500

# ---------------------------
# Custom email verification functions (moved after imports)
# ---------------------------

def custom_send_verification():
    try:
        data = request.get_json(silent=True) or request.form or {}
        email = _normalize_email(data.get('email', ''))
        if not email:
            return jsonify({'error': 'Missing email'}), 400
        if not _is_gmail(email):
            return jsonify({'error': 'Only Gmail addresses are supported.'}), 400
        if is_email_blocked(email):
            return jsonify({'error': 'This email is blocked by admin.'}), 403

        client_id = _get_or_create_client_id()

        token_payload = {'client_id': client_id, 'email': email}
        token = serializer.dumps(token_payload, salt='email-verify')

        verify_url = _app_base_url().rstrip('/') + url_for('custom_verify_email', _external=False) + f"?token={token}"

        # Store token + email on session row
        db = SessionLocal()
        try:
            sess = db.get(SessionModel, client_id)
            if not sess:
                sess = SessionModel(client_id=client_id, created_at=_dt.utcnow())
                db.add(sess)
            sess.email = email
            sess.verification_token = token
            sess.verification_sent_at = _dt.utcnow()
            db.commit()
        finally:
            db.close()

        html = f"""
        <div>
            <p>Verify your email for Historical Image Analyzer.</p>
            <p><a href="{verify_url}">Click here to verify your email</a></p>
            <p>If the button doesn't work, copy this URL into your browser:</p>
            <p>{verify_url}</p>
        </div>
        """

        sent = _send_smtp_email(email, 'Verify your email', html)
        if not sent:
            # If SMTP not configured, return preview link to client
            return jsonify({'ok': True, 'preview_link': verify_url, 'notice': 'SMTP not configured; use preview_link for testing.'})
        return jsonify({'ok': True})
    except Exception as e:
        return jsonify({'error': f'Failed to send verification: {e}'}), 400


def custom_verify_email():
    token = request.args.get('token', '')
    if not token:
        return jsonify({'error': 'Missing token'}), 400
    try:
        data = serializer.loads(token, salt='email-verify', max_age=60*60*24)
        client_id = data.get('client_id')
        email = data.get('email')
    except SignatureExpired:
        return render_template('simple_message.html', title='Link expired', message='Verification link has expired. Please request a new one.'), 400
    except BadSignature:
        return render_template('simple_message.html', title='Invalid link', message='Verification link is invalid.'), 400
    try:
        db = SessionLocal()
        try:
            sess = db.get(SessionModel, client_id)
            if not sess or sess.verification_token != token:
                return render_template('simple_message.html', title='Invalid link', message='Verification link is invalid or does not match session.'), 400
            sess.email_verified = 1
            sess.verified_at = _dt.utcnow()
            db.commit()
        finally:
            db.close()
    except Exception:
        return render_template('simple_message.html', title='Error', message='Could not verify email due to a server error.'), 500

    # Redirect back to login with a flag so frontend can advance to step 3
    redirect_url = url_for('login_page') + '?custom_verified=1'
    return redirect(redirect_url)

# ---------------------------
# Middleware to check user status on each request (moved after imports)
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

# Helper functions moved after imports
def _db():
    return SessionLocal()

def _normalize_username(u: str) -> str:
    try:
        return re.sub(r"[^a-z0-9_\-\.]+", "", (u or '').strip().lower())[:64]
    except Exception:
        return (u or '').strip()[:64]

# ---------------------------
# Password Reset Functions (moved after imports)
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
            from datetime import timedelta, datetime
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
                    import smtplib
                    from email.mime.text import MIMEText
                    from email.mime.multipart import MIMEMultipart
                    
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
                    return jsonify({'ok': True, 'message': 'Reset link generated.', 'preview_link': reset_url})
            else:
                return jsonify({'ok': True, 'message': 'Reset link generated.', 'preview_link': reset_url})
                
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
            
            from datetime import datetime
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
            
            from datetime import datetime
            if sess.reset_token_expires_at and sess.reset_token_expires_at < datetime.utcnow():
                return jsonify({'error': 'Reset link has expired'}), 400
            
            # Update password in Firebase if user has Firebase UID
            if sess.firebase_uid:
                try:
                    fb_auth.update_user(sess.firebase_uid, password=new_password)
                except Exception as e:
                    return jsonify({'error': f'Failed to update Firebase password: {str(e)}'}), 500
            
            # Update password hash in local database
            import bcrypt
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
# Custom Email Verification Functions (moved after imports)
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
                from datetime import datetime as _dt
                sess = SessionModel(client_id=client_id, created_at=_dt.utcnow())
                db.add(sess)
            sess.email = email
            sess.verification_token = token
            db.commit()
        finally:
            db.close()

        # Send email if SMTP is configured
        if SMTP_HOST and SMTP_USER:
            try:
                import smtplib
                from email.mime.text import MIMEText
                from email.mime.multipart import MIMEMultipart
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

# Register routes that were defined before app existed
app.add_url_rule('/auth/custom_send_verification', 'custom_send_verification', custom_send_verification, methods=['POST'])
app.add_url_rule('/auth/custom_verify', 'custom_verify_email', custom_verify_email, methods=['GET'])
app.add_url_rule('/auth/request_password_reset', 'send_password_reset_email', send_password_reset_email, methods=['POST'])
app.add_url_rule('/auth/reset_password', 'reset_password_form', reset_password_form, methods=['GET'])
app.add_url_rule('/auth/update_password', 'update_password', update_password, methods=['POST'])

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

# ---------------------------
# Auth endpoints
# ---------------------------

# Helper functions moved after imports

@app.route('/auth/firebase_login', methods=['POST'])
def auth_firebase_login():
    """Verify Firebase ID token, bind to current client session, and store user info."""
    try:
        data = request.get_json(silent=True) or {}
        id_token = data.get('idToken') or data.get('token')
        if not id_token:
            return jsonify({'error': 'Missing idToken'}), 400

        # Verify Firebase ID token (handle slight clock skew by retrying once)
        try:
            decoded = fb_auth.verify_id_token(id_token)
        except Exception as e:
            emsg = str(e)
            if 'Token used too early' in emsg or 'token is not yet valid' in emsg:
                time.sleep(2)
                decoded = fb_auth.verify_id_token(id_token)
            else:
                raise
        uid = decoded.get('uid')
        email = decoded.get('email')
        email_verified = 1 if decoded.get('email_verified') else 0

        # Enforce verification: allow if Firebase says verified OR our custom
        # verification in DB has marked this email as verified.
        if not email_verified and email:
            _db_check = SessionLocal()
            try:
                existing = _db_check.query(SessionModel).filter(
                    SessionModel.email == email,
                    SessionModel.email_verified == 1
                ).first()
                if existing:
                    email_verified = 1
            finally:
                try:
                    _db_check.close()
                except Exception:
                    pass

        if email and not email_verified:
            return jsonify({'error': 'Email not verified. Please verify your email via the link sent to you.', 'need_verification': True}), 403
        name = data.get('displayName') or decoded.get('name') or ''

        # Blocked email check
        if email and is_email_blocked(email):
            return jsonify({'error': 'This email is blocked by admin.'}), 403

        # Choose the correct client_id for this user:
        # 1) If there's an existing session row for this uid/email, reuse its client_id
        # 2) Else, if current cookie maps to a different uid/email, mint a new client_id
        # 3) Else, use cookie or new
        cookie_cid = request.cookies.get('client_id')
        client_id = cookie_cid

        db = SessionLocal()
        try:
            # Prefer an existing row for this user (uid/email) that ALREADY HAS a profile
            preferred = None
            candidates = []
            if uid:
                candidates = db.query(SessionModel).filter(SessionModel.firebase_uid == uid).all()
            if not candidates and email:
                candidates = db.query(SessionModel).filter(SessionModel.email == email).all()

            # pick candidate that has a profile, most recently updated
            with_profiles = []
            for c in candidates:
                p = db.query(Profile).filter(Profile.client_id == c.client_id).first()
                if p:
                    with_profiles.append((p.updated_at, c))
            if with_profiles:
                with_profiles.sort(key=lambda t: t[0] or 0, reverse=True)
                preferred = with_profiles[0][1]

            # else fall back to first candidate if any
            if not preferred and candidates:
                preferred = candidates[0]

            if preferred:
                client_id = preferred.client_id
                sess = preferred
            else:
                # Validate cookie ownership
                sess = db.get(SessionModel, cookie_cid) if cookie_cid else None
                cookie_conflicts = False
                if sess:
                    if (sess.firebase_uid and sess.firebase_uid != uid) or (email and sess.email and sess.email.lower() != email.lower()):
                        cookie_conflicts = True
                if (not cookie_cid) or cookie_conflicts:
                    client_id = uuid.uuid4().hex
                    sess = None

            if not sess:
                from datetime import datetime as _dt
                sess = SessionModel(client_id=client_id, created_at=_dt.utcnow())
                db.add(sess)
            # Update fields for this client_id
            sess.firebase_uid = uid
            if email:
                sess.email = email
            sess.email_verified = email_verified
            if name and not sess.username:
                sess.username = _normalize_username(name)
            db.commit()
        finally:
            try:
                db.close()
            except Exception:
                pass

        # Mark server-side session as authenticated
        session['fb_uid'] = uid
        session['client_id'] = client_id

        resp = make_response(jsonify({'ok': True, 'client_id': client_id, 'uid': uid, 'username_saved': bool(name)}), 200)
        # Set/update cookie immediately to avoid stale profile linkage
        resp.set_cookie('client_id', client_id, httponly=True, samesite='Lax', max_age=60*60*24*365)
        return resp
    except Exception as e:
        return jsonify({'error': f'Auth failed: {e}'}), 401

@app.route('/admin/blocked_emails', methods=['GET'])
def admin_list_blocked_emails():
    ok, err = _require_admin()
    if not ok:
        return err
    try:
        db = SessionLocal()
        from models import BlockedEmail
        rows = db.query(BlockedEmail).order_by(BlockedEmail.blocked_at.desc()).all()
        return jsonify({'blocked_emails': [
            {'email': r.email, 'reason': r.reason, 'blocked_at': r.blocked_at.isoformat() if r.blocked_at else None}
        for r in rows]}), 200
    except Exception as e:
        return jsonify({'error': f'Failed to list blocked emails: {e}'}), 500
    finally:
        try:
            db.close()
        except Exception:
            pass

@app.route('/admin/block_email', methods=['POST'])
def admin_block_email():
    ok, err = _require_admin()
    if not ok:
        return err
    data = request.get_json(silent=True) or request.form or {}
    email = (data.get('email') or '').strip()
    reason = (data.get('reason') or '').strip() or None
    if not email:
        return jsonify({'error': 'Missing email'}), 400
    if block_email(email, reason):
        return jsonify({'ok': True}), 200
    return jsonify({'error': 'Failed to block email'}), 500

@app.route('/admin/unblock_email', methods=['POST'])
def admin_unblock_email():
    ok, err = _require_admin()
    if not ok:
        return err
    data = request.get_json(silent=True) or request.form or {}
    email = (data.get('email') or '').strip()
    if not email:
        return jsonify({'error': 'Missing email'}), 400
    if unblock_email(email):
        return jsonify({'ok': True}), 200
    return jsonify({'error': 'Failed to unblock email'}), 500

@app.route('/auth/set_username', methods=['POST'])
def auth_set_username():
    """Set or update a username for the current client session."""
    try:
        data = request.get_json(silent=True) or request.form or {}
        username = _normalize_username(data.get('username') or data.get('name') or '')
        if not username:
            return jsonify({'error': 'Missing username'}), 400
        client_id = _get_or_create_client_id()

        db = SessionLocal()
        try:
            sess = db.get(SessionModel, client_id)
            if not sess:
                from datetime import datetime as _dt
                sess = SessionModel(client_id=client_id, created_at=_dt.utcnow())
                db.add(sess)
            sess.username = username
            db.commit()
        finally:
            try:
                db.close()
            except Exception:
                pass
        return jsonify({'ok': True, 'username': username}), 200
    except Exception as e:
        return jsonify({'error': f'Failed to set username: {e}'}), 400

@app.route('/auth/logout', methods=['POST'])
def auth_logout():
    try:
        session_keys = list(session.keys())
        for k in session_keys:
            session.pop(k, None)
        return jsonify({'ok': True}), 200
    except Exception:
        return jsonify({'ok': True}), 200

@app.route('/logout', methods=['GET'])
def logout_get():
    """Convenience route to log out and redirect to login page."""
    try:
        session_keys = list(session.keys())
        for k in session_keys:
            session.pop(k, None)
    except Exception:
        pass
    # Add logout flag so client JS signs out Firebase too
    resp = make_response(redirect(url_for('login_page') + '?logout=1'))
    # Expire client cookie so next login starts clean
    resp.set_cookie('client_id', '', max_age=0)
    return resp

# ---------------------------
# Account deletion
# ---------------------------

@app.route('/account', methods=['DELETE'])
def delete_account():
    """Delete the current user's account and all associated data.
    Requires authenticated session. Clears server session and client cookie.
    """
    try:
        if not session.get('fb_uid'):
            return jsonify({'error': 'Not authenticated'}), 401

        client_id = _get_or_create_client_id()

        # Try to remove avatar file if present in profile
        try:
            prof = get_profile(client_id)
            avatar_path = getattr(prof, 'avatar_path', None)
            if avatar_path:
                rel = avatar_path.replace('\\', '/').lstrip('/')
                candidate = os.path.join(os.path.dirname(__file__), rel)
                base = os.path.dirname(__file__)
                if os.path.exists(candidate) and os.path.commonpath([base, candidate]) == base:
                    try:
                        os.remove(candidate)
                    except Exception:
                        pass
        except Exception:
            pass

        summary = delete_user_data(client_id=client_id)
        if isinstance(summary, dict) and summary.get('error'):
            return jsonify({'error': f"Failed to delete user data: {summary.get('error')}"}), 500

        # Best-effort: delete Firebase Auth user so the same credentials cannot log in again
        fb_deleted = False
        try:
            uid = session.get('fb_uid')
            if uid:
                try:
                    fb_auth.delete_user(uid)
                    fb_deleted = True
                except Exception:
                    fb_deleted = False
        except Exception:
            fb_deleted = False

        # Clear server session and expire cookie
        try:
            session_keys = list(session.keys())
            for k in session_keys:
                session.pop(k, None)
        except Exception:
            pass
        resp = make_response(jsonify({'ok': True, 'summary': summary, 'firebase_deleted': fb_deleted}), 200)
        # In supported browsers, clear site data (cookies/storage) to avoid client-side auto-login artifacts
        resp.headers['Clear-Site-Data'] = '"cookies", "storage"'
        resp.set_cookie('client_id', '', max_age=0)
        return resp
    except Exception as e:
        return jsonify({'error': f'Failed to delete account: {e}'}), 500

# ---------------------------
# Username -> Email resolver for username login (optional)
# ---------------------------

@app.route('/auth/resolve_username')
def auth_resolve_username():
    username = _normalize_username(request.args.get('username', ''))
    if not username:
        return jsonify({'error': 'Missing username'}), 400
    try:
        db = SessionLocal()
        try:
            row = db.query(SessionModel).filter(SessionModel.username == username).first()
            if not row:
                return jsonify({'found': False})
            return jsonify({'found': True, 'email': row.email or ''})
        finally:
            try:
                db.close()
            except Exception:
                pass
    except Exception:
        return jsonify({'found': False})

# ---------------------------
# Auth pages and static bridges for login assets
# ---------------------------

@app.route('/login')
def login_page():
    # Render login.html from templates directory, prevent caching
    resp = make_response(render_template('login.html'))
    resp.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    resp.headers['Pragma'] = 'no-cache'
    resp.headers['Expires'] = '0'
    return resp

@app.route('/main.css')
def serve_login_css_alias():
    # Map main.css -> static/css/login.css without changing login.html
    css_dir = os.path.join(os.path.dirname(__file__), 'static', 'css')
    return send_from_directory(css_dir, 'login.css')

@app.route('/auth.js')
def serve_login_js_alias():
    # Map auth.js -> static/js/login.js without changing login.html
    js_dir = os.path.join(os.path.dirname(__file__), 'static', 'js')
    return send_from_directory(js_dir, 'login.js')

# Configure Google Translate (uses Gemini API for translation)
SUPPORTED_LANGUAGES = {
    'en': 'English',
    'hi': 'Hindi',
    'bn': 'Bengali',
    'ta': 'Tamil',
    'te': 'Telugu',
    'mr': 'Marathi',
    'gu': 'Gujarati',
    'kn': 'Kannada',
    'ml': 'Malayalam',
    'pa': 'Punjabi',
    'or': 'Odia',
    'as': 'Assamese',
    'ur': 'Urdu'
}

if GEMINI_API_KEY:
    genai.configure(api_key=GEMINI_API_KEY)
    print("--- INFO: Gemini API configured successfully.")
else:
    print("--- FATAL: GEMINI_API_KEY is not set. Create a .env file or check .env.example.")

# Voice service has been removed

# 🚀 REVOLUTIONARY ADVANCED ANALYSIS FUNCTIONS

# Database and helper utilities are provided by models.py

def check_gemini_status() -> str:
    """Quick health check for Gemini credentials.
    Returns: 'ok', 'invalid_key', 'rate_limited', or 'error'.
    """
    try:
        if not GEMINI_API_KEY:
            return 'invalid_key'
        model = genai.GenerativeModel(GEMINI_MODEL)
        _ = model.generate_content("ping")
        return 'ok'
    except Exception as e:
        msg = str(e).lower()
        if any(k in msg for k in ['unauthorized', 'invalid api key', 'apikey', 'permission', 'forbidden', '401', '403']):
            return 'invalid_key'
        if any(k in msg for k in ['quota', 'rate', '429', 'exceeded']):
            return 'rate_limited'
        return 'error'

def wiki_summary(query: str, target_language: str = 'en', sentences: int = 3) -> str:
    """Fetch a concise summary from Wikipedia in English and translate if needed.
    Returns an empty string if nothing found.
    """
    try:
        if not query:
            return ""
        # Always use English for better coverage, then translate
        wikipedia.set_lang('en')
        # Try direct summary; if ambiguous, pick first search result
        try:
            text = wikipedia.summary(query, sentences=sentences, auto_suggest=True, redirect=True)
        except wikipedia.exceptions.DisambiguationError as e:
            if e.options:
                text = wikipedia.summary(e.options[0], sentences=sentences, auto_suggest=True, redirect=True)
            else:
                return ""
        except wikipedia.exceptions.PageError:
            # Try search then summarize first hit
            results = wikipedia.search(query)
            if results:
                text = wikipedia.summary(results[0], sentences=sentences, auto_suggest=True, redirect=True)
            else:
                return ""

        if target_language and target_language != 'en':
            try:
                translated = translate_text(text, target_language, 'en')
                # Only sanitize if we actually have a translated string different from the source
                if translated and translated != text:
                    return sanitize_non_english(translated, target_language)
                # Fallback: return original to avoid wiping content
                return text
            except Exception:
                return text
        return text
    except Exception as e:
        print(f"Wikipedia summary error for '{query}': {e}")
        return ""

def get_best_location_from_context(ctx_en: str) -> str:
    """Extract the most likely location string from an English context block.
    Prioritize explicit markers, then use pattern extractor.
    Returns empty string if nothing credible found.
    """
    if not ctx_en:
        return ""
    try:
        # 1) Check explicit labeled lines first
        lines = [l.strip() for l in ctx_en.split('\n') if l.strip()]
        label_patterns = [
            r"^(?:original\s+location|current\s+location|location|place|origin)\s*:\s*(.+)$",
            r"^(?:located\s+in)\s*:\s*(.+)$",
        ]
        for l in lines:
            low = l.lower()
            if 'official name/title' in low:
                continue
            for pat in label_patterns:
                m = re.search(pat, l, re.IGNORECASE)
                if m:
                    text = m.group(1).strip()
                    # Trim extra punctuation at end
                    text = re.sub(r"[\s\-•*]+$", "", text)
                    if text:
                        return text
        # 2) Look for inline phrases
        m = re.search(r"(?:located in|in|at)\s+([A-Z][A-Za-z\- ]+(?:,\s*[A-Z][A-Za-z\- ]+)*)", ctx_en)
        if m:
            return m.group(1).strip()
        # 3) Use generic extractor
        locs = extract_locations_from_text(ctx_en)
        if locs:
            return locs[0]['name']
        return ""
    except Exception:
        return ""

def detect_language(text):
    """Detect language of input text using Gemini API"""
    if not text:
        return 'en'

    try:
        detection_prompt = f"""
Detect the language of the following text. The text might be:
1. Pure English
2. Pure Indian language (Hindi, Bengali, Tamil, Telugu, Marathi, Gujarati, Kannada, Malayalam, Punjabi, Odia, Assamese, Urdu)
3. Code-mixed (English mixed with Indian language like Hinglish, Tenglish, etc.)

For code-mixed text, identify the primary Indian language being mixed with English.

Text: "{text}"

Respond with only the language code:
- en (English)
- hi (Hindi/Hinglish)
- bn (Bengali)
- ta (Tamil/Tenglish)
- te (Telugu)
- mr (Marathi)
- gu (Gujarati)
- kn (Kannada)
- ml (Malayalam)
- pa (Punjabi)
- or (Odia)
- as (Assamese)
- ur (Urdu)

Provide only the language code, nothing else.
"""

        model = genai.GenerativeModel(GEMINI_MODEL)
        response = model.generate_content(detection_prompt)
        detected_lang = response.text.strip().lower()

        # Validate the detected language
        if detected_lang in SUPPORTED_LANGUAGES:
            return detected_lang
        else:
            return 'en'

    except Exception as e:
        print(f"Language detection error: {e}")
        return 'en'

def sanitize_non_english(text, target_language):
    """Remove residual English from non-English outputs.
    - Strips parenthetical English-only phrases
    - Removes standalone Latin-only lines
    - Collapses excessive spaces
    """
    if not text or target_language == 'en':
        return text
    try:
        # Remove ( ... ) blocks that contain only ASCII letters, numbers, punctuation and spaces
        text = re.sub(r"\((?:[A-Za-z0-9,.'\-\s]+)\)", "", text)
        # Remove inline ' - EnglishWord' hints
        text = re.sub(r"\s*-\s*[A-Za-z][A-Za-z\- ]{2,}(?=$|[\n\r])", "", text)
        # Drop lines that are mostly ASCII letters
        lines = []
        for line in text.split('\n'):
            ascii_count = len(re.findall(r"[A-Za-z]", line))
            non_ascii_count = len(re.findall(r"[^\x00-\x7F]", line))
            if non_ascii_count == 0 and ascii_count > 0:
                continue
            lines.append(line)
        text = '\n'.join(lines)
        # Clean multiple spaces
        text = re.sub(r"[ \t]{2,}", " ", text)
        return text.strip()
    except Exception:
        return text

def get_3d_model_suggestions(artifact_type):
    """Suggest 3D model resources based on artifact type"""
    model_databases = {
        'pottery': [
            {'name': 'Sketchfab Ancient Pottery', 'url': 'https://sketchfab.com/search?q=ancient+pottery'},
            {'name': 'Smithsonian 3D', 'url': 'https://3d.si.edu/search?q=pottery'}
        ],
        'sculpture': [
            {'name': 'Sketchfab Sculptures', 'url': 'https://sketchfab.com/search?q=ancient+sculpture'},
            {'name': 'Google Arts & Culture', 'url': 'https://artsandculture.google.com/search?q=sculpture'}
        ],
        'coin': [
            {'name': 'Numismatic 3D Models', 'url': 'https://sketchfab.com/search?q=ancient+coins'},
            {'name': 'British Museum Collection', 'url': 'https://www.britishmuseum.org/collection'}
        ],
        'jewelry': [
            {'name': 'Ancient Jewelry 3D', 'url': 'https://sketchfab.com/search?q=ancient+jewelry'},
            {'name': 'Metropolitan Museum', 'url': 'https://www.metmuseum.org/art/collection'}
        ]
    }

    # Determine artifact type from description
    artifact_lower = artifact_type.lower()
    for key in model_databases:
        if key in artifact_lower:
            return model_databases[key]

    # Default suggestions
    return [
        {'name': 'Sketchfab Cultural Heritage', 'url': 'https://sketchfab.com/search?q=cultural+heritage'},
        {'name': 'Google Arts & Culture', 'url': 'https://artsandculture.google.com/'}
    ]



@app.route('/')
def index():
    # Require authenticated session; otherwise redirect to login
    if not session.get('fb_uid'):
        return redirect(url_for('login_page'))
    # Ensure client_id cookie exists
    cid = _get_or_create_client_id()
    resp = make_response(render_template('index.html'))
    if not request.cookies.get('client_id'):
        resp.set_cookie('client_id', cid, httponly=True, samesite='Lax', max_age=60*60*24*365)
    return resp

@app.route('/profile')
def profile_page():
    # Require authenticated session
    if not session.get('fb_uid'):
        return redirect(url_for('login_page'))
    # Ensure client cookie exists
    cid = _get_or_create_client_id()
    resp = make_response(render_template('profile.html'))
    if not request.cookies.get('client_id'):
        resp.set_cookie('client_id', cid, httponly=True, samesite='Lax', max_age=60*60*24*365)
    return resp

@app.route('/api/profile', methods=['GET'])
def api_profile_get():
    try:
        if not session.get('fb_uid'):
            return jsonify({'error': 'Not authenticated'}), 401
        client_id = _get_or_create_client_id()
        db = SessionLocal()
        try:
            sess = db.get(SessionModel, client_id)
            prof = get_profile(client_id)
            data = {
                'client_id': client_id,
                'email': (sess.email if sess else None),
                'email_verified': (sess.email_verified if sess else 0),
                'name': prof.name if prof else None,
                'username': prof.username if prof else (sess.username if sess else None),
                'age': prof.age if prof else None,
                'sex': prof.sex if prof else None,
                'interests': prof.interests if prof else None,
                'bio': prof.bio if prof else None,
                'avatar_path': prof.avatar_path if prof else None,
                'admin_share_opt_in': (getattr(prof, 'admin_share_opt_in', 1) if prof else 1),
            }
            # Compute avatar URL
            if data.get('avatar_path'):
                rel = data['avatar_path'].replace('\\', '/')
                data['avatar_url'] = ('/' + rel) if not rel.startswith('/') else rel
            else:
                data['avatar_url'] = ''
            resp = make_response(jsonify({'ok': True, 'profile': data}), 200)
            # Prevent any caching of profile payload
            resp.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
            resp.headers['Pragma'] = 'no-cache'
            return resp
        finally:
            try:
                db.close()
            except Exception:
                pass
    except Exception as e:
        return jsonify({'error': f'Failed to load profile: {e}'}), 500

@app.route('/api/profile', methods=['POST'])
def api_profile_update():
    try:
        if not session.get('fb_uid'):
            return jsonify({'error': 'Not authenticated'}), 401
        client_id = _get_or_create_client_id()
        data = request.get_json(silent=True) or request.form or {}
        # Only allow updating profile fields; email must match current session email if provided
        db = SessionLocal()
        try:
            sess = db.get(SessionModel, client_id)
        finally:
            try:
                db.close()
            except Exception:
                pass
        incoming_email = (data.get('email') or '').strip()
        if incoming_email and sess and sess.email and incoming_email.lower() != (sess.email or '').lower():
            return jsonify({'error': 'Email mismatch with logged-in account'}), 400

        # Normalize username a bit like auth_set_username
        username = data.get('username')
        if isinstance(username, str):
            username = _normalize_username(username)

        ok = upsert_profile(
            client_id,
            name=(data.get('name') or None),
            username=username or None,
            age=(int(data['age']) if str(data.get('age') or '').isdigit() else None),
            sex=(data.get('sex') or None),
            interests=(data.get('interests') or None),
            bio=(data.get('bio') or None),
            admin_share_opt_in=(1 if str(data.get('admin_share_opt_in', '1')) in ('1','true','on','yes') else 0),
        )
        if not ok:
            return jsonify({'error': 'Failed to save profile'}), 500
        return jsonify({'ok': True}), 200
    except Exception as e:
        return jsonify({'error': f'Failed to update profile: {e}'}), 500

@app.route('/api/profile/avatar', methods=['POST'])
def api_profile_avatar():
    try:
        if not session.get('fb_uid'):
            return jsonify({'error': 'Not authenticated'}), 401
        client_id = _get_or_create_client_id()
        # Accept either multipart file 'avatar' or base64 in 'image_data'
        img_bytes = None
        if 'avatar' in request.files:
            f = request.files['avatar']
            img_bytes = f.read()
        else:
            payload = request.get_json(silent=True) or {}
            b64 = payload.get('image_data') or ''
            if b64.startswith('data:image'):
                try:
                    b64 = b64.split(',', 1)[1]
                except Exception:
                    pass
            if b64:
                try:
                    img_bytes = base64.b64decode(b64)
                except Exception:
                    img_bytes = None
        if not img_bytes:
            return jsonify({'error': 'No image provided'}), 400

        # Validate and normalize to PNG circle-cropped by client; server just saves
        try:
            with Image.open(io.BytesIO(img_bytes)) as im:
                im.verify()
        except Exception:
            return jsonify({'error': 'Invalid image'}), 400

        # Reopen to save as PNG
        im = Image.open(io.BytesIO(img_bytes))
        if im.mode in ('RGBA', 'P'):
            im = im.convert('RGB')
        buf = io.BytesIO()
        im.save(buf, format='PNG')
        buf.seek(0)

        # Save under uploads/avatars/{client_id}.png
        avatars_dir = os.path.join(UPLOAD_DIR, 'avatars')
        os.makedirs(avatars_dir, exist_ok=True)
        file_path = os.path.join(avatars_dir, f"{client_id}.png")
        with open(file_path, 'wb') as out:
            out.write(buf.getvalue())
        rel_path = os.path.relpath(file_path, os.path.dirname(__file__)).replace('\\', '/')

        # Update profile record
        if not upsert_profile(client_id, avatar_path=rel_path):
            return jsonify({'error': 'Failed to save avatar'}), 500

        return jsonify({'ok': True, 'avatar_url': '/' + rel_path}), 200
    except Exception as e:
        return jsonify({'error': f'Failed to upload avatar: {e}'}), 500

@app.route('/api/profile/avatar', methods=['DELETE'])
def api_profile_avatar_delete():
    try:
        if not session.get('fb_uid'):
            return jsonify({'error': 'Not authenticated'}), 401
        client_id = _get_or_create_client_id()

        # Load profile to find current avatar path
        prof = get_profile(client_id)
        if not prof:
            return jsonify({'error': 'Profile not found'}), 404

        avatar_path = getattr(prof, 'avatar_path', None)
        removed = False

        if avatar_path:
            # Resolve to absolute path inside project dir and delete safely
            rel = avatar_path.replace('\\', '/').lstrip('/')
            candidate = os.path.join(os.path.dirname(__file__), rel)
            base = os.path.dirname(__file__)
            try:
                if os.path.exists(candidate) and os.path.commonpath([base, candidate]) == base:
                    os.remove(candidate)
                    removed = True
            except Exception:
                # Best-effort deletion; proceed to clear DB regardless
                pass

        # Clear avatar_path in DB even if file was missing
        ok = upsert_profile(client_id, avatar_path=None)
        if not ok:
            return jsonify({'error': 'Failed to clear avatar from profile'}), 500

        return jsonify({'ok': True, 'removed': removed, 'avatar_url': ''}), 200
    except Exception as e:
        return jsonify({'error': f'Failed to delete avatar: {e}'}), 500

@app.route('/translate', methods=['POST'])
def translate_content():
    """Translate content to specified language"""
    data = request.get_json()

    # Validate Gemini credentials before chat
    status = check_gemini_status()
    if status == 'invalid_key':
        return jsonify({'error': 'Invalid or unauthorized Gemini API key. Please update GEMINI_API_KEY in .env and restart.'}), 401
    if status == 'rate_limited':
        return jsonify({'error': 'Gemini API rate limit exceeded. Please try again later.'}), 429
    if status == 'error':
        return jsonify({'error': 'Gemini service unavailable right now. Please try again shortly.'}), 503
    if not data or 'text' not in data or 'target_language' not in data:
        return jsonify({'error': 'Missing text or target_language parameter'}), 400

    text = data['text'].strip()
    target_language = data['target_language'].strip()
    source_language = data.get('source_language', 'en')

    # 🐛 DEBUG: Log incoming translation request
    print(f"🌐 TRANSLATE REQUEST: '{target_language}' -> {SUPPORTED_LANGUAGES.get(target_language, 'UNKNOWN')}")
    print(f"🌐 TEXT LENGTH: {len(text)}")
    print(f"🌐 SUPPORTED LANGUAGES: {list(SUPPORTED_LANGUAGES.keys())}")

    if not text:
        return jsonify({'error': 'Empty text provided'}), 400

    if target_language not in SUPPORTED_LANGUAGES:
        return jsonify({'error': f'Unsupported language: {target_language}'}), 400

    try:
        translated_text = translate_text(text, target_language, source_language)
        return jsonify({
            'translated_text': translated_text,
            'source_language': source_language,
            'target_language': target_language,
            'target_language_name': SUPPORTED_LANGUAGES[target_language]
        })
    except Exception as e:
        print(f"Translation endpoint error: {e}")
        return jsonify({'error': 'Translation failed'}), 500

@app.route('/detect-language', methods=['POST'])
def detect_text_language():
    """Detect language of input text"""
    data = request.get_json()
    if not data or 'text' not in data:
        return jsonify({'error': 'Missing text parameter'}), 400

    text = data['text'].strip()
    if not text:
        return jsonify({'error': 'Empty text provided'}), 400

    try:
        detected_language = detect_language(text)
        return jsonify({
            'detected_language': detected_language,
            'language_name': SUPPORTED_LANGUAGES.get(detected_language, 'Unknown'),
            'confidence': 'high' if detected_language != 'en' else 'medium'
        })
    except Exception as e:
        print(f"Language detection endpoint error: {e}")
        return jsonify({'error': 'Language detection failed'}), 500

@app.route('/favicon.ico')
def favicon():
    return '', 204

@app.route('/admin/activity')
def admin_activity():
    """Lightweight admin dashboard for sessions, uploads, and messages.
    Optional auth via ?token= or ADMIN_TOKEN env. If ADMIN_TOKEN is set, require match.
    """
    ok, err = _require_admin()
    if not ok:
        return err
    # Flask admin UI disabled in favor of Streamlit (admin.py)
    return ("Admin UI moved to Streamlit. This Flask route is disabled.", 404)

@app.route('/search', methods=['GET'])
def unified_search():
    """Unified search over uploads (title, analysis_json) and messages (message_text, response_text) for this client.
    Query param: q
    Returns a combined list of results with type, id, upload_id, title (for uploads), snippet, and created_at.
    """
    try:
        client_id = _get_or_create_client_id()
        q = request.args.get('q', '').strip()
        if not q:
            return jsonify({'results': []})

        # Basic LIKE search for SQLite
        like = f"%{q}%"
        db = SessionLocal()

        # Search uploads
        up_q = db.query(Upload).filter(
            Upload.client_id == client_id,
            ((Upload.title.ilike(like)) | (Upload.analysis_json.ilike(like)))
        ).order_by(Upload.created_at.desc()).limit(20).all()

        # Search messages
        msg_q = db.query(Message).filter(
            Message.client_id == client_id,
            ((Message.message_text.ilike(like)) | (Message.response_text.ilike(like)))
        ).order_by(Message.created_at.desc()).limit(40).all()

        results = []
        # Upload results
        for u in up_q:
            snippet = ''
            try:
                if u.title and q.lower() in (u.title or '').lower():
                    snippet = u.title
                else:
                    txt = (u.analysis_json or '')
                    idx = txt.lower().find(q.lower())
                    if idx >= 0:
                        start = max(0, idx - 60)
                        end = min(len(txt), idx + 60)
                        snippet = txt[start:end]
            except Exception:
                snippet = u.title or ''
            results.append({
                'type': 'upload',
                'id': u.id,
                'upload_id': u.id,
                'title': u.title,
                'snippet': snippet,
                'created_at': u.created_at.isoformat()
            })

        # Message results
        for m in msg_q:
            txt = (m.message_text or '') + '\n' + (m.response_text or '')
            snippet = ''
            try:
                idx = txt.lower().find(q.lower())
                if idx >= 0:
                    start = max(0, idx - 60)
                    end = min(len(txt), idx + 60)
                    snippet = txt[start:end]
            except Exception:
                snippet = (m.message_text or m.response_text or '')[:120]
            results.append({
                'type': 'message',
                'id': m.id,
                'upload_id': m.upload_id,
                'title': None,
                'snippet': snippet,
                'created_at': m.created_at.isoformat()
            })

        # Sort combined results by created_at desc and trim
        try:
            results.sort(key=lambda r: r.get('created_at', ''), reverse=True)
        except Exception:
            pass
        return jsonify({'results': results[:50]})
    except Exception as e:
        print(f"Unified search error: {e}")
        return jsonify({'error': 'Search failed'}), 500
    finally:
        try:
            db.close()
        except Exception:
            pass

@app.route('/admin/user/<client_id>')
def admin_user_detail(client_id):
    ok, err = _require_admin()
    if not ok:
        return err
    # Flask admin UI disabled in favor of Streamlit (admin.py)
    return ("Admin UI moved to Streamlit. This Flask route is disabled.", 404)

@app.route('/admin/delete_user', methods=['POST'])
def admin_delete_user():
    ok, err = _require_admin()
    if not ok:
        return err
    # Flask admin UI disabled in favor of Streamlit (admin.py)
    return ("Admin delete is disabled here. Use Streamlit admin.", 404)

@app.route('/admin/download_analysis/<int:upload_id>')
def admin_download_analysis(upload_id):
    # Flask admin UI disabled in favor of Streamlit (admin.py)
    return ("Admin download is disabled here. Use Streamlit admin.", 404)

@app.errorhandler(413)
def request_entity_too_large(e):
    max_mb = app.config.get('MAX_CONTENT_LENGTH', 0) // (1024 * 1024)
    return jsonify({'error': f'File too large. Max {max_mb} MB'}), 413

@app.route('/upload', methods=['POST'])
def upload_image():
    print("=== UPLOAD ROUTE HIT ===")

    if 'file' not in request.files:
        return jsonify({'error': 'No file uploaded'}), 400

    file = request.files['file']
    if not file or file.filename == '':
        return jsonify({'error': 'No file selected'}), 400
    
    # Get language parameter
    target_language = request.form.get('language', 'en')
    # Optional: bypass cache to force re-analysis
    force_reanalyze = request.form.get('force', '0') in ('1', 'true', 'yes')
    print(f"=== REQUESTED LANGUAGE: {target_language} ===")
    
    # Validate language
    if target_language not in SUPPORTED_LANGUAGES:
        target_language = 'en'  # fallback to English
        print(f"=== UNSUPPORTED LANGUAGE, FALLING BACK TO: {target_language} ===")
    else:
        print(f"=== USING LANGUAGE: {SUPPORTED_LANGUAGES[target_language]} ===")

    # Basic server-side MIME type check
    if not getattr(file, 'mimetype', None) or not file.mimetype.startswith('image/'):
        return jsonify({'error': 'Unsupported file type. Please upload an image.'}), 400

    try:
        # Read image file
        img_bytes = file.read()
        if not img_bytes:
            return jsonify({'error': 'Uploaded file is empty'}), 400

        # Validate the image integrity
        try:
            with Image.open(io.BytesIO(img_bytes)) as im:
                im.verify()
                # Get file extension from mime type
                file_extension = f".{im.format.lower()}" if im.format else '.jpg'
        except Exception as e:
            return jsonify({'error': 'Invalid image file'}), 400
            
        # Upload to Supabase Storage
        try:
            from storage_utils import upload_file
            upload_result = upload_file('uploads', img_bytes, file_extension)
            file_url = upload_result['public_url']
            file_path = upload_result['file_path']
            print(f"File uploaded to Supabase: {file_url}")
        except Exception as e:
            print(f"Error uploading to Supabase: {str(e)}")
            return jsonify({'error': 'Failed to upload image to storage'}), 500

        # Reopen for actual use after verify()
        img = Image.open(io.BytesIO(img_bytes))
        # Normalize to PNG bytes to avoid codec issues (e.g., WEBP) and remove alpha
        try:
            if img.mode in ('RGBA', 'P'):
                img = img.convert('RGB')
            png_buf = io.BytesIO()
            img.save(png_buf, format='PNG')
            png_buf.seek(0)
            # Prepare Gemini image part (use actual bytes, not PIL object)
            image_part = {
                'mime_type': 'image/png',
                'data': png_buf.getvalue()
            }
            # Save normalized image to disk for history
            try:
                # Use the same filename from Supabase upload instead of saving locally
                saved_rel_path = file_path  # This is the path from Supabase Storage
            except Exception as _fs_e:
                print(f"Failed to process image: {_fs_e}")
                saved_rel_path = file_path  # Still use Supabase path even if local save fails
        except Exception as e:
            print(f"Image processing error: {e}")
            return jsonify({'error': 'Failed to process image'}), 400

        # 🚀 REVOLUTIONARY ADVANCED ANALYSIS

        # Validate Gemini credentials before attempting analysis
        gemini_status = check_gemini_status()
        can_use_gemini = (gemini_status == 'ok')
        if not can_use_gemini:
            print(f"Gemini not available (status={gemini_status}). Proceeding with graceful fallback.")

        # Check cache by image hash
        import hashlib
        img_hash = hashlib.sha256(img_bytes).hexdigest()
        cache_key = f"{img_hash}:{target_language}:{int(USE_WIKI_FALLBACK)}"
        if not force_reanalyze and cache_key in ANALYSIS_CACHE:
            print(f"Cache hit for image: {img_hash[:8]}... lang={target_language} wiki={USE_WIKI_FALLBACK}")
            return jsonify(ANALYSIS_CACHE[cache_key])

        # Analyze image with Gemini - comprehensive museum-quality analysis
        prompt = """Analyze this image with the expertise of a senior museum curator and historian. Provide a comprehensive report with the following structure:

**Identification**
- Official name/title (in original language and English)
- Type of artifact (painting, sculpture, architecture, document, etc.)
- Alternate names or titles

**Origin & Dating**
- Culture/civilization of origin
- Estimated creation date (with confidence level)
- Historical period/era (e.g., "Early Renaissance", "Ming Dynasty", "Vedic Period")
- Original location vs. current location (if different)

**Physical Description**
- Materials and construction techniques
- Dimensions/scale (if discernible)
- Notable visual features, symbols, or inscriptions
- Condition assessment and preservation state

**Historical Significance**
- Why this artifact is historically important
- Key historical events/figures associated with it
- Cultural/religious meaning and symbolism
- Influence on later works or historical developments

**Contextual Analysis**
- How this reflects its historical period and society
- Similar contemporary artifacts from the same era
- Archaeological discovery history and provenance
- Current museum or collection location (if known)

**Preservation Notes**
- Current conservation status
- Known restoration work or interventions
- Environmental threats to preservation

**Recommended Research**
- Key scholarly works or publications about this artifact
- Museums/institutions with related collections
- Ongoing research projects or unanswered questions

**Specialized Analysis:**
- For paintings: Analyze composition, style, brushwork, and iconography
- For sculptures: Describe materials, carving techniques, posture, and symbolism
- For architecture: Explain structural elements, architectural style, and historical influences
- For documents: Analyze script, language, content, and historical context
- For artifacts: Describe function, daily use, and cultural significance

**IMPORTANT INSTRUCTIONS:**
- Mark uncertain information as "possibly" or "likely" - never invent information
- State "cannot determine" when visual evidence is insufficient
- Use museum-quality terminology but keep explanations accessible
- Focus on factual, verifiable historical information
- For Indian artifacts, provide specific regional and cultural context

Format your response in clear markdown with section headers. For parsing purposes, also include at the very end:
Name: [primary name/title]
Time Period: [historical period]
Significance: [brief summary of historical importance]"""

        # Add language instruction to prompt based on user's selection
        if target_language != 'en':
            language_name = SUPPORTED_LANGUAGES[target_language]
            prompt += (
                f"\n\n**LANGUAGE REQUIREMENT (STRICT):**\n"
                f"Respond ONLY in {language_name} using its native script. Do not include any English text.\n"
                f"Translate ALL sections, headings, terms, names, and descriptions fully into {language_name}.\n"
                f"Use clear, natural phrasing suitable for native readers.\n"
                f"CRITICAL: Begin your response with a single top-level markdown header (H1) that contains ONLY the primary name/title of the artifact."
            )
        else:
            prompt += (
                "\n\n**LANGUAGE REQUIREMENT:**\n"
                "Respond ONLY in English. Use clear, natural English and avoid including non-English scripts.\n"
                "CRITICAL: Begin your response with a single top-level markdown header (H1) that contains ONLY the primary name/title of the artifact."
            )

        # Try Gemini with limited retries on rate-limit
        text = ''
        attempts = 0
        last_error = None
        if can_use_gemini:
            while attempts < 3 and not text:
                attempts += 1
                try:
                    model = genai.GenerativeModel(GEMINI_MODEL)
                    response = model.generate_content([
                        { 'text': prompt },
                        image_part
                    ])
                    text = response.text
                except Exception as e:
                    last_error = e
                    err_s = str(e).lower()
                    print(f"Gemini attempt {attempts} failed: {e}")
                    # Backoff if 429 indicated
                    if '429' in err_s or 'rate limit' in err_s or 'quota' in err_s:
                        time.sleep(min(5 * attempts, 12))
                    else:
                        break
        else:
            last_error = f"Gemini unavailable: {gemini_status}"

        if not text:
            # Graceful degradation: if Gemini fails (e.g., 429 quota), build a minimal analysis (no Wikipedia if disabled)
            print(f"Gemini API error after {attempts} attempts: {last_error}")
            try:
                base_name = os.path.splitext(file.filename or 'artifact')[0]
                base_name = re.sub(r'[_\-]+', ' ', base_name).strip()
                title_for_display = base_name.title() if is_specific_title(base_name) else 'Unknown Artifact'
                header = "# Artifact Analysis\n\n"
                wiki_blurb = ''
                if USE_WIKI_FALLBACK and is_specific_title(base_name):
                    wiki_blurb = wiki_summary(base_name, target_language, sentences=3)
                    if not wiki_blurb:
                        wiki_blurb = wiki_summary('historical artifact', target_language, sentences=2) or ''
                summary_block = (f"**Summary (Wikipedia)**\n{wiki_blurb}\n\n" if wiki_blurb else '')
                text = (
                    f"{header}**Identification**\n- Title: {title_for_display}\n- Type: Artifact (undetermined from image alone)\n\n"
                    f"{summary_block}"
                    f"**Important**\n- Detailed image-based analysis could not be generated due to AI service limits."
                )
            except Exception as _e:
                print(f"Fallback composition error: {_e}")
                text = (
                    "Basic analysis is unavailable right now due to AI service limits. "
                    "Please try again later."
                )

        if not text:
            # Ensure non-empty text so downstream parsing works
            text = 'No detailed analysis available.'

        # 🚀 REVOLUTIONARY ADVANCED PROCESSING

        # Parse the response - extract both full analysis and structured data
        # Ensure the analysis is in the user's selected language
        if target_language != 'en' and text:
            did_translate_upload = False
            try:
                # Common refusal patterns to non-Latin scripts
                refusal_phrases = [
                    'cannot provide a response in',
                    "can't provide a response in",
                    'i can provide the information in english',
                    'use a tool that can translate',
                    'limited to text-based responses'
                ]
                lower = text.lower()
                needs_translation = any(p in lower for p in refusal_phrases)

                # Language detection fallback
                if not needs_translation:
                    detected = detect_language(text)
                    needs_translation = detected != target_language

                if needs_translation:
                    print(f"🌐 Forcing translation to {target_language} (detected mismatch or refusal)")
                    translated_text = translate_text(text, target_language, 'en')
                    if translated_text and translated_text != text:
                        text = translated_text
                        did_translate_upload = True
            except Exception as e:
                print(f"Post-process language enforcement error: {e}")
            # Final sanitization to strip stray English only if we translated or text already has non-ASCII
            if did_translate_upload or re.search(r"[^\x00-\x7F]", text or ''):
                text = sanitize_non_english(text, target_language)

        historical_data = {'full_analysis': text}

        # Extract structured fields from the end of the response for compatibility
        lines = text.split('\n')
        for line in lines:
            line = line.strip()
            if line.startswith('Name:'):
                historical_data['name'] = line.replace('Name:', '').strip()
            elif line.startswith('Significance:'):
                historical_data['significance'] = line.replace('Significance:', '').strip()
            elif line.startswith('Time Period:'):
                historical_data['time_period'] = line.replace('Time Period:', '').strip()
            elif line.startswith('Context:'):
                historical_data['context'] = line.replace('Context:', '').strip()

        # Graceful fallback if 'Name:' marker wasn't produced by the model
        if not historical_data.get('name'):
            # Try to infer a reasonable title from the analysis
            inferred = None
            for l in text.split('\n'):
                s = l.strip()
                if not s:
                    continue
                # Prefer first markdown H1/H2 header
                if s.startswith('#'):
                    inferred = s.lstrip('#').strip('*:- ').strip()
                    break
                # Otherwise take the first informative line
                if not s.startswith(('*', '-', 'Time Period:', 'Significance:', 'Context:', 'Identification', '**')):
                    inferred = s.strip('* ').split('.')[0][:120].strip()
                    break
            historical_data['name'] = inferred or 'Historical Artifact'

        # 🎯 ADD REVOLUTIONARY ADVANCED FEATURES

        # Generate historical timeline
        historical_data['timeline'] = get_historical_timeline(text)

        # Get 3D model suggestions
        artifact_type = historical_data.get('name', '')
        historical_data['3d_models'] = get_3d_model_suggestions(artifact_type)

        # Add basic technical analysis
        technical_analysis = analyze_image_technical_detailed(img)
        historical_data['technical_analysis'] = {
            'shape_complexity': f"{technical_analysis.get('shape_complexity', 0)} detected contours",
            'edge_density': f"{technical_analysis.get('edge_density', 0)} (detail level)",
            'color_analysis': f"Advanced RGB analysis: {technical_analysis.get('unique_colors', 0)} unique colors detected",
            'detailed_metrics': technical_analysis.get('detailed_metrics', {})
        }

        # Get Wikipedia information for more details (optional)
        historical_data['description'] = historical_data.get('description', '')
        if USE_WIKI_FALLBACK and is_specific_title(historical_data.get('name', '')):
            try:
                wiki_response = wikipedia.summary(historical_data['name'], sentences=3, auto_suggest=True, redirect=True)
                # Translate Wikipedia blurb to target language if needed
                if target_language != 'en' and wiki_response:
                    try:
                        translated_wiki = translate_text(wiki_response, target_language, 'en')
                        cleaned = sanitize_non_english(translated_wiki or wiki_response, target_language)
                        historical_data['description'] = cleaned
                    except Exception as _e:
                        print(f"Wikipedia translation error: {_e}")
                        historical_data['description'] = wiki_response
                else:
                    historical_data['description'] = wiki_response
            except wikipedia.exceptions.PageError:
                historical_data['description'] = "No Wikipedia article found for this artifact."
            except wikipedia.exceptions.DisambiguationError as e:
                historical_data['description'] = f"Disambiguation error: {e.options[0]}"
            except Exception as e:
                print(f"Wikipedia API error: {e}")
                historical_data['description'] = "Could not retrieve Wikipedia information."

        # 🗺️ Extract and geocode locations for Google Maps
        try:
            # Improve multilingual support: translate to English temporarily for location extraction
            text_for_locations = text
            if target_language != 'en':
                try:
                    text_for_locations = translate_text(text, 'en', target_language) or text
                except Exception as _e:
                    text_for_locations = text

            locations = extract_locations_from_text(text_for_locations)
            if locations:
                # Store raw extracted location names and context only (no geocoding)
                historical_data['locations'] = locations
                print(f"Found {len(locations)} locations: {[loc['name'] for loc in locations]}")
            else:
                historical_data['locations'] = []
                print("No locations found in analysis")
        except Exception as e:
            print(f"Location extraction error: {e}")
            historical_data['locations'] = []

        # Add to cache
        ANALYSIS_CACHE[cache_key] = historical_data

        # Persist upload entry to DB
        try:
            db = SessionLocal()
            client_id = _get_or_create_client_id()
            upload_row = Upload(
                client_id=client_id,
                title=historical_data.get('name') or 'Historical Artifact',
                file_path=saved_rel_path,
                language=target_language,
                analysis_json=json.dumps(historical_data, ensure_ascii=False)
            )
            db.add(upload_row)
            db.commit()
            
            # Process text extraction and analysis
            try:
                upload_service = get_upload_service(db)
                text_result = upload_service.process_upload(upload_row.id)
                
                # Refresh to get updated text analysis
                db.refresh(upload_row)
                
                # Add text analysis to response
                if upload_row.extracted_text:
                    historical_data['extracted_text'] = upload_row.extracted_text
                    if upload_row.text_language:
                        historical_data['text_language'] = upload_row.text_language
                    if upload_row.text_analysis:
                        try:
                            historical_data['text_analysis'] = json.loads(upload_row.text_analysis)
                        except (json.JSONDecodeError, TypeError):
                            pass
            except Exception as e:
                print(f"Text analysis failed: {e}")
            
            historical_data['upload_id'] = upload_row.id
        except Exception as _db_e:
            print(f"DB persist error (upload): {_db_e}")
        finally:
            try:
                db.close()
            except Exception:
                pass

        return jsonify(historical_data)

    except Exception as e:
        print(f"Upload error: {e}")
        # Avoid leaking internal errors to clients
        return jsonify({'error': 'Internal server error'}), 500

@app.route('/chat', methods=['POST'])
def chat_about_image():
    """Enhanced multilingual chat endpoint for asking questions about the analyzed image using Gemini"""
    data = request.get_json()
    if not data or 'message' not in data:
        return jsonify({'error': 'No message provided'}), 400

    user_message = data['message'].strip()
    if not user_message:
        return jsonify({'error': 'Empty message'}), 400

    # Get context from previous analysis if available
    image_context = data.get('context', '')
    user_language = data.get('user_language', 'en')

    try:
        # 🌐 Detect the language of the user's message
        detected_language = detect_language(user_message)

        # 🌐 Enhanced multilingual prompt with better consistency
        language_instruction = ""

        # Use user's selected content language as primary language preference
        if user_language != 'en':
            language_names = {
                'hi': 'Hindi (हिन्दी)', 'bn': 'Bengali (বাংলা)', 'ta': 'Tamil (தமிழ்)',
                'te': 'Telugu (తెలుగు)', 'mr': 'Marathi (मराठी)', 'gu': 'Gujarati (ગુજરાતી)',
                'kn': 'Kannada (ಕನ್ನಡ)', 'ml': 'Malayalam (മലയാളം)', 'pa': 'Punjabi (ਪੰਜਾਬੀ)',
                'or': 'Odia (ଓଡ଼ିଆ)', 'as': 'Assamese (অসমীয়া)', 'ur': 'Urdu (اردو)'
            }
            user_lang_name = language_names.get(user_language, user_language)

            language_instruction = f"""
CRITICAL LANGUAGE INSTRUCTION:
- You MUST respond ONLY in {user_lang_name} script. DO NOT respond in English.
- Write your entire response in {user_lang_name} characters/script.

Be natural and culturally appropriate for Indian users.
"""

        # Simple relevance heuristic to detect off-topic questions when context exists
        def _is_question_related(q: str, ctx: str) -> bool:
            try:
                if not ctx:
                    return False
                import re
                # If non-English, skip strict filtering as our old tokenizer is Latin-only
                if detected_language != 'en' or user_language != 'en':
                    return True
                stop = set(['the','is','are','a','an','of','and','or','to','in','on','for','with','about','this','that','it','its','was','were','as','at','by','from','be','can','do','does','did','you','your'])
                tokenize = lambda s: [w for w in re.findall(r"[a-zA-Z]{3,}", s.lower()) if w not in stop]
                qt = set(tokenize(q))
                ct = set(tokenize(ctx))
                if not qt or not ct:
                    return False
                overlap = len(qt & ct)
                jaccard = overlap / max(1, len(qt | ct))
                return overlap >= 2 or jaccard >= 0.08
            except Exception:
                return True

        is_related = _is_question_related(user_message, image_context)

        # Prepare the conversation prompt for Gemini with multilingual support
        if image_context:
            chat_prompt = f"""You are an expert museum curator discussing this specific historical artifact with a visitor:

{language_instruction}

ARTIFACT ANALYSIS:
{image_context}

VISITOR'S QUESTION: "{user_message}"

INSTRUCTIONS:
- First, determine if the question is related to this specific artifact.
- If the question IS related (about this artifact's history, materials, significance, creators, time period, etc.), provide a detailed, engaging response.
- If the question is NOT related to this artifact, provide a brief polite note stating it is unrelated to the uploaded artifact, THEN still give a helpful, accurate, general answer to the user's question as a knowledgeable assistant.
- Keep responses conversational but informative (2-4 sentences)
- Use the analysis above as your primary source of information
- Understand code-mixed languages (like Hinglish, Tenglish) and respond naturally
- Be culturally sensitive and appropriate for Indian users

RESPONSE:"""
        else:
            chat_prompt = f"""You are a museum curator. A visitor asks: "{user_message}"

{language_instruction}

Since no specific artifact is being discussed, please provide a brief, helpful response about historical artifacts or art history in general. Keep it concise (2-3 sentences)."""

        # Prefer deterministic answer from context for related questions
        chat_response = ''
        if is_related and image_context:
            # Translate question/context to English for rule-based extraction, then translate back
            q_for_extraction = user_message
            ctx_for_extraction = image_context
            try:
                if detected_language != 'en':
                    q_for_extraction = translate_text(user_message, 'en', detected_language) or user_message
                # Detect context language roughly via presence of non-ASCII; if not English, translate
                if re.search(r"[^\x00-\x7F]", image_context or ''):
                    ctx_for_extraction = translate_text(image_context, 'en', user_language if user_language else 'en') or image_context
            except Exception:
                q_for_extraction = user_message
                ctx_for_extraction = image_context

            ctx_answer = answer_from_context(q_for_extraction, ctx_for_extraction)
            if ctx_answer:
                # Translate back to user's language if needed
                if user_language != 'en':
                    try:
                        ctx_answer_tr = translate_text(ctx_answer, user_language, 'en')
                        if ctx_answer_tr:
                            chat_response = sanitize_non_english(ctx_answer_tr, user_language)
                        else:
                            chat_response = ctx_answer
                    except Exception:
                        chat_response = ctx_answer
                else:
                    chat_response = ctx_answer
            else:
                # Targeted builder/creator extraction using a constrained prompt
                try:
                    q_en = (q_for_extraction or '').lower()
                    if any(k in q_en for k in ['who', 'built', 'builder', 'constructed by', 'architect', 'sculptor', 'artist', 'commissioned']):
                        model = genai.GenerativeModel(GEMINI_MODEL)
                        extraction_prompt = f"""
You are extracting a single fact from the analysis text.
TASK: From the ANALYSIS below, extract the primary person or group who built/created/commissioned/designed the artifact.
OUTPUT: Return exactly one short line in English in one of these formats only:
- Built by: <NAME>
- Creator: <NAME>
- Commissioned by: <NAME>
- Architect: <NAME>
If not stated, output exactly: unknown

ANALYSIS:
{ctx_for_extraction}
"""
                        resp = model.generate_content(extraction_prompt)
                        raw = (getattr(resp, 'text', '') or '').strip()
                        if raw:
                            if raw.lower() == 'unknown':
                                unknown_msg = 'Not stated in the analysis.'
                                if user_language != 'en':
                                    try:
                                        tr = translate_text(unknown_msg, user_language, 'en')
                                        chat_response = sanitize_non_english(tr or unknown_msg, user_language)
                                    except Exception:
                                        chat_response = unknown_msg
                                else:
                                    chat_response = unknown_msg
                            else:
                                if user_language != 'en':
                                    try:
                                        tr = translate_text(raw, user_language, 'en')
                                        chat_response = sanitize_non_english(tr or raw, user_language)
                                    except Exception:
                                        chat_response = raw
                                else:
                                    chat_response = raw
                except Exception:
                    pass

                if not chat_response:
                    # If the intent is a location question, extract locations explicitly from context
                    try:
                        q_en = q_for_extraction.lower()
                        if any(k in q_en for k in ['where', 'location', 'located', 'place', 'city', 'country']):
                            best_loc = get_best_location_from_context(ctx_for_extraction)
                            if best_loc:
                                resp_en = f"It is located in {best_loc}."
                                if user_language != 'en':
                                    tr = translate_text(resp_en, user_language, 'en')
                                    chat_response = sanitize_non_english(tr or resp_en, user_language)
                                else:
                                    chat_response = resp_en
                    except Exception:
                        pass

        # Use Gemini for chat response if no confident context-derived answer
        if not chat_response:
            model = genai.GenerativeModel(GEMINI_MODEL)
            response = model.generate_content(chat_prompt)
            chat_response = response.text

        if not chat_response:
            return fallback_chat_response(user_message, image_context, detected_language)

        # 🌐 Force translation if AI responded in English/refused non-Latin script
        did_translate = False
        if user_language != 'en' and chat_response:
            try:
                refusal_phrases = [
                    'cannot provide a response in',
                    "can't provide a response in",
                    'unable to respond in',
                    'not able to respond in'
                ]
                needs_translation = any(p in chat_response.lower() for p in refusal_phrases) or re.search(r"[A-Za-z]", chat_response)
                if needs_translation:
                    tr = translate_text(chat_response, user_language, 'en')
                    if tr and tr != chat_response:
                        chat_response = tr
                        did_translate = True
            except Exception as _e:
                print(f"Chat post-process language enforcement error: {_e}")

        # Final sanitization to strip stray English when user requested non-English
        if user_language != 'en':
            # Only sanitize if we translated or the string already has non-ASCII (to avoid blanking English fallback)
            if did_translate or re.search(r"[^\x00-\x7F]", chat_response or ''):
                chat_response = sanitize_non_english(chat_response, user_language)

        # If off-topic or no context and model gave meta-response, consider Wikipedia
        meta_markers = [
            'analysis above',
            'would be included in the historical analysis',
            "should be covered in the 'origin & dating' section",
            'refer to the comprehensive analysis above',
            'would typically be found in the physical description section'
        ]
        lower_resp = (chat_response or '').lower()
        if USE_WIKI_FALLBACK and (not is_related or not image_context) and any(m in lower_resp for m in meta_markers):
            candidate = extract_title_from_context(image_context)
            # Only use Wikipedia if we have a specific title; else try the user message if that seems specific
            chosen = candidate if is_specific_title(candidate) else (user_message if is_specific_title(user_message) else '')
            if chosen:
                wiki_text = wiki_summary(chosen, user_language, sentences=3)
                if wiki_text:
                    chat_response = wiki_text

        result = {
            'response': chat_response.strip(),
            'detected_language': detected_language,
            'user_language': user_language
        }

        # Include off-topic flag and note for the frontend to style a red notice
        if image_context:
            result['off_topic'] = not is_related
            if not is_related:
                # Keep note short; frontend will style it in red
                note = 'This question is not related to the uploaded artifact. Providing a general answer below.'
                if user_language != 'en':
                    try:
                        note = sanitize_non_english(translate_text(note, user_language, 'en'), user_language)
                    except Exception:
                        pass
                result['note'] = note

        # Persist chat messages to DB (user and assistant)
        try:
            db = SessionLocal()
            db.commit()
            db.refresh(upload)
            
            # Process text extraction and analysis
            try:
                upload_service = get_upload_service(db)
                text_result = upload_service.process_upload(upload.id)
                if text_result.get('success') and text_result.get('has_text'):
                    # Refresh to get updated text analysis
                    db.refresh(upload)
            except Exception as e:
                print(f"Text analysis failed: {e}")
            
            # Add to cache
            response_data = {
                'upload_id': upload.id,
                'name': analysis_json.get('title', 'Historical Artifact'),
                'description': analysis_json.get('description', ''),
                'full_analysis': analysis_json.get('full_analysis', ''),
                'image_url': url_for('serve_uploaded_image', filename=os.path.basename(saved_rel_path)) if saved_rel_path else None,
                'timestamp': datetime.utcnow().isoformat()
            }
            
            # Add text analysis data to response if available
            if upload.extracted_text:
                response_data['extracted_text'] = upload.extracted_text
                if upload.text_language:
                    response_data['text_language'] = upload.text_language
                if upload.text_analysis:
                    try:
                        response_data['text_analysis'] = json.loads(upload.text_analysis)
                    except (json.JSONDecodeError, TypeError):
                        pass
            
            ANALYSIS_CACHE[cache_key] = response_data
            
            # Limit cache size
            if len(ANALYSIS_CACHE) > 100:
                ANALYSIS_CACHE.pop(next(iter(ANALYSIS_CACHE)), None)
            
            return jsonify(response_data)
        except Exception as e:
            print(f"Upload image error: {e}")
            return jsonify({'error': 'Failed to process image'}), 500
        finally:
            try:
                db.close()
            except Exception:
                pass
    except Exception as e:
        print(f"Upload image error: {e}")
        return jsonify({'error': 'Failed to process image'}), 500
    user_message_lower = user_message.lower()

    # Multilingual responses based on detected language
    responses = {
        'en': {
            'off_topic': "I'm here to discuss this specific historical artifact with you. Please ask me questions about its history, construction, significance, or cultural context based on the analysis above.",
            'time_period': "Based on the analysis: {info}",
            'time_period_general': "I can see this is a historical artifact, but I'd need more specific information to determine the exact time period. The analysis above should contain dating information if it was identifiable.",
            'materials': "The analysis above includes information about the materials and construction techniques used. Look for the 'Physical Description' section for detailed material information.",
            'materials_general': "Material information would typically be found in the physical description section of the analysis above.",
            'creator': "Information about the creator or artist would be included in the historical analysis above if it was identifiable from the image.",
            'location': "The origin and location information should be covered in the 'Origin & Dating' section of the analysis above.",
            'significance': "The historical significance and cultural meaning are detailed in the 'Historical Significance' section of the analysis above.",
            'technique': "Information about techniques and methods used would be found in the 'Physical Description' section, which covers construction techniques and materials.",
            'default': "I'm a simple backup chatbot. For detailed information about this artifact, please refer to the comprehensive analysis above. You can ask me about when it was made, what materials were used, who created it, where it's from, why it's significant, or how it was made."
        },
        'hi': {
            'off_topic': "मैं यहाँ इस विशिष्ट ऐतिहासिक कलाकृति के बारे में आपसे चर्चा करने के लिए हूँ। कृपया मुझसे इसके इतिहास, निर्माण, महत्व, या सांस्कृतिक संदर्भ के बारे में प्रश्न पूछें।",
            'time_period': "विश्लेषण के आधार पर: {info}",
            'time_period_general': "मैं देख सकता हूँ कि यह एक ऐतिहासिक कलाकृति है, लेकिन सटीक समय अवधि निर्धारित करने के लिए मुझे अधिक विशिष्ट जानकारी चाहिए।",
            'default': "मैं एक सरल बैकअप चैटबॉट हूँ। इस कलाकृति के बारे में विस्तृत जानकारी के लिए, कृपया ऊपर दिए गए व्यापक विश्लेषण को देखें।"
        },
        'te': {
            'off_topic': "నేను ఈ నిర్దిష్ట చారిత్రక కళాఖండం గురించి మీతో చర్చించడానికి ఇక్కడ ఉన్నాను. దయచేసి దాని చరిత్ర, నిర్మాణం, ప్రాముఖ్యత గురించి ప్రశ్నలు అడగండి.",
            'default': "నేను ఒక సాధారణ బ్యాకప్ చాట్‌బాట్. ఈ కళాఖండం గురించి వివరణాత్మక సమాచారం కోసం, దయచేసి పైన ఇవ్వబడిన సమగ్ర విశ్లేషణను చూడండి."
        }
    }

    # Get responses for detected language, fallback to English
    lang_responses = responses.get(detected_language, responses['en'])

    # Check if question is off-topic first
    off_topic_keywords = ['cricket', 'virat', 'kohli', 'bollywood', 'politics', 'weather', 'food', 'sports', 'movie', 'celebrity']
    if any(keyword in user_message_lower for keyword in off_topic_keywords):
        return jsonify({'response': lang_responses['off_topic'], 'off_topic': True, 'note': 'This question is not related to the uploaded artifact. Providing a general answer below.'})

    # Extract key information from context if available
    if context:
        context_lower = context.lower()
    else:
        context_lower = ""

    # Try deterministic extraction from context first
    if context:
        ctx_ans = answer_from_context(user_message, context)
        if ctx_ans:
            return jsonify({'response': ctx_ans})

    # Simple pattern matching for common questions (legacy)
    if any(word in user_message_lower for word in ['when', 'date', 'time', 'period', 'year']):
        # Try context first
        if 'time period:' in context_lower:
            lines = context.split('\n')
            for line in lines:
                if 'time period:' in line.lower():
                    return jsonify({'response': line.strip()})
        # Wikipedia fallback
        title = extract_title_from_context(context) or user_message
        if USE_WIKI_FALLBACK and is_specific_title(title):
            wiki = wiki_summary(f"{title}", detected_language)
            if wiki:
                return jsonify({'response': wiki})
        return jsonify({'response': "I couldn't determine the time period from the image context."})

    elif any(word in user_message_lower for word in ['material', 'made', 'construction', 'built']):
        if 'materials' in context_lower or 'construction' in context_lower:
            # Try to extract a nearby line mentioning materials
            for line in context.split('\n'):
                if any(k in line.lower() for k in ['material', 'materials', 'construction', 'technique']):
                    return jsonify({'response': line.strip()})
        title = extract_title_from_context(context) or user_message
        if USE_WIKI_FALLBACK and is_specific_title(title):
            wiki = wiki_summary(f"{title}", detected_language)
            if wiki:
                return jsonify({'response': wiki})
        return jsonify({'response': "Materials and construction details are not clear from the image context."})

    elif any(word in user_message_lower for word in ['who', 'artist', 'creator', 'author', 'maker']):
        # Standardized unknown message
        unknown_msg = 'Not stated in the analysis.'
        if detected_language != 'en':
            try:
                tr = translate_text(unknown_msg, detected_language, 'en')
                unknown_msg = sanitize_non_english(tr or unknown_msg, detected_language)
            except Exception:
                pass
        return jsonify({'response': unknown_msg})

    elif any(word in user_message_lower for word in ['where', 'location', 'place', 'country']):
        # Standardized unknown message
        unknown_msg = 'Not stated in the analysis.'
        if detected_language != 'en':
            try:
                tr = translate_text(unknown_msg, detected_language, 'en')
                unknown_msg = sanitize_non_english(tr or unknown_msg, detected_language)
            except Exception:
                pass
        return jsonify({'response': unknown_msg})

    elif any(word in user_message_lower for word in ['why', 'significance', 'important', 'meaning']):
        title = extract_title_from_context(context) or user_message
        if USE_WIKI_FALLBACK and is_specific_title(title):
            wiki = wiki_summary(title, detected_language)
            if wiki:
                return jsonify({'response': wiki})
        return jsonify({'response': "Significance is not explicitly stated in the image context."})

    elif any(word in user_message_lower for word in ['how', 'technique', 'method', 'process']):
        title = extract_title_from_context(context) or user_message
        if USE_WIKI_FALLBACK and is_specific_title(title):
            wiki = wiki_summary(title, detected_language)
            if wiki:
                return jsonify({'response': wiki})
        return jsonify({'response': "Technique/process is not clear from the image context."})

    else:
        # General overview from Wikipedia about the artifact or the asked topic
        title = extract_title_from_context(context)
        if USE_WIKI_FALLBACK and is_specific_title(title or user_message):
            wiki = wiki_summary(title or user_message, detected_language)
            if wiki:
                return jsonify({'response': wiki})
        return jsonify({'response': "I'm unable to find additional information from the context."})

@app.route('/recent', methods=['GET'])
def recent_activity():
    """Return recent uploads and chats for this client_id."""
    try:
        client_id = _get_or_create_client_id()
        db = SessionLocal()
        # Recent uploads
        uploads = db.query(Upload).filter(Upload.client_id == client_id).order_by(Upload.created_at.desc()).limit(20).all()
        uploads_payload = [
            {
                'id': u.id,
                'title': u.title,
                'file_path': u.file_path,
                'language': u.language,
                'created_at': u.created_at.isoformat()
            } for u in uploads
        ]
        # Recent messages
        messages = db.query(Message).filter(Message.client_id == client_id).order_by(Message.created_at.desc()).limit(50).all()
        messages_payload = [
            {
                'id': m.id,
                'upload_id': m.upload_id,
                'role': m.role,
                'message_text': m.message_text,
                'response_text': m.response_text,
                'language': m.language,
                'created_at': m.created_at.isoformat()
            } for m in messages
        ]
        return jsonify({'uploads': uploads_payload, 'messages': messages_payload})
    except Exception as e:
        print(f"Recent activity error: {e}")
        return jsonify({'error': 'Failed to fetch recent activity'}), 500
    finally:
        try:
            db.close()
        except Exception:
            pass

@app.route('/history', methods=['DELETE'])
def clear_history():
    try:
        client_id = _get_or_create_client_id()
        db = SessionLocal()
        
        # Gather upload file paths first
        uploads = db.query(Upload).filter(Upload.client_id == client_id).all()
        file_paths = [u.file_path for u in uploads if u.file_path]
        
        # Delete messages then uploads from database
        deleted_messages = db.query(Message).filter(Message.client_id == client_id).delete(synchronize_session=False)
        deleted_uploads = db.query(Upload).filter(Upload.client_id == client_id).delete(synchronize_session=False)
        db.commit()

        # Delete files from Supabase Storage
        deleted_files = 0
        from storage_utils import delete_file
        
        for fp in file_paths:
            try:
                # Extract just the filename from the path
                filename = os.path.basename(fp)
                if delete_file('uploads', filename):
                    deleted_files += 1
            except Exception as e:
                print(f"Error deleting file {fp} from Supabase: {e}")
                continue

        return jsonify({
            'status': 'ok', 
            'deleted_uploads': deleted_uploads, 
            'deleted_messages': deleted_messages, 
            'deleted_files': deleted_files
        })
        
    except Exception as e:
        print(f"Clear history error: {e}")
        return jsonify({'error': 'Failed to clear history'}), 500
    finally:
        try:
            db.close()
        except Exception:
            pass

@app.route('/upload/<int:upload_id>', methods=['GET'])
def get_upload(upload_id: int):
    """Fetch a previously saved upload analysis by id"""
    try:
        client_id = _get_or_create_client_id()
        db = SessionLocal()
        u = db.query(Upload).filter(Upload.id == upload_id, Upload.client_id == client_id).first()
        if not u:
            return jsonify({'error': 'Not found'}), 404
        analysis = {}
        try:
            analysis = json.loads(u.analysis_json or '{}')
        except Exception:
            analysis = {}
        payload = {
            'id': u.id,
            'title': u.title,
            'file_path': u.file_path,
            'language': u.language,
            'created_at': u.created_at.isoformat(),
            'analysis': analysis
        }
        return jsonify(payload)
    except Exception as e:
        print(f"Get upload error: {e}")
        return jsonify({'error': 'Failed to fetch upload'}), 500
    finally:
        try:
            db.close()
        except Exception:
            pass

@app.route('/chat/history', methods=['GET'])
def chat_history():
    """Fetch recent chat messages for this client, optionally filtered by upload_id."""
    try:
        client_id = _get_or_create_client_id()
        upload_id = request.args.get('upload_id')
        db = SessionLocal()
        q = db.query(Message).filter(Message.client_id == client_id)
        if upload_id:
            try:
                uid = int(upload_id)
                q = q.filter(Message.upload_id == uid)
            except Exception:
                pass
        msgs = q.order_by(Message.created_at.asc()).limit(200).all()
        payload = [
            {
                'id': m.id,
                'upload_id': m.upload_id,
                'role': m.role,
                'message_text': m.message_text,
                'response_text': m.response_text,
                'language': m.language,
                'created_at': m.created_at.isoformat()
            } for m in msgs
        ]
        return jsonify({'messages': payload})
    except Exception as e:
        print(f"Chat history error: {e}")
        return jsonify({'error': 'Failed to fetch chat history'}), 500
    finally:
        try:
            db.close()
        except Exception:
            pass

@app.route('/uploads/<path:filename>')
def serve_uploaded_image(filename):
    """Redirect to Supabase Storage URL for the image."""
    try:
        from storage_utils import get_supabase
        supabase = get_supabase()
        public_url = supabase.storage.from_('uploads').get_public_url(filename)
        return redirect(public_url)
    except Exception as e:
        print(f"Error serving image {filename}: {str(e)}")
        abort(404)

@app.route('/history/cleanup', methods=['POST'])
def retention_cleanup_route():
    """Manual trigger to cleanup old history based on RETENTION_DAYS env var or provided 'days' JSON."""
    try:
        payload = request.get_json(silent=True) or {}
        days = int(payload.get('days')) if payload.get('days') is not None else RETENTION_DAYS
        if not days or days <= 0:
            return jsonify({'status': 'skipped', 'reason': 'RETENTION_DAYS not set'}), 200
        cutoff = datetime.utcnow() - timedelta(days=days)
        
        db = SessionLocal()
        try:
            # Get old uploads
            old_uploads = db.query(Upload).filter(Upload.created_at < cutoff).all()
            file_paths = [u.file_path for u in old_uploads if u.file_path]
            
            # Delete messages and uploads from database
            deleted_messages = db.query(Message).filter(Message.created_at < cutoff).delete(synchronize_session=False)
            deleted_uploads = db.query(Upload).filter(Upload.created_at < cutoff).delete(synchronize_session=False)
            db.commit()
            
            # Delete files from Supabase Storage
            deleted_files = 0
            from storage_utils import delete_file
            
            for fp in file_paths:
                try:
                    # Extract just the filename from the path
                    filename = os.path.basename(fp)
                    if delete_file('uploads', filename):
                        deleted_files += 1
                except Exception as e:
                    print(f"Error deleting file {fp} from Supabase: {e}")
                    continue
                    
            return jsonify({
                'status': 'ok',
                'cutoff': cutoff.isoformat(),
                'deleted_uploads': deleted_uploads,
                'deleted_messages': deleted_messages,
                'deleted_files': deleted_files
            })
            
        except Exception as e:
            db.rollback()
            print(f"Retention cleanup error: {e}")
            return jsonify({'error': 'Failed to clean up old data'}), 500
            
        finally:
            db.close()
            
    except Exception as e:
        print(f"Retention cleanup error: {e}")
        return jsonify({'error': 'Invalid request'}), 400

def _run_retention_cleanup_once_on_startup():
    """Run retention cleanup once on startup (non-blocking best-effort)"""
    try:
        # Trigger full cleanup via internal call
        with app.test_request_context('/history/cleanup', method='POST', json={'days': RETENTION_DAYS}):
            retention_cleanup_route()
    except Exception as e:
        print(f"Startup retention cleanup skipped: {e}")

# Run retention cleanup once on startup (non-blocking best-effort)
_run_retention_cleanup_once_on_startup()

@app.route('/download', methods=['POST'])
def download_report():
    """Generate a PDF report of the analysis in the requested language and return it as a download."""
    try:
        data = request.get_json() or {}
        title = (data.get('title') or 'Historical Artifact').strip()
        content = (data.get('content') or '').strip()
        language = (data.get('language') or 'en').strip().lower()
        image_b64 = data.get('image_data')  # optional base64 (no data URL prefix)

        if not content:
            return jsonify({'error': 'No content to include in the report'}), 400

        # Sanitize to avoid any stray English when not requested
        if language != 'en':
            content = sanitize_non_english(content, language)

        # Prepare PDF in memory
        buffer = io.BytesIO()
        c = canvas.Canvas(buffer, pagesize=A4)
        width, height = A4

        # Try to register a Unicode font for Indian scripts depending on requested language
        lang_font_map = {
            'hi': ("Mangal", r"C:\\Windows\\Fonts\\Mangal.ttf"),           # Devanagari
            'mr': ("Mangal", r"C:\\Windows\\Fonts\\Mangal.ttf"),           # Devanagari
            'bn': ("Vrinda", r"C:\\Windows\\Fonts\\Vrinda.ttf"),           # Bengali
            'ta': ("Latha", r"C:\\Windows\\Fonts\\Latha.ttf"),             # Tamil
            'te': ("Gautami", r"C:\\Windows\\Fonts\\Gautami.ttf"),         # Telugu
            'kn': ("Tunga", r"C:\\Windows\\Fonts\\Tunga.ttf"),             # Kannada
            'ml': ("Kartika", r"C:\\Windows\\Fonts\\Kartika.ttf"),         # Malayalam
            'gu': ("Shruti", r"C:\\Windows\\Fonts\\Shruti.ttf"),           # Gujarati
            'pa': ("Raavi", r"C:\\Windows\\Fonts\\Raavi.ttf"),             # Gurmukhi
            'or': ("Kalinga", r"C:\\Windows\\Fonts\\Kalinga.ttf"),         # Odia
            'as': ("NirmalaUI", r"C:\\Windows\\Fonts\\Nirmala.ttf"),       # Assamese via Nirmala
            'ur': ("NirmalaUI", r"C:\\Windows\\Fonts\\Nirmala.ttf"),       # Urdu fallback
            'en': ("Helvetica", "")
        }

        # Preferred list: language-specific first, then broad NirmalaUI, then common Linux fonts
        preferred = [lang_font_map.get(language, ("NirmalaUI", r"C:\\Windows\\Fonts\\Nirmala.ttf")),
                     ("NirmalaUI", r"C:\\Windows\\Fonts\\Nirmala.ttf"),
                     ("Mangal", r"C:\\Windows\\Fonts\\Mangal.ttf"),
                     ("NotoSans", r"/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf"),
                     ("DejaVuSans", r"/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")] 

        font_candidates = preferred
        chosen_font = 'Helvetica'
        for fname, fpath in font_candidates:
            try:
                if fpath and os.path.exists(fpath):
                    pdfmetrics.registerFont(TTFont(fname, fpath))
                    chosen_font = fname
                    break
            except Exception:
                continue

        # Title
        title_font_size = 16
        body_font_size = 11
        # Use chosen Unicode font; if Helvetica, fall back to bold Helvetica for title
        c.setFont(chosen_font if chosen_font != 'Helvetica' else 'Helvetica-Bold', title_font_size)
        margin = 50
        max_width = width - 2 * margin
        y = height - margin
        c.drawString(margin, y, title[:200])
        y -= 20

        # Optional image at top
        if image_b64:
            try:
                img_bytes = base64.b64decode(image_b64)
                img_reader = ImageReader(io.BytesIO(img_bytes))
                img_w, img_h = img_reader.getSize()
                # Fit image into a box while preserving aspect
                box_w = max_width
                box_h = height * 0.35
                scale = min(box_w / img_w, box_h / img_h)
                draw_w = img_w * scale
                draw_h = img_h * scale
                c.drawImage(img_reader, margin, y - draw_h, width=draw_w, height=draw_h, preserveAspectRatio=True, mask='auto')
                y -= (draw_h + 20)
            except Exception as _e:
                # If image fails, continue without it
                y -= 0

        # Body text with wrapping and pagination
        c.setFont(chosen_font, body_font_size) if chosen_font != 'Helvetica' else c.setFont('Helvetica', body_font_size)
        paragraphs = [p.strip() for p in content.split('\n') if p.strip()]
        for para in paragraphs:
            lines = simpleSplit(para, c._fontname, body_font_size, max_width)
            for line in lines:
                if y < margin + 40:
                    c.showPage()
                    c.setFont(chosen_font if chosen_font != 'Helvetica' else 'Helvetica', body_font_size)
                    y = height - margin
                c.drawString(margin, y, line)
                y -= 16
            y -= 8

        c.showPage()
        c.save()
        buffer.seek(0)

        safe_name = re.sub(r"[^\w\u00C0-\uFFFF\- ]+", '', title)[:80] or 'analysis'
        return send_file(
            buffer,
            mimetype='application/pdf',
            as_attachment=True,
            download_name=f"{safe_name}.pdf"
        )
    except Exception as e:
        print(f"PDF generation error: {e}")
        return jsonify({'error': 'Failed to generate PDF'}), 500

@app.route('/translate-text', methods=['POST'])
def translate_text_route():
    """Translate text using Gemini"""
    data = request.get_json()
    
    if not data or 'text' not in data or 'target_language' not in data:
        return jsonify({'error': 'Missing text or target_language'}), 400
    
    text = data['text']
    target_language = data['target_language']
    source_language = data.get('source_language', 'en')
    
    try:
        translated_text = voice_service.translate_with_gemini(text, target_language, source_language)
        
        return jsonify({
            'translated_text': translated_text,
            'source_language': source_language,
            'target_language': target_language
        })
        
    except Exception as e:
        return jsonify({'error': f'Translation failed: {str(e)}'}), 500

if __name__ == '__main__':
    host = os.getenv('HOST', os.getenv('FLASK_RUN_HOST', '0.0.0.0'))
    port = int(os.getenv('PORT', os.getenv('FLASK_RUN_PORT', '5000')))
    debug = str(os.getenv('FLASK_DEBUG', 'false')).lower() in ('1', 'true', 'yes')
    app.run(host=host, port=port, debug=debug)