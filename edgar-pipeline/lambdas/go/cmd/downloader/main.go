package main

import (
	"context"
	"fmt"
	"log"
	"os"
	"time"

	"github.com/aws/aws-lambda-go/events"
	"github.com/aws/aws-lambda-go/lambda"
	awsconfig "github.com/aws/aws-sdk-go-v2/config"
	"github.com/aws/aws-sdk-go-v2/service/dynamodb"
	"github.com/aws/aws-sdk-go-v2/service/s3"

	"github.com/edgar-pipeline/lambdas/internal/config"
	"github.com/edgar-pipeline/lambdas/internal/queue"
	"github.com/edgar-pipeline/lambdas/internal/sec"
	"github.com/edgar-pipeline/lambdas/internal/storage"
)

var (
	cfg          *config.Config
	dynamoClient *storage.DynamoDBClient
	s3Client     *storage.S3Client
	downloader   *sec.Downloader
	logger       *log.Logger
)

func init() {
	logger = log.New(os.Stdout, "[DOWNLOADER] ", log.LstdFlags|log.Lshortfile)
}

func main() {
	lambda.Start(handler)
}

func handler(ctx context.Context, sqsEvent events.SQSEvent) error {
	// Initialize clients on first invocation
	if err := initClients(ctx); err != nil {
		return fmt.Errorf("failed to initialize clients: %w", err)
	}

	logger.Printf("Received %d messages from SQS", len(sqsEvent.Records))

	for _, record := range sqsEvent.Records {
		if err := processMessage(ctx, record); err != nil {
			logger.Printf("ERROR: Failed to process message: %v", err)
			// Return error to let SQS retry
			return err
		}
	}

	return nil
}

func processMessage(ctx context.Context, record events.SQSMessage) error {
	startTime := time.Now()

	// Parse the filing message
	msg, err := queue.ParseFilingMessage(record.Body)
	if err != nil {
		return fmt.Errorf("failed to parse message: %w", err)
	}

	logger.Printf("Processing: %s - %s - %s", msg.AccessionNumber, msg.FormType, msg.CompanyName)

	// Update status to downloading
	if err := dynamoClient.UpdateFilingStatus(ctx, msg.AccessionNumber, "downloading"); err != nil {
		logger.Printf("WARN: Failed to update status: %v", err)
	}

	// Download the filing index
	filingIndex, err := downloader.DownloadFilingIndex(ctx, msg.CIK, msg.AccessionNumber)
	if err != nil {
		logFailure(ctx, msg, startTime, err)
		return fmt.Errorf("failed to download index: %w", err)
	}

	logger.Printf("Found %d documents in filing", len(filingIndex.Documents))

	// Download all documents
	var totalSize int64
	var fileCount int
	documents := make([]storage.Document, 0, len(filingIndex.Documents))

	for i, doc := range filingIndex.Documents {
		downloaded, err := downloader.DownloadFile(ctx, doc.URL)
		if err != nil {
			logger.Printf("WARN: Failed to download %s: %v", doc.Filename, err)
			continue
		}

		// Upload to S3
		s3Key := storage.BuildS3Key(msg.CIK, msg.FormType, msg.AccessionNumber, downloaded.Filename)
		contentType := storage.GetContentType(downloaded.Filename)

		if err := s3Client.UploadFile(ctx, s3Key, downloaded.Data, contentType); err != nil {
			logger.Printf("WARN: Failed to upload %s: %v", doc.Filename, err)
			continue
		}

		totalSize += downloaded.Size
		fileCount++

		documents = append(documents, storage.Document{
			Sequence:    fmt.Sprintf("%d", i+1),
			Filename:    downloaded.Filename,
			Type:        doc.Type,
			Size:        downloaded.Size,
			Description: doc.Description,
		})

		logger.Printf("  Uploaded: %s (%d bytes)", downloaded.Filename, downloaded.Size)
	}

	// Upload metadata.json
	metadata := &storage.FilingMetadata{
		AccessionNumber:   msg.AccessionNumber,
		CIK:               msg.CIK,
		CompanyName:       msg.CompanyName,
		FormType:          msg.FormType,
		FilingDate:        msg.FilingDate,
		PrimaryDocument:   filingIndex.PrimaryDocument,
		Documents:         documents,
		DownloadTimestamp: time.Now().Format(time.RFC3339),
		DownloadSource:    "lambda",
		TotalSizeBytes:    totalSize,
		SECFilingURL:      msg.FilingURL,
		SECArchiveURL:     msg.IndexURL,
	}

	if err := s3Client.UploadMetadata(ctx, msg.CIK, msg.FormType, msg.AccessionNumber, metadata); err != nil {
		logger.Printf("WARN: Failed to upload metadata: %v", err)
	}

	// Update status to downloaded
	if err := dynamoClient.UpdateFilingStatus(ctx, msg.AccessionNumber, "downloaded"); err != nil {
		logger.Printf("WARN: Failed to update status: %v", err)
	}

	// Log audit record
	duration := time.Since(startTime)
	audit := &storage.DownloadAudit{
		AccessionNumber:    msg.AccessionNumber,
		AttemptTimestamp:   startTime.Unix(),
		CIK:                msg.CIK,
		FormType:           msg.FormType,
		FilingDate:         msg.FilingDate,
		DownloadStatus:     "success",
		S3Path:             fmt.Sprintf("filings/%s/%s/%s/", msg.CIK, msg.FormType, msg.AccessionNumber),
		FileCount:          fileCount,
		TotalSizeBytes:     totalSize,
		DownloadDurationMs: duration.Milliseconds(),
		WorkerID:           os.Getenv("AWS_LAMBDA_FUNCTION_NAME"),
	}

	if err := dynamoClient.LogDownloadAudit(ctx, audit); err != nil {
		logger.Printf("WARN: Failed to log audit: %v", err)
	}

	logger.Printf("SUCCESS: %s - %d files, %d bytes, %v",
		msg.AccessionNumber, fileCount, totalSize, duration)

	return nil
}

func logFailure(ctx context.Context, msg *queue.FilingMessage, startTime time.Time, downloadErr error) {
	dynamoClient.UpdateFilingStatus(ctx, msg.AccessionNumber, "download_failed")

	audit := &storage.DownloadAudit{
		AccessionNumber:    msg.AccessionNumber,
		AttemptTimestamp:   startTime.Unix(),
		CIK:                msg.CIK,
		FormType:           msg.FormType,
		FilingDate:         msg.FilingDate,
		DownloadStatus:     "failed",
		DownloadDurationMs: time.Since(startTime).Milliseconds(),
		ErrorMessage:       downloadErr.Error(),
		WorkerID:           os.Getenv("AWS_LAMBDA_FUNCTION_NAME"),
	}

	if err := dynamoClient.LogDownloadAudit(ctx, audit); err != nil {
		logger.Printf("WARN: Failed to log failure audit: %v", err)
	}
}

func initClients(ctx context.Context) error {
	if cfg != nil {
		return nil
	}

	cfg = config.Load()

	awsCfg, err := awsconfig.LoadDefaultConfig(ctx, awsconfig.WithRegion(cfg.Region))
	if err != nil {
		return fmt.Errorf("failed to load AWS config: %w", err)
	}

	dynamoClient = storage.NewDynamoDBClient(
		dynamodb.NewFromConfig(awsCfg),
		cfg.DedupTableName,
		cfg.AuditTableName,
	)

	s3Client = storage.NewS3Client(
		s3.NewFromConfig(awsCfg),
		cfg.RawBucketName,
	)

	downloader = sec.NewDownloader(cfg.UserAgent)

	return nil
}
