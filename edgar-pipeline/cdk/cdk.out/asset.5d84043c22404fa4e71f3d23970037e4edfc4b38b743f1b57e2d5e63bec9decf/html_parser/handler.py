"""
HTML Parser Lambda Handler.

Converts raw SEC HTML filings into clean, structured text.
Removes boilerplate, scripts, styles, and navigation elements.
"""
import re
import logging
from typing import Dict, Any, Optional, Tuple
from bs4 import BeautifulSoup, NavigableString, Comment

logger = logging.getLogger()
logger.setLevel(logging.INFO)


# Elements to completely remove
REMOVE_TAGS = {
    "script", "style", "meta", "link", "noscript", "iframe",
    "object", "embed", "applet", "nav", "header", "footer",
}

# Attributes that indicate boilerplate content
BOILERPLATE_CLASSES = {
    "nav", "navbar", "navigation", "menu", "sidebar", "footer",
    "header", "breadcrumb", "pagination", "advertisement", "ad",
}


def handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """
    Lambda handler for HTML parsing.
    
    Input event:
    {
        "accession_number": "0001234567-24-000001",
        "s3_bucket": "edgar-raw-filings-...",
        "s3_key": "filings/.../primary.htm",
        "form_type": "10-K"
    }
    
    Output:
    {
        "accession_number": "...",
        "clean_text": "...",
        "word_count": 12345,
        "char_count": 67890,
        "status": "success"
    }
    """
    import boto3
    from datetime import datetime
    
    start_time = datetime.utcnow()
    
    accession_number = event.get("accession_number", "")
    s3_bucket = event.get("s3_bucket", "")
    s3_key = event.get("s3_key", "")
    
    logger.info(f"Processing: {accession_number}, key: {s3_key}")
    
    try:
        # Download HTML from S3
        s3 = boto3.client("s3")
        response = s3.get_object(Bucket=s3_bucket, Key=s3_key)
        html_content = response["Body"].read()
        
        # Try to decode with multiple encodings
        html_text = decode_html(html_content)
        
        # Parse and clean HTML
        clean_text, stats = parse_html_to_text(html_text)
        
        processing_time = (datetime.utcnow() - start_time).total_seconds() * 1000
        
        return {
            "accession_number": accession_number,
            "clean_text": clean_text,
            "word_count": stats["word_count"],
            "char_count": stats["char_count"],
            "paragraph_count": stats["paragraph_count"],
            "processing_time_ms": int(processing_time),
            "status": "success",
        }
        
    except Exception as e:
        logger.error(f"Error processing {accession_number}: {str(e)}")
        return {
            "accession_number": accession_number,
            "clean_text": "",
            "word_count": 0,
            "char_count": 0,
            "error": str(e),
            "status": "failed",
        }


def decode_html(content: bytes) -> str:
    """Decode HTML bytes to string, trying multiple encodings."""
    # Check for encoding declaration in content
    for encoding in ["utf-8", "latin-1", "cp1252", "iso-8859-1"]:
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    return content.decode("utf-8", errors="replace")


def parse_html_to_text(html: str) -> Tuple[str, Dict[str, int]]:
    """
    Parse HTML and extract clean text.
    
    Returns:
        Tuple of (clean_text, stats_dict)
    """
    # Parse with BeautifulSoup (using built-in html.parser)
    soup = BeautifulSoup(html, "html.parser")
    
    # Remove unwanted elements
    for tag in soup.find_all(REMOVE_TAGS):
        tag.decompose()
    
    # Remove comments
    for comment in soup.find_all(string=lambda text: isinstance(text, Comment)):
        comment.extract()
    
    # Remove elements with boilerplate classes
    for element in soup.find_all(class_=lambda c: c and any(
        bp in str(c).lower() for bp in BOILERPLATE_CLASSES
    )):
        element.decompose()
    
    # Remove hidden elements
    for element in soup.find_all(style=lambda s: s and "display:none" in s.replace(" ", "").lower()):
        element.decompose()
    
    # Extract text with structure preservation
    text_parts = []
    
    for element in soup.find_all(["p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "td", "th"]):
        text = element.get_text(separator=" ", strip=True)
        if text and len(text) > 2:  # Skip very short fragments
            text_parts.append(text)
    
    # If we got very little text, fall back to full text extraction
    if len(text_parts) < 10:
        full_text = soup.get_text(separator="\n", strip=True)
        text_parts = [p.strip() for p in full_text.split("\n") if p.strip()]
    
    # Join and clean up
    clean_text = "\n\n".join(text_parts)
    clean_text = clean_whitespace(clean_text)
    
    # Calculate stats
    words = clean_text.split()
    stats = {
        "word_count": len(words),
        "char_count": len(clean_text),
        "paragraph_count": len(text_parts),
    }
    
    return clean_text, stats


def clean_whitespace(text: str) -> str:
    """Clean up excessive whitespace."""
    # Replace multiple spaces with single space
    text = re.sub(r"[ \t]+", " ", text)
    # Replace multiple newlines with double newline
    text = re.sub(r"\n{3,}", "\n\n", text)
    # Remove leading/trailing whitespace from lines
    lines = [line.strip() for line in text.split("\n")]
    return "\n".join(lines).strip()


# For local testing
if __name__ == "__main__":
    import sys
    
    if len(sys.argv) > 1:
        with open(sys.argv[1], "rb") as f:
            html = f.read()
        text, stats = parse_html_to_text(decode_html(html))
        print(f"Stats: {stats}")
        print(f"Text preview (first 1000 chars):\n{text[:1000]}")
