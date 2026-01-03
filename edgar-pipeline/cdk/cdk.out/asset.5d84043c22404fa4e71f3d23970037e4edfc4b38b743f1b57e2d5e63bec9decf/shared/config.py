"""
Shared configuration for extraction Lambdas.
"""
import os
from dataclasses import dataclass
from typing import List


@dataclass
class Config:
    """Configuration loaded from environment variables."""
    
    # AWS Region
    region: str = os.environ.get("AWS_REGION", "us-east-1")
    
    # S3 Buckets
    raw_bucket: str = os.environ.get("RAW_BUCKET_NAME", "")
    structured_bucket: str = os.environ.get("STRUCTURED_BUCKET_NAME", "")
    
    # DynamoDB Tables
    content_table: str = os.environ.get("CONTENT_TABLE_NAME", "edgar-extracted-content")
    dedup_table: str = os.environ.get("DEDUP_TABLE_NAME", "edgar-filings-seen")
    
    # Processing
    max_file_size_mb: int = int(os.environ.get("MAX_FILE_SIZE_MB", "50"))


# 10-K Section definitions
SECTION_10K = {
    "item_1": {
        "patterns": [r"item\s*1[.\s]*business", r"item\s*1\b(?!\d)"],
        "name": "Business",
        "description": "Description of the company's business operations"
    },
    "item_1a": {
        "patterns": [r"item\s*1a[.\s]*risk\s*factors?", r"item\s*1a\b"],
        "name": "Risk Factors",
        "description": "Material risks facing the company"
    },
    "item_1b": {
        "patterns": [r"item\s*1b[.\s]*unresolved\s*staff", r"item\s*1b\b"],
        "name": "Unresolved Staff Comments",
        "description": "SEC staff comments not yet resolved"
    },
    "item_2": {
        "patterns": [r"item\s*2[.\s]*properties", r"item\s*2\b(?!\d)"],
        "name": "Properties",
        "description": "Physical properties owned or leased"
    },
    "item_3": {
        "patterns": [r"item\s*3[.\s]*legal\s*proceedings", r"item\s*3\b(?!\d)"],
        "name": "Legal Proceedings",
        "description": "Material pending legal proceedings"
    },
    "item_4": {
        "patterns": [r"item\s*4[.\s]*mine\s*safety", r"item\s*4\b(?!\d)"],
        "name": "Mine Safety Disclosures",
        "description": "Mine safety violations (if applicable)"
    },
    "item_5": {
        "patterns": [r"item\s*5[.\s]*market\s*for", r"item\s*5\b(?!\d)"],
        "name": "Market for Common Equity",
        "description": "Stock market and shareholder information"
    },
    "item_6": {
        "patterns": [r"item\s*6[.\s]*reserved", r"item\s*6\b(?!\d)"],
        "name": "Reserved",
        "description": "Reserved section"
    },
    "item_7": {
        "patterns": [r"item\s*7[.\s]*management.{0,30}discussion", r"item\s*7\b(?!\d)"],
        "name": "MD&A",
        "description": "Management Discussion and Analysis"
    },
    "item_7a": {
        "patterns": [r"item\s*7a[.\s]*quantitative", r"item\s*7a\b"],
        "name": "Market Risk Disclosures",
        "description": "Quantitative and qualitative market risk"
    },
    "item_8": {
        "patterns": [r"item\s*8[.\s]*financial\s*statements", r"item\s*8\b(?!\d)"],
        "name": "Financial Statements",
        "description": "Audited financial statements and notes"
    },
    "item_9": {
        "patterns": [r"item\s*9[.\s]*changes.*accountants", r"item\s*9\b(?!\d)"],
        "name": "Changes in Accountants",
        "description": "Disagreements with accountants"
    },
    "item_9a": {
        "patterns": [r"item\s*9a[.\s]*controls", r"item\s*9a\b"],
        "name": "Controls and Procedures",
        "description": "Disclosure controls and internal controls"
    },
}

# 8-K Item definitions
SECTION_8K = {
    "item_1_01": {
        "patterns": [r"item\s*1\.01", r"entry\s*into.*material.*agreement"],
        "name": "Entry into Material Agreement",
        "description": "New material definitive agreement"
    },
    "item_1_02": {
        "patterns": [r"item\s*1\.02", r"termination.*material.*agreement"],
        "name": "Termination of Material Agreement",
        "description": "Termination of a material agreement"
    },
    "item_2_01": {
        "patterns": [r"item\s*2\.01", r"acquisition.*disposition.*assets"],
        "name": "Acquisition or Disposition",
        "description": "Significant acquisition or disposition of assets"
    },
    "item_2_02": {
        "patterns": [r"item\s*2\.02", r"results\s*of\s*operations"],
        "name": "Results of Operations",
        "description": "Non-reliance on financial statements"
    },
    "item_2_03": {
        "patterns": [r"item\s*2\.03", r"direct.*financial.*obligation"],
        "name": "Financial Obligation",
        "description": "Creation of direct financial obligation"
    },
    "item_3_01": {
        "patterns": [r"item\s*3\.01", r"notice.*delisting"],
        "name": "Delisting Notice",
        "description": "Notice of delisting or failure to meet listing rules"
    },
    "item_5_02": {
        "patterns": [r"item\s*5\.02", r"departure.*directors.*officers"],
        "name": "Director/Officer Changes",
        "description": "Departure of directors or principal officers"
    },
    "item_5_03": {
        "patterns": [r"item\s*5\.03", r"amendments.*articles"],
        "name": "Amendments to Articles",
        "description": "Amendments to articles of incorporation"
    },
    "item_7_01": {
        "patterns": [r"item\s*7\.01", r"regulation\s*fd\s*disclosure"],
        "name": "Regulation FD Disclosure",
        "description": "Information under Regulation FD"
    },
    "item_8_01": {
        "patterns": [r"item\s*8\.01", r"other\s*events"],
        "name": "Other Events",
        "description": "Other events the company deems important"
    },
    "item_9_01": {
        "patterns": [r"item\s*9\.01", r"financial\s*statements.*exhibits"],
        "name": "Financial Statements and Exhibits",
        "description": "Financial statements and exhibits"
    },
}


def get_sections_for_form(form_type: str) -> dict:
    """Get section definitions for a form type."""
    form_upper = form_type.upper().replace("/A", "")
    
    if "10-K" in form_upper:
        return SECTION_10K
    elif "8-K" in form_upper:
        return SECTION_8K
    elif "10-Q" in form_upper:
        # 10-Q uses similar sections to 10-K but fewer
        return {k: v for k, v in SECTION_10K.items() 
                if k in ["item_1", "item_2", "item_3", "item_4"]}
    else:
        return {}
