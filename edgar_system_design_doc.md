# EDGAR Automated Data Gathering System
## Professional System Design Document

---

## 1. Executive Summary

**Objective**: Design an industry-grade, automated system to ingest all SEC EDGAR filings in real-time (within 5 minutes), store them in industry-standard formats, extract structured data, and prepare for downstream NLP, RAG, and knowledge graph applications.

**Key Requirements**:
- Real-time ingestion (<5 min latency)
- Complete filing coverage with zero data loss
- Industry-standard storage and organization
- Structured text and table extraction
- AWS Free Tier initial deployment with scale path
- Guaranteed reliability with audit and reconciliation

---

## 2. System Architecture Overview

### 2.1 Architecture Principles
- **Layered Design**: Clear separation between ingestion, storage, processing, and serving
- **Hybrid Compute**: Serverless for orchestration, containers for heavy processing
- **Idempotency**: All operations safe to retry
- **Event-Driven**: Async processing with queues and triggers
- **Fail-Safe**: Dead letter queues, retries, and reconciliation

### 2.2 High-Level Data Flow

**Real-Time Flow**:
```
SEC EDGAR → RSS Polling → Deduplication → Priority Queue → Download → Raw Storage
                ↓                                                          ↓
         Reconciliation                                            Extraction Pipeline
                ↓                                                          ↓
         Gap Detection → Reprocess                          Structured Storage (3-layer)
```

**Historical Backfill Flow**:
```
SEC Full Index → Index Parser → Deduplication Check → Priority Queue → [Existing Pipeline]
  (1996-Present)    (Lambda)        (DynamoDB)           (SQS)              ↓
                                                                    Download → Extract → Store
```

---

## 3. Component Specifications

### 3.1 Ingestion Layer

#### 3.1.1 RSS Feed Poller
**Technology**: AWS Lambda (Python 3.11)

**Configuration**:
- EventBridge rule: Every 5 minutes
- Timeout: 5 minutes
- Memory: 512 MB
- Concurrent execution: 10 (monitor form-type feeds in parallel)

**RSS Feeds to Monitor**:
```
https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=&company=&dateb=&owner=exclude&start=0&count=100&output=atom
```
Plus form-specific feeds for: 8-K, 10-K, 10-Q, 4, 13F, etc.

**Implementation Logic**:
1. Parse RSS feed using `feedparser` library
2. Extract: accession number, CIK, form type, filing date, filing URL
3. Check DynamoDB deduplication table (`edgar-filings-seen`)
4. If new: publish to appropriate SQS queue with metadata
5. Log all activity to CloudWatch

**Recommended Library**:
```python
import feedparser
import boto3
from datetime import datetime
```

**Free Tier Impact**: ~8,640 Lambda invocations/month (within 1M limit)

---

#### 3.1.2 Deduplication Service
**Technology**: DynamoDB with Lambda

**Table Schema** (`edgar-filings-seen`):
```
Partition Key: accession_number (String)
Attributes:
  - cik (String)
  - form_type (String)
  - filing_date (String, ISO format)
  - first_seen_timestamp (Number, Unix epoch)
  - source (String: "rss" | "reconciliation")
  - processing_status (String: "queued" | "downloaded" | "processed" | "failed")
  - retry_count (Number)
  - last_updated (Number)
```

**TTL**: Not enabled (permanent record for audit)

**Indexes**:
- GSI: `cik-filing_date-index` for company queries
- GSI: `processing_status-index` for monitoring

**Free Tier Impact**: 25 GB storage, 25 WCU, 25 RCU (adequate for metadata)

---

#### 3.1.3 Priority Queue System
**Technology**: Amazon SQS FIFO Queues

**Queue Design**:

**High Priority Queue** (`edgar-priority-filings.fifo`):
- Forms: 8-K, 4, 3, 13D, 13G, SC 13G, SC 13D, 425, DEFM14A
- Visibility timeout: 15 minutes
- Message retention: 14 days
- Dead letter queue: Yes (after 3 retries)

**Standard Queue** (`edgar-standard-filings.fifo`):
- Forms: 10-K, 10-Q, 20-F, DEF 14A, S-1, S-3, etc.
- Visibility timeout: 30 minutes
- Message retention: 14 days
- Dead letter queue: Yes (after 3 retries)

**Message Format**:
```json
{
  "accession_number": "0001193125-24-123456",
  "cik": "0000789019",
  "company_name": "MICROSOFT CORP",
  "form_type": "10-K",
  "filing_date": "2024-07-30",
  "filing_url": "https://www.sec.gov/Archives/edgar/data/789019/...",
  "index_url": "https://www.sec.gov/cgi-bin/viewer?action=view&cik=...",
  "source": "rss",
  "priority": "standard",
  "enqueue_timestamp": 1722345678
}
```

**Free Tier Impact**: 1M requests/month (adequate for ~30K filings/month)

---

#### 3.1.4 Reconciliation Job
**Technology**: AWS Lambda (Python) + S3

**Schedule**: Daily at 2:00 AM UTC (EventBridge)

**Process**:
1. Download SEC daily index files from:
   ```
   https://www.sec.gov/Archives/edgar/daily-index/[YEAR]/QTR[Q]/master.[YYYYMMDD].idx
   ```
2. Parse index file for all filings
3. Query DynamoDB for each accession number
4. Identify missing filings
5. Enqueue missing filings to appropriate queue
6. Generate reconciliation report to S3 and CloudWatch

**Recommended Library**: `sec-edgar-downloader` or custom parser

**Configuration**:
- Timeout: 15 minutes
- Memory: 1024 MB
- Environment variables: DynamoDB table names, SQS URLs

**Free Tier Impact**: ~30 Lambda invocations/month

---

### 3.2 Download & Storage Layer

#### 3.2.1 Filing Downloader
**Technology**: Hybrid - Lambda + ECS Fargate Spot

**Lambda Component** (Light workload):
- Handles small filings (<5 MB, ~80% of filings)
- Timeout: 5 minutes
- Memory: 1024 MB
- Triggered by: SQS queue messages

**ECS Fargate Component** (Heavy workload):
- Handles large filings, complete packages with exhibits
- Task definition: 0.5 vCPU, 1 GB RAM
- Spot pricing for cost optimization
- Auto-scaling: 1-5 tasks based on queue depth

**Implementation Logic**:
1. Receive message from SQS
2. Check filing size via HEAD request
3. Route: Lambda (<5MB) or spawn ECS task (>5MB)
4. Download complete submission package:
   - Primary filing document
   - All exhibits (EX-*, GRAPHIC files)
   - FilingSummary.xml (if available)
   - All attachments
5. Respect SEC rate limits: 10 requests/second per IP
6. Set proper User-Agent header: `YourName/YourEmail (University Research)`

**Download Strategy**:
```python
# Pseudo-code structure
def download_filing(filing_metadata):
    # Get submission package index
    index_url = construct_index_url(filing_metadata)
    index_html = download_with_retry(index_url)
    
    # Parse all document links
    documents = parse_filing_index(index_html)
    
    # Download all documents
    for doc in documents:
        content = download_with_retry(doc.url)
        store_to_s3(content, doc.path)
    
    # Update audit log
    log_successful_download(filing_metadata)
```

**Recommended Libraries**:
- `requests` with retry logic
- `requests-ratelimiter` for SEC compliance
- `boto3` for S3 operations
- `BeautifulSoup4` for parsing index pages

**Rate Limiting Implementation**:
```python
from requests_ratelimiter import LimiterSession
from pyrate_limiter import Duration, RequestRate, Limiter

rate_limits = (RequestRate(10, Duration.SECOND),)
session = LimiterSession(limiter=Limiter(*rate_limits))
session.headers.update({'User-Agent': 'YourName/your@email.com'})
```

**Free Tier Impact**:
- Lambda: ~30K invocations/month (within 1M limit)
- ECS: ~150 task-hours/month (Fargate free tier: 25 GB storage, limited compute)

---

#### 3.2.2 Raw Storage (S3)
**Bucket Structure**: `edgar-raw-filings`

