import os
from supabase import create_client, Client
from datetime import datetime
import uuid

def get_supabase():
    """Initialize and return Supabase client."""
    url = os.getenv('SUPABASE_URL')
    key = os.getenv('SUPABASE_KEY')
    if not url or not key:
        raise ValueError("SUPABASE_URL and SUPABASE_KEY must be set in environment variables")
    return create_client(url, key)

def upload_file(bucket_name: str, file_data, file_extension: str = None):
    """
    Upload a file to Supabase Storage.
    
    Args:
        bucket_name: Name of the bucket in Supabase Storage
        file_data: File data (bytes)
        file_extension: File extension including dot (e.g., '.jpg')
        
    Returns:
        dict: Contains 'file_path' and 'public_url' on success
    """
    try:
        supabase = get_supabase()
        
        # Generate a unique filename
        unique_id = str(uuid.uuid4())
        timestamp = datetime.utcnow().strftime('%Y%m%d%H%M%S')
        file_path = f"{timestamp}_{unique_id}{file_extension or ''}"
        
        # Upload the file
        res = supabase.storage.from_(bucket_name).upload(file_path, file_data)
        
        if res.get('error'):
            raise Exception(f"Upload failed: {res['error']}")
        
        # Get the public URL
        public_url = supabase.storage.from_(bucket_name).get_public_url(file_path)
        
        return {
            'file_path': file_path,
            'public_url': public_url
        }
        
    except Exception as e:
        print(f"Error uploading to Supabase: {str(e)}")
        raise

def delete_file(bucket_name: str, file_path: str):
    """Delete a file from Supabase Storage."""
    try:
        supabase = get_supabase()
        res = supabase.storage.from_(bucket_name).remove([file_path])
        if res.get('error'):
            print(f"Error deleting file {file_path}: {res['error']}")
            return False
        return True
    except Exception as e:
        print(f"Exception deleting file {file_path}: {str(e)}")
        return False
