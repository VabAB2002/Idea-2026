"""
Queue Stack - SQS FIFO Queues for filing processing
"""
from aws_cdk import (
    Stack,
    Duration,
    aws_sqs as sqs,
    CfnOutput,
)
from constructs import Construct


class QueueStack(Stack):
    """Creates SQS FIFO queues for EDGAR pipeline processing."""

    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # =====================
        # DEAD LETTER QUEUE
        # =====================
        self.dlq = sqs.Queue(
            self,
            "DeadLetterQueue",
            queue_name="edgar-dlq.fifo",
            fifo=True,
            content_based_deduplication=True,
            retention_period=Duration.days(14),
            visibility_timeout=Duration.minutes(5),
        )

        # =====================
        # PRIORITY QUEUE (8-K, 4, 13D, etc.)
        # =====================
        self.priority_queue = sqs.Queue(
            self,
            "PriorityFilingsQueue",
            queue_name="edgar-priority-filings.fifo",
            fifo=True,
            content_based_deduplication=False,  # We provide dedup IDs
            retention_period=Duration.days(14),
            visibility_timeout=Duration.minutes(15),
            dead_letter_queue=sqs.DeadLetterQueue(
                queue=self.dlq,
                max_receive_count=3,
            ),
        )

        # =====================
        # STANDARD QUEUE (10-K, 10-Q, etc.)
        # =====================
        self.standard_queue = sqs.Queue(
            self,
            "StandardFilingsQueue",
            queue_name="edgar-standard-filings.fifo",
            fifo=True,
            content_based_deduplication=False,
            retention_period=Duration.days(14),
            visibility_timeout=Duration.minutes(30),
            dead_letter_queue=sqs.DeadLetterQueue(
                queue=self.dlq,
                max_receive_count=3,
            ),
        )

        # =====================
        # OUTPUTS
        # =====================
        CfnOutput(self, "PriorityQueueUrl", value=self.priority_queue.queue_url)
        CfnOutput(self, "PriorityQueueArn", value=self.priority_queue.queue_arn)
        CfnOutput(self, "StandardQueueUrl", value=self.standard_queue.queue_url)
        CfnOutput(self, "StandardQueueArn", value=self.standard_queue.queue_arn)
        CfnOutput(self, "DlqUrl", value=self.dlq.queue_url)
        CfnOutput(self, "DlqArn", value=self.dlq.queue_arn)