**Directory Organization**:
```
s3://edgar-raw-filings/
├── filings/
│   ├── {CIK}/                           # Zero-padded 10 digits
│   │   ├── {FORM_TYPE}/
│   │   │   ├── {ACCESSION_NUMBER}/
│   │   │   │   ├── primary_document.htm
│   │   │   │   ├── FilingSummary.xml
│   │   │   │   ├── exhibits/
│   │   │   │   │   ├── ex10-1.htm
│   │   │   │   │   ├── ex21.htm
│   │   │   │   ├── graphics/
│   │   │   │   │   ├── logo.jpg
│   │   │   │   └── metadata.json      # Our generated metadata
├── indexes/
│   ├── daily/
│   │   ├── {YYYY}/
│   │   │   ├── {MM}/
│   │   │   │   ├── master.{YYYYMMDD}.idx
├── reconciliation/
│   ├── reports/
│   │   ├── {YYYY-MM-DD}-reconciliation.json

Example:
s3://edgar-raw-filings/filings/0000789019/10-K/0001193125-24-123456/
```

**Lifecycle Policy**:
- Standard storage for first 90 days
- Transition to S3 Intelligent-Tiering after 90 days
- Never expire (permanent storage requirement)

**Metadata JSON Structure** (`metadata.json`):
```json
{
  "accession_number": "0001193125-24-123456",
  "cik": "0000789019",
  "company_name": "MICROSOFT CORP",
  "form_type": "10-K",
  "filing_date": "2024-07-30",
  "period_of_report": "2024-06-30",
  "accepted_date": "2024-07-30T16:15:23",
  "primary_document": "msft-20240630.htm",
  "primary_doc_description": "10-K",
  "documents": [
    {
      "sequence": "1",
      "filename": "msft-20240630.htm",
      "type": "10-K",
      "size": 2458631,
      "description": "10-K"
    }
  ],
  "exhibits": [...],
  "download_timestamp": "2024-08-01T10:23:45Z",
  "download_source": "lambda",
  "sec_urls": {
    "filing_detail": "https://www.sec.gov/cgi-bin/viewer?...",
    "archive_url": "https://www.sec.gov/Archives/edgar/data/789019/..."
  }
}
```

**S3 Event Notifications**:
- Trigger extraction pipeline when new `metadata.json` is uploaded
- Send to SNS topic → Lambda orchestrator

**Free Tier Impact**:
- 5 GB storage (will exceed quickly - plan transition)
- 20,000 GET requests, 2,000 PUT requests

**Cost Optimization**:
- Use S3 Requester Pays for downstream access
- Compress text documents (gzip)
- Estimated monthly cost after free tier: $23-50 for ~100GB

---

#### 3.2.3 Audit Log (DynamoDB)
**Table**: `edgar-download-audit`

**Schema**:
```
Partition Key: accession_number
Sort Key: attempt_timestamp (Number, Unix epoch)

Attributes:
  - cik
  - form_type
  - filing_date
  - download_status (String: "success" | "failed" | "in_progress")
  - s3_path (String)
  - file_count (Number)
  - total_size_bytes (Number)
  - download_duration_ms (Number)
  - error_message (String, if failed)
  - retry_count (Number)
  - worker_id (String: lambda request ID or ECS task ID)
  - user_agent (String)
```

**Purpose**:
- Complete audit trail of all download attempts
- Debugging and reprocessing
- Compliance and data lineage

**Retention**: Permanent

**Free Tier Impact**: Minimal (metadata only, within 25GB limit)

---

### 3.3 Extraction Pipeline

#### 3.3.1 Pipeline Orchestrator
**Technology**: AWS Step Functions

**Trigger**: S3 Event → SNS → Lambda → Step Functions

**State Machine Workflow**:
```
Start
  ↓
Validate Filing
  ↓
[Parallel Execution]
  ├─→ Extract Metadata
  ├─→ Parse HTML/Text
  ├─→ Extract Tables
  └─→ Parse Sections
  ↓
Aggregate Results
  ↓
Store to Databases
  ↓
Update Status
  ↓
[Error Handling]
  └─→ Send to DLQ if failed
End
```

**Configuration**:
- Standard workflow (long-running tasks supported)
- Timeout: 1 hour per filing
- Error handling: Retry with exponential backoff
- Catch errors: Send to DLQ after 3 attempts

**Free Tier Impact**: 4,000 state transitions/month (will exceed - plan for $0.025/1K transitions)

---

#### 3.3.2 HTML/Text Parser
**Technology**: ECS Fargate Task (Python)

**Container Specifications**:
- Base image: `python:3.11-slim`
- CPU: 0.25 vCPU
- Memory: 512 MB
- Dockerfile includes: BeautifulSoup4, lxml, html5lib

**Processing Logic**:
1. Load HTML from S3 raw storage
2. Parse HTML structure using BeautifulSoup4
3. Extract sections based on filing type:
   - 10-K/10-Q: Item 1 (Business), Item 7 (MD&A), Item 8 (Financials), etc.
   - 8-K: Item numbers and descriptions
4. Generate three outputs:
   - **Structured HTML**: Preserved formatting, cleaned
   - **Plain Text**: Stripped of all HTML for NLP
   - **Section Map**: JSON mapping sections to content

**Recommended Libraries**:
```python
from bs4 import BeautifulSoup
from lxml import html
import re
```

**Section Identification Strategy**:
- Use regex patterns for "Item X" headers
- Utilize FilingSummary.xml when available (10-K/10-Q)
- Custom parsers for each major form type
- Fallback to heuristic-based section detection

**Output Format** (JSON to DynamoDB):
```json
{
  "accession_number": "0001193125-24-123456",
  "sections": [
    {
      "section_id": "item1",
      "section_name": "Business",
      "section_type": "text",
      "html_content": "<div>...</div>",
      "plain_text": "Microsoft Corporation...",
      "word_count": 15420,
      "start_position": 1250,
      "end_position": 45680
    }
  ],
  "extraction_timestamp": "2024-08-01T11:30:00Z",
  "parser_version": "1.0.0"
}
```

**Error Handling**:
- Log parsing failures with sample content
- Store partial results if section extraction fails
- Flag problematic filings for manual review

---

#### 3.3.3 Table Extractor
**Technology**: ECS Fargate Task (Python)

**Container Specifications**:
- Base image: `python:3.11-slim`
- CPU: 0.5 vCPU
- Memory: 1 GB
- Dockerfile includes: Camelot-py, pandas, tabula-py, pdfplumber

**Processing Logic**:
1. Identify tables in HTML using:
   - `<table>` tags
   - Financial statement patterns
   - XBRL references (if present)
2. Extract tables to structured format
3. Parse financial tables specifically:
   - Balance sheets
   - Income statements
   - Cash flow statements
4. Generate dual outputs:
   - **Original HTML tables**: Preserved in document store
   - **Structured CSV/JSON**: For analytics

**Recommended Libraries**:
```python
import pandas as pd
from bs4 import BeautifulSoup
import camelot  # For PDF tables if needed
```

**Table Extraction Strategy**:
```python
def extract_tables(html_content):
    soup = BeautifulSoup(html_content, 'lxml')
    tables = []
    
    for idx, table in enumerate(soup.find_all('table')):
        # Convert HTML table to DataFrame
        df = pd.read_html(str(table))[0]
        
        # Detect table type (heuristic)
        table_type = classify_table(df)
        
        # Store both formats
        tables.append({
            'table_id': f"table_{idx}",
            'table_type': table_type,
            'html': str(table),
            'csv': df.to_csv(index=False),
            'json': df.to_json(orient='records'),
            'rows': len(df),
            'columns': len(df.columns)
        })
    
    return tables
```

**Output Storage**:
- **DynamoDB**: Table metadata and small tables (<400KB)
- **S3 Parquet**: Large financial tables for analytics
- **Link preserved**: Each table linked to source accession + section

**Special Handling**:
- XBRL files: Parse using `python-xbrl` library
- Multi-level headers: Preserve hierarchy in JSON
- Merged cells: Handle using pandas merge logic

---

#### 3.3.4 Metadata Extractor
**Technology**: AWS Lambda (Python)

**Configuration**:
- Timeout: 5 minutes
- Memory: 512 MB
- Concurrent executions: 10

