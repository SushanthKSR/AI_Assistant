import json
from pathlib import Path

from aws_cdk import (
    CfnOutput,
    Duration,
    RemovalPolicy,
    Stack,
)
from aws_cdk import aws_certificatemanager as acm
from aws_cdk import aws_dynamodb as dynamodb
from aws_cdk import aws_ec2 as ec2
from aws_cdk import aws_ecr_assets as ecr_assets
from aws_cdk import aws_ecs as ecs
from aws_cdk import aws_ecs_patterns as patterns
from aws_cdk import aws_iam as iam
from aws_cdk import aws_lambda as lambda_
from aws_cdk import aws_logs as logs
from aws_cdk import aws_s3 as s3
from aws_cdk import aws_scheduler as scheduler
from aws_cdk import aws_secretsmanager as secrets
from aws_cdk import aws_sns as sns
from aws_cdk import aws_sqs as sqs
from aws_cdk import aws_stepfunctions as sfn
from aws_cdk import aws_stepfunctions_tasks as tasks
from constructs import Construct


class DavinciStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, *, config, **kwargs):
        super().__init__(scope, construct_id, **kwargs)
        root = str(Path(__file__).resolve().parents[1])
        exclude = [
            ".venv",
            ".git",
            ".env",
            ".davinci",
            "cdk.out",
            "**/__pycache__",
            ".pytest_cache",
            ".ruff_cache",
            "**/*.egg-info",
        ]
        bucket = s3.Bucket(
            self,
            "Artifacts",
            versioned=True,
            encryption=s3.BucketEncryption.S3_MANAGED,
            enforce_ssl=True,
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            removal_policy=RemovalPolicy.RETAIN,
        )
        table = dynamodb.Table(
            self,
            "Records",
            partition_key=dynamodb.Attribute(name="pk", type=dynamodb.AttributeType.STRING),
            sort_key=dynamodb.Attribute(name="sk", type=dynamodb.AttributeType.STRING),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            point_in_time_recovery_specification=dynamodb.PointInTimeRecoverySpecification(
                point_in_time_recovery_enabled=True
            ),
            removal_policy=RemovalPolicy.RETAIN,
        )
        topic = sns.Topic(self, "MonitoringAlerts")
        training_role = iam.Role(
            self, "TrainingRole", assumed_by=iam.ServicePrincipal("sagemaker.amazonaws.com")
        )
        bucket.grant_read_write(training_role)
        for name in config["data_buckets"]:
            imported = s3.Bucket.from_bucket_name(self, f"Data-{name}", name)
            imported.grant_read(training_role)
        training_role.add_to_policy(
            iam.PolicyStatement(actions=["ecr:GetAuthorizationToken"], resources=["*"])
        )
        training_role.add_to_policy(
            iam.PolicyStatement(
                actions=[
                    "ecr:BatchGetImage",
                    "ecr:GetDownloadUrlForLayer",
                    "ecr:BatchCheckLayerAvailability",
                ],
                resources=config["training_repository_arns"],
            )
        )
        training_role.add_to_policy(
            iam.PolicyStatement(
                actions=["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents"],
                resources=[
                    self.format_arn(
                        service="logs", resource="log-group", resource_name="/aws/sagemaker/*"
                    )
                ],
            )
        )
        environment = {
            "DAVINCI_BACKEND": "aws",
            "DAVINCI_AWS_REGION": self.region,
            "DAVINCI_TABLE_NAME": table.table_name,
            "DAVINCI_ARTIFACT_BUCKET": bucket.bucket_name,
            "DAVINCI_TRAINING_ROLE_ARN": training_role.role_arn,
            "DAVINCI_ALLOWED_DATA_BUCKETS": json.dumps(config["data_buckets"]),
            "DAVINCI_ALLOWED_TRAINING_IMAGE_PREFIXES": json.dumps(
                config["training_image_prefixes"]
            ),
            "DAVINCI_ALLOWED_HTTP_HOSTS": json.dumps(config["http_hosts"]),
            "DAVINCI_ALLOWED_PLUGINS": json.dumps(config.get("plugins", ["http", "bedrock"])),
            "DAVINCI_ALLOWED_SECRET_PREFIXES": json.dumps(config.get("provider_secret_arns", [])),
            "DAVINCI_ALERT_TOPIC_ARN": topic.topic_arn,
        }

        def worker(name, handler, timeout):
            fn = lambda_.DockerImageFunction(
                self,
                name,
                code=lambda_.DockerImageCode.from_image_asset(
                    root,
                    file="Dockerfile.worker",
                    cmd=[handler],
                    exclude=exclude,
                    platform=ecr_assets.Platform.LINUX_AMD64,
                ),
                architecture=lambda_.Architecture.X86_64,
                environment=environment,
                timeout=Duration.seconds(timeout),
                memory_size=512,
            )
            table.grant_read_write_data(fn)
            bucket.grant_read_write(fn)
            return fn

        monitor = worker("Monitor", "davinci.workers.monitoring_handler", 120)
        trainer = worker("Trainer", "davinci.workers.training_handler", 60)
        topic.grant_publish(monitor)
        trainer.add_to_role_policy(
            iam.PolicyStatement(
                actions=[
                    "sagemaker:CreateTrainingJob",
                    "sagemaker:DescribeTrainingJob",
                    "sagemaker:AddTags",
                ],
                resources=[
                    self.format_arn(
                        service="sagemaker", resource="training-job", resource_name="dv-*"
                    )
                ],
            )
        )
        trainer.add_to_role_policy(
            iam.PolicyStatement(
                actions=["iam:PassRole"],
                resources=[training_role.role_arn],
                conditions={"StringEquals": {"iam:PassedToService": "sagemaker.amazonaws.com"}},
            )
        )
        poll = tasks.LambdaInvoke(
            self, "SubmitOrPollTraining", lambda_function=trainer, payload_response_only=True
        )
        failed = tasks.LambdaInvoke(
            self,
            "RecordWorkflowFailure",
            lambda_function=trainer,
            payload_response_only=True,
            payload=sfn.TaskInput.from_object(
                {
                    "action": "workflow_failed",
                    "tenant": sfn.JsonPath.string_at("$.tenant"),
                    "job_name": sfn.JsonPath.string_at("$.job_name"),
                }
            ),
        )
        failed.next(sfn.Fail(self, "TrainingOrchestrationFailed"))
        poll.add_catch(failed, result_path="$.workflow_error")
        wait = sfn.Wait(self, "WaitForTraining", time=sfn.WaitTime.duration(Duration.seconds(30)))
        decision = sfn.Choice(self, "TrainingFinished")
        poll.next(decision)
        decision.when(
            sfn.Condition.string_equals("$.state", "Completed"),
            sfn.Succeed(self, "CandidateArtifactsReady"),
        )
        decision.when(
            sfn.Condition.or_(
                sfn.Condition.string_equals("$.state", "Failed"),
                sfn.Condition.string_equals("$.state", "Stopped"),
            ),
            sfn.Fail(self, "TrainingFailedOrStopped"),
        )
        decision.otherwise(wait)
        wait.next(poll)
        machine = sfn.StateMachine(
            self,
            "TrainingWorkflow",
            definition_body=sfn.DefinitionBody.from_chainable(poll),
            timeout=Duration.days(9),
        )
        environment["DAVINCI_TRAINING_STATE_MACHINE_ARN"] = machine.state_machine_arn

        # Internal HTTPS load balancer. Callers must have network access to this VPC.
        vpc = ec2.Vpc(self, "Network", max_azs=2, nat_gateways=1)
        cluster = ecs.Cluster(self, "Cluster", vpc=vpc)
        certificate = acm.Certificate.from_certificate_arn(
            self, "Certificate", config["certificate_arn"]
        )
        api_secret = secrets.Secret.from_secret_complete_arn(
            self, "APIKeys", config["api_keys_secret_arn"]
        )
        gateway = patterns.ApplicationLoadBalancedFargateService(
            self,
            "Gateway",
            cluster=cluster,
            cpu=512,
            memory_limit_mib=1024,
            desired_count=2,
            public_load_balancer=False,
            certificate=certificate,
            listener_port=443,
            open_listener=False,
            task_image_options=patterns.ApplicationLoadBalancedTaskImageOptions(
                image=ecs.ContainerImage.from_asset(
                    root,
                    file="Dockerfile",
                    exclude=exclude,
                    platform=ecr_assets.Platform.LINUX_AMD64,
                ),
                container_port=8000,
                environment=environment,
                secrets={"DAVINCI_API_KEYS": ecs.Secret.from_secrets_manager(api_secret)},
                log_driver=ecs.LogDrivers.aws_logs(
                    stream_prefix="davinci", log_retention=logs.RetentionDays.ONE_MONTH
                ),
            ),
        )
        gateway.load_balancer.connections.allow_from(
            ec2.Peer.ipv4(config["caller_cidr"]), ec2.Port.tcp(443)
        )
        gateway.target_group.configure_health_check(path="/ready", healthy_http_codes="200")
        gateway.load_balancer.set_attribute("idle_timeout.timeout_seconds", "180")
        role = gateway.task_definition.task_role
        table.grant_read_write_data(role)
        bucket.grant_read_write(role)
        topic.grant_publish(role)
        machine.grant_start_execution(role)
        for name in config["data_buckets"]:
            s3.Bucket.from_bucket_name(self, f"GatewayData-{name}", name).grant_read(role)
        role.add_to_policy(
            iam.PolicyStatement(
                actions=["bedrock:InvokeModel"], resources=config["bedrock_resource_arns"]
            )
        )
        role.add_to_policy(
            iam.PolicyStatement(
                actions=["sagemaker:StopTrainingJob"],
                resources=[
                    self.format_arn(
                        service="sagemaker", resource="training-job", resource_name="dv-*"
                    )
                ],
            )
        )
        if config.get("provider_secret_arns"):
            role.add_to_policy(
                iam.PolicyStatement(
                    actions=["secretsmanager:GetSecretValue"],
                    resources=config["provider_secret_arns"],
                )
            )
        schedule_role = iam.Role(
            self, "SchedulerRole", assumed_by=iam.ServicePrincipal("scheduler.amazonaws.com")
        )
        monitor.grant_invoke(schedule_role)
        dlq = sqs.Queue(
            self,
            "SchedulerDeliveryFailures",
            encryption=sqs.QueueEncryption.SQS_MANAGED,
            retention_period=Duration.days(14),
        )
        dlq.grant_send_messages(schedule_role)
        # Lambda execution failures are distinct from Scheduler delivery failures.
        execution_dlq = sqs.Queue(
            self, "MonitorExecutionFailures", encryption=sqs.QueueEncryption.SQS_MANAGED
        )
        from aws_cdk import aws_lambda_destinations as destinations

        monitor.configure_async_invoke(
            max_event_age=Duration.hours(1),
            retry_attempts=2,
            on_failure=destinations.SqsDestination(execution_dlq),
        )
        for tenant in config["tenants"]:
            scheduler.CfnSchedule(
                self,
                f"Monitor-{tenant}",
                schedule_expression="rate(15 minutes)",
                flexible_time_window=scheduler.CfnSchedule.FlexibleTimeWindowProperty(mode="OFF"),
                target=scheduler.CfnSchedule.TargetProperty(
                    arn=monitor.function_arn,
                    role_arn=schedule_role.role_arn,
                    input=json.dumps(
                        {"tenant": tenant, "scheduled_time": "<aws.scheduler.scheduled-time>"}
                    ),
                    retry_policy=scheduler.CfnSchedule.RetryPolicyProperty(
                        maximum_event_age_in_seconds=3600, maximum_retry_attempts=3
                    ),
                    dead_letter_config=scheduler.CfnSchedule.DeadLetterConfigProperty(
                        arn=dlq.queue_arn
                    ),
                ),
            )
        CfnOutput(self, "LoadBalancerDNS", value=gateway.load_balancer.load_balancer_dns_name)
        CfnOutput(self, "ArtifactBucket", value=bucket.bucket_name)
        CfnOutput(self, "TrainingStateMachine", value=machine.state_machine_arn)
        CfnOutput(self, "AlertTopic", value=topic.topic_arn)
        CfnOutput(self, "VpcId", value=vpc.vpc_id)
