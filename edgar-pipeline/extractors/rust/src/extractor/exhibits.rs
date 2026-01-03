//! Exhibit extraction from SEC filings

use crate::models::Exhibit;
use lazy_static::lazy_static;
use regex::Regex;

lazy_static! {
    /// Pattern for exhibit references in text
    static ref EXHIBIT_REF_PATTERN: Regex = Regex::new(
        r"(?i)Exhibit\s+(\d+(?:\.\d+)?)\s*[-—:]\s*([^\n]+)"
    ).unwrap();
}

/// Extractor for exhibit information
pub struct ExhibitExtractor;

impl ExhibitExtractor {
    /// Extract exhibit references from document text
    pub fn extract_from_text(text: &str) -> Vec<Exhibit> {
        let mut exhibits = Vec::new();

        for caps in EXHIBIT_REF_PATTERN.captures_iter(text) {
            let number = caps.get(1).map(|m| m.as_str().to_string()).unwrap_or_default();
            let description = caps
                .get(2)
                .map(|m| m.as_str().trim().to_string())
                .unwrap_or_default();

            // Skip if we already have this exhibit
            if exhibits.iter().any(|e: &Exhibit| e.number == number) {
                continue;
            }

            let doc_type = Self::infer_doc_type(&description);

            exhibits.push(Exhibit {
                number,
                description,
                filename: String::new(),
                doc_type,
            });
        }

        exhibits
    }

    /// Infer document type from exhibit description
    fn infer_doc_type(description: &str) -> Option<String> {
        let lower = description.to_lowercase();

        if lower.contains("agreement") || lower.contains("contract") {
            Some("Agreement".to_string())
        } else if lower.contains("certificate") {
            Some("Certificate".to_string())
        } else if lower.contains("bylaws") {
            Some("Bylaws".to_string())
        } else if lower.contains("consent") {
            Some("Consent".to_string())
        } else if lower.contains("opinion") {
            Some("Legal Opinion".to_string())
        } else if lower.contains("certification") || lower.contains("302") || lower.contains("906")
        {
            Some("Certification".to_string())
        } else if lower.contains("power of attorney") {
            Some("Power of Attorney".to_string())
        } else if lower.contains("subsidiaries") {
            Some("Subsidiaries List".to_string())
        } else {
            None
        }
    }

    /// Get common exhibit number descriptions
    pub fn exhibit_type_description(exhibit_number: &str) -> &'static str {
        match exhibit_number {
            "3.1" => "Certificate of Incorporation",
            "3.2" => "Bylaws",
            "4.1" => "Form of Stock Certificate",
            "10.1" | "10.2" | "10.3" => "Material Contract",
            "21.1" => "List of Subsidiaries",
            "23.1" => "Consent of Independent Auditor",
            "31.1" => "CEO Certification (Section 302)",
            "31.2" => "CFO Certification (Section 302)",
            "32.1" => "CEO Certification (Section 906)",
            "32.2" => "CFO Certification (Section 906)",
            "101.INS" => "XBRL Instance Document",
            "101.SCH" => "XBRL Schema",
            "101.CAL" => "XBRL Calculation",
            "101.DEF" => "XBRL Definition",
            "101.LAB" => "XBRL Label",
            "101.PRE" => "XBRL Presentation",
            _ => "Other Exhibit",
        }
    }
}