**Extraction Sources**:
1. **Filing Header**: Parse from primary document
2. **Company Information**: Extract from filing or lookup CIK database
3. **XBRL Tags**: If available, extract key facts
4. **Document Type**: Identify and classify

**Recommended Library**: `edgartools` or `sec-edgar-downloader`

```python
from edgar import Company, set_identity

set_identity("YourName your@email.com")

def extract_metadata(accession_number, cik):
    # Use edgartools for company lookup
    company = Company(cik)
    filing = company.get_filings(accession_number=accession_number).latest()
    
    metadata = {
        'company': {
            'cik': company.cik,
            'name': company.name,
            'ticker': company.tickers,
            'sic': company.sic,
            'sic_description': company.sic_description,
            'state_incorporation': company.state_of_incorporation,
            'fiscal_year_end': company.fiscal_year_end
        },
        'filing': {
            'accession_number': filing.accession_number,
            'form': filing.form,
            'filing_date': filing.filing_date,
            'period_of_report': filing.period_of_report,
            'accepted': filing.accepted
        }
    }
    
    return metadata
```

**Output**: Write to PostgreSQL metadata database

---

#### 3.3.5 Section Parser
**Technology**: ECS Fargate Task (Python)

**Purpose**: Advanced section parsing using specialized library

**Recommended Library**: `sec-parser` (open-source SEC filing parser)

```python
from sec_parser import Edgar10QParser

parser = Edgar10QParser()
sections = parser.parse(html_content)

# Extract standardized sections
for section in sections:
    print(f"Section: {section.title}")
    print(f"Content: {section.text[:200]}...")
```

**Parsing Strategy**:
- **10-K/10-Q**: Use structured parser for all Items
- **8-K**: Parse by Item number and event type
- **Proxy (DEF 14A)**: Extract executive compensation, voting matters
- **13F**: Parse holdings table

**Output Format**:
```json
{
  "accession_number": "0001193125-24-123456",
  "form_type": "10-K",
  "sections": [
    {
      "item_number": "1",
      "item_name": "Business",
      "content_html": "...",
      "content_text": "...",
      "subsections": [
        {
          "title": "Overview",
          "content": "..."
        }
      ]
    }
  ]
}
```

---

### 3.4 Structured Storage Layer

#### 3.4.1 Metadata Database (PostgreSQL)
**Technology**: Amazon RDS PostgreSQL (db.t3.micro)

**Configuration**:
- Instance: db.t3.micro (Free Tier: 750 hours/month)
- Storage: 20 GB SSD (Free Tier limit)
- Multi-AZ: No (enable for production)
- Automated backups: 7 days retention
- PostgreSQL version: 15+

**Database Schema**:

**Table: `companies`**
```sql
CREATE TABLE companies (
    cik VARCHAR(10) PRIMARY KEY,
    company_name VARCHAR(255) NOT NULL,
    ticker VARCHAR(10)[],  -- Array for multiple tickers
    exchange VARCHAR(10),
    sic_code VARCHAR(4),
    sic_description VARCHAR(255),
    state_of_incorporation VARCHAR(2),
    fiscal_year_end VARCHAR(4),
    business_address JSONB,
    mailing_address JSONB,
    status VARCHAR(20) DEFAULT 'active',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_companies_ticker ON companies USING GIN (ticker);
CREATE INDEX idx_companies_sic ON companies (sic_code);
```

**Table: `filings`**
```sql
CREATE TABLE filings (
    accession_number VARCHAR(20) PRIMARY KEY,
    cik VARCHAR(10) REFERENCES companies(cik),
    form_type VARCHAR(20) NOT NULL,
    filing_date DATE NOT NULL,
    period_of_report DATE,
    accepted_datetime TIMESTAMP,
    file_number VARCHAR(20),
    film_number VARCHAR(20),
    s3_raw_path VARCHAR(500) NOT NULL,
    primary_document VARCHAR(255),
    document_count INTEGER,
    total_size_bytes BIGINT,
    has_xbrl BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_filings_cik_date ON filings (cik, filing_date DESC);
CREATE INDEX idx_filings_form_date ON filings (form_type, filing_date DESC);
CREATE INDEX idx_filings_date ON filings (filing_date DESC);
```

**Table: `processing_status`**
```sql
CREATE TABLE processing_status (
    accession_number VARCHAR(20) PRIMARY KEY REFERENCES filings(accession_number),
    download_status VARCHAR(20) DEFAULT 'pending',
    download_timestamp TIMESTAMP,
    extraction_status VARCHAR(20) DEFAULT 'pending',
    extraction_timestamp TIMESTAMP,
    parse_status VARCHAR(20) DEFAULT 'pending',
    parse_timestamp TIMESTAMP,
    table_extract_status VARCHAR(20) DEFAULT 'pending',
    table_extract_timestamp TIMESTAMP,
    retry_count INTEGER DEFAULT 0,
    last_error TEXT,
    last_retry_timestamp TIMESTAMP,
    completed_at TIMESTAMP,
    processing_duration_seconds INTEGER
);

CREATE INDEX idx_processing_extraction ON processing_status (extraction_status);
```

**Table: `filing_sections`**
```sql
CREATE TABLE filing_sections (
    id SERIAL PRIMARY KEY,
    accession_number VARCHAR(20) REFERENCES filings(accession_number),
    section_id VARCHAR(50),
    section_name VARCHAR(255),
    section_type VARCHAR(50),
    word_count INTEGER,
    dynamodb_key VARCHAR(100),  -- Reference to full content in DynamoDB
    s3_path VARCHAR(500),  -- Reference to S3 if large
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_sections_accession ON filing_sections (accession_number);
```

**Table: `extracted_tables`**
```sql
CREATE TABLE extracted_tables (
    id SERIAL PRIMARY KEY,
    accession_number VARCHAR(20) REFERENCES filings(accession_number),
    section_id VARCHAR(50),
    table_id VARCHAR(50),
    table_type VARCHAR(100),
    row_count INTEGER,
    column_count INTEGER,
    s3_parquet_path VARCHAR(500),
    s3_csv_path VARCHAR(500),
    dynamodb_key VARCHAR(100),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_tables_accession ON extracted_tables (accession_number);
CREATE INDEX idx_tables_type ON extracted_tables (table_type);
```

**Table: `reconciliation_runs`**
```sql
CREATE TABLE reconciliation_runs (
    run_id SERIAL PRIMARY KEY,
    run_date DATE NOT NULL,
    total_filings_in_index INTEGER,
    total_filings_in_system INTEGER,
    missing_filings INTEGER,
    reconciliation_status VARCHAR(20),
    s3_report_path VARCHAR(500),
    run_timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

**Table: `audit_log`**
```sql
CREATE TABLE audit_log (
    id SERIAL PRIMARY KEY,
    accession_number VARCHAR(20),
    event_type VARCHAR(50) NOT NULL,
    event_status VARCHAR(20),
    event_message TEXT,
    worker_id VARCHAR(100),
    event_timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    metadata JSONB
);

CREATE INDEX idx_audit_accession ON audit_log (accession_number, event_timestamp DESC);
CREATE INDEX idx_audit_timestamp ON audit_log (event_timestamp DESC);
```

**Maintenance**:
- Vacuum: Weekly
- Analyze: Daily
- Backup: Daily to S3

**Free Tier Impact**: 20GB storage, 750 hours (adequate for metadata)

---

#### 3.4.2 Document Store (DynamoDB)
**Table**: `edgar-extracted-content`

**Purpose**: Store extracted sections, full text, and moderate-sized tables

**Schema**:
```
Partition Key: accession_number
Sort Key: content_type#content_id

Attributes:
  - accession_number (String)
  - content_type (String: "section" | "full_text" | "table" | "metadata")
  - content_id (String: e.g., "item1", "table_5")
  - form_type (String)
  - cik (String)
  - content_html (String, up to 400KB)
  - content_text (String, up to 400KB)
  - content_json (Map)
  - word_count (Number)
  - extraction_timestamp (Number)
  - version (String)
```

**Access Patterns**:
```
# Get all sections for a filing
Query: PK = accession_number, SK begins_with "section#"

# Get specific section
Query: PK = accession_number, SK = "section#item1"

