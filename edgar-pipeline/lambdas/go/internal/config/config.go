package config

import (
	"os"
)

// Config holds all configuration for the Lambda functions
type Config struct {
	// AWS Region
	Region string

	// SEC
	UserAgent string

	// DynamoDB Tables
	DedupTableName   string
	AuditTableName   string
	ContentTableName string

	// SQS Queues
	PriorityQueueURL string
	StandardQueueURL string

	// S3 Buckets
	RawBucketName        string
	StructuredBucketName string
}

// Load loads configuration from environment variables
func Load() *Config {
	return &Config{
		Region:               getEnv("AWS_REGION", "us-east-1"),
		UserAgent:            getEnv("SEC_USER_AGENT", "Vishal vab5296@psu.edu"),
		DedupTableName:       getEnv("DEDUP_TABLE_NAME", "edgar-filings-seen"),
		AuditTableName:       getEnv("AUDIT_TABLE_NAME", "edgar-download-audit"),
		ContentTableName:     getEnv("CONTENT_TABLE_NAME", "edgar-extracted-content"),
		PriorityQueueURL:     getEnv("PRIORITY_QUEUE_URL", ""),
		StandardQueueURL:     getEnv("STANDARD_QUEUE_URL", ""),
		RawBucketName:        getEnv("RAW_BUCKET_NAME", ""),
		StructuredBucketName: getEnv("STRUCTURED_BUCKET_NAME", ""),
	}
}

func getEnv(key, defaultValue string) string {
	if value := os.Getenv(key); value != "" {
		return value
	}
	return defaultValue
}

// PriorityFormTypes returns form types that should go to priority queue
func PriorityFormTypes() []string {
	return []string{
		"8-K",     // Current reports (breaking news)
		"4",       // Insider trading
		"3",       // Initial insider ownership
		"13D",     // Beneficial ownership >5%
		"13G",     // Passive investor >5%
		"SC 13D",  // Schedule 13D
		"SC 13G",  // Schedule 13G
		"425",     // M&A communications
		"DEFM14A", // Merger proxy
	}
}

// AllMonitoredFormTypes returns all form types we monitor
func AllMonitoredFormTypes() []string {
	return []string{
		// Priority forms
		"8-K", "4", "3", "13D", "13G", "SC 13D", "SC 13G", "425", "DEFM14A",
		// Standard forms
		"10-K", "10-Q", "10-K/A", "10-Q/A",
		"20-F", "6-K",
		"DEF 14A", "DEFA14A",
		"S-1", "S-3", "S-4",
		"13F-HR", "13F-NT",
		"N-CSR", "N-Q",
	}
}

// IsPriorityForm checks if a form type should go to priority queue
func IsPriorityForm(formType string) bool {
	for _, pf := range PriorityFormTypes() {
		if formType == pf {
			return true
		}
	}
	return false
}
