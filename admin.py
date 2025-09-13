import os
import sqlite3
import pandas as pd
import streamlit as st
from models import delete_user_data
from firebase_admin import auth as fb_auth, credentials as fb_credentials, initialize_app as fb_initialize_app
from datetime import datetime

# Paths
BASE_DIR = os.path.dirname(__file__)
DB_PATH = os.path.join(BASE_DIR, 'app.db')

st.set_page_config(page_title='Admin Dashboard (Streamlit)', layout='wide')
st.title('Admin Dashboard')

# Sidebar filters
st.sidebar.header('Filters')
q = st.sidebar.text_input('Search (title/message)')
client_id_filter = st.sidebar.text_input('Client ID')
client_username_filter = st.sidebar.text_input('Client Username')
lang = st.sidebar.selectbox('Language', options=['', 'en','hi','bn','ta','te','mr','gu','kn','ml','pa','or','as','ur'], format_func=lambda x: 'All' if x=='' else x)
start = st.sidebar.date_input('Start date', value=None)
end = st.sidebar.date_input('End date', value=None)

# Display options
st.sidebar.header('Display')
show_full = st.sidebar.checkbox('Show full assistant replies', value=False)
tail_len = st.sidebar.slider('Preview tail length', min_value=80, max_value=400, value=160, step=20)

# Developer utilities
st.sidebar.header('Developer')
if st.sidebar.button('Refresh data (clear cache)', use_container_width=True):
    try:
        # Clear all data caches, including load_tables
        try:
            load_tables.clear()
        except Exception:
            pass
        try:
            st.cache_data.clear()
        except Exception:
            pass
    finally:
        st.rerun()

# Load DB
if not os.path.exists(DB_PATH):
    st.error(f'Database not found: {DB_PATH}')
    st.stop()

con = sqlite3.connect(DB_PATH)
con.row_factory = sqlite3.Row

