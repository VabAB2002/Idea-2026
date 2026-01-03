package queue

import (
	"context"
	"encoding/json"
	"fmt"
	"time"

	"github.com/aws/aws-sdk-go-v2/aws"
	"github.com/aws/aws-sdk-go-v2/service/sqs"
)

// SQSClient wraps the SQS client with helper methods
type SQSClient struct {
	client           *sqs.Client
	priorityQueueURL string
	standardQueueURL string
}

// FilingMessage is the message format sent to SQS
type FilingMessage struct {
	AccessionNumber  string `json:"accession_number"`
	CIK              string `json:"cik"`
	CompanyName      string `json:"company_name"`
	FormType         string `json:"form_type"`
	FilingDate       string `json:"filing_date"`
	FilingURL        string `json:"filing_url"`
	IndexURL         string `json:"index_url"`
	Source           string `json:"source"`
	Priority         string `json:"priority"`
	EnqueueTimestamp int64  `json:"enqueue_timestamp"`
}

// NewSQSClient creates a new SQS client wrapper
func NewSQSClient(client *sqs.Client, priorityURL, standardURL string) *SQSClient {
	return &SQSClient{
		client:           client,
		priorityQueueURL: priorityURL,
		standardQueueURL: standardURL,
	}
}

// SendToPriorityQueue sends a filing message to the priority queue
func (s *SQSClient) SendToPriorityQueue(ctx context.Context, msg *FilingMessage) error {
	return s.sendToQueue(ctx, s.priorityQueueURL, msg, "priority")
}

// SendToStandardQueue sends a filing message to the standard queue
func (s *SQSClient) SendToStandardQueue(ctx context.Context, msg *FilingMessage) error {
	return s.sendToQueue(ctx, s.standardQueueURL, msg, "standard")
}

// SendToQueue sends a filing to the appropriate queue based on priority
func (s *SQSClient) SendToQueue(ctx context.Context, msg *FilingMessage, isPriority bool) error {
	if isPriority {
		return s.SendToPriorityQueue(ctx, msg)
	}
	return s.SendToStandardQueue(ctx, msg)
}

func (s *SQSClient) sendToQueue(ctx context.Context, queueURL string, msg *FilingMessage, priority string) error {
	msg.EnqueueTimestamp = time.Now().Unix()
	msg.Priority = priority

	body, err := json.Marshal(msg)
	if err != nil {
		return fmt.Errorf("failed to marshal message: %w", err)
	}

	_, err = s.client.SendMessage(ctx, &sqs.SendMessageInput{
		QueueUrl:               aws.String(queueURL),
		MessageBody:            aws.String(string(body)),
		MessageGroupId:         aws.String(msg.FormType),
		MessageDeduplicationId: aws.String(msg.AccessionNumber),
	})
	if err != nil {
		return fmt.Errorf("failed to send message to SQS: %w", err)
	}
	return nil
}

// ParseFilingMessage parses a filing message from SQS message body
func ParseFilingMessage(body string) (*FilingMessage, error) {
	var msg FilingMessage
	if err := json.Unmarshal([]byte(body), &msg); err != nil {
		return nil, fmt.Errorf("failed to parse filing message: %w", err)
	}
	return &msg, nil
}
