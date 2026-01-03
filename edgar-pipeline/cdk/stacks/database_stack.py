"""
Database Stack - RDS PostgreSQL for metadata storage
"""
from aws_cdk import (
    Stack,
    Duration,
    RemovalPolicy,
    aws_ec2 as ec2,
    aws_rds as rds,
    CfnOutput,
)
from constructs import Construct


class DatabaseStack(Stack):
    """Creates RDS PostgreSQL database for EDGAR metadata."""

    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # =====================
        # VPC (Create a simple VPC for RDS)
        # =====================
        self.vpc = ec2.Vpc(
            self,
            "EdgarVpc",
            vpc_name="edgar-pipeline-vpc",
            max_azs=2,  # Free tier friendly
            nat_gateways=0,  # No NAT to save costs (Free Tier)
            subnet_configuration=[
                ec2.SubnetConfiguration(
                    name="public",
                    subnet_type=ec2.SubnetType.PUBLIC,
                    cidr_mask=24,
                ),
                ec2.SubnetConfiguration(
                    name="isolated",
                    subnet_type=ec2.SubnetType.PRIVATE_ISOLATED,
                    cidr_mask=24,
                ),
            ],
        )

        # =====================
        # SECURITY GROUP
        # =====================
        self.db_security_group = ec2.SecurityGroup(
            self,
            "DatabaseSecurityGroup",
            vpc=self.vpc,
            security_group_name="edgar-db-sg",
            description="Security group for EDGAR PostgreSQL database",
            allow_all_outbound=True,
        )

        # Allow PostgreSQL access from within VPC
        self.db_security_group.add_ingress_rule(
            peer=ec2.Peer.ipv4(self.vpc.vpc_cidr_block),
            connection=ec2.Port.tcp(5432),
            description="PostgreSQL access from VPC",
        )

        # =====================
        # RDS POSTGRESQL INSTANCE
        # =====================
        self.database = rds.DatabaseInstance(
            self,
            "MetadataDatabase",
            instance_identifier="edgar-metadata-db",
            engine=rds.DatabaseInstanceEngine.postgres(
                version=rds.PostgresEngineVersion.VER_15,
            ),
            instance_type=ec2.InstanceType.of(
                ec2.InstanceClass.T3,
                ec2.InstanceSize.MICRO,  # Free Tier eligible
            ),
            vpc=self.vpc,
            vpc_subnets=ec2.SubnetSelection(
                subnet_type=ec2.SubnetType.PRIVATE_ISOLATED,
            ),
            security_groups=[self.db_security_group],
            credentials=rds.Credentials.from_generated_secret(
                username="edgar_admin",
                secret_name="edgar-pipeline/db-credentials",
            ),
            database_name="edgar_db",
            allocated_storage=20,  # GB - Free Tier limit
            max_allocated_storage=20,  # Disable autoscaling for Free Tier
            storage_type=rds.StorageType.GP2,
            multi_az=False,  # Single AZ for Free Tier
            publicly_accessible=False,  # Private within VPC
            backup_retention=Duration.days(7),
            delete_automated_backups=True,
            removal_policy=RemovalPolicy.SNAPSHOT,  # Snapshot on delete
            deletion_protection=False,  # Disable for dev
        )

        # =====================
        # OUTPUTS
        # =====================
        CfnOutput(
            self,
            "VpcId",
            value=self.vpc.vpc_id,
        )
        CfnOutput(
            self,
            "DatabaseEndpoint",
            value=self.database.db_instance_endpoint_address,
        )
        CfnOutput(
            self,
            "DatabasePort",
            value=self.database.db_instance_endpoint_port,
        )
        CfnOutput(
            self,
            "DatabaseSecretArn",
            value=self.database.secret.secret_arn if self.database.secret else "N/A",
        )
        CfnOutput(
            self,
            "DatabaseName",
            value="edgar_db",
        )