@st.cache_data(show_spinner=False)
def load_tables(q, client_id_filter, client_username_filter, lang, start, end):
    cu = con.cursor()
    # Try to include username if column exists; else add empty column after load
    try:
        sessions = pd.read_sql_query('SELECT client_id, username, email, created_at, last_seen FROM sessions ORDER BY last_seen DESC', con)
    except Exception:
        sessions = pd.read_sql_query('SELECT client_id, created_at, last_seen FROM sessions ORDER BY last_seen DESC', con)
        sessions['username'] = ''
        sessions['email'] = ''
    uploads = pd.read_sql_query('SELECT id, client_id, title, language, created_at FROM uploads', con)
    messages = pd.read_sql_query('SELECT id, client_id, upload_id, role, message_text, response_text, language, created_at FROM messages', con)
    # Profiles: bring in admin_share_opt_in (default 1)
    try:
        profiles = pd.read_sql_query('SELECT client_id, admin_share_opt_in, name, username AS p_username, age, sex, interests, bio, avatar_path, updated_at FROM profiles', con)
    except Exception:
        profiles = pd.DataFrame(columns=['client_id','admin_share_opt_in'])
    if 'admin_share_opt_in' not in profiles.columns:
        profiles['admin_share_opt_in'] = 1

    # Convert dates
    for df in (sessions, uploads, messages):
        for col in [c for c in df.columns if 'created' in c or 'seen' in c]:
            try:
                df[col] = pd.to_datetime(df[col])
            except Exception:
                pass

    # Merge opt-in flag into sessions and filter uploads/messages by opt-in
    try:
        sessions = sessions.merge(profiles[['client_id','admin_share_opt_in']], on='client_id', how='left')
    except Exception:
        if 'admin_share_opt_in' not in sessions.columns:
            sessions['admin_share_opt_in'] = 1
    sessions['admin_share_opt_in'] = sessions.get('admin_share_opt_in', 1)
    sessions['admin_share_opt_in'] = sessions['admin_share_opt_in'].fillna(1).astype(int)
    try:
        uploads = uploads.merge(profiles[['client_id','admin_share_opt_in']], on='client_id', how='left')
        messages = messages.merge(profiles[['client_id','admin_share_opt_in']], on='client_id', how='left')
    except Exception:
        if 'admin_share_opt_in' not in uploads.columns:
            uploads['admin_share_opt_in'] = 1
        if 'admin_share_opt_in' not in messages.columns:
            messages['admin_share_opt_in'] = 1
    uploads['admin_share_opt_in'] = uploads['admin_share_opt_in'].fillna(1).astype(int)
    messages['admin_share_opt_in'] = messages['admin_share_opt_in'].fillna(1).astype(int)
    # Only show data for users who opted-in (1)
    uploads = uploads[(uploads['admin_share_opt_in'] == 1)]
    messages = messages[(messages['admin_share_opt_in'] == 1)]

    # Filters
    # Client ID filter (exact match)
    if client_id_filter:
        sessions = sessions[sessions['client_id'].astype(str) == str(client_id_filter)]
        uploads = uploads[uploads['client_id'].astype(str) == str(client_id_filter)]
        messages = messages[messages['client_id'].astype(str) == str(client_id_filter)]
    # Client Username filter (case-insensitive contains on sessions.username)
    if client_username_filter:
        if 'username' in sessions.columns:
            sess_mask = sessions['username'].astype(str).str.contains(str(client_username_filter), case=False, na=False)
            sessions = sessions[sess_mask]
            matched_ids = sessions['client_id'].astype(str).unique().tolist()
            if matched_ids:
                uploads = uploads[uploads['client_id'].astype(str).isin(matched_ids)]
                messages = messages[messages['client_id'].astype(str).isin(matched_ids)]
    if lang:
        uploads = uploads[uploads['language'] == lang]
        messages = messages[messages['language'] == lang]
    if start is not None:
        uploads = uploads[uploads['created_at'] >= pd.to_datetime(start)]
        messages = messages[messages['created_at'] >= pd.to_datetime(start)]
    if end is not None:
        # add one day to include the end date fully
        messages = messages[messages['created_at'] <= pd.to_datetime(end) + pd.Timedelta(days=1)]
        uploads = uploads[uploads['created_at'] <= pd.to_datetime(end) + pd.Timedelta(days=1)]
    if q:
        m_mask = messages['message_text'].fillna('').str.contains(q, case=False) | messages['response_text'].fillna('').str.contains(q, case=False)
        u_mask = uploads['title'].fillna('').str.contains(q, case=False)
        messages = messages[m_mask]
        uploads = uploads[u_mask]

    # Optional client username support (future-proof)
    # If sessions has a 'username' column, map it into uploads/messages
    if 'username' in sessions.columns:
        user_map = sessions.set_index('client_id')['username']
        uploads['client_username'] = uploads['client_id'].map(user_map).fillna('')
        messages['client_username'] = messages['client_id'].map(user_map).fillna('')
    else:
        uploads['client_username'] = ''
        messages['client_username'] = ''

    return sessions, uploads, messages

sessions, uploads, messages = load_tables(q, client_id_filter, client_username_filter, lang, start, end)

# Normalize username/email to avoid showing literal 'None'
try:
    if 'username' in sessions.columns:
        sessions['username'] = sessions['username'].apply(lambda v: '' if v is None or str(v).strip().lower() == 'none' else str(v))
    if 'email' in sessions.columns:
        sessions['email'] = sessions['email'].apply(lambda v: '' if v is None or str(v).strip().lower() == 'none' else str(v))
except Exception:
    pass

# KPIs
c1, c2, c3 = st.columns(3)
c1.metric('Total Sessions', len(sessions))
c2.metric('Total Uploads', len(uploads))
c3.metric('Total Messages', len(messages))

st.subheader('Sessions')
# Reorder to show username and client_id, then email
sess_cols = list(sessions.columns)
if 'username' in sess_cols and 'email' in sess_cols:
    ordered = ['username', 'client_id', 'email'] + [c for c in sess_cols if c not in ('username', 'client_id', 'email')]
elif 'username' in sess_cols:
    ordered = ['username', 'client_id'] + [c for c in sess_cols if c not in ('username', 'client_id')]
    st.dataframe(sessions[ordered], use_container_width=True)
else:
    st.dataframe(sessions, use_container_width=True)

