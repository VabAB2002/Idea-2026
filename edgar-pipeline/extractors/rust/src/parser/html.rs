//! HTML parsing and text extraction

use scraper::{Html, Selector};
use std::collections::HashSet;

/// HTML Parser for cleaning and extracting text from SEC filings
pub struct HtmlParser {
    /// Tags to remove entirely (including content)
    remove_tags: HashSet<&'static str>,
    /// Tags to unwrap (remove tag but keep content)
    unwrap_tags: HashSet<&'static str>,
}

impl Default for HtmlParser {
    fn default() -> Self {
        Self::new()
    }
}

impl HtmlParser {
    /// Create a new HTML parser
    pub fn new() -> Self {
        let mut remove_tags = HashSet::new();
        remove_tags.insert("script");
        remove_tags.insert("style");
        remove_tags.insert("noscript");
        remove_tags.insert("head");
        remove_tags.insert("meta");
        remove_tags.insert("link");
        remove_tags.insert("iframe");
        remove_tags.insert("object");
        remove_tags.insert("embed");

        let mut unwrap_tags = HashSet::new();
        unwrap_tags.insert("span");
        unwrap_tags.insert("font");
        unwrap_tags.insert("b");
        unwrap_tags.insert("i");
        unwrap_tags.insert("u");
        unwrap_tags.insert("strong");
        unwrap_tags.insert("em");

        Self {
            remove_tags,
            unwrap_tags,
        }
    }

    /// Parse HTML and extract clean text
    pub fn extract_text(&self, html: &str) -> String {
        let document = Html::parse_document(html);

        // Remove unwanted elements and extract text
        let mut text_parts: Vec<String> = Vec::new();

        // Get body content or fall back to entire document
        let body_selector = Selector::parse("body").unwrap();
        let root = document
            .select(&body_selector)
            .next()
            .map(|e| e.html())
            .unwrap_or_else(|| html.to_string());

        let body_doc = Html::parse_fragment(&root);

        // Walk through all text nodes
        for text in body_doc.root_element().text() {
            let cleaned = self.clean_text(text);
            if !cleaned.is_empty() {
                text_parts.push(cleaned);
            }
        }

        // Join with appropriate spacing
        self.join_text_parts(&text_parts)
    }

    /// Extract text while preserving some structure (paragraphs, headings)
    pub fn extract_structured_text(&self, html: &str) -> Vec<TextBlock> {
        let document = Html::parse_document(html);
        let mut blocks = Vec::new();

        // Extract headings
        for level in 1..=6 {
            let selector = Selector::parse(&format!("h{}", level)).unwrap();
            for element in document.select(&selector) {
                let text = self.clean_text(&element.text().collect::<String>());
                if !text.is_empty() {
                    blocks.push(TextBlock {
                        block_type: BlockType::Heading(level),
                        text,
                        position: None,
                    });
                }
            }
        }

        // Extract paragraphs
        let p_selector = Selector::parse("p").unwrap();
        for element in document.select(&p_selector) {
            let text = self.clean_text(&element.text().collect::<String>());
            if !text.is_empty() && text.len() > 20 {
                // Skip very short paragraphs
                blocks.push(TextBlock {
                    block_type: BlockType::Paragraph,
                    text,
                    position: None,
                });
            }
        }

        // Extract list items
        let li_selector = Selector::parse("li").unwrap();
        for element in document.select(&li_selector) {
            let text = self.clean_text(&element.text().collect::<String>());
            if !text.is_empty() {
                blocks.push(TextBlock {
                    block_type: BlockType::ListItem,
                    text,
                    position: None,
                });
            }
        }

        blocks
    }

    /// Clean text by removing extra whitespace and special characters
    fn clean_text(&self, text: &str) -> String {
        // Replace various whitespace with single space
        let cleaned: String = text
            .chars()
            .map(|c| if c.is_whitespace() { ' ' } else { c })
            .collect();

        // Collapse multiple spaces
        let mut result = String::new();
        let mut last_was_space = true; // Start true to trim leading

        for c in cleaned.chars() {
            if c == ' ' {
                if !last_was_space {
                    result.push(' ');
                    last_was_space = true;
                }
            } else {
                result.push(c);
                last_was_space = false;
            }
        }

        // Trim trailing space
        result.trim().to_string()
    }

    /// Join text parts with appropriate spacing
    fn join_text_parts(&self, parts: &[String]) -> String {
        let mut result = String::new();

        for (i, part) in parts.iter().enumerate() {
            if i > 0 {
                // Check if we need a space between parts
                let needs_space = !result.ends_with(' ')
                    && !result.ends_with('\n')
                    && !part.starts_with(' ')
                    && !part.starts_with('\n');

                if needs_space {
                    result.push(' ');
                }
            }
            result.push_str(part);
        }

        result
    }

    /// Remove all HTML tags and return plain text
    pub fn strip_tags(&self, html: &str) -> String {
        let document = Html::parse_fragment(html);
        document.root_element().text().collect::<String>()
    }

    /// Check if HTML contains meaningful content
    pub fn has_content(&self, html: &str) -> bool {
        let text = self.extract_text(html);
        text.split_whitespace().count() > 10
    }
}

/// Type of text block
#[derive(Debug, Clone, PartialEq)]
pub enum BlockType {
    /// Heading with level (1-6)
    Heading(u8),
    /// Paragraph
    Paragraph,
    /// List item
    ListItem,
    /// Preformatted text
    Preformatted,
}

/// A block of text with type information
#[derive(Debug, Clone)]
pub struct TextBlock {
    /// Type of block
    pub block_type: BlockType,
    /// Text content
    pub text: String,
    /// Position in original document
    pub position: Option<usize>,
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_extract_text() {
        let parser = HtmlParser::new();
        let html = r#"
            <html>
                <head><title>Test</title></head>
                <body>
                    <h1>Hello World</h1>
                    <p>This is a <strong>test</strong> paragraph.</p>
                    <script>alert('ignored');</script>
                </body>
            </html>
        "#;

        let text = parser.extract_text(html);
        assert!(text.contains("Hello World"));
        assert!(text.contains("This is a test paragraph"));
        assert!(!text.contains("alert"));
    }

    #[test]
    fn test_clean_text() {
        let parser = HtmlParser::new();
        let dirty = "  Hello   \n\t  World  ";
        let clean = parser.clean_text(dirty);
        assert_eq!(clean, "Hello World");
    }
}
