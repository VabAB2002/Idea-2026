"""
Extraction Stack - Step Functions workflow for orchestrating extraction
"""
import json
from aws_cdk import (
    Stack,
    Duration,
    aws_stepfunctions as sfn,
    aws_stepfunctions_tasks as tasks,
    aws_ecs as ecs,
    aws_ec2 as ec2,
    aws_logs as logs,
    CfnOutput,
)
from constructs import Construct

from stacks.ecs_stack import EcsStack
from stacks.storage_stack import StorageStack


class ExtractionStack(Stack):
    """Creates Step Functions workflow for extraction orchestration."""

    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        ecs_stack: EcsStack,
        storage_stack: StorageStack,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # =====================
        # ECS RUN TASK
        # =====================
        run_extraction = tasks.EcsRunTask(
            self,
            "RunExtraction",
            integration_pattern=sfn.IntegrationPattern.RUN_JOB,
            cluster=ecs_stack.cluster,
            task_definition=ecs_stack.task_definition,
            launch_target=tasks.EcsFargateLaunchTarget(
                platform_version=ecs.FargatePlatformVersion.LATEST,
            ),
            subnets=ec2.SubnetSelection(
                subnet_type=ec2.SubnetType.PUBLIC,
            ),
            security_groups=[ecs_stack.security_group],
            assign_public_ip=True,  # Needed for public subnet without NAT
            container_overrides=[
                tasks.ContainerOverride(
                    container_definition=ecs_stack.container,
                    command=sfn.JsonPath.list_at("$.command"),
                )
            ],
            result_path="$.extraction_result",
        )

        # =====================
        # SUCCESS STATE
        # =====================
        success = sfn.Succeed(
            self,
            "ExtractionComplete",
            comment="Filing extraction completed successfully",
        )

        # =====================
        # FAILURE STATE
        # =====================
        failure = sfn.Fail(
            self,
            "ExtractionFailed",
            cause="Extraction task failed",
            error="EXTRACTION_ERROR",
        )

        # =====================
        # ERROR HANDLING
        # =====================
        run_extraction.add_catch(
            failure,
            errors=["States.ALL"],
            result_path="$.error",
        )

        # =====================
        # WORKFLOW DEFINITION
        # =====================
        definition = run_extraction.next(success)

        # =====================
        # STATE MACHINE
        # =====================
        self.state_machine = sfn.StateMachine(
            self,
            "ExtractionStateMachine",
            state_machine_name="edgar-extraction-workflow",
            definition_body=sfn.DefinitionBody.from_chainable(definition),
            timeout=Duration.hours(1),
            tracing_enabled=True,
            logs=sfn.LogOptions(
                destination=logs.LogGroup(
                    self,
                    "StateMachineLogs",
                    log_group_name="/stepfunctions/edgar-extraction",
                ),
                level=sfn.LogLevel.ALL,
            ),
        )

        # =====================
        # OUTPUTS
        # =====================
        CfnOutput(self, "StateMachineArn", value=self.state_machine.state_machine_arn)
        CfnOutput(self, "StateMachineName", value=self.state_machine.state_machine_name)

        # Output example input for invoking the state machine
        example_input = {
            "accession_number": "0001325878-26-000002",
            "cik": "0001325878",
            "form_type": "8-K",
            "command": [
                "--accession-number", "0001325878-26-000002",
                "--cik", "0001325878",
                "--form-type", "8-K"
            ]
        }
        CfnOutput(
            self,
            "ExampleInput",
            value=json.dumps(example_input),
            description="Example input for starting an extraction",
        )
