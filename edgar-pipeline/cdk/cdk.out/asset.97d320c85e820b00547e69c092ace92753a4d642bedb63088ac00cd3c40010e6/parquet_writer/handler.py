"""
Parquet Writer Lambda Handler.

Aggregates extraction results and writes to S3 as Parquet files.
Partitions by form_type and filing_date for efficient querying.
"""
import io
import json
import logging
from typing import Dict, Any, List
from datetime import datetime

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from shared.storage import S3Storage, DynamoDBStorage
from shared.config import Config

logger = logging.getLogger()
logger.setLevel(logging.INFO)


def handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """
    Lambda handler for Parquet writing.
    
    Input event:
    {
        "accession_number": "0001234567-24-000001",
        "form_type": "10-K",
        "filing_date": "2024-01-15",
        "cik": "0001234567",
        "metadata": {...},
        "sections": [...],
        "tables": [...],
        "full_text": "..."
    }
    
    Output:
    {
        "accession_number": "...",
        "parquet_paths": {
            "sections": "s3://bucket/path/sections.parquet",
            "tables": "s3://bucket/path/tables.parquet",
            "metadata": "s3://bucket/path/metadata.parquet"
        },
        "status": "success"
    }
    """
    start_time = datetime.utcnow()
    
    accession_number = event.get("accession_number", "")
    form_type = event.get("form_type", "")
    filing_date = event.get("filing_date", "")
    cik = event.get("cik", "")
    metadata = event.get("metadata", {})
    sections = event.get("sections", [])
    tables = event.get("tables", [])
    full_text = event.get("full_text", "")
    
    logger.info(f"Writing Parquet for: {accession_number}")
    
    try:
        config = Config()
        s3 = S3Storage(region=config.region)
        dynamo = DynamoDBStorage(config.content_table, config.region)
        
        # Parse filing date for partitioning
        try:
            dt = datetime.strptime(filing_date, "%Y-%m-%d")
            year = dt.strftime("%Y")
            month = dt.strftime("%m")
        except:
            year = "unknown"
            month = "00"
        
        # Base path for this filing's Parquet files
        # Partitioned by: form_type/year/month/
        base_path = f"parquet/form_type={form_type}/year={year}/month={month}"
        
        parquet_paths = {}
        
        # Write sections Parquet
        if sections:
            sections_path = write_sections_parquet(
                s3, config.structured_bucket, base_path, 
                accession_number, cik, form_type, filing_date, sections
            )
            parquet_paths["sections"] = sections_path
        
        # Write tables Parquet
        if tables:
            tables_path = write_tables_parquet(
                s3, config.structured_bucket, base_path,
                accession_number, cik, form_type, filing_date, tables
            )
            parquet_paths["tables"] = tables_path
        
        # Write filing-level metadata Parquet
        if metadata:
            metadata_path = write_metadata_parquet(
                s3, config.structured_bucket, base_path,
                accession_number, cik, form_type, filing_date, metadata
            )
            parquet_paths["metadata"] = metadata_path
        
        # Store sections in DynamoDB for querying
        if sections:
            dynamo_items = []
            for section in sections:
                item = {
                    "accession_number": accession_number,
                    "content_key": f"section#{section.get('section_id', '')}",
                    "content_type": "section",
                    "section_id": section.get("section_id", ""),
                    "section_name": section.get("section_name", ""),
                    "content": section.get("content", "")[:400000],  # DynamoDB limit
                    "word_count": section.get("word_count", 0),
                    "extracted_at": datetime.utcnow().isoformat(),
                }
                dynamo_items.append(item)
            dynamo.put_items_batch(dynamo_items)
        
        # Update filing status
        dynamo.update_filing_status(accession_number, "extracted", config.dedup_table)
        
        processing_time = (datetime.utcnow() - start_time).total_seconds() * 1000
        
        return {
            "accession_number": accession_number,
            "parquet_paths": parquet_paths,
            "dynamo_items_written": len(sections),
            "processing_time_ms": int(processing_time),
            "status": "success"
        }
        
    except Exception as e:
        logger.error(f"Error writing Parquet for {accession_number}: {str(e)}")
        return {
            "accession_number": accession_number,
            "parquet_paths": {},
            "error": str(e),
            "status": "failed"
        }


def write_sections_parquet(
    s3: S3Storage, bucket: str, base_path: str,
    accession_number: str, cik: str, form_type: str, filing_date: str,
    sections: List[Dict]
) -> str:
    """Write sections to Parquet format."""
    records = []
    for section in sections:
        records.append({
            "accession_number": accession_number,
            "cik": cik,
            "form_type": form_type,
            "filing_date": filing_date,
            "section_id": section.get("section_id", ""),
            "section_name": section.get("section_name", ""),
            "content": section.get("content", ""),
            "word_count": section.get("word_count", 0),
        })
    
    key = f"{base_path}/{accession_number}_sections.parquet"
    s3.put_parquet(bucket, key, records)
    return f"s3://{bucket}/{key}"


def write_tables_parquet(
    s3: S3Storage, bucket: str, base_path: str,
    accession_number: str, cik: str, form_type: str, filing_date: str,
    tables: List[Dict]
) -> str:
    """Write tables to Parquet format."""
    records = []
    for table in tables:
        records.append({
            "accession_number": accession_number,
            "cik": cik,
            "form_type": form_type,
            "filing_date": filing_date,
            "table_id": table.get("table_id", ""),
            "caption": table.get("caption", ""),
            "headers": json.dumps(table.get("headers", [])),
            "rows": json.dumps(table.get("rows", [])),
            "row_count": len(table.get("rows", [])),
            "column_count": len(table.get("headers", [])),
        })
    
    key = f"{base_path}/{accession_number}_tables.parquet"
    s3.put_parquet(bucket, key, records)
    return f"s3://{bucket}/{key}"


def write_metadata_parquet(
    s3: S3Storage, bucket: str, base_path: str,
    accession_number: str, cik: str, form_type: str, filing_date: str,
    metadata: Dict
) -> str:
    """Write filing metadata to Parquet format."""
    records = [{
        "accession_number": accession_number,
        "cik": cik,
        "form_type": form_type,
        "filing_date": filing_date,
        "company_name": metadata.get("company_name", ""),
        "fiscal_year_end": metadata.get("fiscal_year_end", ""),
        "primary_document": metadata.get("primary_document", ""),
        "document_count": metadata.get("document_count", 0),
        "total_size_bytes": metadata.get("total_size_bytes", 0),
        "exhibit_count": len(metadata.get("exhibits", [])),
    }]
    
    key = f"{base_path}/{accession_number}_metadata.parquet"
    s3.put_parquet(bucket, key, records)
    return f"s3://{bucket}/{key}"


# For local testing
if __name__ == "__main__":
    sample_event = {
        "accession_number": "0001234567-24-000001",
        "form_type": "10-K",
        "filing_date": "2024-01-15",
        "cik": "0001234567",
        "metadata": {"company_name": "Test Corp"},
        "sections": [
            {"section_id": "item_1a", "section_name": "Risk Factors", "content": "Test", "word_count": 1}
        ],
        "tables": [],
    }
    print(f"Sample event: {sample_event}")
