package main

import (
	"context"
	"fmt"
	"log"
	"os"
	"time"

	"github.com/aws/aws-lambda-go/lambda"
	awsconfig "github.com/aws/aws-sdk-go-v2/config"
	"github.com/aws/aws-sdk-go-v2/service/dynamodb"
	"github.com/aws/aws-sdk-go-v2/service/sqs"

	"github.com/edgar-pipeline/lambdas/internal/config"
	"github.com/edgar-pipeline/lambdas/internal/queue"
	"github.com/edgar-pipeline/lambdas/internal/sec"
	"github.com/edgar-pipeline/lambdas/internal/storage"
)

// Response is the Lambda response type
type Response struct {
	StatusCode int    `json:"statusCode"`
	Message    string `json:"message"`
	NewFilings int    `json:"newFilings"`
	Skipped    int    `json:"skipped"`
	Errors     int    `json:"errors"`
}

var (
	cfg          *config.Config
	dynamoClient *storage.DynamoDBClient
	sqsClient    *queue.SQSClient
	rssClient    *sec.RSSClient
	logger       *log.Logger
)

func init() {
	logger = log.New(os.Stdout, "[RSS-POLLER] ", log.LstdFlags|log.Lshortfile)
}

func main() {
	lambda.Start(handler)
}

func handler(ctx context.Context) (*Response, error) {
	startTime := time.Now()

	// Initialize clients on first invocation (cold start)
	if err := initClients(ctx); err != nil {
		return nil, fmt.Errorf("failed to initialize clients: %w", err)
	}

	logger.Printf("Starting RSS polling at %s", startTime.Format(time.RFC3339))

	// Fetch latest filings from SEC RSS feed
	filings, err := rssClient.FetchLatestFilings(100)
	if err != nil {
		logger.Printf("ERROR: Failed to fetch RSS feed: %v", err)
		return nil, fmt.Errorf("failed to fetch RSS feed: %w", err)
	}

	logger.Printf("Fetched %d filings from RSS feed", len(filings))

	var newCount, skippedCount, errorCount int

	for _, filing := range filings {
		// Check if this form type is one we monitor
		if !isMonitoredFormType(filing.FormType) {
			continue
		}

		// Check if already seen
		seen, err := dynamoClient.IsFilingSeen(ctx, filing.AccessionNumber)
		if err != nil {
			logger.Printf("ERROR: Failed to check dedup for %s: %v", filing.AccessionNumber, err)
			errorCount++
			continue
		}

		if seen {
			skippedCount++
			continue
		}

		// New filing - mark as seen and enqueue
		filingRecord := &storage.FilingSeen{
			AccessionNumber:  filing.AccessionNumber,
			CIK:              filing.CIK,
			FormType:         filing.FormType,
			FilingDate:       filing.FilingDate,
			Source:           "rss",
			ProcessingStatus: "queued",
		}

		if err := dynamoClient.MarkFilingSeen(ctx, filingRecord); err != nil {
			logger.Printf("ERROR: Failed to mark filing as seen %s: %v", filing.AccessionNumber, err)
			errorCount++
			continue
		}

		// Send to appropriate queue
		msg := &queue.FilingMessage{
			AccessionNumber: filing.AccessionNumber,
			CIK:             filing.CIK,
			CompanyName:     filing.CompanyName,
			FormType:        filing.FormType,
			FilingDate:      filing.FilingDate,
			FilingURL:       filing.FilingURL,
			IndexURL:        filing.IndexURL,
			Source:          "rss",
		}

		isPriority := config.IsPriorityForm(filing.FormType)
		if err := sqsClient.SendToQueue(ctx, msg, isPriority); err != nil {
			logger.Printf("ERROR: Failed to enqueue filing %s: %v", filing.AccessionNumber, err)
			// Update status to failed
			dynamoClient.UpdateFilingStatus(ctx, filing.AccessionNumber, "enqueue_failed")
			errorCount++
			continue
		}

		logger.Printf("NEW FILING: %s - %s - %s (%s)",
			filing.AccessionNumber, filing.FormType, filing.CompanyName,
			map[bool]string{true: "priority", false: "standard"}[isPriority])
		newCount++
	}

	duration := time.Since(startTime)
	logger.Printf("Completed: new=%d, skipped=%d, errors=%d, duration=%v",
		newCount, skippedCount, errorCount, duration)

	return &Response{
		StatusCode: 200,
		Message:    fmt.Sprintf("Processed in %v", duration),
		NewFilings: newCount,
		Skipped:    skippedCount,
		Errors:     errorCount,
	}, nil
}

func initClients(ctx context.Context) error {
	if cfg != nil {
		return nil // Already initialized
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

	sqsClient = queue.NewSQSClient(
		sqs.NewFromConfig(awsCfg),
		cfg.PriorityQueueURL,
		cfg.StandardQueueURL,
	)

	rssClient = sec.NewRSSClient(cfg.UserAgent)

	return nil
}

func isMonitoredFormType(formType string) bool {
	monitored := config.AllMonitoredFormTypes()
	for _, ft := range monitored {
		if formType == ft {
			return true
		}
	}
	return false
}
