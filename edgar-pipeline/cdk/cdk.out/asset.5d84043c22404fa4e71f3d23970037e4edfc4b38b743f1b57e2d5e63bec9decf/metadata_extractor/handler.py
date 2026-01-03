"""
Metadata Extractor Lambda Handler.

Extracts company metadata, exhibit lists, and filing information from SEC filings.
"""
import re
import json
import logging
from typing import Dict, Any, List, Optional
from xml.etree import ElementTree as ET

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from shared.models import FilingMetadata

logger = logging.getLogger()
logger.setLevel(logging.INFO)


def handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """
    Lambda handler for metadata extraction.
    
    Input event:
    {
        "accession_number": "0001234567-24-000001",
        "s3_bucket": "edgar-raw-filings-...",
        "s3_prefix": "filings/CIK/FORM/ACCESSION/",
        "form_type": "10-K",
        "cik": "0001234567"
    }
    
    Output:
    {
        "accession_number": "...",
        "metadata": {
            "company_name": "...",
            "cik": "...",
            "form_type": "10-K",
            "filing_date": "2024-01-15",
            "fiscal_year_end": "12/31",
            "exhibits": [...]
        },
        "status": "success"
    }
    """
    import boto3
    from datetime import datetime
    
    start_time = datetime.utcnow()
    
    accession_number = event.get("accession_number", "")
    s3_bucket = event.get("s3_bucket", "")
    s3_prefix = event.get("s3_prefix", "")
    form_type = event.get("form_type", "")
    cik = event.get("cik", "")
    
    logger.info(f"Extracting metadata for: {accession_number}")
    
    try:
        s3 = boto3.client("s3")
        
        # Try to get metadata.json first (from our downloader)
        metadata_key = f"{s3_prefix}metadata.json"
        try:
            response = s3.get_object(Bucket=s3_bucket, Key=metadata_key)
            existing_metadata = json.loads(response["Body"].read().decode("utf-8"))
        except s3.exceptions.NoSuchKey:
            existing_metadata = {}
        
        # Try to get FilingSummary.xml for more details
        filing_summary = None
        summary_key = f"{s3_prefix}FilingSummary.xml"
        try:
            response = s3.get_object(Bucket=s3_bucket, Key=summary_key)
            filing_summary = response["Body"].read().decode("utf-8")
        except:
            pass
        
        # Extract exhibits from FilingSummary.xml if available
        exhibits = []
        primary_document = existing_metadata.get("primary_document", "")
        
        if filing_summary:
            try:
                exhibits, primary_document = parse_filing_summary(filing_summary)
            except Exception as e:
                logger.warning(f"Error parsing FilingSummary.xml: {e}")
        
        # Build metadata object
        metadata = FilingMetadata(
            accession_number=accession_number,
            cik=cik or existing_metadata.get("cik", ""),
            company_name=existing_metadata.get("company_name", ""),
            form_type=form_type or existing_metadata.get("form_type", ""),
            filing_date=existing_metadata.get("filing_date", ""),
            fiscal_year_end=extract_fiscal_year_end(filing_summary) if filing_summary else None,
            document_count=len(existing_metadata.get("documents", [])),
            total_size_bytes=existing_metadata.get("total_size_bytes", 0),
            primary_document=primary_document,
            exhibits=exhibits,
        )
        
        processing_time = (datetime.utcnow() - start_time).total_seconds() * 1000
        
        return {
            "accession_number": accession_number,
            "metadata": metadata.to_dict(),
            "processing_time_ms": int(processing_time),
            "status": "success"
        }
        
    except Exception as e:
        logger.error(f"Error extracting metadata for {accession_number}: {str(e)}")
        return {
            "accession_number": accession_number,
            "metadata": None,
            "error": str(e),
            "status": "failed"
        }


