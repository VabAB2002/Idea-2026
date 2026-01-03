"""
Storage utilities for DynamoDB and S3.
"""
import boto3
import json
import io
from typing import Dict, Any, List, Optional
from datetime import datetime

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq


class DynamoDBStorage:
    """DynamoDB storage client for extracted content."""
    
    def __init__(self, table_name: str, region: str = "us-east-1"):
        self.dynamodb = boto3.resource("dynamodb", region_name=region)
        self.table = self.dynamodb.Table(table_name)
        self.table_name = table_name
    
    def put_item(self, item: Dict[str, Any]) -> None:
        """Store a single item."""
        # Clean up None values
        cleaned = {k: v for k, v in item.items() if v is not None}
        self.table.put_item(Item=cleaned)
    
    def put_items_batch(self, items: List[Dict[str, Any]]) -> None:
        """Store multiple items in batch."""
        with self.table.batch_writer() as batch:
            for item in items:
                cleaned = {k: v for k, v in item.items() if v is not None}
                batch.put_item(Item=cleaned)
    
    def get_item(self, accession_number: str, content_key: str) -> Optional[Dict[str, Any]]:
        """Retrieve a single item."""
        response = self.table.get_item(
            Key={
                "accession_number": accession_number,
                "content_key": content_key,
            }
        )
        return response.get("Item")
    
    def query_by_accession(self, accession_number: str) -> List[Dict[str, Any]]:
        """Get all items for an accession number."""
        response = self.table.query(
            KeyConditionExpression="accession_number = :acc",
            ExpressionAttributeValues={":acc": accession_number}
        )
        return response.get("Items", [])
    
    def update_filing_status(self, accession_number: str, status: str, dedup_table: str) -> None:
        """Update status in the deduplication table."""
        dedup = self.dynamodb.Table(dedup_table)
        dedup.update_item(
            Key={"accession_number": accession_number},
            UpdateExpression="SET processing_status = :status, last_updated = :updated",
            ExpressionAttributeValues={
                ":status": status,
                ":updated": int(datetime.utcnow().timestamp()),
            }
        )


class S3Storage:
    """S3 storage client for raw files and Parquet output."""
    
    def __init__(self, region: str = "us-east-1"):
        self.s3 = boto3.client("s3", region_name=region)
    
    def get_file(self, bucket: str, key: str) -> bytes:
        """Download a file from S3."""
        response = self.s3.get_object(Bucket=bucket, Key=key)
        return response["Body"].read()
    
    def get_file_text(self, bucket: str, key: str, encoding: str = "utf-8") -> str:
        """Download a file and decode as text."""
        data = self.get_file(bucket, key)
        # Try multiple encodings if UTF-8 fails
        for enc in [encoding, "latin-1", "cp1252"]:
            try:
                return data.decode(enc)
            except UnicodeDecodeError:
                continue
        return data.decode("utf-8", errors="replace")
    
    def put_file(self, bucket: str, key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        """Upload a file to S3."""
        self.s3.put_object(
            Bucket=bucket,
            Key=key,
            Body=data,
            ContentType=content_type,
        )
    
    def put_json(self, bucket: str, key: str, data: Dict[str, Any]) -> None:
        """Upload JSON data to S3."""
        json_bytes = json.dumps(data, indent=2, default=str).encode("utf-8")
        self.put_file(bucket, key, json_bytes, "application/json")
    
    def put_parquet(
        self, 
        bucket: str, 
        key: str, 
        data: List[Dict[str, Any]],
        schema: Optional[pa.Schema] = None
    ) -> None:
        """Upload data as Parquet file to S3."""
        if not data:
            return
        
        df = pd.DataFrame(data)
        
        # Write to buffer
        buffer = io.BytesIO()
        table = pa.Table.from_pandas(df, schema=schema)
        pq.write_table(table, buffer, compression="snappy")
        
        # Upload
        buffer.seek(0)
        self.put_file(bucket, key, buffer.read(), "application/octet-stream")
    
    def list_files(self, bucket: str, prefix: str) -> List[str]:
        """List files in S3 with given prefix."""
        response = self.s3.list_objects_v2(Bucket=bucket, Prefix=prefix)
        return [obj["Key"] for obj in response.get("Contents", [])]
