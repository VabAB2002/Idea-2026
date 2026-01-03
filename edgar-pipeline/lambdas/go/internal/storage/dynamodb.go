package storage

import (
	"context"
	"fmt"
	"time"

	"github.com/aws/aws-sdk-go-v2/aws"
	"github.com/aws/aws-sdk-go-v2/feature/dynamodb/attributevalue"
	"github.com/aws/aws-sdk-go-v2/service/dynamodb"
	"github.com/aws/aws-sdk-go-v2/service/dynamodb/types"
)

// DynamoDBClient wraps the DynamoDB client with helper methods
type DynamoDBClient struct {
	client         *dynamodb.Client
	dedupTableName string
	auditTableName string
}

// FilingSeen represents an entry in the deduplication table
type FilingSeen struct {
	AccessionNumber   string `dynamodbav:"accession_number"`
	CIK               string `dynamodbav:"cik"`
	FormType          string `dynamodbav:"form_type"`
	FilingDate        string `dynamodbav:"filing_date"`
	Source            string `dynamodbav:"source"`
	ProcessingStatus  string `dynamodbav:"processing_status"`
	FirstSeenTimestamp int64  `dynamodbav:"first_seen_timestamp"`
	LastUpdated       int64  `dynamodbav:"last_updated"`
}

// DownloadAudit represents an entry in the audit table
type DownloadAudit struct {
	AccessionNumber    string `dynamodbav:"accession_number"`
	AttemptTimestamp   int64  `dynamodbav:"attempt_timestamp"`
	CIK                string `dynamodbav:"cik"`
	FormType           string `dynamodbav:"form_type"`
	FilingDate         string `dynamodbav:"filing_date"`
	DownloadStatus     string `dynamodbav:"download_status"`
	S3Path             string `dynamodbav:"s3_path"`
	FileCount          int    `dynamodbav:"file_count"`
	TotalSizeBytes     int64  `dynamodbav:"total_size_bytes"`
	DownloadDurationMs int64  `dynamodbav:"download_duration_ms"`
	ErrorMessage       string `dynamodbav:"error_message,omitempty"`
	WorkerID           string `dynamodbav:"worker_id"`
}

// NewDynamoDBClient creates a new DynamoDB client wrapper
func NewDynamoDBClient(client *dynamodb.Client, dedupTable, auditTable string) *DynamoDBClient {
	return &DynamoDBClient{
		client:         client,
		dedupTableName: dedupTable,
		auditTableName: auditTable,
	}
}

// IsFilingSeen checks if a filing has already been processed
func (d *DynamoDBClient) IsFilingSeen(ctx context.Context, accessionNumber string) (bool, error) {
	result, err := d.client.GetItem(ctx, &dynamodb.GetItemInput{
		TableName: aws.String(d.dedupTableName),
		Key: map[string]types.AttributeValue{
			"accession_number": &types.AttributeValueMemberS{Value: accessionNumber},
		},
		ProjectionExpression: aws.String("accession_number"),
	})
	if err != nil {
		return false, fmt.Errorf("failed to check dedup table: %w", err)
	}
	return result.Item != nil, nil
}

// MarkFilingSeen marks a filing as seen (with conditional write to prevent races)
func (d *DynamoDBClient) MarkFilingSeen(ctx context.Context, filing *FilingSeen) error {
	filing.FirstSeenTimestamp = time.Now().Unix()
	filing.LastUpdated = filing.FirstSeenTimestamp

	item, err := attributevalue.MarshalMap(filing)
	if err != nil {
		return fmt.Errorf("failed to marshal filing: %w", err)
	}

	_, err = d.client.PutItem(ctx, &dynamodb.PutItemInput{
		TableName:           aws.String(d.dedupTableName),
		Item:                item,
		ConditionExpression: aws.String("attribute_not_exists(accession_number)"),
	})
	if err != nil {
		// Check if it's a condition check failure (already exists)
		var ccf *types.ConditionalCheckFailedException
		if ok := err.(*types.ConditionalCheckFailedException); ok != nil {
			_ = ccf // suppress unused variable
			return nil // Already exists, not an error
		}
		return fmt.Errorf("failed to mark filing as seen: %w", err)
	}
	return nil
}

// UpdateFilingStatus updates the processing status of a filing
func (d *DynamoDBClient) UpdateFilingStatus(ctx context.Context, accessionNumber, status string) error {
	_, err := d.client.UpdateItem(ctx, &dynamodb.UpdateItemInput{
		TableName: aws.String(d.dedupTableName),
		Key: map[string]types.AttributeValue{
			"accession_number": &types.AttributeValueMemberS{Value: accessionNumber},
		},
		UpdateExpression: aws.String("SET processing_status = :status, last_updated = :updated"),
		ExpressionAttributeValues: map[string]types.AttributeValue{
			":status":  &types.AttributeValueMemberS{Value: status},
			":updated": &types.AttributeValueMemberN{Value: fmt.Sprintf("%d", time.Now().Unix())},
		},
	})
	if err != nil {
		return fmt.Errorf("failed to update filing status: %w", err)
	}
	return nil
}

// LogDownloadAudit logs a download attempt to the audit table
func (d *DynamoDBClient) LogDownloadAudit(ctx context.Context, audit *DownloadAudit) error {
	item, err := attributevalue.MarshalMap(audit)
	if err != nil {
		return fmt.Errorf("failed to marshal audit: %w", err)
	}

	_, err = d.client.PutItem(ctx, &dynamodb.PutItemInput{
		TableName: aws.String(d.auditTableName),
		Item:      item,
	})
	if err != nil {
		return fmt.Errorf("failed to log audit: %w", err)
	}
	return nil
}
