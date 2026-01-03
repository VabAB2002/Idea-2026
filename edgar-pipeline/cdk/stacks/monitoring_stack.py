"""
Monitoring Stack - CloudWatch Log Groups and Alarms
"""
from aws_cdk import (
    Stack,
    RemovalPolicy,
    Duration,
    aws_logs as logs,
    aws_cloudwatch as cloudwatch,
    CfnOutput,
)
from constructs import Construct


class MonitoringStack(Stack):
    """Creates CloudWatch log groups and monitoring for EDGAR pipeline."""

    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # =====================
        # LOG GROUPS
        # =====================

        self.rss_poller_log_group = logs.LogGroup(
            self,
            "RssPollerLogGroup",
            log_group_name="/aws/lambda/edgar-rss-poller",
            retention=logs.RetentionDays.ONE_MONTH,
            removal_policy=RemovalPolicy.DESTROY,
        )

        self.downloader_log_group = logs.LogGroup(
            self,
            "DownloaderLogGroup",
            log_group_name="/aws/lambda/edgar-downloader",
            retention=logs.RetentionDays.ONE_MONTH,
            removal_policy=RemovalPolicy.DESTROY,
        )

        self.orchestrator_log_group = logs.LogGroup(
            self,
            "OrchestratorLogGroup",
            log_group_name="/aws/lambda/edgar-orchestrator",
            retention=logs.RetentionDays.ONE_MONTH,
            removal_policy=RemovalPolicy.DESTROY,
        )

        self.extraction_log_group = logs.LogGroup(
            self,
            "ExtractionLogGroup",
            log_group_name="/aws/ecs/edgar-extraction-tasks",
            retention=logs.RetentionDays.ONE_MONTH,
            removal_policy=RemovalPolicy.DESTROY,
        )

        self.stepfunctions_log_group = logs.LogGroup(
            self,
            "StepFunctionsLogGroup",
            log_group_name="/aws/stepfunctions/edgar-pipeline",
            retention=logs.RetentionDays.ONE_MONTH,
            removal_policy=RemovalPolicy.DESTROY,
        )

        self.backfill_log_group = logs.LogGroup(
            self,
            "BackfillLogGroup",
            log_group_name="/aws/lambda/edgar-backfill",
            retention=logs.RetentionDays.ONE_MONTH,
            removal_policy=RemovalPolicy.DESTROY,
        )

        # =====================
        # CUSTOM METRICS NAMESPACE
        # =====================
        # Note: Custom metrics will be created by Lambda/ECS at runtime
        # Namespace: EDGAR/Pipeline

        # =====================
        # DASHBOARD (Basic - will be expanded later)
        # =====================
        self.dashboard = cloudwatch.Dashboard(
            self,
            "EdgarPipelineDashboard",
            dashboard_name="EDGAR-Pipeline-Overview",
        )

        # Add placeholder text widget
        self.dashboard.add_widgets(
            cloudwatch.TextWidget(
                markdown="# EDGAR Pipeline Dashboard\n\nMetrics will appear here once the pipeline is running.",
                width=24,
                height=2,
            )
        )

        # =====================
        # OUTPUTS
        # =====================
        CfnOutput(self, "RssPollerLogGroupName", value=self.rss_poller_log_group.log_group_name)
        CfnOutput(self, "DownloaderLogGroupName", value=self.downloader_log_group.log_group_name)
        CfnOutput(self, "DashboardName", value=self.dashboard.dashboard_name)
