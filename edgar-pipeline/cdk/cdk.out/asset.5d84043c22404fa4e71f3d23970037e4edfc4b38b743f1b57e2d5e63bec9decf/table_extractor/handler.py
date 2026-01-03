"""
Table Extractor Lambda Handler.

Extracts tables from SEC HTML filings and converts them to structured format.
Handles nested tables, merged cells, and financial data formatting.
"""
import re
import logging
from typing import Dict, Any, List, Optional, Tuple
from bs4 import BeautifulSoup, Tag

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from shared.models import ExtractedTable

logger = logging.getLogger()
logger.setLevel(logging.INFO)


def handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """
    Lambda handler for table extraction.
    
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
        "tables": [
            {
                "table_id": "table_001",
                "headers": ["Column1", "Column2"],
                "rows": [["val1", "val2"], ...],
                "caption": "Table caption if found"
            },
            ...
        ],
        "table_count": 15,
        "status": "success"
    }
    """
    import boto3
    from datetime import datetime
    
    start_time = datetime.utcnow()
    
    accession_number = event.get("accession_number", "")
    s3_bucket = event.get("s3_bucket", "")
    s3_key = event.get("s3_key", "")
    
    logger.info(f"Extracting tables from: {accession_number}")
    
    try:
        # Download HTML from S3
        s3 = boto3.client("s3")
        response = s3.get_object(Bucket=s3_bucket, Key=s3_key)
        html_content = response["Body"].read()
        
        # Decode
        html_text = decode_html(html_content)
        
        # Extract tables
        tables = extract_tables(html_text)
        
        processing_time = (datetime.utcnow() - start_time).total_seconds() * 1000
        
        return {
            "accession_number": accession_number,
            "tables": [t.to_dict() for t in tables],
            "table_count": len(tables),
            "processing_time_ms": int(processing_time),
            "status": "success"
        }
        
    except Exception as e:
        logger.error(f"Error extracting tables from {accession_number}: {str(e)}")
        return {
            "accession_number": accession_number,
            "tables": [],
            "table_count": 0,
            "error": str(e),
            "status": "failed"
        }


def decode_html(content: bytes) -> str:
    """Decode HTML bytes to string."""
    for encoding in ["utf-8", "latin-1", "cp1252", "iso-8859-1"]:
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    return content.decode("utf-8", errors="replace")


def extract_tables(html: str) -> List[ExtractedTable]:
    """
    Extract all tables from HTML content.
    
    Args:
        html: HTML content as string
    
    Returns:
        List of ExtractedTable objects
    """
    soup = BeautifulSoup(html, "html.parser")
    tables = []
    
    # Find all table elements
    table_elements = soup.find_all("table")
    
    logger.info(f"Found {len(table_elements)} table elements")
    
    for idx, table_elem in enumerate(table_elements):
        try:
            extracted = parse_table(table_elem, idx)
            if extracted and len(extracted.rows) > 0:
                tables.append(extracted)
        except Exception as e:
            logger.warning(f"Error parsing table {idx}: {e}")
            continue
    
    # Filter out very small tables (likely layout tables)
    tables = [t for t in tables if len(t.rows) >= 2 or len(t.headers) >= 2]
    
    logger.info(f"Extracted {len(tables)} valid tables")
    return tables


