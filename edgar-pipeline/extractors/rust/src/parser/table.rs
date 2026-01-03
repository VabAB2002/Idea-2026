//! Table parser for extracting tables from SEC filings

use crate::models::{ExtractedTable, TableCell, TableRow};
use scraper::{Html, Selector};
use uuid::Uuid;

/// Parser for extracting tables from HTML documents
pub struct TableParser {
    /// Minimum rows for a table to be considered meaningful
    min_rows: usize,
    /// Minimum columns for a table to be considered meaningful
    min_cols: usize,
}

impl Default for TableParser {
    fn default() -> Self {
        Self::new()
    }
}

impl TableParser {
    /// Create a new table parser
    pub fn new() -> Self {
        Self {
            min_rows: 2,
            min_cols: 2,
        }
    }

    /// Create a table parser with custom minimums
    pub fn with_minimums(min_rows: usize, min_cols: usize) -> Self {
        Self { min_rows, min_cols }
    }

    /// Extract all tables from an HTML document
    pub fn extract_tables(&self, html: &str) -> Vec<ExtractedTable> {
        let document = Html::parse_document(html);
        let table_selector = Selector::parse("table").unwrap();

        let mut tables = Vec::new();

        for (idx, table_element) in document.select(&table_selector).enumerate() {
            if let Some(table) = self.parse_table(&table_element.html(), idx) {
                // Filter out tables that don't meet minimum requirements
                if table.row_count >= self.min_rows && table.column_count >= self.min_cols {
                    tables.push(table);
                }
            }
        }

        tables
    }

    /// Parse a single table element
    fn parse_table(&self, table_html: &str, position: usize) -> Option<ExtractedTable> {
        let fragment = Html::parse_fragment(table_html);

        let tr_selector = Selector::parse("tr").unwrap();
        let th_selector = Selector::parse("th").unwrap();
        let td_selector = Selector::parse("td").unwrap();
        let caption_selector = Selector::parse("caption").unwrap();

        // Extract caption
        let caption = fragment
            .select(&caption_selector)
            .next()
            .map(|e| e.text().collect::<String>().trim().to_string());

        let mut headers = Vec::new();
        let mut rows = Vec::new();
        let mut in_header = true;

        for tr in fragment.select(&tr_selector) {
            let mut cells = Vec::new();
            let mut is_header_row = false;

            // Check for th elements
            for th in tr.select(&th_selector) {
                is_header_row = true;
                let cell = self.parse_cell(&th.html(), true);
                cells.push(cell);
            }

            // If no th elements, look for td
            if cells.is_empty() {
                for td in tr.select(&td_selector) {
                    let cell = self.parse_cell(&td.html(), false);
                    cells.push(cell);
                }
            }

            if cells.is_empty() {
                continue;
            }

            let row = TableRow::new(cells, is_header_row);

            if is_header_row && in_header {
                headers.push(row);
            } else {
                in_header = false;
                rows.push(row);
            }
        }

        // If no explicit headers, treat first row as header
        if headers.is_empty() && !rows.is_empty() {
            let first_row = rows.remove(0);
            headers.push(TableRow::new(
                first_row
                    .cells
                    .into_iter()
                    .map(|mut c| {
                        c.is_header = true;
                        c
                    })
                    .collect(),
                true,
            ));
        }

        if headers.is_empty() && rows.is_empty() {
            return None;
        }

        let mut table = ExtractedTable::new(
            Uuid::new_v4().to_string(),
            headers,
            rows,
        );

        table.caption = caption;
        table.position = Some(position);
        table.identify_type();

        Some(table)
    }

    /// Parse a single table cell
    fn parse_cell(&self, cell_html: &str, is_header: bool) -> TableCell {
        let fragment = Html::parse_fragment(cell_html);
        let text: String = fragment
            .root_element()
            .text()
            .collect::<String>()
            .split_whitespace()
            .collect::<Vec<_>>()
            .join(" ");

        // Extract rowspan and colspan
        let rowspan = self.extract_span_attr(cell_html, "rowspan");
        let colspan = self.extract_span_attr(cell_html, "colspan");

        let mut cell = TableCell::new(text, is_header);
        cell.rowspan = rowspan;
        cell.colspan = colspan;

        cell
    }

    /// Extract span attribute from HTML
    fn extract_span_attr(&self, html: &str, attr: &str) -> usize {
        let pattern = format!(r#"{}="?(\d+)"?"#, attr);
        if let Ok(re) = regex::Regex::new(&pattern) {
            if let Some(caps) = re.captures(html) {
                if let Some(m) = caps.get(1) {
                    return m.as_str().parse().unwrap_or(1);
                }
            }
        }
        1
    }

    /// Check if a table looks like a financial table
    pub fn is_financial_table(table: &ExtractedTable) -> bool {
        let has_numbers = table
            .rows
            .iter()
            .flat_map(|r| r.cells.iter())
            .any(|c| c.numeric_value.is_some());

        let has_financial_keywords = table
            .headers
            .iter()
            .flat_map(|r| r.cells.iter())
            .any(|c| {
                let lower = c.text.to_lowercase();
                lower.contains("year")
                    || lower.contains("quarter")
                    || lower.contains("period")
                    || lower.contains("$")
                    || lower.contains("amount")
            });

        has_numbers && has_financial_keywords
    }

    /// Extract only financial tables
    pub fn extract_financial_tables(&self, html: &str) -> Vec<ExtractedTable> {
        self.extract_tables(html)
            .into_iter()
            .filter(Self::is_financial_table)
            .collect()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_parse_simple_table() {
        let html = r#"
            <table>
                <tr><th>Name</th><th>Value</th></tr>
                <tr><td>Revenue</td><td>$1,000</td></tr>
                <tr><td>Profit</td><td>$200</td></tr>
            </table>
        "#;

        let parser = TableParser::new();
        let tables = parser.extract_tables(html);

        assert_eq!(tables.len(), 1);
        assert_eq!(tables[0].column_count, 2);
        assert_eq!(tables[0].row_count, 3);
    }

    #[test]
    fn test_numeric_parsing() {
        let cell = TableCell::new("$1,234.56".to_string(), false);
        assert!(cell.numeric_value.is_some());
        assert!((cell.numeric_value.unwrap() - 1234.56).abs() < 0.01);
    }

    #[test]
    fn test_negative_number_parsing() {
        let cell = TableCell::new("(500)".to_string(), false);
        assert!(cell.numeric_value.is_some());
        assert!((cell.numeric_value.unwrap() - (-500.0)).abs() < 0.01);
    }
}