# Get all tables
Query: PK = accession_number, SK begins_with "table#"
```

**Indexes**:
- GSI: `cik-extraction_timestamp-index` for company queries
- GSI: `form_type-extraction_timestamp-index` for form queries

**Item Size Management**:
- DynamoDB item limit: 400 KB
- Large sections (>400KB): Store in S3, reference path in DynamoDB
- Compression: Use gzip for large text content

**Free Tier Impact**: 25 GB storage, 25 WCU, 25 RCU (adequate initially)

---

#### 3.4.3 Structured Data Lake (S3 + AWS Glue)
**Bucket**: `edgar-structured-data`

**Organization**:
```
s3://edgar-structured-data/
├── tables/
│   ├── form_type={FORM}/
│   │   ├── year={YYYY}/
│   │   │   ├── month={MM}/
│   │   │   │   ├── table_type={TYPE}/
│   │   │   │   │   ├── part-00001.parquet
│   │   │   │   │   ├── part-00002.parquet
├── full_texts/
│   ├── form_type={FORM}/
│   │   ├── year={YYYY}/
│   │   │   ├── {ACCESSION_NUMBER}.txt.gz
├── sections/
│   ├── section_type={SECTION}/
│   │   ├── year={YYYY}/
│   │   │   ├── {ACCESSION_NUMBER}_{SECTION}.txt
```

**Format**: Apache Parquet for tables (columnar, efficient for analytics)

**AWS Glue Data Catalog**:

**Database**: `edgar_structured`

**Tables**:
1. **`financial_tables`**: All extracted financial tables
2. **`full_texts`**: Complete filing texts
3. **`sections`**: Individual sections

**Crawler Configuration**:
- Schedule: Daily at 3:00 AM
- Scan new data: S3 path
- Update table schemas automatically

**Partitioning Strategy**:
- By form type (high cardinality)
- By year and month (time-series queries)
- By table type (financial vs. narrative)

**Query Access**:
- AWS Athena for SQL queries
- AWS Glue ETL jobs for transformations
- Direct S3 access for ML workloads

**Example Athena Query**:
```sql
SELECT 
    accession_number,
    cik,
    filing_date,
    table_type,
    json_extract_scalar(table_data, '$.revenue') as revenue
FROM edgar_structured.financial_tables
WHERE form_type = '10-K'
  AND year = '2024'
  AND table_type = 'income_statement';
```

**Free Tier Impact**:
- S3: 5 GB (will exceed)
- Athena: 10GB processed/month free in first 2 months
- Glue: 1M requests/month for Data Catalog

---

#### 3.4.4 Dead Letter Queue (SQS + S3)
**Queue**: `edgar-dlq.fifo`

**Configuration**:
- FIFO queue for ordering
- Message retention: 14 days
- Visibility timeout: 5 minutes

**Message Format**:
```json
{
  "original_message": {...},
  "failure_reason": "Extraction timeout",
  "failure_timestamp": "2024-08-01T12:00:00Z",
  "retry_count": 3,
  "last_error_trace": "...",
  "source_component": "table_extractor"
}
```

**DLQ Monitoring & Reprocessing**:

**S3 Archive** (`edgar-dlq-archive`):
- Failed messages archived to S3 for analysis
- Retention: Permanent
- Path: `/dlq/{YYYY}/{MM}/{DD}/{accession_number}.json`

**Reprocessing Service** (Lambda):
- Triggered: Manually or scheduled
- Read from DLQ
- Analyze failure patterns
- Attempt reprocessing with fixes
- Track outcomes in audit log

**Alerting**:
- CloudWatch alarm if DLQ depth >10
- SNS notification to operations team
- Weekly summary report of all DLQ entries

---

### 3.5 Monitoring & Reliability

#### 3.5.1 CloudWatch Logging & Metrics

**Log Groups**:
```
/aws/lambda/edgar-rss-poller
/aws/lambda/edgar-downloader
/aws/lambda/edgar-orchestrator
/aws/ecs/edgar-extraction-tasks
/aws/stepfunctions/edgar-pipeline
```

**Custom Metrics**:
```python
# In each component
import boto3
cloudwatch = boto3.client('cloudwatch')

# Publish metrics
cloudwatch.put_metric_data(
    Namespace='EDGAR/Pipeline',
    MetricData=[
        {
            'MetricName': 'FilingsProcessed',
            'Value': 1,
            'Unit': 'Count',
            'Dimensions': [
                {'Name': 'FormType', 'Value': '10-K'},
                {'Name': 'Status', 'Value': 'Success'}
            ]
        }
    ]
)
```

**Key Metrics to Track**:
1. **Ingestion Metrics**:
   - RSS polling latency
   - Filings discovered per poll
   - Deduplication rate
   - Queue depth (priority vs. standard)

2. **Download Metrics**:
   - Download success rate
   - Download duration (p50, p95, p99)
   - Bytes downloaded
   - Rate limit throttles

3. **Extraction Metrics**:
   - Extraction success rate
   - Processing duration by form type
   - Sections extracted per filing
   - Tables extracted per filing
   - Extraction errors by type

4. **System Health**:
   - Lambda errors and throttles
   - ECS task failures
   - DynamoDB throttles
   - S3 API errors
   - Step Functions failures

**Dashboards**:

**Dashboard 1: Real-Time Ingestion**
- Current filings in queue (by priority)
- Filings processed in last hour
- RSS polling success rate
- Download worker utilization

**Dashboard 2: Processing Pipeline**
- Extraction pipeline state distribution
- Average processing time by form type
- Error rate by component
- DLQ depth trend

**Dashboard 3: Data Quality**
- Reconciliation status
- Missing filings count
- Failed extractions by reason
- Retry success rate

---

#### 3.5.2 Alerting & Notifications

**SNS Topics**:
1. **`edgar-critical-alerts`**: System failures, data loss risks
2. **`edgar-operational-alerts`**: High error rates, performance degradation
3. **`edgar-daily-reports`**: Summary statistics, reconciliation reports

**CloudWatch Alarms**:

**Critical Alarms**:
```
- DLQ depth >50 messages (5 min period)
- Download success rate <90% (15 min period)
- Extraction failure rate >20% (15 min period)
- RDS CPU >80% (10 min period)
- Lambda errors >10/min
```

**Operational Alarms**:
```
- Queue age >30 minutes
- Processing latency >15 minutes
- S3 4xx errors >5/min
- DynamoDB throttles detected
```

**Alarm Actions**:
- Critical: SNS → Email + PagerDuty (if configured)
- Operational: SNS → Email
- All alarms: Log to CloudWatch Logs Insights

---

#### 3.5.3 Reliability Mechanisms

**Retry Logic**:
```python
# Exponential backoff with jitter
import time
import random

def retry_with_backoff(func, max_retries=3):
    for attempt in range(max_retries):
        try:
            return func()
        except Exception as e:
            if attempt == max_retries - 1:
                raise
            wait_time = (2 ** attempt) + random.uniform(0, 1)
            time.sleep(wait_time)
```

**Idempotency**:
- All operations keyed by accession_number
- DynamoDB conditional writes for deduplication
- S3 object key versioning for overwrite protection

**Circuit Breaker**:
```python
class CircuitBreaker:
    def __init__(self, failure_threshold=5, timeout=60):
        self.failure_count = 0
        self.failure_threshold = failure_threshold
        self.timeout = timeout
        self.last_failure_time = None
        self.state = "CLOSED"  # CLOSED, OPEN, HALF_OPEN
    
    def call(self, func):
        if self.state == "OPEN":
            if time.time() - self.last_failure_time > self.timeout:
                self.state = "HALF_OPEN"
            else:
                raise Exception("Circuit breaker OPEN")
        
        try:
            result = func()
            if self.state == "HALF_OPEN":
                self.state = "CLOSED"
                self.failure_count = 0
            return result
        except Exception as e:
            self.failure_count += 1
            self.last_failure_time = time.time()
            if self.failure_count >= self.failure_threshold:
                self.state = "OPEN"
            raise
