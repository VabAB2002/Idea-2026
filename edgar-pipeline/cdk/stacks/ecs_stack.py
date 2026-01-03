"""
ECS Stack - Fargate cluster and task definitions for extraction
"""
from aws_cdk import (
    Stack,
    Duration,
    RemovalPolicy,
    aws_ecs as ecs,
    aws_ecr as ecr,
    aws_ec2 as ec2,
    aws_logs as logs,
    aws_iam as iam,
    CfnOutput,
)
from constructs import Construct

from stacks.storage_stack import StorageStack


class EcsStack(Stack):
    """Creates ECS Fargate cluster and task definitions for extraction."""

    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        storage_stack: StorageStack,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # =====================
        # ECR REPOSITORY
        # =====================
        self.ecr_repo = ecr.Repository(
            self,
            "ExtractorRepo",
            repository_name="edgar-extractor",
            removal_policy=RemovalPolicy.DESTROY,
            empty_on_delete=True,
            image_scan_on_push=True,
        )

        # =====================
        # VPC (use default for simplicity, or create new)
        # =====================
        self.vpc = ec2.Vpc(
            self,
            "ExtractorVpc",
            max_azs=2,
            nat_gateways=0,  # No NAT to save costs
            subnet_configuration=[
                ec2.SubnetConfiguration(
                    name="Public",
                    subnet_type=ec2.SubnetType.PUBLIC,
                    cidr_mask=24,
                ),
            ],
        )

        # =====================
        # ECS CLUSTER
        # =====================
        self.cluster = ecs.Cluster(
            self,
            "ExtractorCluster",
            cluster_name="edgar-extraction-cluster",
            vpc=self.vpc,
            container_insights_v2=ecs.ContainerInsights.ENABLED,
        )

        # =====================
        # LOG GROUP
        # =====================
        self.log_group = logs.LogGroup(
            self,
            "ExtractorLogs",
            log_group_name="/ecs/edgar-extractor",
            retention=logs.RetentionDays.ONE_MONTH,
            removal_policy=RemovalPolicy.DESTROY,
        )

        # =====================
        # ECS TASK EXECUTION ROLE (for ECR pull, logs)
        # =====================
        self.ecs_execution_role = iam.Role(
            self,
            "EcsExecutionRole",
            role_name="edgar-ecs-extractor-execution-role",
            assumed_by=iam.ServicePrincipal("ecs-tasks.amazonaws.com"),
            description="Execution role for EDGAR extraction ECS tasks",
        )
        self.ecs_execution_role.add_managed_policy(
            iam.ManagedPolicy.from_aws_managed_policy_name(
                "service-role/AmazonECSTaskExecutionRolePolicy"
            )
        )

        # =====================
        # ECS TASK ROLE (for S3, DynamoDB access)
        # =====================
        self.ecs_task_role = iam.Role(
            self,
            "EcsTaskRole",
            role_name="edgar-ecs-extractor-task-role",
            assumed_by=iam.ServicePrincipal("ecs-tasks.amazonaws.com"),
            description="Task role for EDGAR extraction ECS tasks",
        )

        # Grant S3 access
        storage_stack.raw_bucket.grant_read(self.ecs_task_role)
        storage_stack.structured_bucket.grant_read_write(self.ecs_task_role)

        # Grant DynamoDB access
        storage_stack.dedup_table.grant_read_write_data(self.ecs_task_role)
        storage_stack.content_table.grant_read_write_data(self.ecs_task_role)

        # CloudWatch Logs
        self.ecs_task_role.add_managed_policy(
            iam.ManagedPolicy.from_aws_managed_policy_name("CloudWatchLogsFullAccess")
        )

        # =====================
        # TASK DEFINITION
        # =====================
        self.task_definition = ecs.FargateTaskDefinition(
            self,
            "ExtractorTask",
            family="edgar-extractor",
            cpu=512,  # 0.5 vCPU
            memory_limit_mib=1024,  # 1 GB
            execution_role=self.ecs_execution_role,
            task_role=self.ecs_task_role,
            runtime_platform=ecs.RuntimePlatform(
                cpu_architecture=ecs.CpuArchitecture.ARM64,
                operating_system_family=ecs.OperatingSystemFamily.LINUX,
            ),
        )

        # Container definition
        self.container = self.task_definition.add_container(
            "ExtractorContainer",
            container_name="edgar-extractor",
            image=ecs.ContainerImage.from_ecr_repository(self.ecr_repo, tag="latest"),
            logging=ecs.LogDrivers.aws_logs(
                stream_prefix="extractor",
                log_group=self.log_group,
            ),
            environment={
                "RAW_BUCKET_NAME": storage_stack.raw_bucket.bucket_name,
                "STRUCTURED_BUCKET_NAME": storage_stack.structured_bucket.bucket_name,
                "CONTENT_TABLE_NAME": storage_stack.content_table.table_name,
                "DEDUP_TABLE_NAME": storage_stack.dedup_table.table_name,
                "RUST_LOG": "info",
            },
            essential=True,
        )

        # =====================
        # SECURITY GROUP
        # =====================
        self.security_group = ec2.SecurityGroup(
            self,
            "ExtractorSecurityGroup",
            vpc=self.vpc,
            description="Security group for EDGAR extractor tasks",
            allow_all_outbound=True,
        )

        # =====================
        # OUTPUTS
        # =====================
        CfnOutput(self, "EcrRepoUri", value=self.ecr_repo.repository_uri)
        CfnOutput(self, "ClusterArn", value=self.cluster.cluster_arn)
        CfnOutput(self, "TaskDefinitionArn", value=self.task_definition.task_definition_arn)
        CfnOutput(self, "VpcId", value=self.vpc.vpc_id)
