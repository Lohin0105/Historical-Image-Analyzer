from supabase import create_client, Client
import os
from datetime import datetime

def get_supabase():
    url = os.getenv('SUPABASE_URL')
    key = os.getenv('SUPABASE_KEY')
    return create_client(url, key)

def upload_file(bucket: str, file_path: str, file_data):
    supabase = get_supabase()
    
    # Generate unique filename
    file_ext = os.path.splitext(file_path)[1]
    unique_filename = f"{datetime.utcnow().strftime('%Y%m%d%H%M%S')}{file_ext}"
    
    # Upload file
    res = supabase.storage.from_(bucket).upload(unique_filename, file_data)
    
    if res.get('error'):
        raise Exception(f"Upload failed: {res['error']}")
    
    # Get public URL
    return supabase.storage.from_(bucket).get_public_url(unique_filename)