def parse_table(table_elem: Tag, table_idx: int) -> Optional[ExtractedTable]:
    """
    Parse a single HTML table element.
    
    Args:
        table_elem: BeautifulSoup table element
        table_idx: Index of this table in the document
    
    Returns:
        ExtractedTable or None if table is invalid
    """
    # Look for caption
    caption = None
    caption_elem = table_elem.find("caption")
    if caption_elem:
        caption = clean_cell_text(caption_elem.get_text())
    
    # Check for preceding text that might be a caption
    if not caption:
        prev = table_elem.find_previous_sibling()
        if prev and prev.name in ["p", "div", "h3", "h4", "h5"]:
            prev_text = clean_cell_text(prev.get_text())
            if len(prev_text) < 200:  # Reasonable caption length
                caption = prev_text
    
    # Extract headers
    headers = []
    header_row = table_elem.find("thead")
    if header_row:
        th_elements = header_row.find_all("th")
        headers = [clean_cell_text(th.get_text()) for th in th_elements]
    
    # If no thead, try first row
    if not headers:
        first_row = table_elem.find("tr")
        if first_row:
            # Check if first row has th elements
            th_elements = first_row.find_all("th")
            if th_elements:
                headers = [clean_cell_text(th.get_text()) for th in th_elements]
            else:
                # Use first row as headers if it looks like a header
                td_elements = first_row.find_all("td")
                first_row_text = [clean_cell_text(td.get_text()) for td in td_elements]
                if is_likely_header_row(first_row_text):
                    headers = first_row_text
    
    # Extract rows
    rows = []
    tbody = table_elem.find("tbody") or table_elem
    
    for tr in tbody.find_all("tr"):
        cells = tr.find_all(["td", "th"])
        if not cells:
            continue
        
        row_data = []
        for cell in cells:
            text = clean_cell_text(cell.get_text())
            
            # Handle colspan - repeat the value
            colspan = int(cell.get("colspan", 1))
            for _ in range(colspan):
                row_data.append(text)
        
        # Skip if row matches headers exactly
        if headers and row_data == headers:
            continue
        
        # Skip empty rows
        if all(not cell.strip() for cell in row_data):
            continue
        
        rows.append(row_data)
    
    # If no explicit headers, use first row
    if not headers and rows:
        headers = rows[0]
        rows = rows[1:]
    
    if not headers and not rows:
        return None
    
    return ExtractedTable(
        table_id=f"table_{table_idx:03d}",
        headers=headers,
        rows=rows,
        caption=caption,
    )


def clean_cell_text(text: str) -> str:
    """Clean and normalize cell text."""
    if not text:
        return ""
    
    # Replace various whitespace with single space
    text = re.sub(r"[\s\xa0]+", " ", text)
    
    # Remove extra whitespace
    text = text.strip()
    
    # Handle common financial formatting
    # Keep parentheses for negative numbers
    # Clean up dollar signs and commas
    text = re.sub(r"\$\s+", "$", text)
    
    return text


def is_likely_header_row(row: List[str]) -> bool:
    """
    Determine if a row is likely a header row.
    
    Heuristics:
    - No numeric values
    - Contains common header words
    - Short text in each cell
    """
    if not row:
        return False
    
    header_indicators = {
        "date", "amount", "total", "description", "name", "type",
        "year", "quarter", "month", "period", "balance", "revenue",
        "income", "expense", "asset", "liability", "equity",
    }
    
    has_header_word = False
    for cell in row:
        cell_lower = cell.lower()
        
        # Check for header words
        for indicator in header_indicators:
            if indicator in cell_lower:
                has_header_word = True
                break
        
        # If cell is mostly numeric, probably not a header
        if cell and re.match(r"^[\d,.$()%-]+$", cell.replace(" ", "")):
            return False
    
    return has_header_word or all(len(cell) < 50 for cell in row)


# For local testing
if __name__ == "__main__":
    import sys
    
    sample_html = """
    <html>
    <body>
    <p>Financial Summary</p>
    <table>
        <tr><th>Year</th><th>Revenue</th><th>Net Income</th></tr>
        <tr><td>2024</td><td>$1,234,567</td><td>$123,456</td></tr>
        <tr><td>2023</td><td>$987,654</td><td>$98,765</td></tr>
    </table>
    </body>
    </html>
    """
    
    tables = extract_tables(sample_html)
    for t in tables:
        print(f"\nTable: {t.table_id}")
        print(f"Caption: {t.caption}")
        print(f"Headers: {t.headers}")
        print(f"Rows: {len(t.rows)}")
        for row in t.rows[:3]:
            print(f"  {row}")
