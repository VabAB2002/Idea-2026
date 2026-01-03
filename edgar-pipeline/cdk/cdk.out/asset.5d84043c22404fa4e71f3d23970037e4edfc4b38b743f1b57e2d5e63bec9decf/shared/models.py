"""
Data models for extraction pipeline.
"""
from dataclasses import dataclass, field, asdict
from typing import List, Dict, Any, Optional
from datetime import datetime
import json


@dataclass
class ExtractedSection:
    """Represents an extracted section from a filing."""
    section_id: str  # e.g., "item_1a"
    section_name: str  # e.g., "Risk Factors"
    content: str  # Full text content
    start_position: int  # Character position in original document
    end_position: int
    word_count: int
    
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
    
    def to_dynamodb_item(self, accession_number: str) -> Dict[str, Any]:
        """Convert to DynamoDB item format."""
        return {
            "accession_number": accession_number,
            "content_key": f"section#{self.section_id}",
            "content_type": "section",
            "section_id": self.section_id,
            "section_name": self.section_name,
            "content": self.content[:400000] if len(self.content) > 400000 else self.content,  # DynamoDB 400KB limit
            "content_truncated": len(self.content) > 400000,
            "word_count": self.word_count,
            "extracted_at": datetime.utcnow().isoformat(),
        }


@dataclass
class ExtractedTable:
    """Represents an extracted table from a filing."""
    table_id: str  # e.g., "table_001"
    headers: List[str]
    rows: List[List[str]]
    caption: Optional[str] = None
    section_context: Optional[str] = None  # Which section this table is in
    
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
    
    def to_dynamodb_item(self, accession_number: str) -> Dict[str, Any]:
        """Convert to DynamoDB item format."""
        table_json = json.dumps({
            "headers": self.headers,
            "rows": self.rows,
            "caption": self.caption,
        })
        return {
            "accession_number": accession_number,
            "content_key": f"table#{self.table_id}",
            "content_type": "table",
            "table_id": self.table_id,
            "headers": self.headers,
            "row_count": len(self.rows),
            "column_count": len(self.headers),
            "caption": self.caption or "",
            "section_context": self.section_context or "",
            "table_data": table_json if len(table_json) < 400000 else "{}",
            "extracted_at": datetime.utcnow().isoformat(),
        }


@dataclass
class FilingMetadata:
    """Extracted metadata about a filing."""
    accession_number: str
    cik: str
    company_name: str
    form_type: str
    filing_date: str
    fiscal_year_end: Optional[str] = None
    document_count: int = 0
    total_size_bytes: int = 0
    primary_document: Optional[str] = None
    exhibits: List[Dict[str, str]] = field(default_factory=list)
    
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
    
    def to_dynamodb_item(self) -> Dict[str, Any]:
        """Convert to DynamoDB item format."""
        return {
            "accession_number": self.accession_number,
            "content_key": "metadata#filing",
            "content_type": "metadata",
            "cik": self.cik,
            "company_name": self.company_name,
            "form_type": self.form_type,
            "filing_date": self.filing_date,
            "fiscal_year_end": self.fiscal_year_end or "",
            "document_count": self.document_count,
            "total_size_bytes": self.total_size_bytes,
            "primary_document": self.primary_document or "",
            "exhibit_count": len(self.exhibits),
            "exhibits": json.dumps(self.exhibits),
            "extracted_at": datetime.utcnow().isoformat(),
        }


@dataclass
class ExtractionResult:
    """Complete extraction result for a filing."""
    accession_number: str
    form_type: str
    status: str  # "success", "partial", "failed"
    metadata: Optional[FilingMetadata] = None
    sections: List[ExtractedSection] = field(default_factory=list)
    tables: List[ExtractedTable] = field(default_factory=list)
    full_text: Optional[str] = None
    full_text_word_count: int = 0
    errors: List[str] = field(default_factory=list)
    processing_time_ms: int = 0
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "accession_number": self.accession_number,
            "form_type": self.form_type,
            "status": self.status,
            "metadata": self.metadata.to_dict() if self.metadata else None,
            "section_count": len(self.sections),
            "table_count": len(self.tables),
            "full_text_word_count": self.full_text_word_count,
            "errors": self.errors,
            "processing_time_ms": self.processing_time_ms,
        }
