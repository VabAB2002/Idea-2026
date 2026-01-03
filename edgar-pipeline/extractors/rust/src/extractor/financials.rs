//! Financial data extraction from SEC filings

use crate::models::{ExtractedTable, TableType};

/// Extractor for financial data from tables
pub struct FinancialExtractor;

impl FinancialExtractor {
    /// Identify and extract key financial metrics from tables
    pub fn extract_key_metrics(tables: &[ExtractedTable]) -> Vec<FinancialMetric> {
        let mut metrics = Vec::new();

        for table in tables {
            match table.table_type {
                TableType::IncomeStatement => {
                    metrics.extend(Self::extract_income_metrics(table));
                }
                TableType::BalanceSheet => {
                    metrics.extend(Self::extract_balance_metrics(table));
                }
                TableType::CashFlowStatement => {
                    metrics.extend(Self::extract_cashflow_metrics(table));
                }
                _ => {}
            }
        }

        metrics
    }

    /// Extract metrics from income statement
    fn extract_income_metrics(table: &ExtractedTable) -> Vec<FinancialMetric> {
        let mut metrics = Vec::new();

        let keywords = [
            ("revenue", "Revenue", MetricType::Revenue),
            ("total revenue", "Total Revenue", MetricType::Revenue),
            ("net sales", "Net Sales", MetricType::Revenue),
            ("gross profit", "Gross Profit", MetricType::GrossProfit),
            ("operating income", "Operating Income", MetricType::OperatingIncome),
            ("net income", "Net Income", MetricType::NetIncome),
            ("earnings per share", "EPS", MetricType::EPS),
            ("basic eps", "Basic EPS", MetricType::EPS),
            ("diluted eps", "Diluted EPS", MetricType::EPS),
        ];

        for row in &table.rows {
            if row.cells.is_empty() {
                continue;
            }

            let label = row.cells[0].text.to_lowercase();

            for (keyword, name, metric_type) in &keywords {
                if label.contains(keyword) {
                    // Get the most recent value (usually last column)
                    if let Some(value_cell) = row.cells.last() {
                        if let Some(value) = value_cell.numeric_value {
                            metrics.push(FinancialMetric {
                                name: name.to_string(),
                                metric_type: metric_type.clone(),
                                value,
                                period: None,
                                unit: Some("USD".to_string()),
                            });
                            break;
                        }
                    }
                }
            }
        }

        metrics
    }

    /// Extract metrics from balance sheet
    fn extract_balance_metrics(table: &ExtractedTable) -> Vec<FinancialMetric> {
        let mut metrics = Vec::new();

        let keywords = [
            ("total assets", "Total Assets", MetricType::TotalAssets),
            ("total liabilities", "Total Liabilities", MetricType::TotalLiabilities),
            ("stockholders equity", "Stockholders Equity", MetricType::TotalEquity),
            ("shareholders equity", "Shareholders Equity", MetricType::TotalEquity),
            ("total equity", "Total Equity", MetricType::TotalEquity),
            ("cash and cash equivalents", "Cash", MetricType::Cash),
            ("total debt", "Total Debt", MetricType::TotalDebt),
        ];

        for row in &table.rows {
            if row.cells.is_empty() {
                continue;
            }

            let label = row.cells[0].text.to_lowercase();

            for (keyword, name, metric_type) in &keywords {
                if label.contains(keyword) {
                    if let Some(value_cell) = row.cells.last() {
                        if let Some(value) = value_cell.numeric_value {
                            metrics.push(FinancialMetric {
                                name: name.to_string(),
                                metric_type: metric_type.clone(),
                                value,
                                period: None,
                                unit: Some("USD".to_string()),
                            });
                            break;
                        }
                    }
                }
            }
        }

        metrics
    }

    /// Extract metrics from cash flow statement
    fn extract_cashflow_metrics(table: &ExtractedTable) -> Vec<FinancialMetric> {
        let mut metrics = Vec::new();

        let keywords = [
            ("operating activities", "Operating Cash Flow", MetricType::OperatingCashFlow),
            ("investing activities", "Investing Cash Flow", MetricType::InvestingCashFlow),
            ("financing activities", "Financing Cash Flow", MetricType::FinancingCashFlow),
            ("free cash flow", "Free Cash Flow", MetricType::FreeCashFlow),
            ("capital expenditure", "CapEx", MetricType::CapEx),
        ];

        for row in &table.rows {
            if row.cells.is_empty() {
                continue;
            }

            let label = row.cells[0].text.to_lowercase();

            for (keyword, name, metric_type) in &keywords {
                if label.contains(keyword) {
                    if let Some(value_cell) = row.cells.last() {
                        if let Some(value) = value_cell.numeric_value {
                            metrics.push(FinancialMetric {
                                name: name.to_string(),
                                metric_type: metric_type.clone(),
                                value,
                                period: None,
                                unit: Some("USD".to_string()),
                            });
                            break;
                        }
                    }
                }
            }
        }

        metrics
    }
}

/// Type of financial metric
#[derive(Debug, Clone, PartialEq)]
pub enum MetricType {
    Revenue,
    GrossProfit,
    OperatingIncome,
    NetIncome,
    EPS,
    TotalAssets,
    TotalLiabilities,
    TotalEquity,
    Cash,
    TotalDebt,
    OperatingCashFlow,
    InvestingCashFlow,
    FinancingCashFlow,
    FreeCashFlow,
    CapEx,
    Other,
}

/// A financial metric extracted from a filing
#[derive(Debug, Clone)]
pub struct FinancialMetric {
    /// Metric name
    pub name: String,
    /// Metric type
    pub metric_type: MetricType,
    /// Metric value
    pub value: f64,
    /// Period (e.g., "2024Q1", "2024FY")
    pub period: Option<String>,
    /// Unit (e.g., "USD", "shares")
    pub unit: Option<String>,
}
