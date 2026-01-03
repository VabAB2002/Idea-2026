//! DynamoDB storage for extracted content

use crate::models::{ExtractedTable, Section};
use anyhow::Result;
use aws_sdk_dynamodb::types::AttributeValue;
use aws_sdk_dynamodb::Client;
use chrono::Utc;
use std::collections::HashMap;

/// DynamoDB storage client for extracted content
pub struct DynamoDBStorage {
    client: Client,
    content_table: String,
    dedup_table: String,
}

impl DynamoDBStorage {
    /// Create a new DynamoDB storage client
    pub fn new(client: Client, content_table: String, dedup_table: String) -> Self {
        Self {
            client,
            content_table,
            dedup_table,
        }
    }

    /// Store an extracted section
    pub async fn store_section(
        &self,
        accession_number: &str,
        section: &Section,
    ) -> Result<()> {
        let content_key = format!(
            "section#{}",
            section.section_type.item_number().unwrap_or("other")
        );

        let mut item = HashMap::new();
        item.insert(
            "accession_number".to_string(),
            AttributeValue::S(accession_number.to_string()),
        );
        item.insert(
            "content_key".to_string(),
            AttributeValue::S(content_key),
        );
        item.insert(
            "content_type".to_string(),
            AttributeValue::S("section".to_string()),
        );
        item.insert(
            "section_type".to_string(),
            AttributeValue::S(section.section_type.to_string()),
        );
        item.insert(
            "title".to_string(),
            AttributeValue::S(section.title.clone()),
        );
        item.insert(
            "text".to_string(),
            AttributeValue::S(section.text.clone()),
        );
        item.insert(
            "word_count".to_string(),
            AttributeValue::N(section.word_count.to_string()),
        );
        item.insert(
            "extracted_at".to_string(),
            AttributeValue::S(Utc::now().to_rfc3339()),
        );

        self.client
            .put_item()
            .table_name(&self.content_table)
            .set_item(Some(item))
            .send()
            .await?;

        Ok(())
    }

    /// Store an extracted table
    pub async fn store_table(
        &self,
        accession_number: &str,
        table: &ExtractedTable,
    ) -> Result<()> {
        let content_key = format!("table#{}", table.id);

        let mut item = HashMap::new();
        item.insert(
            "accession_number".to_string(),
            AttributeValue::S(accession_number.to_string()),
        );
        item.insert(
            "content_key".to_string(),
            AttributeValue::S(content_key),
        );
        item.insert(
            "content_type".to_string(),
            AttributeValue::S("table".to_string()),
        );
        item.insert(
            "table_type".to_string(),
            AttributeValue::S(format!("{:?}", table.table_type)),
        );
        if let Some(caption) = &table.caption {
            item.insert(
                "caption".to_string(),
                AttributeValue::S(caption.clone()),
            );
        }
        item.insert(
            "row_count".to_string(),
            AttributeValue::N(table.row_count.to_string()),
        );
        item.insert(
            "column_count".to_string(),
            AttributeValue::N(table.column_count.to_string()),
        );

        // Store table data as JSON
        let table_json = serde_json::to_string(&table.to_string_array())?;
        item.insert(
            "data".to_string(),
            AttributeValue::S(table_json),
        );
        item.insert(
            "extracted_at".to_string(),
            AttributeValue::S(Utc::now().to_rfc3339()),
        );

        self.client
            .put_item()
            .table_name(&self.content_table)
            .set_item(Some(item))
            .send()
            .await?;

        Ok(())
    }

    /// Store full text content
    pub async fn store_full_text(
        &self,
        accession_number: &str,
        text: &str,
    ) -> Result<()> {
        let mut item = HashMap::new();
        item.insert(
            "accession_number".to_string(),
            AttributeValue::S(accession_number.to_string()),
        );
        item.insert(
            "content_key".to_string(),
            AttributeValue::S("full_text".to_string()),
        );
        item.insert(
            "content_type".to_string(),
            AttributeValue::S("full_text".to_string()),
        );
        item.insert(
            "text".to_string(),
            AttributeValue::S(text.to_string()),
        );
        item.insert(
            "word_count".to_string(),
            AttributeValue::N(text.split_whitespace().count().to_string()),
        );
        item.insert(
            "extracted_at".to_string(),
            AttributeValue::S(Utc::now().to_rfc3339()),
        );

        self.client
            .put_item()
            .table_name(&self.content_table)
            .set_item(Some(item))
            .send()
            .await?;

        Ok(())
    }

    /// Update filing status to "extracted"
    pub async fn update_filing_status(
        &self,
        accession_number: &str,
        status: &str,
    ) -> Result<()> {
        self.client
            .update_item()
            .table_name(&self.dedup_table)
            .key("accession_number", AttributeValue::S(accession_number.to_string()))
            .update_expression("SET processing_status = :status, last_updated = :updated")
            .expression_attribute_values(
                ":status",
                AttributeValue::S(status.to_string()),
            )
            .expression_attribute_values(
                ":updated",
                AttributeValue::N(Utc::now().timestamp().to_string()),
            )
            .send()
            .await?;

        Ok(())
    }
}
