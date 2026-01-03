//! Filing data structures

use chrono::{DateTime, Utc};
use serde::{Deserialize, Serialize};

/// Represents an SEC filing
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Filing {
    /// Unique accession number (e.g., "0001234567-24-000001")
    pub accession_number: String,

    /// Central Index Key (CIK) of the filer
    pub cik: String,

    /// Company name
    pub company_name: String,

    /// Form type (e.g., "10-K", "8-K", "10-Q")
    pub form_type: String,

    /// Filing date
    pub filing_date: String,

    /// S3 path to raw filing
    pub s3_path: String,

    /// Primary document filename
    pub primary_document: Option<String>,

    /// Filing metadata
    pub metadata: FilingMetadata,
}

/// Metadata extracted from filing
#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct FilingMetadata {
    /// Fiscal year end (e.g., "1231" for December 31)
    pub fiscal_year_end: Option<String>,

    /// Period of report
    pub period_of_report: Option<String>,

    /// State of incorporation
    pub state_of_incorporation: Option<String>,

    /// SIC code
    pub sic_code: Option<String>,

    /// Business address
    pub business_address: Option<Address>,

    /// List of exhibits
    pub exhibits: Vec<Exhibit>,

    /// Total document count
    pub document_count: usize,

    /// Extraction timestamp
    pub extracted_at: Option<DateTime<Utc>>,
}

/// Address structure
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Address {
    pub street1: Option<String>,
    pub street2: Option<String>,
    pub city: Option<String>,
    pub state: Option<String>,
    pub zip: Option<String>,
}

/// Exhibit information
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Exhibit {
    /// Exhibit number (e.g., "10.1", "21.1")
    pub number: String,

    /// Exhibit description
    pub description: String,

    /// Filename
    pub filename: String,

    /// Document type
    pub doc_type: Option<String>,
}

impl Filing {
    /// Create a new Filing from basic information
    pub fn new(
        accession_number: String,
        cik: String,
        company_name: String,
        form_type: String,
        filing_date: String,
        s3_path: String,
    ) -> Self {
        Self {
            accession_number,
            cik,
            company_name,
            form_type,
            filing_date,
            s3_path,
            primary_document: None,
            metadata: FilingMetadata::default(),
        }
    }

    /// Build S3 key for a document within this filing
    pub fn document_key(&self, filename: &str) -> String {
        format!("{}/{}", self.s3_path.trim_end_matches('/'), filename)
    }
}
