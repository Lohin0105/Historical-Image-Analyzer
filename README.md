# Historical Image Analyzer

A web application that analyzes uploaded images of historical artifacts, paintings, or monuments and displays their full history, with multilingual support and a chat assistant.

## Features

- Upload an artifact image and get a detailed, museum-style analysis
- Multilingual content generation (Indian languages supported)
- Chat assistant to ask follow-up questions about the artifact
- Recent Activity panel for quick access to past uploads and chats
- Clear History per-user and automatic retention cleanup (optional)

## Setup

1. Clone this repository
2. Create a `.env` file (copy `.env.example`):
   - GEMINI_API_KEY=your_gemini_api_key_here
   - GEMINI_MODEL=gemini-1.5-flash (optional; default shown)
   - MAX_UPLOAD_MB=5 (optional)
   - RETENTION_DAYS=0 (optional; set > 0 to enable auto cleanup)
3. Install dependencies: `pip install -r requirements.txt`
4. Run the server: `python app.py`

Note: Never commit your real API keys. The `.gitignore` excludes local `.env` files.

## Clear History and Retention Policy

- The UI has a Clear History button in the Recent Activity header. It removes your uploads, chat messages, and the associated files for your current browser session.
- Backend endpoint: `DELETE /history`
  - Deletes database rows for the current `client_id` and removes files in `uploads/` associated with those rows.
- Retention cleanup endpoint: `POST /history/cleanup`
  - JSON body: `{ "days": 30 }` (optional). If omitted, uses `RETENTION_DAYS` from environment.
  - Deletes uploads older than the cutoff and their related messages and files.
- Automatic cleanup at startup: If `RETENTION_DAYS > 0`, the app triggers a best-effort cleanup once when the server starts.

### Quick API checks

Use curl while the server is running:

```bash
# Clear current browser session history (you must include the client_id cookie for server-to-server calls)
curl -X DELETE http://127.0.0.1:5000/history

# Manual retention cleanup for 30 days
curl -X POST http://127.0.0.1:5000/history/cleanup -H "Content-Type: application/json" -d '{"days":30}'
```

## Data Storage

- SQLite DB at `app.db` in the project root
- Uploaded files saved under `uploads/`

## Troubleshooting

- Ensure `GEMINI_API_KEY` is set. Without it, the AI features will not work.
- If packages are missing, run `pip install -r requirements.txt`.