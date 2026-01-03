"""
Storage Stack - S3 Buckets and DynamoDB Tables
"""
from aws_cdk import (
    Stack,
    RemovalPolicy,
    Duration,
    aws_s3 as s3,
    aws_dynamodb as dynamodb,
    CfnOutput,
)
from constructs import Construct


class StorageStack(Stack):
    """Creates S3 buckets and DynamoDB tables for EDGAR pipeline."""

    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # =====================
        # S3 BUCKETS
        # =====================

        # Raw Filings Bucket - stores original SEC filings
        self.raw_bucket = s3.Bucket(
            self,
            "RawFilingsBucket",
            bucket_name=f"edgar-raw-filings-{self.account}",
            versioned=False,
            encryption=s3.BucketEncryption.S3_MANAGED,
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            removal_policy=RemovalPolicy.RETAIN,  # Never delete data
            lifecycle_rules=[
                s3.LifecycleRule(
                    id="TransitionToIntelligentTiering",
                    enabled=True,
                    transitions=[
                        s3.Transition(
                            storage_class=s3.StorageClass.INTELLIGENT_TIERING,
                            transition_after=Duration.days(90),
                        )
                    ],
                )
            ],
        )

        # Structured Data Bucket - stores Parquet files for analytics
        self.structured_bucket = s3.Bucket(
            self,
            "StructuredDataBucket",
            bucket_name=f"edgar-structured-data-{self.account}",
            versioned=False,
            encryption=s3.BucketEncryption.S3_MANAGED,
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            removal_policy=RemovalPolicy.RETAIN,
        )

        # DLQ Archive Bucket - stores failed processing records
        self.dlq_bucket = s3.Bucket(
            self,
            "DlqArchiveBucket",
            bucket_name=f"edgar-dlq-archive-{self.account}",
            versioned=False,
            encryption=s3.BucketEncryption.S3_MANAGED,
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            removal_policy=RemovalPolicy.RETAIN,
        )

        # =====================
        # DYNAMODB TABLES
        # =====================

        # Deduplication Table - tracks all seen filings
        self.dedup_table = dynamodb.Table(
            self,
            "DeduplicationTable",
            table_name="edgar-filings-seen",
            partition_key=dynamodb.Attribute(
                name="accession_number",
                type=dynamodb.AttributeType.STRING,
            ),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,  # Free tier friendly
            removal_policy=RemovalPolicy.RETAIN,
            point_in_time_recovery_specification=dynamodb.PointInTimeRecoverySpecification(
                point_in_time_recovery_enabled=True
            ),
        )

        # Add GSI for querying by CIK and filing date
        self.dedup_table.add_global_secondary_index(
            index_name="cik-filing_date-index",
            partition_key=dynamodb.Attribute(
                name="cik",
                type=dynamodb.AttributeType.STRING,
            ),
            sort_key=dynamodb.Attribute(
                name="filing_date",
                type=dynamodb.AttributeType.STRING,
            ),
        )

        # Add GSI for querying by processing status
        self.dedup_table.add_global_secondary_index(
            index_name="processing_status-index",
            partition_key=dynamodb.Attribute(
                name="processing_status",
                type=dynamodb.AttributeType.STRING,
            ),
        )

        # Download Audit Table - tracks all download attempts
        self.audit_table = dynamodb.Table(
            self,
            "DownloadAuditTable",
            table_name="edgar-download-audit",
            partition_key=dynamodb.Attribute(
                name="accession_number",
                type=dynamodb.AttributeType.STRING,
            ),
            sort_key=dynamodb.Attribute(
                name="attempt_timestamp",
                type=dynamodb.AttributeType.NUMBER,
            ),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            removal_policy=RemovalPolicy.RETAIN,
        )

        # Extracted Content Table - stores parsed document content
        self.content_table = dynamodb.Table(
            self,
            "ExtractedContentTable",
            table_name="edgar-extracted-content",
            partition_key=dynamodb.Attribute(
                name="accession_number",
                type=dynamodb.AttributeType.STRING,
            ),
            sort_key=dynamodb.Attribute(
                name="content_key",  # Format: content_type#content_id
                type=dynamodb.AttributeType.STRING,
            ),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            removal_policy=RemovalPolicy.RETAIN,
        )

        # Add GSI for querying by CIK
        self.content_table.add_global_secondary_index(
            index_name="cik-extraction_timestamp-index",
            partition_key=dynamodb.Attribute(
                name="cik",
                type=dynamodb.AttributeType.STRING,
            ),
            sort_key=dynamodb.Attribute(
                name="extraction_timestamp",
                type=dynamodb.AttributeType.NUMBER,
            ),
        )

        # Add GSI for querying by form type
        self.content_table.add_global_secondary_index(
            index_name="form_type-extraction_timestamp-index",
            partition_key=dynamodb.Attribute(
                name="form_type",
                type=dynamodb.AttributeType.STRING,
            ),
            sort_key=dynamodb.Attribute(
                name="extraction_timestamp",
                type=dynamodb.AttributeType.NUMBER,
            ),
        )

        # =====================
        # OUTPUTS
        # =====================
        CfnOutput(self, "RawBucketName", value=self.raw_bucket.bucket_name)
        CfnOutput(self, "StructuredBucketName", value=self.structured_bucket.bucket_name)
        CfnOutput(self, "DlqBucketName", value=self.dlq_bucket.bucket_name)
        CfnOutput(self, "DedupTableName", value=self.dedup_table.table_name)
        CfnOutput(self, "AuditTableName", value=self.audit_table.table_name)
        CfnOutput(self, "ContentTableName", value=self.content_table.table_name)
