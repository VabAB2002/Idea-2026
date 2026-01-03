"""
JSON Writer Lambda Handler (renamed from Parquet Writer).

Aggregates extraction results and writes to S3 as JSON files.
Partitions by form_type and filing_date for efficient querying.
Also stores in DynamoDB for querying.
"""
import io
import json
import logging
from typing import Dict, Any, List
from datetime import datetime

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from shared.storage import S3Storage, DynamoDBStorage
from shared.config import Config

logger = logging.getLogger()
logger.setLevel(logging.INFO)


def handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """
    Lambda handler for JSON writing.
    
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
        "output_paths": {
            "sections": "s3://bucket/path/sections.json",
            "tables": "s3://bucket/path/tables.json"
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
    
    logger.info(f"Writing JSON for: {accession_number}")
    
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
        
        # Base path for this filing's JSON files
        base_path = f"extracted/form_type={form_type}/year={year}/month={month}/{accession_number}"
        
        output_paths = {}
        
        # Write sections JSON
        if sections:
            sections_data = {
                "accession_number": accession_number,
                "cik": cik,
                "form_type": form_type,
                "filing_date": filing_date,
                "sections": sections,
            }
            key = f"{base_path}/sections.json"
            s3.put_json(config.structured_bucket, key, sections_data)
            output_paths["sections"] = f"s3://{config.structured_bucket}/{key}"
        
        # Write tables JSON
        if tables:
            tables_data = {
                "accession_number": accession_number,
                "cik": cik,
                "form_type": form_type,
                "filing_date": filing_date,
                "tables": tables,
            }
            key = f"{base_path}/tables.json"
            s3.put_json(config.structured_bucket, key, tables_data)
            output_paths["tables"] = f"s3://{config.structured_bucket}/{key}"
        
        # Write metadata JSON
        if metadata:
            metadata["extracted_at"] = datetime.utcnow().isoformat()
            key = f"{base_path}/metadata.json"
            s3.put_json(config.structured_bucket, key, metadata)
            output_paths["metadata"] = f"s3://{config.structured_bucket}/{key}"
        
        # Store sections in DynamoDB for querying
        if sections:
            dynamo_items = []
            for section in sections:
                content = section.get("content", "")
                item = {
                    "accession_number": accession_number,
                    "content_key": f"section#{section.get('section_id', '')}",
                    "content_type": "section",
                    "cik": cik,
                    "form_type": form_type,
                    "filing_date": filing_date,
                    "section_id": section.get("section_id", ""),
                    "section_name": section.get("section_name", ""),
                    "content": content[:400000] if len(content) > 400000 else content,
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
            "output_paths": output_paths,
            "sections_stored": len(sections),
            "tables_stored": len(tables),
            "processing_time_ms": int(processing_time),
            "status": "success"
        }
        
    except Exception as e:
        logger.error(f"Error writing JSON for {accession_number}: {str(e)}")
        return {
            "accession_number": accession_number,
            "output_paths": {},
            "error": str(e),
            "status": "failed"
        }