```

**Health Checks**:
- Lambda: Periodic test invocations
- RDS: Connection pool monitoring
- S3: Availability checks
- DynamoDB: Throttle monitoring

---

### 3.6 Historical Backfill Service

This component enables bulk ingestion of historical filings from SEC EDGAR archives (1996-present). It reuses the existing download and extraction pipeline by feeding filings into the same SQS queues.

#### 3.6.1 Backfill Orchestrator
**Technology**: AWS Step Functions

**Trigger**: Manual invocation or one-time scheduled

**Configuration**:
```json
{
  "start_year": 2021,
  "end_year": 2025,
  "form_types": ["10-K", "10-Q", "8-K"],
  "rate_limit_per_second": 8,
  "batch_size": 100,
  "max_concurrent_quarters": 4
}
```

**State Machine Workflow**:
```
Start
  ↓
Generate Quarter List (e.g., 2021-Q1 to 2025-Q4 = 20 quarters)
  ↓
[Map State - For Each Quarter]
  ├─→ Download SEC Full Index
  ├─→ Parse & Filter (selected form types only)
  ├─→ Check Deduplication Table
  ├─→ Enqueue Missing Filings to SQS
  ↓
Aggregate Progress Stats
  ↓
Store Backfill Report to S3
  ↓
End
```

**Free Tier Impact**: ~100 state transitions per backfill run

---

#### 3.6.2 Index Downloader
**Technology**: AWS Lambda (Python)

**SEC Full Index URL Pattern**:
```
https://www.sec.gov/Archives/edgar/full-index/{YEAR}/QTR{Q}/master.idx
```

**Configuration**:
- Timeout: 5 minutes
- Memory: 512 MB
- Environment variables: S3 bucket for index cache

**Implementation**:
```python
import requests
import boto3

def download_quarter_index(year: int, quarter: int) -> list:
    """Download and parse SEC full-index for a quarter"""
    
    url = f"https://www.sec.gov/Archives/edgar/full-index/{year}/QTR{quarter}/master.idx"
    
    headers = {'User-Agent': 'YourName your@email.com'}
    response = requests.get(url, headers=headers)
    
    filings = []
    # Skip first 11 header lines
    for line in response.text.split('\n')[11:]:
        parts = line.split('|')
        if len(parts) >= 5:
            cik, company, form_type, date_filed, filename = parts[:5]
            
            # Filter only forms we want
            if form_type.strip() in ['10-K', '10-Q', '8-K']:
                filings.append({
                    'cik': cik.strip().zfill(10),
                    'company_name': company.strip(),
                    'form_type': form_type.strip(),
                    'filing_date': date_filed.strip(),
                    'accession_number': extract_accession_from_filename(filename),
                    'filing_url': f"https://www.sec.gov/Archives/{filename.strip()}"
                })
    
    return filings

def extract_accession_from_filename(filename: str) -> str:
    """Extract accession number from SEC filename path"""
    # Example: edgar/data/320193/0000320193-17-000070.txt
    parts = filename.split('/')
    if len(parts) >= 4:
        return parts[3].replace('.txt', '')
    return None
```

**Index Cache** (S3):
```
s3://edgar-raw-filings/indexes/full-index/
├── 2021/
│   ├── QTR1/
│   │   └── master.idx
│   ├── QTR2/
│   │   └── master.idx
│   ...
```

---

#### 3.6.3 Backfill Enqueuer
**Technology**: AWS Lambda (Python)

**Purpose**: Check deduplication table and enqueue missing filings

**Configuration**:
- Timeout: 15 minutes
- Memory: 1024 MB
- Batch size: 100 filings per invocation

**Implementation**:
```python
import json
import time
import boto3

def enqueue_historical_filings(filings: list, dynamodb, sqs) -> dict:
    """Check dedup and enqueue missing filings to existing pipeline"""
    
    enqueued = 0
    skipped = 0
    
    for filing in filings:
        # Check if already processed
        response = dynamodb.get_item(
            TableName='edgar-filings-seen',
            Key={'accession_number': {'S': filing['accession_number']}}
        )
        
        if 'Item' not in response:
            # Not processed - enqueue to existing pipeline
            queue_url = get_queue_url(filing['form_type'])
            
            sqs.send_message(
                QueueUrl=queue_url,
                MessageBody=json.dumps({
                    **filing,
                    'source': 'historical_backfill',
                    'priority': 'standard',
                    'enqueue_timestamp': int(time.time())
                }),
                MessageGroupId=filing['form_type'],
                MessageDeduplicationId=filing['accession_number']
            )
            
            # Mark as seen in deduplication table
            dynamodb.put_item(
                TableName='edgar-filings-seen',
                Item={
                    'accession_number': {'S': filing['accession_number']},
                    'cik': {'S': filing['cik']},
                    'form_type': {'S': filing['form_type']},
                    'filing_date': {'S': filing['filing_date']},
                    'source': {'S': 'historical_backfill'},
                    'processing_status': {'S': 'queued'},
                    'first_seen_timestamp': {'N': str(int(time.time()))}
                }
            )
            enqueued += 1
        else:
            skipped += 1
    
    return {
        'enqueued': enqueued,
        'skipped': skipped,
        'total': len(filings)
    }

def get_queue_url(form_type: str) -> str:
    """Route to appropriate queue based on form type"""
    # 8-K goes to priority queue, others to standard
    if form_type == '8-K':
        return 'https://sqs.region.amazonaws.com/account/edgar-priority-filings.fifo'
    return 'https://sqs.region.amazonaws.com/account/edgar-standard-filings.fifo'
```

---

#### 3.6.4 Rate Limiting & SEC Compliance

**SEC Fair Access Policy**:
- Maximum 10 requests per second per IP
- Backfill runs at 8 req/sec to leave headroom for real-time

**Implementation**:
```python
from requests_ratelimiter import LimiterSession
from pyrate_limiter import Duration, RequestRate, Limiter

# Configure rate limiter for backfill (8 req/sec)
rate_limits = (RequestRate(8, Duration.SECOND),)
backfill_session = LimiterSession(limiter=Limiter(*rate_limits))
backfill_session.headers.update({
    'User-Agent': 'YourName your@email.com (Historical Backfill)'
})
```

**Throttling Strategy**:
- Step Functions runs 4 quarters in parallel maximum
- Each quarter processes 100 filings per batch
- Built-in delay between batches if queue depth too high

---

#### 3.6.5 Scale Estimates (Last 5 Years)

**Filing Counts by Form Type**:
| Form Type | Avg/Year | 5 Years (2021-2025) |
|-----------|----------|---------------------|
| 10-K      | ~8,000   | ~40,000             |
| 10-Q      | ~24,000  | ~120,000            |
| 8-K       | ~80,000  | ~400,000            |
| **TOTAL** |          | **~560,000 filings**|

**Time Estimates**:
- At 8 filings/second: ~19.5 hours of downloading
- With extraction pipeline: ~3-5 days total (parallelized)

**Cost Estimates**:
| Resource | Usage | Estimated Cost |
|----------|-------|----------------|
| Lambda (index parsing) | ~80 invocations | Free tier |
| Lambda (enqueuing) | ~5,600 invocations | Free tier |
| ECS Fargate (extraction) | ~200 task-hours | ~$10-15 |
| S3 Storage | 500GB - 1TB | $12-25/month |
| Step Functions | ~2,000 transitions | ~$0.05 |
| **Total One-Time** | | **~$15-20** |

---

#### 3.6.6 Backfill Monitoring

**CloudWatch Metrics**:
```python
cloudwatch.put_metric_data(
    Namespace='EDGAR/Backfill',
    MetricData=[
        {
            'MetricName': 'FilingsEnqueued',
            'Value': enqueued_count,
            'Dimensions': [
                {'Name': 'Year', 'Value': str(year)},
                {'Name': 'Quarter', 'Value': f'Q{quarter}'}
            ]
        }
    ]
)
```

**Progress Tracking Table** (DynamoDB):
```
Table: edgar-backfill-progress

Partition Key: backfill_run_id
Sort Key: quarter (e.g., "2021-Q1")

Attributes:
  - total_in_index (Number)
  - filtered_by_form (Number)
  - already_processed (Number)
  - newly_enqueued (Number)
  - status (String: "pending" | "in_progress" | "completed")
  - started_at (Number)
  - completed_at (Number)
