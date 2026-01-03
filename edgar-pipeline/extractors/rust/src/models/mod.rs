//! Data models for EDGAR filings

pub mod filing;
pub mod section;
pub mod table;

pub use filing::{Address, Exhibit, Filing, FilingMetadata};
pub use section::{Section, SectionType};
pub use table::{ExtractedTable, TableCell, TableRow, TableType};
