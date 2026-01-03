//! Section parser for extracting SEC filing sections

use crate::models::{Section, SectionType};
use crate::parser::HtmlParser;
use lazy_static::lazy_static;
use regex::Regex;

lazy_static! {
    /// Pattern for matching SEC item headers (e.g., "Item 1A", "ITEM 7")
    static ref ITEM_PATTERN: Regex = Regex::new(
        r"(?i)(?:^|\n)\s*(?:PART\s+[IVX]+\s*[-—]?\s*)?ITEM\s+(\d+[A-Z]?)\s*[-—.:]\s*([^\n]+)"
    ).unwrap();

    /// Pattern for 8-K items (e.g., "Item 1.01", "Item 5.02")
    static ref ITEM_8K_PATTERN: Regex = Regex::new(
        r"(?i)(?:^|\n)\s*ITEM\s+(\d+\.\d+)\s*[-—.:]\s*([^\n]+)"
    ).unwrap();

    /// Pattern for detecting section boundaries
    static ref SECTION_BOUNDARY: Regex = Regex::new(
        r"(?i)(?:^|\n)\s*(?:PART|ITEM|SIGNATURE)"
    ).unwrap();
}

/// Parser for extracting sections from SEC filings
pub struct SectionParser {
    html_parser: HtmlParser,
}

impl Default for SectionParser {
    fn default() -> Self {
        Self::new()
    }
}

impl SectionParser {
    /// Create a new section parser
    pub fn new() -> Self {
        Self {
            html_parser: HtmlParser::new(),
        }
    }

    /// Extract all sections from a filing document
    pub fn extract_sections(&self, html: &str) -> Vec<Section> {
        let text = self.html_parser.extract_text(html);
        self.extract_sections_from_text(&text)
    }

    /// Extract sections from plain text
    pub fn extract_sections_from_text(&self, text: &str) -> Vec<Section> {
        let mut sections = Vec::new();

        // Find all item matches
        let mut matches: Vec<(usize, String, String)> = Vec::new();

        for cap in ITEM_PATTERN.captures_iter(text) {
            if let Some(m) = cap.get(0) {
                let item_num = cap.get(1).map(|m| m.as_str()).unwrap_or("");
                let title = cap.get(2).map(|m| m.as_str()).unwrap_or("");
                matches.push((m.start(), item_num.to_string(), title.trim().to_string()));
            }
        }

        // Also check for 8-K style items
        for cap in ITEM_8K_PATTERN.captures_iter(text) {
            if let Some(m) = cap.get(0) {
                let item_num = cap.get(1).map(|m| m.as_str()).unwrap_or("");
                let title = cap.get(2).map(|m| m.as_str()).unwrap_or("");
                matches.push((m.start(), item_num.to_string(), title.trim().to_string()));
            }
        }

        // Sort by position
        matches.sort_by_key(|(pos, _, _)| *pos);

        // Extract text for each section
        for i in 0..matches.len() {
            let (start, item_num, title) = &matches[i];

            // Find the end of this section (start of next section or end of document)
            let end = if i + 1 < matches.len() {
                matches[i + 1].0
            } else {
                // Look for SIGNATURES or end of document
                self.find_section_end(text, *start)
            };

            // Extract section text
            let section_text = &text[*start..end];

            // Skip if section is too short (likely a table of contents reference)
            if section_text.split_whitespace().count() < 50 {
                continue;
            }

            // Clean the section text (remove the header itself)
            let cleaned_text = self.clean_section_text(section_text);

            let section_type = SectionType::from_item(item_num);

            let mut section = Section::new(section_type, title.clone(), cleaned_text);
            section.start_offset = Some(*start);
            section.end_offset = Some(end);

            sections.push(section);
        }

        sections
    }

    /// Find the end of a section
    fn find_section_end(&self, text: &str, start: usize) -> usize {
        // Look for SIGNATURES section
        if let Some(m) = text[start..]
            .find("SIGNATURES")
            .or_else(|| text[start..].find("Signatures"))
        {
            return start + m;
        }

        text.len()
    }

    /// Clean section text by removing the header line
    fn clean_section_text(&self, text: &str) -> String {
        // Skip the first line (header) and clean up
        let lines: Vec<&str> = text.lines().collect();
        if lines.len() > 1 {
            lines[1..]
                .join("\n")
                .trim()
                .to_string()
        } else {
            text.to_string()
        }
    }

    /// Extract a specific section by type
    pub fn extract_section(&self, html: &str, section_type: SectionType) -> Option<Section> {
        self.extract_sections(html)
            .into_iter()
            .find(|s| s.section_type == section_type)
    }

    /// Extract Risk Factors section (Item 1A)
    pub fn extract_risk_factors(&self, html: &str) -> Option<Section> {
        self.extract_section(html, SectionType::RiskFactors)
    }

    /// Extract MD&A section (Item 7)
    pub fn extract_mda(&self, html: &str) -> Option<Section> {
        self.extract_section(html, SectionType::MDA)
    }

    /// Extract Business section (Item 1)
    pub fn extract_business(&self, html: &str) -> Option<Section> {
        self.extract_section(html, SectionType::Business)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_item_pattern() {
        let text = "Item 1A. Risk Factors\n\nThe following are risk factors...";
        let sections = SectionParser::new().extract_sections_from_text(text);

        // Note: This will fail the 50-word minimum, but tests the pattern
        assert!(ITEM_PATTERN.is_match(text));
    }

    #[test]
    fn test_section_type_parsing() {
        assert_eq!(SectionType::from_item("1A"), SectionType::RiskFactors);
        assert_eq!(SectionType::from_item("7"), SectionType::MDA);
        assert_eq!(SectionType::from_item("1"), SectionType::Business);
    }
}