# Click to open a client detail (dual selectboxes)
client_ids = sessions['client_id'].astype(str).tolist()
client_usernames = sessions['username'].astype(str).tolist() if 'username' in sessions.columns else []
# Build a cleaner display list for usernames and emails
display_usernames = []
display_emails = []
try:
    if 'username' in sessions.columns:
        display_usernames = [u for u in client_usernames if u and u.strip()]
        # Deduplicate while preserving order
        seen = set()
        display_usernames = [u for u in display_usernames if not (u in seen or seen.add(u))]
    if 'email' in sessions.columns:
        emails = sessions['email'].astype(str).tolist()
        display_emails = [e for e in emails if e and e.strip()]
        seen_e = set()
        display_emails = [e for e in display_emails if not (e in seen_e or seen_e.add(e))]
except Exception:
    pass

col_sid, col_sun = st.columns(2)
with col_sid:
    sel_by_id = st.selectbox('Open client detail by client_id', options=[''] + client_ids, format_func=lambda x: 'Select by client_id' if x=='' else x)
with col_sun:
    sel_by_un = st.selectbox('Open client detail by client_username', options=[''] + display_usernames if display_usernames else [''], format_func=lambda x: 'Open client detail by client_username' if x=='' else x)

# Additional selector by email for cases with no username
sel_by_email = ''
if display_emails:
    sel_by_email = st.selectbox('Open client detail by email', options=[''] + display_emails, format_func=lambda x: 'Open client detail by email' if x=='' else x)

# Resolve selection precedence: username first if chosen, else email, else id
sel = ''
if sel_by_un and display_usernames:
    # Map username back to client_id (if multiple, pick first)
    try:
        match_ids = sessions.loc[sessions['username'].astype(str) == sel_by_un, 'client_id'].astype(str).tolist()
        sel = match_ids[0] if match_ids else ''
    except Exception:
        sel = ''
elif sel_by_email:
    try:
        match_ids = sessions.loc[sessions['email'].astype(str) == sel_by_email, 'client_id'].astype(str).tolist()
        sel = match_ids[0] if match_ids else ''
    except Exception:
        sel = ''
elif sel_by_id:
    sel = sel_by_id

