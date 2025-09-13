import os
import sqlite3
import html
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(__file__), '..', 'app.db')
OUT_DIR = os.path.join(os.path.dirname(__file__), '..', 'reports')

STYLE = """
body{font-family:system-ui,Segoe UI,Arial,sans-serif;background:#0a0a1a;color:#e5e7eb;margin:0;padding:24px}
.container{max-width:1100px;margin:0 auto}
a{color:#93c5fd}
h1,h2{margin:8px 0 12px}
.kpi{display:inline-block;background:#0b1220;border:1px solid #1f2937;border-radius:12px;padding:12px 16px;margin:0 8px 12px 0}
.mono{font-family:ui-monospace,Consolas,Menlo,monospace;font-size:12px}
table{width:100%;border-collapse:collapse;margin-top:8px}
th,td{border:1px solid #1f2937;padding:8px;vertical-align:top}
th{background:#0b1220;text-align:left}
.badge{display:inline-block;padding:2px 8px;border-radius:999px;background:#111827;color:#e5e7eb;font-size:12px}
.small{font-size:12px;color:#9ca3af}
.note{margin:8px 0 16px;color:#9ca3af}
.header{display:flex;justify-content:space-between;align-items:center;margin-bottom:8px}
.btn{display:inline-block;background:#0b1220;border:1px solid #1f2937;padding:6px 10px;border-radius:999px;text-decoration:none;color:#e5e7eb;font-size:12px}
"""


def _dt(s):
    if not s:
        return ''
    return s


def ensure_out_dir():
    os.makedirs(OUT_DIR, exist_ok=True)


def fetchall(cursor, q, params=()):
    cursor.execute(q, params)
    cols = [c[0] for c in cursor.description]
    rows = [dict(zip(cols, r)) for r in cursor.fetchall()]
    return rows


def load_data(conn):
    cu = conn.cursor()
    sessions = fetchall(cu, "SELECT client_id, created_at, last_seen FROM sessions ORDER BY last_seen DESC")
    uploads = fetchall(cu, "SELECT id, client_id, title, language, created_at FROM uploads ORDER BY created_at DESC")
    messages = fetchall(cu, "SELECT id, client_id, upload_id, role, message_text, response_text, language, created_at FROM messages ORDER BY created_at DESC")
    # Aggregate counts
    up_count = {}
    msg_count = {}
    for u in uploads:
        up_count[u['client_id']] = up_count.get(u['client_id'], 0) + 1
    for m in messages:
        if m['role'] == 'user':
            msg_count[m['client_id']] = msg_count.get(m['client_id'], 0) + 1
    return sessions, uploads, messages, up_count, msg_count


def write_index(sessions, uploads, messages, up_count, msg_count):
    path = os.path.join(OUT_DIR, 'index.html')
    with open(path, 'w', encoding='utf-8') as f:
        f.write('<!doctype html><meta charset="utf-8"><title>Admin Report</title>')
        f.write(f'<style>{STYLE}</style>')
        f.write('<div class="container">')
        f.write('<div class="header"><h1>Admin Report</h1><span class="small">Static snapshot • open this file locally</span></div>')
        f.write('<div>')
        f.write(f'<div class="kpi"><div>Total Sessions</div><div class="badge">{len(sessions)}</div></div>')
        f.write(f'<div class="kpi"><div>Total Uploads</div><div class="badge">{len(uploads)}</div></div>')
        f.write(f'<div class="kpi"><div>Total Messages</div><div class="badge">{len(messages)}</div></div>')
        f.write('</div>')
        # Sessions table
        f.write('<h2>Sessions</h2>')
        f.write('<div class="note">Click a Client ID to view full history.</div>')
        f.write('<table><thead><tr><th>Client ID</th><th>Created</th><th>Last Seen</th><th>Uploads</th><th>User Messages</th></tr></thead><tbody>')
        for s in sessions:
            cid = html.escape(s['client_id'])
            f.write('<tr>')
            f.write(f'<td class="mono"><a href="user_{cid}.html">{cid}</a></td>')
            f.write(f'<td>{_dt(s["created_at"])}</td>')
            f.write(f'<td>{_dt(s["last_seen"])}</td>')
            f.write(f'<td>{up_count.get(s["client_id"], 0)}</td>')
            f.write(f'<td>{msg_count.get(s["client_id"], 0)}</td>')
            f.write('</tr>')
        f.write('</tbody></table>')
        # Recent uploads summary
        f.write('<h2 style="margin-top:18px">Recent Uploads</h2>')
        f.write('<table><thead><tr><th>ID</th><th>Client</th><th>Title</th><th>Lang</th><th>Created</th></tr></thead><tbody>')
        for u in uploads[:100]:
            f.write('<tr>')
            f.write(f'<td class="mono">#{u["id"]}</td>')
            f.write(f'<td class="mono">{html.escape(u["client_id"])}</td>')
            f.write(f'<td>{html.escape(u["title"] or "")}</td>')
            f.write(f'<td><span class="badge">{html.escape(u["language"] or "")}</span></td>')
            f.write(f'<td>{_dt(u["created_at"])}</td>')
            f.write('</tr>')
        f.write('</tbody></table>')
        f.write('</div>')
    return path


