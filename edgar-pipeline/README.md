# EDGAR Pipeline

Automated SEC EDGAR filing ingestion and extraction system.

## Project Structure

```
edgar-pipeline/
├── cdk/                          # AWS CDK infrastructure (Python)
│   ├── app.py                    # CDK app entry point
│   ├── cdk.json                  # CDK configuration
│   ├── requirements.txt          # Python dependencies
│   └── stacks/
│       ├── storage_stack.py      # S3, DynamoDB
│       ├── database_stack.py     # RDS PostgreSQL
│       ├── queue_stack.py        # SQS queues
│       ├── iam_stack.py          # IAM roles/policies
│       └── monitoring_stack.py   # CloudWatch
│
├── lambdas/                      # Lambda source code
│   └── go/                       # Go Lambda functions
│
├── extractors/                   # ECS task source code
│   └── rust/                     # Rust extraction tasks
│
└── README.md
```

## Prerequisites

- Go 1.21+
- Rust 1.75+
- Python 3.11+
- Node.js 18+
- AWS CLI configured
- AWS CDK CLI

## Setup

1. **Create Python virtual environment:**
   ```bash
   cd cdk
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

2. **Bootstrap CDK (first time only):**
   ```bash
   cdk bootstrap
   ```

3. **Deploy infrastructure:**
   ```bash
   cdk deploy --all
   ```

## Configuration

- **Region:** us-east-1
- **User-Agent:** Vishal vab5296@psu.edu

## Stacks

| Stack | Resources |
|-------|-----------|
| EdgarStorageStack | S3 buckets, DynamoDB tables |
| EdgarQueueStack | SQS FIFO queues |
| EdgarDatabaseStack | RDS PostgreSQL |
| EdgarIamStack | IAM roles and policies |
| EdgarMonitoringStack | CloudWatch log groups |
