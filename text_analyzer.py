import cv2
import numpy as np
import pytesseract
from paddleocr import PaddleOCR
from langdetect import detect, LangDetectException
from googletrans import Translator
from typing import Tuple, Dict, Any, Optional
import logging
import re

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class TextExtractor:
    """Handles text extraction from images using OCR."""
    
    def __init__(self, use_paddle: bool = True):
        """Initialize the text extractor.
        
        Args:
            use_paddle: Whether to use PaddleOCR (more accurate but slower) or Tesseract
        """
        self.use_paddle = use_paddle
        if use_paddle:
            try:
                self.paddle_ocr = PaddleOCR(use_angle_cls=True, lang='en')
                logger.info("PaddleOCR initialized successfully")
            except Exception as e:
                logger.error(f"Failed to initialize PaddleOCR: {e}")
                logger.info("Falling back to Tesseract")
                self.use_paddle = False
        
        # Configure Tesseract path if needed (update this path based on your system)
        # pytesseract.pytesseract.tesseract_cmd = r'C:\Program Files\Tesseract-OCR\\tesseract.exe'
    
    def preprocess_image(self, image_data: np.ndarray) -> np.ndarray:
        """Preprocess image to improve OCR accuracy."""
        try:
            # Convert to grayscale
            if len(image_data.shape) == 3:
                gray = cv2.cvtColor(image_data, cv2.COLOR_BGR2GRAY)
            else:
                gray = image_data
            
            # Apply thresholding to get binary image
            _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
            
            # Apply denoising
            denoised = cv2.fastNlMeansDenoising(binary, None, 10, 7, 21)
            
            # Apply dilation to make text more visible
            kernel = np.ones((1, 1), np.uint8)
            dilated = cv2.dilate(denoised, kernel, iterations=1)
            
            return dilated
        except Exception as e:
            logger.error(f"Error during image preprocessing: {e}")
            return image_data
    
    def extract_text(self, image_data: np.ndarray) -> str:
        """Extract text from image data."""
        try:
            # Preprocess the image
            processed_img = self.preprocess_image(image_data)
            
            if self.use_paddle:
                # Use PaddleOCR for text extraction
                result = self.paddle_ocr.ocr(processed_img, cls=True)
                text_blocks = []
                if result is not None:
                    for line in result[0]:
                        if line and len(line) >= 2:
                            text_blocks.append(line[1][0])
                return '\n'.join(text_blocks)
            else:
                # Fall back to Tesseract
                return pytesseract.image_to_string(processed_img)
        except Exception as e:
            logger.error(f"Error during text extraction: {e}")
            return ""


class TextAnalyzer:
    """Handles text analysis including language detection and translation."""
    
    def __init__(self):
        self.translator = Translator()
    
    def detect_language(self, text: str) -> Tuple[str, float]:
        """Detect the language of the given text.
        
        Returns:
            Tuple of (language_code, confidence)
        """
        try:
            # Simple language detection using langdetect
            lang = detect(text)
            # For simplicity, we'll use a fixed confidence value
            return lang, 0.9
        except LangDetectException as e:
            logger.warning(f"Language detection failed: {e}")
            return "en", 0.0
    
    def translate_text(self, text: str, target_lang: str = 'en') -> str:
        """Translate text to the target language."""
        try:
            if not text.strip():
                return ""
                
            translation = self.translator.translate(text, dest=target_lang)
            return translation.text
        except Exception as e:
            logger.error(f"Translation failed: {e}")
            return text
    
    def analyze_sentiment(self, text: str) -> Dict[str, Any]:
        """Basic sentiment analysis.
        
        Returns:
            Dict containing sentiment analysis results
        """
        # This is a simple implementation. Consider using a more advanced NLP library
        # like NLTK, TextBlob, or a pre-trained model for production use.
        
        positive_words = {"good", "great", "excellent", "wonderful", "amazing", "love", "like"}
        negative_words = {"bad", "terrible", "awful", "hate", "dislike", "poor"}
        
        words = re.findall(r'\b\w+\b', text.lower())
        word_count = len(words)
        
        if word_count == 0:
            return {
                "sentiment": "neutral",
                "score": 0.0,
                "word_count": 0
            }
        
        positive_count = sum(1 for word in words if word in positive_words)
        negative_count = sum(1 for word in words if word in negative_words)
        
        score = (positive_count - negative_count) / word_count
        
        if score > 0.1:
            sentiment = "positive"
        elif score < -0.1:
            sentiment = "negative"
        else:
            sentiment = "neutral"
        
        return {
            "sentiment": sentiment,
            "score": round(score, 2),
            "word_count": word_count,
            "positive_words": positive_count,
            "negative_words": negative_count
        }
    
    def extract_key_phrases(self, text: str, top_n: int = 5) -> list:
        """Extract key phrases from the text."""
        # Simple implementation - split into sentences and return the first few
        sentences = re.split(r'[.!?]', text)
        # Filter out empty strings and strip whitespace
        sentences = [s.strip() for s in sentences if s.strip()]
        return sentences[:top_n]


def get_text_analyzer() -> TextAnalyzer:
    """Factory function to get a TextAnalyzer instance."""
    return TextAnalyzer()


def get_text_extractor(use_paddle: bool = True) -> TextExtractor:
    """Factory function to get a TextExtractor instance."""
    return TextExtractor(use_paddle=use_paddle)