def parse_filing_summary(xml_content: str) -> tuple:
    """
    Parse FilingSummary.xml to extract exhibit information.
    
    Returns:
        Tuple of (exhibits_list, primary_document)
    """
    exhibits = []
    primary_document = ""
    
    try:
        root = ET.fromstring(xml_content)
        
        # Find primary document
        for report in root.findall(".//Report"):
            role = report.get("role", "")
            if "primary" in role.lower() or report.find("HtmlFileName") is not None:
                html_file = report.find("HtmlFileName")
                if html_file is not None and html_file.text:
                    if not primary_document:
                        primary_document = html_file.text
        
        # Find exhibits
        for input_file in root.findall(".//InputFile"):
            file_type = input_file.get("type", "")
            sequence = input_file.get("sequence", "")
            file_name = input_file.get("file", "") or input_file.text or ""
            
            # Check for exhibit types
            if "EX-" in file_type.upper() or "EXHIBIT" in file_type.upper():
                exhibits.append({
                    "sequence": sequence,
                    "type": file_type,
                    "filename": file_name,
                    "description": get_exhibit_description(file_type),
                })
        
        # Alternative: look for MyReports section
        if not exhibits:
            for report in root.findall(".//Report"):
                menu_cat = report.find("MenuCategory")
                if menu_cat is not None and "Exhibit" in (menu_cat.text or ""):
                    short_name = report.find("ShortName")
                    html_file = report.find("HtmlFileName")
                    exhibits.append({
                        "sequence": report.get("sequence", ""),
                        "type": short_name.text if short_name is not None else "",
                        "filename": html_file.text if html_file is not None else "",
                        "description": short_name.text if short_name is not None else "",
                    })
    
    except ET.ParseError as e:
        logger.warning(f"XML parsing error: {e}")
    
    return exhibits, primary_document


def extract_fiscal_year_end(xml_content: str) -> Optional[str]:
    """Extract fiscal year end from filing."""
    if not xml_content:
        return None
    
    # Look for common patterns
    patterns = [
        r"fiscal\s*year\s*end[:\s]*(\d{1,2}/\d{1,2})",
        r"FYE[:\s]*(\d{1,2}/\d{1,2})",
        r"fiscal\s*period[:\s]*(\d{1,2}/\d{1,2})",
    ]
    
    for pattern in patterns:
        match = re.search(pattern, xml_content, re.IGNORECASE)
        if match:
            return match.group(1)
    
    return None


def get_exhibit_description(exhibit_type: str) -> str:
    """Get description for common exhibit types."""
    exhibit_descriptions = {
        "EX-10": "Material Contract",
        "EX-10.1": "Material Contract",
        "EX-21": "Subsidiaries List",
        "EX-21.1": "Subsidiaries List",
        "EX-23": "Consent of Experts",
        "EX-23.1": "Consent of Independent Auditors",
        "EX-31": "Rule 13a-14(a) Certification",
        "EX-31.1": "CEO Certification (SOX 302)",
        "EX-31.2": "CFO Certification (SOX 302)",
        "EX-32": "Section 1350 Certification",
        "EX-32.1": "CEO/CFO Certification (SOX 906)",
        "EX-99": "Additional Exhibits",
        "EX-99.1": "Press Release",
        "EX-101": "XBRL Instance",
    }
    
    for key, description in exhibit_descriptions.items():
        if exhibit_type.upper().startswith(key):
            return description
    
    return exhibit_type


# For local testing
if __name__ == "__main__":
    sample_xml = """
    <?xml version="1.0"?>
    <FilingSummary>
        <MyReports>
            <Report sequence="1">
                <ShortName>10-K</ShortName>
                <HtmlFileName>aapl-20240928.htm</HtmlFileName>
            </Report>
            <Report sequence="2">
                <MenuCategory>Exhibit</MenuCategory>
                <ShortName>EX-21.1</ShortName>
                <HtmlFileName>ex21-1.htm</HtmlFileName>
            </Report>
        </MyReports>
    </FilingSummary>
    """
    
    exhibits, primary = parse_filing_summary(sample_xml)
    print(f"Primary document: {primary}")
    print(f"Exhibits: {exhibits}")
