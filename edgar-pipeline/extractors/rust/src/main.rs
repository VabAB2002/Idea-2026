//! EDGAR Filing Extractor - Main Entry Point
//!
//! This service extracts structured data from SEC EDGAR filings:
//! - Sections (Risk Factors, MD&A, Business, etc.)
//! - Tables (Balance Sheet, Income Statement, etc.)
//! - Metadata (CIK, company info, exhibits)
//!
//! Output is stored in DynamoDB and S3 (Parquet format).

use anyhow::{Context, Result};
use aws_config::BehaviorVersion;
use aws_sdk_dynamodb::Client as DynamoClient;
use aws_sdk_s3::Client as S3Client;
use clap::Parser;
use edgar_extractor::config::Config;
use edgar_extractor::parser::{HtmlParser, SectionParser, TableParser};
use edgar_extractor::storage::{DynamoDBStorage, ParquetWriter, S3Storage};
use tracing::{error, info, warn};
use tracing_subscriber::{layer::SubscriberExt, util::SubscriberInitExt};

/// CLI Arguments
#[derive(Parser, Debug)]
#[command(name = "edgar-extractor")]
#[command(about = "Extract structured data from SEC EDGAR filings")]
struct Args {
    /// Accession number to process
    #[arg(short, long)]
    accession_number: String,

    /// CIK of the filer
    #[arg(short, long)]
    cik: String,

    /// Form type (e.g., 10-K, 8-K)
    #[arg(short, long)]
    form_type: String,

    /// Local file path (for testing without S3)
    #[arg(long)]
    local_file: Option<String>,

    /// Dry run - don't write to storage
    #[arg(long, default_value = "false")]
    dry_run: bool,
}