```

**Backfill Report** (S3):
```
s3://edgar-raw-filings/backfill-reports/
├── 2026-01-02-backfill-5yr/
│   ├── summary.json
│   ├── by-quarter/
│   │   ├── 2021-Q1.json
│   │   ├── 2021-Q2.json
│   │   ...
```

---

#### 3.6.7 Deployment

**Step 1: Deploy Backfill Lambdas**
```bash
# Index Downloader
aws lambda create-function \
  --function-name edgar-backfill-index-downloader \
  --runtime python3.11 \
  --handler index_downloader.handler \
  --role arn:aws:iam::xxx:role/edgar-lambda-role \
  --timeout 300 \
  --memory-size 512

# Backfill Enqueuer
aws lambda create-function \
  --function-name edgar-backfill-enqueuer \
  --runtime python3.11 \
  --handler enqueuer.handler \
  --role arn:aws:iam::xxx:role/edgar-lambda-role \
  --timeout 900 \
  --memory-size 1024
```

**Step 2: Create Step Functions State Machine**
```bash
aws stepfunctions create-state-machine \
  --name edgar-historical-backfill \
  --definition file://backfill-state-machine.json \
  --role-arn arn:aws:iam::xxx:role/edgar-stepfunctions-role
```

**Step 3: Execute Backfill**
```bash
aws stepfunctions start-execution \
  --state-machine-arn arn:aws:states:region:account:stateMachine:edgar-historical-backfill \
  --input '{
    "start_year": 2021,
    "end_year": 2025,
    "form_types": ["10-K", "10-Q", "8-K"]
  }'
```

**Step 4: Monitor Progress**
```bash
# Check queue depth
aws sqs get-queue-attributes \
  --queue-url https://sqs.region.amazonaws.com/account/edgar-standard-filings.fifo \
  --attribute-names ApproximateNumberOfMessages

# Check Step Functions execution
aws stepfunctions describe-execution \
  --execution-arn arn:aws:states:region:account:execution:edgar-historical-backfill:run-001
```

---

## 4. Data Models & Schemas

### 4.1 Unified Data Model

**Entity Relationship**:
```
Companies (1) ←→ (Many) Filings
Filings (1) ←→ (Many) Sections
Filings (1) ←→ (Many) Tables
Filings (1) ←→ (1) ProcessingStatus
```

### 4.2 Form-Specific Schemas

**10-K Specific**:
```json
{
  "form_type": "10-K",
  "sections": {
    "item1": "Business",
    "item1a": "Risk Factors",
    "item1b": "Unresolved Staff Comments",
    "item2": "Properties",
    "item3": "Legal Proceedings",
    "item4": "Mine Safety Disclosures",
    "item5": "Market for Registrant's Common Equity",
    "item6": "Reserved",
    "item7": "Management's Discussion and Analysis",
    "item7a": "Quantitative and Qualitative Disclosures About Market Risk",
    "item8": "Financial Statements and Supplementary Data",
    "item9": "Changes in and Disagreements With Accountants",
    "item9a": "Controls and Procedures",
    "item9b": "Other Information",
    "item9c": "Disclosure Regarding Foreign Jurisdictions",
    "item10": "Directors, Executive Officers and Corporate Governance",
    "item11": "Executive Compensation",
    "item12": "Security Ownership of Certain Beneficial Owners",
    "item13": "Certain Relationships and Related Transactions",
    "item14": "Principal Accounting Fees and Services",
    "item15": "Exhibits, Financial Statement Schedules"
  }
}
```

**8-K Specific**:
```json
{
  "form_type": "8-K",
  "event_date": "2024-07-30",
  "items_reported": [
    {
      "item_number": "2.02",
      "item_name": "Results of Operations and Financial Condition",
      "content": "..."
    }
  ]
}
```

---

## 5. Implementation Plan

### 5.1 Phase 1: Foundation (Week 1-2)

**Week 1: Infrastructure Setup**
- [ ] Create AWS account, configure IAM roles
- [ ] Set up VPC, security groups (if needed)
- [ ] Create S3 buckets with lifecycle policies
- [ ] Deploy DynamoDB tables with indexes
- [ ] Set up RDS PostgreSQL instance
- [ ] Configure CloudWatch log groups

**Week 2: Core Ingestion**
- [ ] Implement RSS poller Lambda
- [ ] Create deduplication service
- [ ] Deploy SQS queues (priority + standard)
- [ ] Implement basic downloader (Lambda only)
- [ ] Test end-to-end: RSS → Queue → Download → S3

**Success Criteria**:
- Successfully poll RSS feeds every 5 minutes
- Download 100 test filings to S3
- Zero data loss, all filings in audit log

---

### 5.2 Phase 2: Extraction Pipeline (Week 3-4)

**Week 3: Extraction Components**
- [ ] Build extraction Docker images
- [ ] Deploy ECS cluster with Fargate
- [ ] Implement HTML parser
- [ ] Implement table extractor
- [ ] Implement metadata extractor
- [ ] Create Step Functions workflow

**Week 4: Storage & Integration**
- [ ] Connect extractors to DynamoDB
- [ ] Set up S3 data lake with partitioning
- [ ] Configure Glue crawler
- [ ] Implement section parser
- [ ] Test extraction on 50 filings of each major type

**Success Criteria**:
- Extract structured data from 10-K, 10-Q, 8-K
- Store results in all three storage layers
- Query data via Athena successfully

---

### 5.3 Phase 3: Reliability & Scale (Week 5-6)

**Week 5: Reliability**
- [ ] Implement DLQ handling
- [ ] Build reconciliation job
- [ ] Add retry logic to all components
- [ ] Deploy circuit breakers
- [ ] Configure CloudWatch alarms

**Week 6: Optimization**
- [ ] Implement ECS auto-scaling
- [ ] Optimize Lambda memory/timeout
- [ ] Add caching where appropriate
- [ ] Performance testing: 1000 filings/day
- [ ] Tune RDS queries, add indexes

**Success Criteria**:
- Process 1000 filings with <5% error rate
- Reconciliation detects and fixes gaps
- All alarms functioning correctly

---

### 5.4 Phase 4: Production Readiness (Week 7-8)

**Week 7: Monitoring & Ops**
- [ ] Create CloudWatch dashboards
- [ ] Set up SNS notifications
- [ ] Document runbooks for common issues
- [ ] Implement daily/weekly reports
- [ ] Load testing: Simulate high volume days

**Week 8: Documentation & Handoff**
- [ ] Complete API documentation
- [ ] Write operational procedures
- [ ] Create troubleshooting guide
- [ ] Final testing with 30-day backfill
- [ ] Go-live checklist

**Success Criteria**:
- 99% availability over 7-day test period
- All filings from 30-day period processed
- Documentation complete
- Operational team trained

---

## 6. Cost Analysis

### 6.1 AWS Free Tier (First 12 Months)

**Included Services**:
- **Lambda**: 1M requests/month, 400K GB-seconds compute
- **S3**: 5 GB storage, 20K GET, 2K PUT requests
- **RDS**: 750 hours/month db.t3.micro, 20GB storage
- **DynamoDB**: 25 GB storage, 25 WCU, 25 RCU
- **CloudWatch**: 10 custom metrics, 5GB logs
- **SNS**: 1,000 notifications
- **SQS**: 1M requests

### 6.2 Expected Monthly Costs (After Free Tier)

**Assumptions**:
- 30,000 filings/month (~1,000/day)
- Average filing size: 2 MB
- Total monthly data: ~60 GB raw + 20 GB structured
- 90 days retention in Standard storage

**Cost Breakdown**:

| Service | Usage | Monthly Cost |
|---------|-------|--------------|
| S3 (Standard) | 100 GB storage | $2.30 |
| S3 (Intelligent-Tiering) | 200 GB | $4.10 |
| S3 Requests | 100K PUT, 500K GET | $1.50 |
| Lambda | 3M invocations, 1M GB-sec | $18.35 |
| ECS Fargate | 500 task-hours/month | $20.00 |
| RDS (db.t3.micro) | 750 hours | $0 (free tier) |
| DynamoDB | 50 GB, 100 WCU, 100 RCU | $35.00 |
| Step Functions | 100K transitions | $2.50 |
| CloudWatch | Logs, metrics | $10.00 |
| Data Transfer | 50 GB out | $4.50 |
| **Total** | | **~$98/month** |

**Cost Optimization Tips**:
1. Use S3 Intelligent-Tiering for automatic cost optimization
2. Implement S3 Select to reduce data transfer
3. Use Fargate Spot for 70% discount on compute
4. Compress files before S3 upload
5. Use DynamoDB on-demand if usage is unpredictable
6. Set up AWS Budgets with alerts at $50, $75, $100

**Student Tier Options**:
- **AWS Educate**: $100-200/year in credits
- **GitHub Student Pack**: Often includes AWS credits
- **AWS Free Tier**: First 12 months free for many services

---

## 7. Deployment Guide

### 7.1 Prerequisites

**Required Tools**:
```bash
# Install AWS CLI
pip install awscli

