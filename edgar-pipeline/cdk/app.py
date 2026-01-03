#!/usr/bin/env python3
"""
EDGAR Pipeline CDK Application
Deploys all infrastructure for the SEC EDGAR data ingestion system.
"""
import os
import aws_cdk as cdk

from stacks.storage_stack import StorageStack
from stacks.database_stack import DatabaseStack
from stacks.queue_stack import QueueStack
from stacks.iam_stack import IamStack
from stacks.monitoring_stack import MonitoringStack
from stacks.lambda_stack import LambdaStack
from stacks.ecs_stack import EcsStack
from stacks.extraction_stack import ExtractionStack

# Configuration
env = cdk.Environment(
    account=os.environ.get("CDK_DEFAULT_ACCOUNT", "114594328643"),
    region=os.environ.get("CDK_DEFAULT_REGION", "us-east-1"),
)

app = cdk.App()

# Deploy stacks in dependency order
storage_stack = StorageStack(
    app, 
    "EdgarStorageStack",
    env=env,
    description="EDGAR Pipeline - S3 and DynamoDB storage resources"
)

queue_stack = QueueStack(
    app,
    "EdgarQueueStack",
    env=env,
    description="EDGAR Pipeline - SQS queues for filing processing"
)

database_stack = DatabaseStack(
    app,
    "EdgarDatabaseStack",
    env=env,
    description="EDGAR Pipeline - RDS PostgreSQL metadata database"
)

iam_stack = IamStack(
    app,
    "EdgarIamStack",
    storage_stack=storage_stack,
    queue_stack=queue_stack,
    env=env,
    description="EDGAR Pipeline - IAM roles and policies"
)

monitoring_stack = MonitoringStack(
    app,
    "EdgarMonitoringStack",
    env=env,
    description="EDGAR Pipeline - CloudWatch log groups and dashboards"
)

lambda_stack = LambdaStack(
    app,
    "EdgarLambdaStack",
    storage_stack=storage_stack,
    queue_stack=queue_stack,
    iam_stack=iam_stack,
    env=env,
    description="EDGAR Pipeline - Lambda functions for ingestion"
)

ecs_stack = EcsStack(
    app,
    "EdgarEcsStack",
    storage_stack=storage_stack,
    env=env,
    description="EDGAR Pipeline - ECS Fargate cluster for extraction"
)

extraction_stack = ExtractionStack(
    app,
    "EdgarExtractionStack",
    ecs_stack=ecs_stack,
    storage_stack=storage_stack,
    env=env,
    description="EDGAR Pipeline - Step Functions extraction workflow"
)

# Add tags to all resources
all_stacks = [
    storage_stack, queue_stack, database_stack, iam_stack,
    monitoring_stack, lambda_stack, ecs_stack, extraction_stack
]
for stack in all_stacks:
    cdk.Tags.of(stack).add("Project", "edgar-pipeline")
    cdk.Tags.of(stack).add("Environment", "dev")
    cdk.Tags.of(stack).add("ManagedBy", "cdk")

app.synth()


