import os
import json
import logging
from datetime import datetime
from typing import Dict, Any, Optional
import cv2
import numpy as np
from sqlalchemy.orm import Session

from models import Upload, SessionLocal
from text_analyzer import get_text_extractor, get_text_analyzer

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class UploadService:
    """Service for handling file uploads and text extraction."""
    
    def __init__(self, db_session: Optional[Session] = None):
        self.db_session = db_session or SessionLocal()
        self.text_extractor = get_text_extractor(use_paddle=True)
        self.text_analyzer = get_text_analyzer()
    
    def process_upload(self, upload_id: int) -> Dict[str, Any]:
        """Process an uploaded image to extract and analyze text."""
        try:
            # Get the upload record
            upload = self.db_session.query(Upload).filter_by(id=upload_id).first()
            if not upload:
                return {"success": False, "error": "Upload not found"}
            
            # Check if the file exists
            if not upload.file_path or not os.path.exists(upload.file_path):
                return {"success": False, "error": "File not found"}
            
            # Read the image
            image = cv2.imread(upload.file_path)
            if image is None:
                return {"success": False, "error": "Failed to read image"}
            
            # Extract text
            extracted_text = self.text_extractor.extract_text(image)
            
            # Update the upload record with extracted text
            upload.extracted_text = extracted_text
            upload.text_extracted_at = datetime.utcnow()
            
            # If we have text, analyze it
            if extracted_text.strip():
                # Detect language
                lang, confidence = self.text_analyzer.detect_language(extracted_text)
                upload.text_language = lang
                
                # Perform analysis
                analysis = {
                    "language": lang,
                    "language_confidence": confidence,
                    "word_count": len(extracted_text.split()),
                    "character_count": len(extracted_text),
                    "sentiment": self.text_analyzer.analyze_sentiment(extracted_text),
                    "key_phrases": self.text_analyzer.extract_key_phrases(extracted_text, top_n=5)
                }
                
                # Always translate to the target language if it's different from the detected language
                target_language = upload.language or 'en'  # Default to English if not specified
                
                # If the detected language is different from target, translate
                if lang != target_language:
                    try:
                        # First translate to English if not already in English
                        if lang != 'en':
                            en_text = self.text_analyzer.translate_text(extracted_text, 'en')
                            analysis['translated_to_english'] = en_text
                        else:
                            en_text = extracted_text
                        
                        # Then translate to target language if different from English
                        if target_language != 'en':
                            translated_text = self.text_analyzer.translate_text(
                                en_text if lang != 'en' else extracted_text,
                                target_language
                            )
                            analysis['translated_text'] = translated_text
                            
                    except Exception as e:
                        logger.error(f"Translation failed: {e}")
                        analysis['translation_error'] = str(e)
                # If the text is already in the target language, just include it as is
                elif lang == target_language:
                    analysis['translated_text'] = extracted_text
                
                # Save analysis results
                upload.text_analysis = json.dumps(analysis, ensure_ascii=False)
                upload.text_analyzed_at = datetime.utcnow()
            
            # Save changes to the database
            self.db_session.commit()
            
            return {
                "success": True,
                "upload_id": upload.id,
                "has_text": bool(extracted_text.strip()),
                "language": upload.text_language
            }
            
        except Exception as e:
            logger.error(f"Error processing upload {upload_id}: {e}")
            if self.db_session:
                self.db_session.rollback()
            return {"success": False, "error": str(e)}
        finally:
            if self.db_session:
                self.db_session.close()
    
    def get_text_analysis(self, upload_id: int) -> Dict[str, Any]:
        """Get the text analysis for an upload."""
        try:
            upload = self.db_session.query(Upload).filter_by(id=upload_id).first()
            if not upload:
                return {"success": False, "error": "Upload not found"}
            
            if not upload.text_analysis:
                return {"success": False, "error": "No text analysis available"}
            
            return {
                "success": True,
                "extracted_text": upload.extracted_text,
                "language": upload.text_language,
                "analysis": json.loads(upload.text_analysis),
                "extracted_at": upload.text_extracted_at.isoformat() if upload.text_extracted_at else None,
                "analyzed_at": upload.text_analyzed_at.isoformat() if upload.text_analyzed_at else None
            }
            
        except Exception as e:
            logger.error(f"Error getting text analysis for upload {upload_id}: {e}")
            return {"success": False, "error": str(e)}
        finally:
            if self.db_session:
                self.db_session.close()


def get_upload_service(db_session=None) -> UploadService:
    """Factory function to get an UploadService instance."""
    return UploadService(db_session=db_session)