if sel:
    st.markdown('---')
    # Show username first if available
    username = ''
    email = ''
    try:
        if 'username' in sessions.columns:
            username = sessions.loc[sessions['client_id'].astype(str) == str(sel), 'username'].astype(str).iloc[0]
        if 'email' in sessions.columns:
            email = sessions.loc[sessions['client_id'].astype(str) == str(sel), 'email'].astype(str).iloc[0]
    except Exception:
        username = ''
        email = ''
    # Header shows Username or Email (client_id)
    label_name = username if username else (email if email else '')
    header_label = f"User Detail: {label_name} ({sel})" if label_name else f"User Detail: {sel}"
    st.header(header_label)
    # Load profile row for details (if exists)
    try:
        prof_row = pd.read_sql_query(
            "SELECT client_id, name, username AS p_username, age, sex, interests, bio, avatar_path, admin_share_opt_in, updated_at FROM profiles WHERE client_id = ?",
            con,
            params=[str(sel)],
        )
    except Exception:
        prof_row = pd.DataFrame()

    # Determine permission using profile table as source of truth when available
    allowed = True
    if not prof_row.empty and 'admin_share_opt_in' in prof_row.columns:
        try:
            allowed = int(prof_row.iloc[0]['admin_share_opt_in']) == 1
        except Exception:
            allowed = True
    else:
        # Fallback to sessions merge value
        opt_series = sessions.loc[sessions['client_id'].astype(str) == str(sel), 'admin_share_opt_in']
        if len(opt_series):
            try:
                allowed = int(opt_series.iloc[0]) == 1
            except Exception:
                allowed = True

    # Show profile card (only when allowed)
    if allowed:
        with st.expander("Profile", expanded=True):
            col1, col2 = st.columns([1,2])
            with col1:
                img_path = None
                if not prof_row.empty:
                    ap = str(prof_row.iloc[0].get('avatar_path') or '').strip()
                    if ap:
                        import os
                        base_dir = os.path.dirname(__file__)
                        # Treat leading '/' as project-relative, not absolute filesystem path
                        rel_ap = ap[1:] if ap.startswith('/') else ap
                        candidate = os.path.join(base_dir, rel_ap)
                        if os.path.exists(candidate):
                            img_path = candidate
                        else:
                            # Try as-is if absolute Windows-style or already absolute
                            if os.path.isabs(ap) and os.path.exists(ap):
                                img_path = ap
                if img_path:
                    st.image(img_path, caption="Avatar", use_container_width=True)
                else:
                    st.info("No avatar uploaded")
            with col2:
                if not prof_row.empty:
                    p = prof_row.iloc[0]
                    st.markdown(f"**Name:** {p.get('name') or ''}")
                    st.markdown(f"**Username:** {p.get('p_username') or ''}")
                    st.markdown(f"**Email:** {email}")
                    st.markdown(f"**Age:** {p.get('age') if pd.notna(p.get('age')) else ''}")
                    st.markdown(f"**Sex:** {p.get('sex') or ''}")
                    st.markdown(f"**Interests:** {p.get('interests') or ''}")
                    st.markdown(f"**Bio:** {p.get('bio') or ''}")
                else:
                    st.info("No profile details found")
    else:
        st.warning("This user has disabled admin access to their data.")
        st.stop()

    u_up = uploads[uploads['client_id'].astype(str) == str(sel)].sort_values('created_at', ascending=False)
    u_msg = messages[messages['client_id'].astype(str) == str(sel)].sort_values('created_at', ascending=False)

    st.subheader('Uploads')
    # Reorder to show client_username before client_id when present
    up_cols = list(u_up.columns)
    if 'client_username' in up_cols and 'client_id' in up_cols:
        up_ordered = ['client_username', 'client_id'] + [c for c in up_cols if c not in ('client_username', 'client_id')]
        st.dataframe(u_up[up_ordered], use_container_width=True)
    else:
        st.dataframe(u_up, use_container_width=True)

    st.subheader('Messages (User → AI)')
    # Pair user question with first assistant reply after it (robust when upload_id missing)
    import numpy as np
    u_only = u_msg[u_msg['role'] == 'user']
    a_only = u_msg[u_msg['role'] == 'assistant']

    def tail_preview(text: str, keep_tail: int = 160, min_len: int = 200) -> str:
        try:
            if not isinstance(text, str):
                return ''
            if len(text) <= min_len:
                return text
            return '… ' + text[-keep_tail:]
        except Exception:
            return text or ''

    paired_rows = []
    for _, row in u_only.iterrows():
        # Prefer same upload_id if present; else any assistant reply after timestamp
        if pd.notna(row.get('upload_id')):
            candidates = a_only[(a_only['created_at'] >= row['created_at']) & (a_only['upload_id'] == row['upload_id'])]
        else:
            candidates = a_only[(a_only['created_at'] >= row['created_at']) & (a_only['client_id'] == row['client_id'])]
        reply = candidates.sort_values('created_at', ascending=True).head(1)
        reply_text = reply['response_text'].iloc[0] if len(reply) else ''
        preview = reply_text if show_full else tail_preview(reply_text, keep_tail=tail_len)
        paired_rows.append({
            'created_at': row['created_at'],
            'client_username': row.get('client_username', ''),
            'client_id': row['client_id'],
            'upload_id': row['upload_id'],
            'language': row['language'],
            'user_message': row['message_text'],
            'assistant_reply' if show_full else 'assistant_reply_preview': preview,
        })
    if paired_rows:
        df_pairs = pd.DataFrame(paired_rows)
        # Ensure column order with preview column name handling
        cols = ['created_at', 'client_username', 'client_id', 'upload_id', 'language', 'user_message']
        if show_full:
            cols.append('assistant_reply')
        else:
            cols.append('assistant_reply_preview')
        st.dataframe(df_pairs[cols], use_container_width=True)
    else:
        st.info('No user messages for this client.')

st.markdown('---')
st.subheader('Recent Uploads')
_up = uploads.sort_values('created_at', ascending=False).head(100)
up_cols = list(_up.columns)
if 'client_username' in up_cols and 'client_id' in up_cols:
    up_ordered = ['client_username', 'client_id'] + [c for c in up_cols if c not in ('client_username', 'client_id')]
    st.dataframe(_up[up_ordered], use_container_width=True)
else:
    st.dataframe(_up, use_container_width=True)

