//! Section data structures

use serde::{Deserialize, Serialize};
use std::fmt;

/// Types of sections in SEC filings
#[derive(Debug, Clone, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum SectionType {
    /// Item 1 - Business
    Business,
    /// Item 1A - Risk Factors
    RiskFactors,
    /// Item 1B - Unresolved Staff Comments
    UnresolvedStaffComments,
    /// Item 2 - Properties
    Properties,
    /// Item 3 - Legal Proceedings
    LegalProceedings,
    /// Item 4 - Mine Safety Disclosures
    MineSafetyDisclosures,
    /// Item 5 - Market for Registrant's Common Equity
    MarketForEquity,
    /// Item 6 - Selected Financial Data (deprecated)
    SelectedFinancialData,
    /// Item 7 - MD&A (Management's Discussion and Analysis)
    MDA,
    /// Item 7A - Quantitative and Qualitative Disclosures About Market Risk
    MarketRiskDisclosures,
    /// Item 8 - Financial Statements and Supplementary Data
    FinancialStatements,
    /// Item 9 - Changes in and Disagreements with Accountants
    AccountantChanges,
    /// Item 9A - Controls and Procedures
    ControlsAndProcedures,
    /// Item 10 - Directors, Executive Officers and Corporate Governance
    DirectorsAndOfficers,
    /// Item 11 - Executive Compensation
    ExecutiveCompensation,
    /// Item 12 - Security Ownership
    SecurityOwnership,
    /// Item 13 - Certain Relationships and Related Transactions
    RelatedTransactions,
    /// Item 14 - Principal Accountant Fees and Services
    AccountantFees,
    /// Item 15 - Exhibits and Financial Statement Schedules
    ExhibitsAndSchedules,
    /// 8-K Item - specific current report item
    CurrentReportItem(u8),
    /// Unknown or other section
    Other(String),
}

impl SectionType {
    /// Get the item number for this section type
    pub fn item_number(&self) -> Option<&str> {
        match self {
            SectionType::Business => Some("1"),
            SectionType::RiskFactors => Some("1A"),
            SectionType::UnresolvedStaffComments => Some("1B"),
            SectionType::Properties => Some("2"),
            SectionType::LegalProceedings => Some("3"),
            SectionType::MineSafetyDisclosures => Some("4"),
            SectionType::MarketForEquity => Some("5"),
            SectionType::SelectedFinancialData => Some("6"),
            SectionType::MDA => Some("7"),
            SectionType::MarketRiskDisclosures => Some("7A"),
            SectionType::FinancialStatements => Some("8"),
            SectionType::AccountantChanges => Some("9"),
            SectionType::ControlsAndProcedures => Some("9A"),
            SectionType::DirectorsAndOfficers => Some("10"),
            SectionType::ExecutiveCompensation => Some("11"),
            SectionType::SecurityOwnership => Some("12"),
            SectionType::RelatedTransactions => Some("13"),
            SectionType::AccountantFees => Some("14"),
            SectionType::ExhibitsAndSchedules => Some("15"),
            _ => None,
        }
    }

    /// Parse section type from item string
    pub fn from_item(item: &str) -> Self {
        let normalized = item.to_uppercase().replace(" ", "");
        match normalized.as_str() {
            "1" | "ITEM1" => SectionType::Business,
            "1A" | "ITEM1A" => SectionType::RiskFactors,
            "1B" | "ITEM1B" => SectionType::UnresolvedStaffComments,
            "2" | "ITEM2" => SectionType::Properties,
            "3" | "ITEM3" => SectionType::LegalProceedings,
            "4" | "ITEM4" => SectionType::MineSafetyDisclosures,
            "5" | "ITEM5" => SectionType::MarketForEquity,
            "6" | "ITEM6" => SectionType::SelectedFinancialData,
            "7" | "ITEM7" => SectionType::MDA,
            "7A" | "ITEM7A" => SectionType::MarketRiskDisclosures,
            "8" | "ITEM8" => SectionType::FinancialStatements,
            "9" | "ITEM9" => SectionType::AccountantChanges,
            "9A" | "ITEM9A" => SectionType::ControlsAndProcedures,
            "10" | "ITEM10" => SectionType::DirectorsAndOfficers,
            "11" | "ITEM11" => SectionType::ExecutiveCompensation,
            "12" | "ITEM12" => SectionType::SecurityOwnership,
            "13" | "ITEM13" => SectionType::RelatedTransactions,
            "14" | "ITEM14" => SectionType::AccountantFees,
            "15" | "ITEM15" => SectionType::ExhibitsAndSchedules,
            other => SectionType::Other(other.to_string()),
        }
    }
}

impl fmt::Display for SectionType {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            SectionType::Business => write!(f, "Item 1 - Business"),
            SectionType::RiskFactors => write!(f, "Item 1A - Risk Factors"),
            SectionType::UnresolvedStaffComments => {
                write!(f, "Item 1B - Unresolved Staff Comments")
            }
            SectionType::Properties => write!(f, "Item 2 - Properties"),
            SectionType::LegalProceedings => write!(f, "Item 3 - Legal Proceedings"),
            SectionType::MineSafetyDisclosures => write!(f, "Item 4 - Mine Safety Disclosures"),
            SectionType::MarketForEquity => write!(f, "Item 5 - Market for Registrant's Equity"),
            SectionType::SelectedFinancialData => write!(f, "Item 6 - Selected Financial Data"),
            SectionType::MDA => write!(f, "Item 7 - Management's Discussion and Analysis"),
            SectionType::MarketRiskDisclosures => write!(f, "Item 7A - Market Risk Disclosures"),
            SectionType::FinancialStatements => write!(f, "Item 8 - Financial Statements"),
            SectionType::AccountantChanges => write!(f, "Item 9 - Accountant Changes"),
            SectionType::ControlsAndProcedures => write!(f, "Item 9A - Controls and Procedures"),
            SectionType::DirectorsAndOfficers => write!(f, "Item 10 - Directors and Officers"),
            SectionType::ExecutiveCompensation => write!(f, "Item 11 - Executive Compensation"),
            SectionType::SecurityOwnership => write!(f, "Item 12 - Security Ownership"),
            SectionType::RelatedTransactions => write!(f, "Item 13 - Related Transactions"),
            SectionType::AccountantFees => write!(f, "Item 14 - Accountant Fees"),
            SectionType::ExhibitsAndSchedules => write!(f, "Item 15 - Exhibits and Schedules"),
            SectionType::CurrentReportItem(n) => write!(f, "8-K Item {}", n),
            SectionType::Other(s) => write!(f, "Other: {}", s),
        }
    }
}

/// An extracted section from a filing
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Section {
    /// Section type
    pub section_type: SectionType,

    /// Section title as it appears in the document
    pub title: String,

    /// Extracted text content
    pub text: String,

    /// Word count
    pub word_count: usize,

    /// Character count
    pub char_count: usize,

    /// Start position in original document
    pub start_offset: Option<usize>,

    /// End position in original document
    pub end_offset: Option<usize>,
}

impl Section {
    /// Create a new section
    pub fn new(section_type: SectionType, title: String, text: String) -> Self {
        let word_count = text.split_whitespace().count();
        let char_count = text.len();

        Self {
            section_type,
            title,
            text,
            word_count,
            char_count,
            start_offset: None,
            end_offset: None,
        }
    }
}
