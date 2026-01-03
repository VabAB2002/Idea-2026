//! Parquet writer for structured data output

use crate::models::{ExtractedTable, Section};
use anyhow::Result;
use arrow::array::{ArrayRef, Int64Array, StringArray};
use arrow::datatypes::{DataType, Field, Schema};
use arrow::record_batch::RecordBatch;
use parquet::arrow::ArrowWriter;
use parquet::basic::Compression;
use parquet::file::properties::WriterProperties;
use std::sync::Arc;

/// Writer for Parquet files
pub struct ParquetWriter;

impl ParquetWriter {
    /// Write sections to Parquet format
    pub fn write_sections(
        accession_number: &str,
        cik: &str,
        form_type: &str,
        sections: &[Section],
    ) -> Result<Vec<u8>> {
        // Define schema
        let schema = Schema::new(vec![
            Field::new("accession_number", DataType::Utf8, false),
            Field::new("cik", DataType::Utf8, false),
            Field::new("form_type", DataType::Utf8, false),
            Field::new("section_type", DataType::Utf8, false),
            Field::new("section_title", DataType::Utf8, true),
            Field::new("text", DataType::Utf8, false),
            Field::new("word_count", DataType::Int64, false),
        ]);

        // Build arrays
        let accession_numbers: Vec<&str> = sections.iter().map(|_| accession_number).collect();
        let ciks: Vec<&str> = sections.iter().map(|_| cik).collect();
        let form_types: Vec<&str> = sections.iter().map(|_| form_type).collect();
        let section_types: Vec<String> = sections
            .iter()
            .map(|s| s.section_type.item_number().unwrap_or("other").to_string())
            .collect();
        let titles: Vec<&str> = sections.iter().map(|s| s.title.as_str()).collect();
        let texts: Vec<&str> = sections.iter().map(|s| s.text.as_str()).collect();
        let word_counts: Vec<i64> = sections.iter().map(|s| s.word_count as i64).collect();

        let columns: Vec<ArrayRef> = vec![
            Arc::new(StringArray::from(accession_numbers)),
            Arc::new(StringArray::from(ciks)),
            Arc::new(StringArray::from(form_types)),
            Arc::new(StringArray::from(section_types.iter().map(|s| s.as_str()).collect::<Vec<_>>())),
            Arc::new(StringArray::from(titles)),
            Arc::new(StringArray::from(texts)),
            Arc::new(Int64Array::from(word_counts)),
        ];

        let batch = RecordBatch::try_new(Arc::new(schema.clone()), columns)?;

        // Write to buffer
        let mut buffer = Vec::new();
        let props = WriterProperties::builder()
            .set_compression(Compression::SNAPPY)
            .build();

        let mut writer = ArrowWriter::try_new(&mut buffer, Arc::new(schema), Some(props))?;
        writer.write(&batch)?;
        writer.close()?;

        Ok(buffer)
    }

    /// Write tables to Parquet format
    pub fn write_tables(
        accession_number: &str,
        cik: &str,
        form_type: &str,
        tables: &[ExtractedTable],
    ) -> Result<Vec<u8>> {
        // Define schema
        let schema = Schema::new(vec![
            Field::new("accession_number", DataType::Utf8, false),
            Field::new("cik", DataType::Utf8, false),
            Field::new("form_type", DataType::Utf8, false),
            Field::new("table_id", DataType::Utf8, false),
            Field::new("table_type", DataType::Utf8, false),
            Field::new("caption", DataType::Utf8, true),
            Field::new("row_count", DataType::Int64, false),
            Field::new("column_count", DataType::Int64, false),
            Field::new("data_json", DataType::Utf8, false),
        ]);

        // Build arrays
        let accession_numbers: Vec<&str> = tables.iter().map(|_| accession_number).collect();
        let ciks: Vec<&str> = tables.iter().map(|_| cik).collect();
        let form_types: Vec<&str> = tables.iter().map(|_| form_type).collect();
        let table_ids: Vec<&str> = tables.iter().map(|t| t.id.as_str()).collect();
        let table_types: Vec<String> = tables.iter().map(|t| format!("{:?}", t.table_type)).collect();
        let captions: Vec<Option<&str>> = tables.iter().map(|t| t.caption.as_deref()).collect();
        let row_counts: Vec<i64> = tables.iter().map(|t| t.row_count as i64).collect();
        let col_counts: Vec<i64> = tables.iter().map(|t| t.column_count as i64).collect();
        let data_jsons: Vec<String> = tables
            .iter()
            .map(|t| serde_json::to_string(&t.to_string_array()).unwrap_or_default())
            .collect();

        let columns: Vec<ArrayRef> = vec![
            Arc::new(StringArray::from(accession_numbers)),
            Arc::new(StringArray::from(ciks)),
            Arc::new(StringArray::from(form_types)),
            Arc::new(StringArray::from(table_ids)),
            Arc::new(StringArray::from(table_types.iter().map(|s| s.as_str()).collect::<Vec<_>>())),
            Arc::new(StringArray::from(captions)),
            Arc::new(Int64Array::from(row_counts)),
            Arc::new(Int64Array::from(col_counts)),
            Arc::new(StringArray::from(data_jsons.iter().map(|s| s.as_str()).collect::<Vec<_>>())),
        ];

        let batch = RecordBatch::try_new(Arc::new(schema.clone()), columns)?;

        // Write to buffer
        let mut buffer = Vec::new();
        let props = WriterProperties::builder()
            .set_compression(Compression::SNAPPY)
            .build();

        let mut writer = ArrowWriter::try_new(&mut buffer, Arc::new(schema), Some(props))?;
        writer.write(&batch)?;
        writer.close()?;

        Ok(buffer)
    }

    /// Build Parquet key for sections
    pub fn sections_key(form_type: &str, accession_number: &str) -> String {
        format!(
            "parquet/sections/form_type={}/accession={}/sections.parquet",
            form_type.replace("/", "_"),
            accession_number
        )
    }

    /// Build Parquet key for tables
    pub fn tables_key(form_type: &str, accession_number: &str) -> String {
        format!(
            "parquet/tables/form_type={}/accession={}/tables.parquet",
            form_type.replace("/", "_"),
            accession_number
        )
    }
}
