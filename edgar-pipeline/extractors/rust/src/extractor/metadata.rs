//! Metadata extractor for SEC filings

use crate::models::{Address, Exhibit, FilingMetadata};
use lazy_static::lazy_static;
use regex::Regex;

lazy_static! {
    /// Pattern for extracting CIK
    static ref CIK_PATTERN: Regex = Regex::new(r"(?i)CENTRAL\s+INDEX\s+KEY:\s*(\d+)").unwrap();

    /// Pattern for extracting company name
    static ref COMPANY_PATTERN: Regex = Regex::new(r"(?i)COMPANY\s+CONFORMED\s+NAME:\s*(.+)").unwrap();

    /// Pattern for extracting form type
    static ref FORM_TYPE_PATTERN: Regex = Regex::new(r"(?i)FORM\s+TYPE:\s*(.+)").unwrap();

    /// Pattern for extracting filing date
    static ref FILING_DATE_PATTERN: Regex = Regex::new(r"(?i)FILED\s+AS\s+OF\s+DATE:\s*(\d{8})").unwrap();

    /// Pattern for extracting fiscal year end
    static ref FISCAL_YEAR_PATTERN: Regex = Regex::new(r"(?i)FISCAL\s+YEAR\s+END:\s*(\d{4})").unwrap();

    /// Pattern for extracting SIC code
    static ref SIC_PATTERN: Regex = Regex::new(r"(?i)STANDARD\s+INDUSTRIAL\s+CLASSIFICATION:\s*.*\[(\d{4})\]").unwrap();

    /// Pattern for extracting state of incorporation
    static ref STATE_PATTERN: Regex = Regex::new(r"(?i)STATE\s+OF\s+INCORPORATION:\s*(\w+)").unwrap();

    /// Pattern for extracting period of report
    static ref PERIOD_PATTERN: Regex = Regex::new(r"(?i)CONFORMED\s+PERIOD\s+OF\s+REPORT:\s*(\d{8})").unwrap();

    /// Pattern for extracting exhibit information
    static ref EXHIBIT_PATTERN: Regex = Regex::new(
        r"(?i)EX-(\d+(?:\.\d+)?)\s+(\d+)\s+(\S+\.(?:htm|txt|xml))"
    ).unwrap();
}

/// Extractor for filing metadata from SGML/header sections
pub struct MetadataExtractor;

impl MetadataExtractor {
    /// Extract metadata from the filing header text
    pub fn extract(header_text: &str) -> FilingMetadata {
        let mut metadata = FilingMetadata::default();

        // Extract fiscal year end
        if let Some(caps) = FISCAL_YEAR_PATTERN.captures(header_text) {
            metadata.fiscal_year_end = caps.get(1).map(|m| m.as_str().to_string());
        }

        // Extract SIC code
        if let Some(caps) = SIC_PATTERN.captures(header_text) {
            metadata.sic_code = caps.get(1).map(|m| m.as_str().to_string());
        }

        // Extract state of incorporation
        if let Some(caps) = STATE_PATTERN.captures(header_text) {
            metadata.state_of_incorporation = caps.get(1).map(|m| m.as_str().to_string());
        }

        // Extract period of report
        if let Some(caps) = PERIOD_PATTERN.captures(header_text) {
            metadata.period_of_report = caps.get(1).map(|m| Self::format_date(m.as_str()));
        }

        // Extract business address
        metadata.business_address = Self::extract_address(header_text, "BUSINESS ADDRESS");

        // Extract exhibits
        metadata.exhibits = Self::extract_exhibits(header_text);
        metadata.document_count = metadata.exhibits.len();

        metadata
    }

    /// Extract CIK from header
    pub fn extract_cik(header_text: &str) -> Option<String> {
        CIK_PATTERN
            .captures(header_text)
            .and_then(|caps| caps.get(1))
            .map(|m| m.as_str().to_string())
    }

    /// Extract company name from header
    pub fn extract_company_name(header_text: &str) -> Option<String> {
        COMPANY_PATTERN
            .captures(header_text)
            .and_then(|caps| caps.get(1))
            .map(|m| m.as_str().trim().to_string())
    }

    /// Extract form type from header
    pub fn extract_form_type(header_text: &str) -> Option<String> {
        FORM_TYPE_PATTERN
            .captures(header_text)
            .and_then(|caps| caps.get(1))
            .map(|m| m.as_str().trim().to_string())
    }

    /// Extract filing date from header (returns YYYY-MM-DD format)
    pub fn extract_filing_date(header_text: &str) -> Option<String> {
        FILING_DATE_PATTERN
            .captures(header_text)
            .and_then(|caps| caps.get(1))
            .map(|m| Self::format_date(m.as_str()))
    }

    /// Format YYYYMMDD to YYYY-MM-DD
    fn format_date(date: &str) -> String {
        if date.len() == 8 {
            format!("{}-{}-{}", &date[0..4], &date[4..6], &date[6..8])
        } else {
            date.to_string()
        }
    }

    /// Extract address from header
    fn extract_address(header_text: &str, address_type: &str) -> Option<Address> {
        // Look for the address section
        let start = header_text.find(address_type)?;
        let section = &header_text[start..];

        // Find the end of the address section (next major section or 500 chars)
        let end = section
            .find("MAIL ADDRESS")
            .or_else(|| section.find("FORMER COMPANY"))
            .unwrap_or(500.min(section.len()));

        let address_section = &section[..end];

        let street1 = Self::extract_line(address_section, "STREET 1:");
        let street2 = Self::extract_line(address_section, "STREET 2:");
        let city = Self::extract_line(address_section, "CITY:");
        let state = Self::extract_line(address_section, "STATE:");
        let zip = Self::extract_line(address_section, "ZIP:");

        if street1.is_some() || city.is_some() {
            Some(Address {
                street1,
                street2,
                city,
                state,
                zip,
            })
        } else {
            None
        }
    }

    /// Extract a single line value
    fn extract_line(text: &str, prefix: &str) -> Option<String> {
        text.lines()
            .find(|line| line.contains(prefix))
            .map(|line| {
                line.split(prefix)
                    .nth(1)
                    .map(|s| s.trim().to_string())
                    .unwrap_or_default()
            })
    }

    /// Extract exhibit information
    fn extract_exhibits(header_text: &str) -> Vec<Exhibit> {
        let mut exhibits = Vec::new();

        for caps in EXHIBIT_PATTERN.captures_iter(header_text) {
            let number = caps.get(1).map(|m| m.as_str().to_string()).unwrap_or_default();
            let filename = caps.get(3).map(|m| m.as_str().to_string()).unwrap_or_default();

            exhibits.push(Exhibit {
                number,
                description: String::new(), // Would need additional parsing
                filename,
                doc_type: None,
            });
        }

        exhibits
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_extract_cik() {
        let text = "CENTRAL INDEX KEY: 0000320193";
        assert_eq!(
            MetadataExtractor::extract_cik(text),
            Some("0000320193".to_string())
        );
    }

    #[test]
    fn test_format_date() {
        assert_eq!(MetadataExtractor::format_date("20240102"), "2024-01-02");
    }
}
