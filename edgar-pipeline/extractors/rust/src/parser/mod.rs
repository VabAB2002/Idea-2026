//! Parser modules for extracting data from SEC filings

pub mod html;
pub mod section;
pub mod table;

pub use html::HtmlParser;
pub use section::SectionParser;
pub use table::TableParser;
