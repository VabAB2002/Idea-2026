"""
Lambda Stack - Go Lambda functions for RSS Polling and Downloading
"""
import os
from aws_cdk import (
    Stack,
    Duration,
    aws_lambda as lambda_,
    aws_events as events,
    aws_events_targets as events_targets,
    aws_lambda_event_sources as event_sources,
    CfnOutput,
)
from constructs import Construct

from stacks.storage_stack import StorageStack
from stacks.queue_stack import QueueStack
from stacks.iam_stack import IamStack


class LambdaStack(Stack):
    """Creates Lambda functions for EDGAR pipeline."""

    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        storage_stack: StorageStack,
        queue_stack: QueueStack,
        iam_stack: IamStack,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # Paths to Lambda zip files
        lambda_base_path = os.path.join(
            os.path.dirname(__file__),
            "..",
            "..",
            "lambdas",
            "go",
            "build",
        )

        # =====================
        # RSS POLLER LAMBDA
        # =====================
        self.rss_poller = lambda_.Function(
            self,
            "RssPollerFunction",
            function_name="edgar-rss-poller",
            runtime=lambda_.Runtime.PROVIDED_AL2023,
            handler="bootstrap",
            code=lambda_.Code.from_asset(
                os.path.join(lambda_base_path, "rss-poller", "rss-poller.zip")
            ),
            architecture=lambda_.Architecture.ARM_64,
            memory_size=256,
            timeout=Duration.minutes(2),
            role=iam_stack.lambda_role,
            environment={
                "SEC_USER_AGENT": "Vishal vab5296@psu.edu",
                "DEDUP_TABLE_NAME": storage_stack.dedup_table.table_name,
                "AUDIT_TABLE_NAME": storage_stack.audit_table.table_name,
                "PRIORITY_QUEUE_URL": queue_stack.priority_queue.queue_url,
                "STANDARD_QUEUE_URL": queue_stack.standard_queue.queue_url,
            },
            description="Polls SEC EDGAR RSS feeds for new filings",
        )

        # EventBridge rule to trigger every 5 minutes
        rule = events.Rule(
            self,
            "RssPollerSchedule",
            rule_name="edgar-rss-poller-schedule",
            schedule=events.Schedule.rate(Duration.minutes(5)),
            description="Triggers RSS Poller every 5 minutes",
        )
        rule.add_target(events_targets.LambdaFunction(self.rss_poller))

        # =====================
        # DOWNLOADER LAMBDA
        # =====================
        self.downloader = lambda_.Function(
            self,
            "DownloaderFunction",
            function_name="edgar-downloader",
            runtime=lambda_.Runtime.PROVIDED_AL2023,
            handler="bootstrap",
            code=lambda_.Code.from_asset(
                os.path.join(lambda_base_path, "downloader", "downloader.zip")
            ),
            architecture=lambda_.Architecture.ARM_64,
            memory_size=512,  # More memory for downloading
            timeout=Duration.minutes(5),
            role=iam_stack.lambda_role,
            environment={
                "SEC_USER_AGENT": "Vishal vab5296@psu.edu",
                "DEDUP_TABLE_NAME": storage_stack.dedup_table.table_name,
                "AUDIT_TABLE_NAME": storage_stack.audit_table.table_name,
                "RAW_BUCKET_NAME": storage_stack.raw_bucket.bucket_name,
            },
            description="Downloads SEC filings and stores them in S3",
        )

        # SQS triggers for downloader
        self.downloader.add_event_source(
            event_sources.SqsEventSource(
                queue_stack.priority_queue,
                batch_size=1,
            )
        )

        self.downloader.add_event_source(
            event_sources.SqsEventSource(
                queue_stack.standard_queue,
                batch_size=5,
            )
        )

        # =====================
        # OUTPUTS
        # =====================
        CfnOutput(self, "RssPollerArn", value=self.rss_poller.function_arn)
        CfnOutput(self, "DownloaderArn", value=self.downloader.function_arn)
