//! Table data structures

use serde::{Deserialize, Serialize};

/// Type of financial table
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub enum TableType {
    /// Balance Sheet / Statement of Financial Position
    BalanceSheet,
    /// Income Statement / Statement of Operations
    IncomeStatement,
    /// Cash Flow Statement
    CashFlowStatement,
    /// Statement of Shareholders' Equity
    ShareholdersEquity,
    /// Compensation table
    Compensation,
    /// Schedule of investments
    Investments,
    /// Generic data table
    Generic,
}

/// A single cell in a table
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct TableCell {
    /// Cell text content
    pub text: String,

    /// Numeric value if parseable
    pub numeric_value: Option<f64>,

    /// Whether this is a header cell
    pub is_header: bool,

    /// Row span
    pub rowspan: usize,

    /// Column span
    pub colspan: usize,
}

impl TableCell {
    /// Create a new table cell
    pub fn new(text: String, is_header: bool) -> Self {
        let numeric_value = Self::parse_numeric(&text);
        Self {
            text,
            numeric_value,
            is_header,
            rowspan: 1,
            colspan: 1,
        }
    }

    /// Try to parse a numeric value from the text
    fn parse_numeric(text: &str) -> Option<f64> {
        // Remove common formatting: $, commas, parentheses (for negatives), spaces
        let cleaned: String = text
            .chars()
            .filter(|c| c.is_ascii_digit() || *c == '.' || *c == '-' || *c == '(' || *c == ')')
            .collect();

        if cleaned.is_empty() {
            return None;
        }

        // Handle parentheses as negative
        let (is_negative, number_str) = if cleaned.starts_with('(') && cleaned.ends_with(')') {
            (true, cleaned[1..cleaned.len() - 1].to_string())
        } else {
            (false, cleaned)
        };

        number_str.parse::<f64>().ok().map(|n| {
            if is_negative {
                -n
            } else {
                n
            }
        })
    }
}

/// A row in a table
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct TableRow {
    /// Cells in this row
    pub cells: Vec<TableCell>,

    /// Whether this is a header row
    pub is_header: bool,
}

impl TableRow {
    /// Create a new table row
    pub fn new(cells: Vec<TableCell>, is_header: bool) -> Self {
        Self { cells, is_header }
    }
}

/// An extracted table from a filing
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ExtractedTable {
    /// Unique identifier for this table
    pub id: String,

    /// Table type (if identified)
    pub table_type: TableType,

    /// Table caption/title if found
    pub caption: Option<String>,

    /// Header rows
    pub headers: Vec<TableRow>,

    /// Data rows
    pub rows: Vec<TableRow>,

    /// Number of columns
    pub column_count: usize,

    /// Number of rows (including headers)
    pub row_count: usize,

    /// Position in document
    pub position: Option<usize>,
}

impl ExtractedTable {
    /// Create a new extracted table
    pub fn new(id: String, headers: Vec<TableRow>, rows: Vec<TableRow>) -> Self {
        let column_count = headers
            .first()
            .map(|r| r.cells.len())
            .or_else(|| rows.first().map(|r| r.cells.len()))
            .unwrap_or(0);

        let row_count = headers.len() + rows.len();

        Self {
            id,
            table_type: TableType::Generic,
            caption: None,
            headers,
            rows,
            column_count,
            row_count,
            position: None,
        }
    }

    /// Convert table to a simple 2D string array (for easy serialization)
    pub fn to_string_array(&self) -> Vec<Vec<String>> {
        let mut result = Vec::new();

        for row in &self.headers {
            result.push(row.cells.iter().map(|c| c.text.clone()).collect());
        }

        for row in &self.rows {
            result.push(row.cells.iter().map(|c| c.text.clone()).collect());
        }

        result
    }

    /// Identify table type based on content
    pub fn identify_type(&mut self) {
        let all_text: String = self
            .headers
            .iter()
            .chain(self.rows.iter())
            .flat_map(|r| r.cells.iter())
            .map(|c| c.text.to_lowercase())
            .collect::<Vec<_>>()
            .join(" ");

        if all_text.contains("assets") && all_text.contains("liabilities") {
            self.table_type = TableType::BalanceSheet;
        } else if all_text.contains("revenue") || all_text.contains("net income") {
            self.table_type = TableType::IncomeStatement;
        } else if all_text.contains("cash flow") || all_text.contains("operating activities") {
            self.table_type = TableType::CashFlowStatement;
        } else if all_text.contains("stockholders") && all_text.contains("equity") {
            self.table_type = TableType::ShareholdersEquity;
        } else if all_text.contains("compensation") || all_text.contains("salary") {
            self.table_type = TableType::Compensation;
        }
    }
}
