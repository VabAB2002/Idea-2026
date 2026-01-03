//! Storage modules for persisting extracted data

pub mod dynamodb;
pub mod parquet;
pub mod s3;

pub use dynamodb::DynamoDBStorage;
pub use parquet::ParquetWriter;
pub use s3::S3Storage;
