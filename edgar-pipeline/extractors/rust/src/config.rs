//! Configuration module for the EDGAR Extractor

use std::env;

/// Configuration for the extraction service
#[derive(Debug, Clone)]
pub struct Config {
    /// AWS Region
    pub aws_region: String,

    /// S3 bucket for raw filings
    pub raw_bucket: String,

    /// S3 bucket for structured data (Parquet)
    pub structured_bucket: String,

    /// DynamoDB table for extracted content
    pub content_table: String,

    /// DynamoDB table for filing status
    pub dedup_table: String,

    /// Maximum concurrent extractions
    pub max_concurrency: usize,
}

impl Config {
    /// Load configuration from environment variables
    pub fn from_env() -> Self {
        Self {
            aws_region: env::var("AWS_REGION").unwrap_or_else(|_| "us-east-1".to_string()),
            raw_bucket: env::var("RAW_BUCKET_NAME").expect("RAW_BUCKET_NAME must be set"),
            structured_bucket: env::var("STRUCTURED_BUCKET_NAME")
                .expect("STRUCTURED_BUCKET_NAME must be set"),
            content_table: env::var("CONTENT_TABLE_NAME")
                .unwrap_or_else(|_| "edgar-extracted-content".to_string()),
            dedup_table: env::var("DEDUP_TABLE_NAME")
                .unwrap_or_else(|_| "edgar-filings-seen".to_string()),
            max_concurrency: env::var("MAX_CONCURRENCY")
                .ok()
                .and_then(|v| v.parse().ok())
                .unwrap_or(4),
        }
    }

    /// Create a test configuration
    #[cfg(test)]
    pub fn test_config() -> Self {
        Self {
            aws_region: "us-east-1".to_string(),
            raw_bucket: "test-raw-bucket".to_string(),
            structured_bucket: "test-structured-bucket".to_string(),
            content_table: "test-content-table".to_string(),
            dedup_table: "test-dedup-table".to_string(),
            max_concurrency: 2,
        }
    }
}