# Install AWS SAM CLI
pip install aws-sam-cli

# Install Terraform (optional, for IaC)
brew install terraform

# Install Docker
# https://docs.docker.com/get-docker/
```

**AWS Configuration**:
```bash
aws configure
# Enter: Access Key, Secret Key, Region (us-east-1), Output format (json)
```

### 7.2 Infrastructure as Code

**Using AWS SAM** (`template.yaml`):
```yaml
AWSTemplateFormatVersion: '2010-09-09'
Transform: AWS::Serverless-2016-10-31
Description: EDGAR Data Gathering System

Parameters:
  Environment:
    Type: String
    Default: dev
    AllowedValues: [dev, prod]

Resources:
  # S3 Buckets
  EdgarRawBucket:
    Type: AWS::S3::Bucket
    Properties:
      BucketName: !Sub edgar-raw-filings-${Environment}
      VersioningConfiguration:
        Status: Enabled
      LifecycleConfiguration:
        Rules:
          - Id: TransitionToIA
            Status: Enabled
            Transitions:
              - StorageClass: INTELLIGENT_TIERING
                TransitionInDays: 90

  # DynamoDB Tables
  FilingsSeenTable:
    Type: AWS::DynamoDB::Table
    Properties:
      TableName: edgar-filings-seen
      BillingMode: PAY_PER_REQUEST
      AttributeDefinitions:
        - AttributeName: accession_number
          AttributeType: S
        - AttributeName: cik
          AttributeType: S
        - AttributeName: filing_date
          AttributeType: S
      KeySchema:
        - AttributeName: accession_number
          KeyType: HASH
      GlobalSecondaryIndexes:
        - IndexName: cik-filing_date-index
          KeySchema:
            - AttributeName: cik
              KeyType: HASH
            - AttributeName: filing_date
              KeyType: RANGE
          Projection:
            ProjectionType: ALL

  # Lambda Functions
  RSSPollerFunction:
    Type: AWS::Serverless::Function
    Properties:
      FunctionName: edgar-rss-poller
      Runtime: python3.11
      Handler: rss_poller.lambda_handler
      CodeUri: ./src/lambda/rss_poller/
      Timeout: 300
      MemorySize: 512
      Environment:
        Variables:
          DEDUP_TABLE: !Ref FilingsSeenTable
          PRIORITY_QUEUE_URL: !Ref PriorityQueue
          STANDARD_QUEUE_URL: !Ref StandardQueue
      Events:
        ScheduleRule:
          Type: Schedule
          Properties:
            Schedule: rate(5 minutes)
      Policies:
        - DynamoDBCrudPolicy:
            TableName: !Ref FilingsSeenTable
        - SQSSendMessagePolicy:
            QueueName: !GetAtt PriorityQueue.QueueName

  # SQS Queues
  PriorityQueue:
    Type: AWS::SQS::Queue
    Properties:
      QueueName: edgar-priority-filings.fifo
      FifoQueue: true
      ContentBasedDeduplication: true
      VisibilityTimeout: 900
      MessageRetentionPeriod: 1209600
      RedrivePolicy:
        deadLetterTargetArn: !GetAtt DeadLetterQueue.Arn
        maxReceiveCount: 3

  StandardQueue:
    Type: AWS::SQS::Queue
    Properties:
      QueueName: edgar-standard-filings.fifo
      FifoQueue: true
      ContentBasedDeduplication: true
      VisibilityTimeout: 1800
      MessageRetentionPeriod: 1209600
      RedrivePolicy:
        deadLetterTargetArn: !GetAtt DeadLetterQueue.Arn
        maxReceiveCount: 3

  DeadLetterQueue:
    Type: AWS::SQS::Queue
    Properties:
      QueueName: edgar-dlq.fifo
      FifoQueue: true
      MessageRetentionPeriod: 1209600

  # RDS Instance
  EdgarDatabase:
    Type: AWS::RDS::DBInstance
    Properties:
      DBInstanceIdentifier: edgar-metadata-db
      Engine: postgres
      EngineVersion: '15.3'
      DBInstanceClass: db.t3.micro
      AllocatedStorage: 20
      StorageType: gp2
      MasterUsername: edgar_admin
      MasterUserPassword: !Ref DBPassword
      BackupRetentionPeriod: 7
      PreferredBackupWindow: "03:00-04:00"
      PreferredMaintenanceWindow: "sun:04:00-sun:05:00"

Outputs:
  RawBucketName:
    Value: !Ref EdgarRawBucket
  PriorityQueueURL:
    Value: !Ref PriorityQueue
  DatabaseEndpoint:
    Value: !GetAtt EdgarDatabase.Endpoint.Address
```

**Deploy with SAM**:
```bash
# Build
sam build

# Deploy (first time)
sam deploy --guided

# Deploy updates
sam deploy
```

---

### 7.3 Application Code Structure

**Repository Organization**:
```
edgar-pipeline/
├── infrastructure/
│   ├── sam-template.yaml
│   ├── terraform/
│   └── cloudformation/
├── src/
│   ├── lambda/
│   │   ├── rss_poller/
│   │   │   ├── rss_poller.py
│   │   │   ├── requirements.txt
│   │   │   └── tests/
│   │   ├── downloader/
│   │   ├── orchestrator/
│   │   └── reconciliation/
│   ├── containers/
│   │   ├── html_parser/
│   │   │   ├── Dockerfile
│   │   │   ├── parser.py
│   │   │   ├── requirements.txt
│   │   │   └── tests/
│   │   ├── table_extractor/
│   │   ├── section_parser/
│   │   └── metadata_extractor/
│   ├── step_functions/
│   │   └── extraction_workflow.json
│   └── shared/
│       ├── utils.py
│       ├── sec_api.py
│       └── storage.py
├── sql/
│   ├── schema.sql
│   ├── migrations/
│   └── queries/
├── tests/
│   ├── integration/
│   └── e2e/
├── docs/
│   ├── architecture.md
│   ├── operations.md
│   └── api.md
├── scripts/
│   ├── deploy.sh
│   ├── backfill.py
│   └── monitoring.py
├── requirements.txt
├── README.md
└── .gitignore
```

---

## 8. Operational Procedures

### 8.1 Daily Operations

**Morning Checks** (5 minutes):
```bash
# Check yesterday's ingestion
python scripts/daily_check.py --date yesterday

# Review CloudWatch dashboard
# Check for alarms

# Verify reconciliation ran
aws s3 ls s3://edgar-raw-filings/reconciliation/reports/ | tail -1
```

**Weekly Tasks**:
- Review DLQ entries, investigate patterns
- Check RDS disk usage, vacuum if needed
- Review cost reports, adjust if over budget
- Update documentation with any issues encountered

---

### 8.2 Troubleshooting Guide

**Issue: Filings Missing from System**

**Diagnosis**:
```sql
-- Check reconciliation results
SELECT * FROM reconciliation_runs 
ORDER BY run_date DESC LIMIT 7;

-- Find specific missing filing
SELECT * FROM filings 
WHERE accession_number = '0001193125-24-123456';

