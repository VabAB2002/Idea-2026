"""
Section Parser Lambda Handler.

Identifies and extracts SEC filing sections (e.g., Risk Factors, MD&A).
Supports 10-K, 10-Q, and 8-K form types.
"""
import re
import logging
from typing import Dict, Any, List, Tuple, Optional
from dataclasses import dataclass

# Import shared config
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from shared.config import get_sections_for_form, SECTION_10K, SECTION_8K
from shared.models import ExtractedSection

logger = logging.getLogger()
logger.setLevel(logging.INFO)


def handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """
    Lambda handler for section parsing.
    
    Input event:
    {
        "accession_number": "0001234567-24-000001",
        "form_type": "10-K",
        "clean_text": "... full document text ..."
    }
    
    Output:
    {
        "accession_number": "...",
        "form_type": "10-K",
        "sections": [
            {
                "section_id": "item_1a",
                "section_name": "Risk Factors",
                "content": "...",
                "word_count": 1234
            },
            ...
        ],
        "section_count": 12,
        "status": "success"
    }
    """
    from datetime import datetime
    
    start_time = datetime.utcnow()
    
    accession_number = event.get("accession_number", "")
    form_type = event.get("form_type", "")
    clean_text = event.get("clean_text", "")
    
    logger.info(f"Parsing sections for: {accession_number}, form: {form_type}")
    
    if not clean_text:
        return {
            "accession_number": accession_number,
            "form_type": form_type,
            "sections": [],
            "section_count": 0,
            "status": "failed",
            "error": "No text content provided"
        }
    
    try:
        # Get section definitions for this form type
        section_defs = get_sections_for_form(form_type)
        
        if not section_defs:
            logger.warning(f"No section definitions for form type: {form_type}")
            return {
                "accession_number": accession_number,
                "form_type": form_type,
                "sections": [],
                "section_count": 0,
                "status": "partial",
                "warning": f"No section definitions for {form_type}"
            }
        
        # Find all section boundaries
        sections = extract_sections(clean_text, section_defs)
        
        processing_time = (datetime.utcnow() - start_time).total_seconds() * 1000
        
        return {
            "accession_number": accession_number,
            "form_type": form_type,
            "sections": [s.to_dict() for s in sections],
            "section_count": len(sections),
            "processing_time_ms": int(processing_time),
            "status": "success"
        }
        
    except Exception as e:
        logger.error(f"Error parsing sections for {accession_number}: {str(e)}")
        return {
            "accession_number": accession_number,
            "form_type": form_type,
            "sections": [],
            "section_count": 0,
            "error": str(e),
            "status": "failed"
        }


def extract_sections(text: str, section_defs: Dict[str, Dict]) -> List[ExtractedSection]:
    """
    Extract sections from document text using pattern matching.
    
    Args:
        text: Full document text
        section_defs: Section definitions with patterns
    
    Returns:
        List of ExtractedSection objects
    """
    # Find all section header positions
    section_positions = []
    text_lower = text.lower()
    
    for section_id, section_info in section_defs.items():
        patterns = section_info.get("patterns", [])
        
        for pattern in patterns:
            try:
                matches = list(re.finditer(pattern, text_lower, re.IGNORECASE))
                for match in matches:
                    section_positions.append({
                        "section_id": section_id,
                        "section_name": section_info.get("name", section_id),
                        "start": match.start(),
                        "match_text": match.group(),
                    })
            except re.error as e:
                logger.warning(f"Invalid regex pattern '{pattern}': {e}")
                continue
    
    # Sort by position
    section_positions.sort(key=lambda x: x["start"])
    
    # Remove duplicates (keep first occurrence of each section)
    seen_sections = set()
    unique_positions = []
    for pos in section_positions:
        if pos["section_id"] not in seen_sections:
            seen_sections.add(pos["section_id"])
            unique_positions.append(pos)
    
    # Re-sort after deduplication
    unique_positions.sort(key=lambda x: x["start"])
    
    # Extract content between section boundaries
    sections = []
    for i, pos in enumerate(unique_positions):
        start = pos["start"]
        
        # End is either next section or end of document
        if i + 1 < len(unique_positions):
            end = unique_positions[i + 1]["start"]
        else:
            end = len(text)
        
        content = text[start:end].strip()
        
        # Skip if content is too short (likely a false match)
        if len(content) < 100:
            continue
        
        # Skip the header line itself
        lines = content.split("\n", 1)
        if len(lines) > 1:
            content = lines[1].strip()
        
        word_count = len(content.split())
        
        sections.append(ExtractedSection(
            section_id=pos["section_id"],
            section_name=pos["section_name"],
            content=content,
            start_position=start,
            end_position=end,
            word_count=word_count,
        ))
    
    logger.info(f"Extracted {len(sections)} sections")
    return sections


def find_section_by_id(sections: List[ExtractedSection], section_id: str) -> Optional[ExtractedSection]:
    """Find a specific section by ID."""
    for section in sections:
        if section.section_id == section_id:
            return section
    return None


# For local testing
if __name__ == "__main__":
    import sys
    
    # Test with sample text
    sample_text = """
    ITEM 1. BUSINESS
    
    We are a technology company that develops software solutions.
    Our products serve enterprise customers worldwide.
    
    ITEM 1A. RISK FACTORS
    
    Investing in our securities involves significant risks.
    You should carefully consider the following risk factors:
    
    - Market competition risk
    - Technology obsolescence risk
    - Regulatory compliance risk
    
    ITEM 7. MANAGEMENT'S DISCUSSION AND ANALYSIS
    
    The following discussion provides analysis of our financial condition
    and results of operations for the periods presented.
    
    Revenue increased by 25% year over year.
    """
    
    sections = extract_sections(sample_text, SECTION_10K)
    for s in sections:
        print(f"\n{s.section_id}: {s.section_name}")
        print(f"  Words: {s.word_count}")
        print(f"  Preview: {s.content[:100]}...")
