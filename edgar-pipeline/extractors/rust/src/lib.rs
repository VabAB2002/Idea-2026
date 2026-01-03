//! EDGAR Filing Extractor
//!
//! A Rust service for extracting structured data from SEC EDGAR filings.

pub mod config;
pub mod extractor;
pub mod models;
pub mod parser;
pub mod storage;

pub use config::Config;