st.subheader('Recent Messages (all)')
# Add preview and username columns to messages listing
msgs = messages.copy().sort_values('created_at', ascending=False).head(200)
if not show_full:
    msgs['assistant_reply_preview'] = msgs['response_text'].fillna('').apply(lambda t: ('… ' + t[-tail_len:]) if isinstance(t, str) and len(t) > 200 else t)
# Reorder to show client_username before client_id when present
msg_cols = list(msgs.columns)
if 'client_username' in msg_cols and 'client_id' in msg_cols:
    # Keep preview col placement sensible
    base = ['client_username', 'client_id']
    rest = [c for c in msg_cols if c not in base]
    msgs = msgs[base + rest]
st.dataframe(msgs, use_container_width=True)

# CSV exports
st.markdown('---')
colx, coly, colz = st.columns(3)
colx.download_button('Export Sessions CSV', sessions.to_csv(index=False).encode('utf-8'), 'sessions.csv', 'text/csv')
coly.download_button('Export Uploads CSV', uploads.to_csv(index=False).encode('utf-8'), 'uploads.csv', 'text/csv')
colz.download_button('Export Messages CSV', messages.to_csv(index=False).encode('utf-8'), 'messages.csv', 'text/csv')

# ---------------------------
# Account Deletion (Admin)
# ---------------------------
st.markdown('---')
st.subheader('Account Deletion')

# Lazy init Firebase Admin if credentials file exists
try:
    if not os.environ.get('FIREBASE_APP_READY'):
        cred_path = os.path.join(BASE_DIR, 'firebase-private-key.json')
        if os.path.exists(cred_path):
            try:
                fb_initialize_app(fb_credentials.Certificate(cred_path))
                os.environ['FIREBASE_APP_READY'] = '1'
            except Exception:
                # Already initialized or failed; proceed best-effort
                os.environ['FIREBASE_APP_READY'] = '1'
except Exception:
    pass

with st.form('admin_delete_account_form'):
    col_a, col_b = st.columns([2,1])
    with col_a:
        del_email = st.text_input('User Email to delete', placeholder='user@example.com')
        also_firebase = st.checkbox('Also delete Firebase Authentication user (by email)', value=True)
        confirm_text = st.text_input("Type DELETE to confirm", placeholder='DELETE')
    with col_b:
        submit_delete = st.form_submit_button('Delete Account', use_container_width=True)

if submit_delete:
    if not del_email:
        st.error('Email is required')
    elif confirm_text.strip().upper() != 'DELETE':
        st.error('Confirmation text mismatch. Type DELETE to proceed.')
    else:
        try:
            # Purge DB for all client_ids linked to this email
            summary = delete_user_data(email=del_email.strip())
            fb_ok = False
            if also_firebase:
                try:
                    user = fb_auth.get_user_by_email(del_email.strip())
                    fb_auth.delete_user(user.uid)
                    fb_ok = True
                except Exception as e:
                    st.warning(f'Firebase deletion skipped: {e}')
            st.success(f"Deleted data for {del_email}. Summary: {summary}. Firebase deleted: {fb_ok}")
        except Exception as e:
            st.error(f'Failed to delete account: {e}')

# ---------------------------
# Check Firebase User (Admin utility)
# ---------------------------
st.markdown('---')
st.subheader('Check Firebase User')
with st.form('admin_check_firebase_user_form'):
    chk_col1, chk_col2 = st.columns([2,1])
    with chk_col1:
        chk_email = st.text_input('Email to check', placeholder='user@example.com')
    with chk_col2:
        submit_check = st.form_submit_button('Check User', use_container_width=True)

if submit_check:
    if not chk_email:
        st.error('Email is required')
    else:
        try:
            user = fb_auth.get_user_by_email(chk_email.strip())
            st.success('User found')
            st.json({
                'uid': user.uid,
                'email': user.email,
                'email_verified': user.email_verified,
                'disabled': user.disabled,
                'provider_data_count': len(getattr(user, 'provider_data', []) or [])
            })
        except Exception as e:
            st.warning(f'User not found or cannot fetch: {e}')

# ---------------------------
# Sync Firebase Deletions
# ---------------------------
st.markdown('---')
st.subheader('Sync Firebase Deletions')
st.write("Remove local database entries for users that no longer exist in Firebase Authentication")

