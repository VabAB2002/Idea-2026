package storage

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"path"

	"github.com/aws/aws-sdk-go-v2/aws"
	"github.com/aws/aws-sdk-go-v2/service/s3"
)

// S3Client wraps the S3 client with helper methods
type S3Client struct {
	client     *s3.Client
	bucketName string
}

// FilingMetadata is the metadata.json structure we create for each filing
type FilingMetadata struct {
	AccessionNumber     string     `json:"accession_number"`
	CIK                 string     `json:"cik"`
	CompanyName         string     `json:"company_name"`
	FormType            string     `json:"form_type"`
	FilingDate          string     `json:"filing_date"`
	PrimaryDocument     string     `json:"primary_document"`
	Documents           []Document `json:"documents"`
	DownloadTimestamp   string     `json:"download_timestamp"`
	DownloadSource      string     `json:"download_source"`
	TotalSizeBytes      int64      `json:"total_size_bytes"`
	SECFilingURL        string     `json:"sec_filing_url"`
	SECArchiveURL       string     `json:"sec_archive_url"`
}

// Document represents a single document in a filing
type Document struct {
	Sequence    string `json:"sequence"`
	Filename    string `json:"filename"`
	Type        string `json:"type"`
	Size        int64  `json:"size"`
	Description string `json:"description"`
}

// NewS3Client creates a new S3 client wrapper
func NewS3Client(client *s3.Client, bucketName string) *S3Client {
	return &S3Client{
		client:     client,
		bucketName: bucketName,
	}
}

// BuildS3Key constructs the S3 key for a filing document
// Format: filings/{CIK}/{FORM_TYPE}/{ACCESSION_NUMBER}/{filename}
func BuildS3Key(cik, formType, accessionNumber, filename string) string {
	return path.Join("filings", cik, formType, accessionNumber, filename)
}

// UploadFile uploads a file to S3
func (s *S3Client) UploadFile(ctx context.Context, key string, data []byte, contentType string) error {
	_, err := s.client.PutObject(ctx, &s3.PutObjectInput{
		Bucket:      aws.String(s.bucketName),
		Key:         aws.String(key),
		Body:        bytes.NewReader(data),
		ContentType: aws.String(contentType),
	})
	if err != nil {
		return fmt.Errorf("failed to upload to S3: %w", err)
	}
	return nil
}

// UploadMetadata uploads the metadata.json file for a filing
func (s *S3Client) UploadMetadata(ctx context.Context, cik, formType, accessionNumber string, metadata *FilingMetadata) error {
	data, err := json.MarshalIndent(metadata, "", "  ")
	if err != nil {
		return fmt.Errorf("failed to marshal metadata: %w", err)
	}

	key := BuildS3Key(cik, formType, accessionNumber, "metadata.json")
	return s.UploadFile(ctx, key, data, "application/json")
}

// GetContentType returns the content type for a file based on extension
func GetContentType(filename string) string {
	ext := path.Ext(filename)
	switch ext {
	case ".htm", ".html":
		return "text/html"
	case ".xml":
		return "application/xml"
	case ".txt":
		return "text/plain"
	case ".json":
		return "application/json"
	case ".pdf":
		return "application/pdf"
	case ".jpg", ".jpeg":
		return "image/jpeg"
	case ".png":
		return "image/png"
	case ".gif":
		return "image/gif"
	case ".xlsx":
		return "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
	case ".xls":
		return "application/vnd.ms-excel"
	default:
		return "application/octet-stream"
	}
}