-- Check audit log
SELECT * FROM audit_log 
WHERE accession_number = '0001193125-24-123456' 
ORDER BY event_timestamp DESC;
```

**Resolution**:
1. Check if in DLQ: `aws sqs receive-message --queue-url <DLQ_URL>`
2. Manual reprocess: `python scripts/reprocess_filing.py --accession 0001193125-24-123456`
3. If not in system at all: Check RSS feed logs, may need manual download

---

**Issue: High Processing Latency**

**Diagnosis**:
```sql
-- Check average processing times
SELECT 
    form_type,
    AVG(processing_duration_seconds) as avg_duration,
    MAX(processing_duration_seconds) as max_duration,
    COUNT(*) as count
FROM processing_status
WHERE extraction_timestamp > NOW() - INTERVAL '24 hours'
GROUP BY form_type
ORDER BY avg_duration DESC;
```

**Resolution**:
1. Check ECS cluster: Is auto-scaling working?
2. Check SQS queue depth: Is backlog building?
3. Increase ECS task count temporarily
4. Review recent code changes for performance regressions

---

**Issue: DynamoDB Throttling**

**Diagnosis**:
- CloudWatch metric: `ThrottledRequests` > 0
- Error logs: "ProvisionedThroughputExceededException"

**Resolution**:
1. Check current WCU/RCU usage
2. Temporarily increase capacity
3. Switch to on-demand billing mode if unpredictable
4. Review access patterns, add caching layer
5. Implement exponential backoff in code

---

### 8.3 Disaster Recovery

**Backup Strategy**:
- **RDS**: Automated daily snapshots (7-day retention)
- **S3**: Versioning enabled, cross-region replication (for production)
- **DynamoDB**: Point-in-time recovery enabled

**Recovery Procedures**:

**Scenario 1: Accidental Data Deletion**
```bash
# Restore RDS from snapshot
aws rds restore-db-instance-from-db-snapshot \
  --db-instance-identifier edgar-metadata-db-restored \
  --db-snapshot-identifier snapshot-20240801

# Restore S3 objects
aws s3api list-object-versions --bucket edgar-raw-filings
aws s3api restore-object --bucket edgar-raw-filings --key <object_key> --version-id <version_id>
```

**Scenario 2: Complete System Failure**
1. Deploy infrastructure from IaC templates
2. Restore RDS from latest snapshot
3. Re-run reconciliation for last 7 days
4. Verify data integrity with spot checks

---

## 9. Future Enhancements

### 9.1 Phase 5: Advanced Features (Months 3-6)

**NLP Integration**:
- Sentiment analysis on MD&A sections
- Named entity recognition for companies, people
- Topic modeling across filings
- Automated summarization

**RAG System**:
- Vector embeddings for all sections (OpenAI Ada-002)
- Vector database: Pinecone or Weaviate
- Semantic search API
- Question-answering interface

**Knowledge Graph**:
- Neo4j graph database
- Entity relationships: Company → Subsidiary, Executive → Company
- Event relationships: Filing → Risk Factor, Company → Legal Proceeding
- Graph query API (Cypher)

---

### 9.2 Scalability Improvements

**When to Scale**:
- S3 storage >500 GB: Move to tiered storage
- RDS >80% CPU: Upgrade to db.t3.small or read replicas
- DynamoDB throttling: Switch to on-demand or provision higher capacity
- Processing latency >1 hour: Add more ECS tasks, optimize parsers

**Long-Term Architecture**:
- Multi-region deployment for HA
- Separate data lakes by year for cost management
- Real-time streaming with Kinesis
- Machine learning pipeline for automated classification

---

## 10. Summary & Next Steps

### 10.1 System Capabilities

**What This System Provides**:
✅ Real-time ingestion of all SEC filings (<5 min latency)
✅ Complete data retention with industry-standard organization
✅ Structured extraction of text, tables, and metadata
✅ Three-layer storage: relational, document, data lake
✅ Guaranteed reliability with audit, reconciliation, retry
✅ Ready for NLP, RAG, and knowledge graph applications
✅ Scalable from free tier to production workloads

### 10.2 Implementation Checklist

**Before You Start**:
- [ ] Create AWS account with billing alerts
- [ ] Set up GitHub repository
- [ ] Install required tools (AWS CLI, SAM, Docker)
- [ ] Read SEC EDGAR usage guidelines
- [ ] Prepare User-Agent string with your email

**Immediate Next Steps**:
1. Deploy Phase 1 infrastructure (S3, DynamoDB, SQS)
2. Implement RSS poller and test with live feeds
3. Build downloader, test with 100 filings
4. Verify data lands correctly in S3
5. Set up basic CloudWatch monitoring

**Success Metrics (First Month)**:
- 100% of filings discovered via RSS
- >95% download success rate
- <10 minute average processing time
- Zero data loss confirmed by reconciliation
- Staying within $50/month budget

---

## Appendix A: Recommended Libraries

**Python Dependencies** (`requirements.txt`):
```txt
# SEC Data Access
sec-edgar-downloader==5.0.2
edgartools==2.25.0
sec-api==1.0.17

# Web Requests
requests==2.31.0
requests-ratelimiter==0.5.0
feedparser==6.0.11

# HTML/XML Parsing
beautifulsoup4==4.12.3
lxml==5.2.1
html5lib==1.1

# PDF Processing
PyPDF2==3.0.1
pdfplumber==0.11.0

# Table Extraction
pandas==2.2.1
camelot-py[cv]==0.11.0
tabula-py==2.9.0

# Data Storage
boto3==1.34.90
psycopg2-binary==2.9.9
pymongo==4.6.3

# AWS SDK
aws-lambda-powertools==2.37.0

# Testing
pytest==8.1.1
moto==5.0.5
```

---

## Appendix B: SEC EDGAR API Reference

**Base URLs**:
```
Main site: https://www.sec.gov
Archives: https://www.sec.gov/Archives/edgar/data/
RSS feeds: https://www.sec.gov/cgi-bin/browse-edgar
Daily index: https://www.sec.gov/Archives/edgar/daily-index/
Company search: https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=<CIK>
```

**Rate Limits**:
- Maximum 10 requests per second
- Must include User-Agent with identity
- Excessive requests may result in IP ban

**User-Agent Format**:
```
User-Agent: YourName YourEmail@university.edu (University Research Project)
```

---

## Appendix C: SQL Query Examples

**Query 1: Recent Filings by Company**
```sql
SELECT 
    f.accession_number,
    f.form_type,
    f.filing_date,
    f.primary_document,
    c.company_name,
    c.ticker
FROM filings f
JOIN companies c ON f.cik = c.cik
WHERE c.cik = '0000789019'
ORDER BY f.filing_date DESC
LIMIT 10;
```

**Query 2: Processing Status Summary**
```sql
SELECT 
    form_type,
    COUNT(*) as total_filings,
    SUM(CASE WHEN extraction_status = 'completed' THEN 1 ELSE 0 END) as extracted,
    SUM(CASE WHEN extraction_status = 'failed' THEN 1 ELSE 0 END) as failed,
    AVG(processing_duration_seconds) as avg_duration
FROM filings f
JOIN processing_status ps ON f.accession_number = ps.accession_number
WHERE f.filing_date >= CURRENT_DATE - INTERVAL '7 days'
GROUP BY form_type
ORDER BY total_filings DESC;
```

**Query 3: Companies with Most Filings**
```sql
SELECT 
    c.cik,
    c.company_name,
    c.ticker,
    COUNT(f.accession_number) as filing_count,
    MAX(f.filing_date) as latest_filing
FROM companies c
JOIN filings f ON c.cik = f.cik
WHERE f.filing_date >= '2024-01-01'
GROUP BY c.cik, c.company_name, c.ticker
ORDER BY filing_count DESC
LIMIT 20;
```

---

## Appendix D: Contact & Support

**SEC EDGAR Support**:
- Email: webmaster@sec.gov
- User Guide: https://www.sec.gov/edgar/searchedgar/accessing-edgar-data.htm

**AWS Support**:
- Free tier limits: https://aws.amazon.com/free/
- Documentation: https://docs.aws.amazon.com/

**Community Resources**:
- SEC EDGAR API discussions: r/algotrading, r/datasets
- AWS Community: https://repost.aws/

---

**Document Version**: 1.0  
**Last Updated**: 2024-08-01  
**Author**: System Design Team  
**Status**: Ready for Implementation