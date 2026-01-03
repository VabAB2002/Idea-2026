//! S3 storage for raw and extracted files

use anyhow::Result;
use aws_sdk_s3::primitives::ByteStream;
use aws_sdk_s3::Client;

/// S3 storage client
pub struct S3Storage {
    client: Client,
    raw_bucket: String,
    structured_bucket: String,
}

impl S3Storage {
    /// Create a new S3 storage client
    pub fn new(client: Client, raw_bucket: String, structured_bucket: String) -> Self {
        Self {
            client,
            raw_bucket,
            structured_bucket,
        }
    }

    /// Download a file from the raw bucket
    pub async fn download_raw_file(&self, key: &str) -> Result<Vec<u8>> {
        let response = self
            .client
            .get_object()
            .bucket(&self.raw_bucket)
            .key(key)
            .send()
            .await?;

        let bytes = response.body.collect().await?;
        Ok(bytes.to_vec())
    }

    /// Download and decode as UTF-8 string
    pub async fn download_raw_text(&self, key: &str) -> Result<String> {
        let bytes = self.download_raw_file(key).await?;
        
        // Try UTF-8 first, fall back to ISO-8859-1
        String::from_utf8(bytes.clone()).or_else(|_| {
            // Decode as ISO-8859-1
            Ok(bytes.iter().map(|&b| b as char).collect())
        })
    }

    /// Upload a file to the structured bucket
    pub async fn upload_structured_file(
        &self,
        key: &str,
        data: Vec<u8>,
        content_type: &str,
    ) -> Result<()> {
        self.client
            .put_object()
            .bucket(&self.structured_bucket)
            .key(key)
            .body(ByteStream::from(data))
            .content_type(content_type)
            .send()
            .await?;

        Ok(())
    }

    /// Upload JSON data
    pub async fn upload_json(&self, key: &str, data: &impl serde::Serialize) -> Result<()> {
        let json = serde_json::to_vec_pretty(data)?;
        self.upload_structured_file(key, json, "application/json")
            .await
    }

    /// List files in a filing directory
    pub async fn list_filing_files(
        &self,
        cik: &str,
        form_type: &str,
        accession_number: &str,
    ) -> Result<Vec<String>> {
        let prefix = format!("filings/{}/{}/{}/", cik, form_type, accession_number);

        let response = self
            .client
            .list_objects_v2()
            .bucket(&self.raw_bucket)
            .prefix(&prefix)
            .send()
            .await?;

        let keys = response
            .contents()
            .iter()
            .filter_map(|obj| obj.key().map(|k| k.to_string()))
            .collect();

        Ok(keys)
    }

    /// Check if a file exists
    pub async fn file_exists(&self, bucket: &str, key: &str) -> Result<bool> {
        match self
            .client
            .head_object()
            .bucket(bucket)
            .key(key)
            .send()
            .await
        {
            Ok(_) => Ok(true),
            Err(e) => {
                if e.to_string().contains("404") || e.to_string().contains("NotFound") {
                    Ok(false)
                } else {
                    Err(e.into())
                }
            }
        }
    }

    /// Get the raw bucket name
    pub fn raw_bucket(&self) -> &str {
        &self.raw_bucket
    }

    /// Get the structured bucket name
    pub fn structured_bucket(&self) -> &str {
        &self.structured_bucket
    }
}