def write_user_pages(sessions, uploads, messages):
    # Group by client_id
    up_by_c = {}
    msg_by_c = {}
    for u in uploads:
        up_by_c.setdefault(u['client_id'], []).append(u)
    for m in messages:
        msg_by_c.setdefault(m['client_id'], []).append(m)

    for s in sessions:
        cid = s['client_id']
        safe = html.escape(cid)
        path = os.path.join(OUT_DIR, f'user_{safe}.html')
        user_uploads = up_by_c.get(cid, [])
        user_msgs = msg_by_c.get(cid, [])
        with open(path, 'w', encoding='utf-8') as f:
            f.write('<!doctype html><meta charset="utf-8"><title>User Detail</title>')
            f.write(f'<style>{STYLE}</style>')
            f.write('<div class="container">')
            f.write('<div class="header">')
            f.write(f'<h1>User: <span class="mono">{safe}</span></h1>')
            f.write('<a class="btn" href="index.html">Back</a></div>')
            f.write(f'<div class="small">Created: {_dt(s["created_at"]) } • Last seen: {_dt(s["last_seen"]) }</div>')
            # Uploads
            f.write('<h2 style="margin-top:12px">Uploads</h2>')
            f.write('<table><thead><tr><th>ID</th><th>Title</th><th>Lang</th><th>Created</th></tr></thead><tbody>')
            for u in user_uploads:
                f.write('<tr>')
                f.write(f'<td class="mono">#{u["id"]}</td>')
                f.write(f'<td>{html.escape(u["title"] or "")}</td>')
                f.write(f'<td><span class="badge">{html.escape(u["language"] or "")}</span></td>')
                f.write(f'<td>{_dt(u["created_at"])}</td>')
                f.write('</tr>')
            if not user_uploads:
                f.write('<tr><td colspan="4" class="small">No uploads</td></tr>')
            f.write('</tbody></table>')
            # Messages
            f.write('<h2 style="margin-top:18px">Messages (User → AI)</h2>')
            f.write('<table><thead><tr><th>When</th><th>Upload</th><th>User</th><th>AI Reply</th><th>Lang</th></tr></thead><tbody>')
            for m in user_msgs:
                if m['role'] != 'user':
                    continue
                f.write('<tr>')
                f.write(f'<td>{_dt(m["created_at"])}</td>')
                f.write(f'<td class="mono">{m["upload_id"] or "-"}</td>')
                f.write(f'<td style="max-width:420px">{html.escape(m["message_text"] or "")}</td>')
                f.write(f'<td style="max-width:420px">{html.escape(m["response_text"] or "")}</td>')
                f.write(f'<td><span class="badge">{html.escape(m["language"] or "")}</span></td>')
                f.write('</tr>')
            if not any(m['role']=='user' for m in user_msgs):
                f.write('<tr><td colspan="5" class="small">No messages</td></tr>')
            f.write('</tbody></table>')
            f.write('</div>')


def main():
    ensure_out_dir()
    if not os.path.exists(DB_PATH):
        raise SystemExit(f"Database not found at {DB_PATH}")
    conn = sqlite3.connect(DB_PATH)
    try:
        sessions, uploads, messages, up_count, msg_count = load_data(conn)
        index_path = write_index(sessions, uploads, messages, up_count, msg_count)
        write_user_pages(sessions, uploads, messages)
        print("Report generated:", os.path.abspath(index_path))
    finally:
        conn.close()

if __name__ == '__main__':
    main()
