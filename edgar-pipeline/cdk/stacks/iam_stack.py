"""
IAM Stack - Roles and Policies for EDGAR pipeline components
"""
from aws_cdk import (
    Stack,
    aws_iam as iam,
    CfnOutput,
)
from constructs import Construct

from stacks.storage_stack import StorageStack
from stacks.queue_stack import QueueStack


class IamStack(Stack):
    """Creates IAM roles and policies for EDGAR pipeline."""

    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        storage_stack: StorageStack,
        queue_stack: QueueStack,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # =====================
        # LAMBDA EXECUTION ROLE
        # =====================
        self.lambda_role = iam.Role(
            self,
            "LambdaExecutionRole",
            role_name="edgar-lambda-role",
            assumed_by=iam.ServicePrincipal("lambda.amazonaws.com"),
            description="Execution role for EDGAR Lambda functions",
        )

        # CloudWatch Logs permissions
        self.lambda_role.add_managed_policy(
            iam.ManagedPolicy.from_aws_managed_policy_name(
                "service-role/AWSLambdaBasicExecutionRole"
            )
        )

        # S3 permissions
        storage_stack.raw_bucket.grant_read_write(self.lambda_role)
        storage_stack.structured_bucket.grant_read_write(self.lambda_role)
        storage_stack.dlq_bucket.grant_write(self.lambda_role)

        # DynamoDB permissions
        storage_stack.dedup_table.grant_read_write_data(self.lambda_role)
        storage_stack.audit_table.grant_read_write_data(self.lambda_role)
        storage_stack.content_table.grant_read_write_data(self.lambda_role)

        # SQS permissions
        queue_stack.priority_queue.grant_send_messages(self.lambda_role)
        queue_stack.priority_queue.grant_consume_messages(self.lambda_role)
        queue_stack.standard_queue.grant_send_messages(self.lambda_role)
        queue_stack.standard_queue.grant_consume_messages(self.lambda_role)
        queue_stack.dlq.grant_send_messages(self.lambda_role)

        # =====================
        # ECS TASK ROLE
        # =====================
        self.ecs_task_role = iam.Role(
            self,
            "EcsTaskRole",
            role_name="edgar-ecs-task-role",
            assumed_by=iam.ServicePrincipal("ecs-tasks.amazonaws.com"),
            description="Task role for EDGAR ECS Fargate tasks",
        )

        # S3 permissions
        storage_stack.raw_bucket.grant_read(self.ecs_task_role)
        storage_stack.structured_bucket.grant_read_write(self.ecs_task_role)

        # DynamoDB permissions
        storage_stack.dedup_table.grant_read_write_data(self.ecs_task_role)
        storage_stack.content_table.grant_read_write_data(self.ecs_task_role)

        # CloudWatch Logs permissions
        self.ecs_task_role.add_managed_policy(
            iam.ManagedPolicy.from_aws_managed_policy_name(
                "CloudWatchLogsFullAccess"
            )
        )

        # =====================
        # ECS TASK EXECUTION ROLE
        # =====================
        self.ecs_execution_role = iam.Role(
            self,
            "EcsExecutionRole",
            role_name="edgar-ecs-execution-role",
            assumed_by=iam.ServicePrincipal("ecs-tasks.amazonaws.com"),
            description="Execution role for EDGAR ECS Fargate tasks",
        )

        self.ecs_execution_role.add_managed_policy(
            iam.ManagedPolicy.from_aws_managed_policy_name(
                "service-role/AmazonECSTaskExecutionRolePolicy"
            )
        )

        # =====================
        # STEP FUNCTIONS ROLE
        # =====================
        self.stepfunctions_role = iam.Role(
            self,
            "StepFunctionsRole",
            role_name="edgar-stepfunctions-role",
            assumed_by=iam.ServicePrincipal("states.amazonaws.com"),
            description="Execution role for EDGAR Step Functions",
        )

        # Lambda invoke permissions
        self.stepfunctions_role.add_to_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=["lambda:InvokeFunction"],
                resources=["*"],  # Will be scoped to specific functions later
            )
        )

        # ECS task permissions
        self.stepfunctions_role.add_to_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=[
                    "ecs:RunTask",
                    "ecs:StopTask",
                    "ecs:DescribeTasks",
                ],
                resources=["*"],  # Will be scoped to specific tasks later
            )
        )

        # IAM PassRole for ECS
        self.stepfunctions_role.add_to_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=["iam:PassRole"],
                resources=[
                    self.ecs_task_role.role_arn,
                    self.ecs_execution_role.role_arn,
                ],
            )
        )

        # Events permissions for waiting
        self.stepfunctions_role.add_to_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=[
                    "events:PutTargets",
                    "events:PutRule",
                    "events:DescribeRule",
                ],
                resources=["*"],
            )
        )

        # =====================
        # OUTPUTS
        # =====================
        CfnOutput(self, "LambdaRoleArn", value=self.lambda_role.role_arn)
        CfnOutput(self, "EcsTaskRoleArn", value=self.ecs_task_role.role_arn)
        CfnOutput(self, "EcsExecutionRoleArn", value=self.ecs_execution_role.role_arn)
        CfnOutput(self, "StepFunctionsRoleArn", value=self.stepfunctions_role.role_arn)