with st.form('sync_firebase_deletions_form'):
    sync_col1, sync_col2 = st.columns([3, 1])
    with sync_col1:
        st.write("This will check all emails in the local database against Firebase and remove entries for deleted users.")
    with sync_col2:
        submit_sync = st.form_submit_button('Sync Deletions', use_container_width=True)

if submit_sync:
    try:
        # Get all unique emails from local database
        cur = con.cursor()
        cur.execute("SELECT DISTINCT email FROM sessions WHERE email IS NOT NULL AND email != ''")
        local_emails = [row[0] for row in cur.fetchall()]
        
        deleted_count = 0
        errors = []
        
        for email in local_emails:
            try:
                # Check if user exists in Firebase
                fb_auth.get_user_by_email(email)
                # User exists, continue
            except Exception:
                # User doesn't exist in Firebase, delete from local DB
                try:
                    summary = delete_user_data(email=email)
                    deleted_count += 1
                    st.info(f"Removed local data for {email}: {summary}")
                except Exception as e:
                    errors.append(f"Failed to delete {email}: {e}")
        
        if deleted_count > 0:
            # Clear the cache to refresh the data
            try:
                load_tables.clear()
                st.cache_data.clear()
            except Exception:
                pass
            st.success(f"Successfully synced! Removed {deleted_count} users from local database.")
            st.info("Page data has been refreshed. The dropdowns should now reflect the updated user list.")
            # Force a rerun to refresh the UI
            st.rerun()
        else:
            st.info("No orphaned users found. Local database is in sync with Firebase.")
            
        if errors:
            st.error("Some deletions failed:")
            for error in errors:
                st.error(error)
                
    except Exception as e:
        st.error(f'Sync failed: {e}')

# ---------------------------
# Email Moderation (Block/Unblock)
# ---------------------------
st.markdown('---')
st.subheader('Email Moderation')

with st.form('email_block_form'):
    em_col1, em_col2 = st.columns([2, 1])
    with em_col1:
        email_to_block = st.text_input('Email', placeholder='user@example.com')
        reason = st.text_input('Reason (optional)', placeholder='Reason for block')
    with em_col2:
        submitted_block = st.form_submit_button('Block Email', use_container_width=True)
        submitted_unblock = st.form_submit_button('Unblock Email', use_container_width=True)

if 'blocked_emails' not in st.session_state:
    st.session_state['blocked_emails'] = None

def _refresh_blocked_emails():
    try:
        df = pd.read_sql_query('SELECT email, reason, blocked_at FROM blocked_emails ORDER BY blocked_at DESC', con)
    except Exception:
        df = pd.DataFrame(columns=['email', 'reason', 'blocked_at'])
    st.session_state['blocked_emails'] = df

if submitted_block and email_to_block:
    try:
        cur = con.cursor()
        cur.execute('CREATE TABLE IF NOT EXISTS blocked_emails (id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT UNIQUE, reason TEXT, blocked_at TEXT)')
        # Upsert-like behavior: try insert, else update reason
        try:
            cur.execute('INSERT INTO blocked_emails (email, reason, blocked_at) VALUES (?, ?, ?)', (email_to_block.strip(), reason.strip() if reason else None, datetime.utcnow().isoformat()))
        except Exception:
            cur.execute('UPDATE blocked_emails SET reason = ?, blocked_at = ? WHERE email = ?', (reason.strip() if reason else None, datetime.utcnow().isoformat(), email_to_block.strip()))
        con.commit()
        st.success(f'Blocked {email_to_block}')
        _refresh_blocked_emails()
    except Exception as e:
        st.error(f'Failed to block email: {e}')

if submitted_unblock and email_to_block:
    try:
        cur = con.cursor()
        cur.execute('DELETE FROM blocked_emails WHERE email = ?', (email_to_block.strip(),))
        con.commit()
        st.warning(f'Unblocked {email_to_block}')
        _refresh_blocked_emails()
    except Exception as e:
        st.error(f'Failed to unblock email: {e}')

if st.session_state.get('blocked_emails') is None:
    _refresh_blocked_emails()

st.write('Currently Blocked Emails')
blocked_df = st.session_state.get('blocked_emails')
if blocked_df is not None and not blocked_df.empty:
    st.dataframe(blocked_df, use_container_width=True)
else:
    st.info('No blocked emails found.')