#[tokio::main]
async fn main() -> Result<()> {
    // Initialize tracing
    tracing_subscriber::registry()
        .with(tracing_subscriber::EnvFilter::new(
            std::env::var("RUST_LOG").unwrap_or_else(|_| "info".to_string()),
        ))
        .with(tracing_subscriber::fmt::layer().json())
        .init();

    let args = Args::parse();

    info!(
        accession = %args.accession_number,
        cik = %args.cik,
        form_type = %args.form_type,
        "Starting extraction"
    );

    // Load configuration
    let config = if std::env::var("RAW_BUCKET_NAME").is_ok() {
        Config::from_env()
    } else {
        // Use test/default config for local development
        info!("Using default configuration for local development");
        Config {
            aws_region: "us-east-1".to_string(),
            raw_bucket: "edgar-raw-filings-114594328643".to_string(),
            structured_bucket: "edgar-structured-data-114594328643".to_string(),
            content_table: "edgar-extracted-content".to_string(),
            dedup_table: "edgar-filings-seen".to_string(),
            max_concurrency: 4,
        }
    };

    // Initialize AWS clients
    let aws_config = aws_config::defaults(BehaviorVersion::latest())
        .region(aws_config::Region::new(config.aws_region.clone()))
        .load()
        .await;

    let s3_client = S3Client::new(&aws_config);
    let dynamo_client = DynamoClient::new(&aws_config);

    let s3_storage = S3Storage::new(
        s3_client,
        config.raw_bucket.clone(),
        config.structured_bucket.clone(),
    );
    let dynamo_storage = DynamoDBStorage::new(
        dynamo_client,
        config.content_table.clone(),
        config.dedup_table.clone(),
    );

    // Get the filing content
    let html_content = if let Some(local_path) = &args.local_file {
        // Read from local file for testing
        std::fs::read_to_string(local_path)
            .with_context(|| format!("Failed to read local file: {}", local_path))?
    } else {
        // Download from S3
        let s3_key = format!(
            "filings/{}/{}/{}/",
            args.cik, args.form_type, args.accession_number
        );

        // List files and find the primary document
        let files = s3_storage
            .list_filing_files(&args.cik, &args.form_type, &args.accession_number)
            .await
            .context("Failed to list filing files")?;

        // Find the main HTML/HTM file
        let primary_file = files
            .iter()
            .find(|f| {
                let lower = f.to_lowercase();
                (lower.ends_with(".htm") || lower.ends_with(".html"))
                    && !lower.contains("index")
                    && !lower.contains("filing")
            })
            .or_else(|| files.iter().find(|f| f.ends_with(".htm")))
            .cloned();

        if let Some(file_key) = primary_file {
            info!(key = %file_key, "Downloading primary document");
            s3_storage
                .download_raw_text(&file_key)
                .await
                .context("Failed to download filing")?
        } else {
            warn!("No primary HTML document found, trying FilingSummary.xml");
            let summary_key = format!("{}FilingSummary.xml", s3_key);
            s3_storage
                .download_raw_text(&summary_key)
                .await
                .context("Failed to download FilingSummary.xml")?
        }
    };

    info!(
        content_length = html_content.len(),
        "Downloaded filing content"
    );

    // Initialize parsers
    let html_parser = HtmlParser::new();
    let section_parser = SectionParser::new();
    let table_parser = TableParser::new();

    // Extract full text
    let full_text = html_parser.extract_text(&html_content);
    info!(
        word_count = full_text.split_whitespace().count(),
        "Extracted full text"
    );

    // Extract sections
    let sections = section_parser.extract_sections(&html_content);
    info!(section_count = sections.len(), "Extracted sections");

    for section in &sections {
        info!(
            section_type = %section.section_type,
            word_count = section.word_count,
            "Found section"
        );
    }

    // Extract tables
    let tables = table_parser.extract_tables(&html_content);
    info!(table_count = tables.len(), "Extracted tables");

    let financial_tables: Vec<_> = tables
        .iter()
        .filter(|t| edgar_extractor::parser::TableParser::is_financial_table(t))
        .collect();
    info!(
        financial_table_count = financial_tables.len(),
        "Identified financial tables"
    );

    if args.dry_run {
        info!("Dry run - skipping storage");
        println!("\n=== Extraction Results ===");
        println!("Full text: {} words", full_text.split_whitespace().count());
        println!("Sections: {}", sections.len());
        for s in &sections {
            println!("  - {} ({} words)", s.section_type, s.word_count);
        }
        println!("Tables: {}", tables.len());
        println!("  - Financial: {}", financial_tables.len());
        return Ok(());
    }

    // Store to DynamoDB
    info!("Storing extracted content to DynamoDB");

    // Store full text
    dynamo_storage
        .store_full_text(&args.accession_number, &full_text)
        .await
        .context("Failed to store full text")?;

    // Store sections
    for section in &sections {
        dynamo_storage
            .store_section(&args.accession_number, section)
            .await
            .context("Failed to store section")?;
    }

    // Store tables
    for table in &tables {
        dynamo_storage
            .store_table(&args.accession_number, table)
            .await
            .context("Failed to store table")?;
    }

    // Write Parquet files to S3
    info!("Writing Parquet files to S3");

    if !sections.is_empty() {
        let sections_parquet = ParquetWriter::write_sections(
            &args.accession_number,
            &args.cik,
            &args.form_type,
            &sections,
        )?;
        let sections_key = ParquetWriter::sections_key(&args.form_type, &args.accession_number);
        s3_storage
            .upload_structured_file(&sections_key, sections_parquet, "application/octet-stream")
            .await
            .context("Failed to upload sections parquet")?;
        info!(key = %sections_key, "Uploaded sections Parquet");
    }

    if !tables.is_empty() {
        let tables_parquet = ParquetWriter::write_tables(
            &args.accession_number,
            &args.cik,
            &args.form_type,
            &tables,
        )?;
        let tables_key = ParquetWriter::tables_key(&args.form_type, &args.accession_number);
        s3_storage
            .upload_structured_file(&tables_key, tables_parquet, "application/octet-stream")
            .await
            .context("Failed to upload tables parquet")?;
        info!(key = %tables_key, "Uploaded tables Parquet");
    }

    // Update filing status
    dynamo_storage
        .update_filing_status(&args.accession_number, "extracted")
        .await
        .context("Failed to update filing status")?;

    info!(
        accession = %args.accession_number,
        sections = sections.len(),
        tables = tables.len(),
        "Extraction complete"
    );

    Ok(())
}
