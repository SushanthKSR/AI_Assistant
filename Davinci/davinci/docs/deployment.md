# AWS deployment setup

The CDK code is an initial deployment template. No resources have been deployed by preparing this repository.

1. Install Python dependencies with `pip install -e '.[dev,infra]'`, supported Node.js, AWS CDK CLI, and Docker.
2. Copy `infrastructure/config.example.json` to your environment-specific JSON file. Replace every placeholder.
3. Create an API-key secret whose SecretString is the JSON map documented in `.env.example`. Use distinct
   strong tokens per client. Do not commit this secret. ECS injects it into the gateway; rotate tokens by
   updating the secret and rolling the gateway tasks. The monitoring/training workers do not need API tokens.
4. Supply an ACM certificate for your private gateway hostname. Create a private DNS alias to the stack's
   internal load balancer after deployment. The generated ALB hostname itself will not match your certificate.
5. Supply approved Bedrock model/inference-profile ARNs, training ECR repository, and dataset bucket names.
   Include underlying model permissions if your inference profile requires them. Existing KMS-encrypted
   datasets or secrets may require explicit KMS grants, which the template cannot infer.
6. Review networking. The template creates a new VPC with one NAT gateway and two gateway tasks. Establish
   routes/peering or adapt it to your existing VPC so the business Lambdas can reach it and it can resolve
   and reach your EC2 model services. Narrow `caller_cidr` to your actual clients. Model endpoints must use
   HTTPS by default. The HTTPS load balancer forwards HTTP inside its security-group-restricted task network.
7. Set `DAVINCI_INFRA_CONFIG` to the reviewed configuration file; run `cdk synth` and `cdk diff` before deployment.

```bash
export DAVINCI_INFRA_CONFIG=infrastructure/config.production.json
cdk synth
# After reviewing the synthesized resources and IAM changes:
cdk deploy
```

The default example values support offline synthesis but cannot be used for a real deployment. Synthesis
builds asset manifests; `cdk deploy` builds/publishes Docker images and provisions billable resources.
Run CDK bootstrap in the selected account/region if needed before deployment.

Subscribe an operational destination to the SNS alert topic. Monitor both failure queues: Scheduler's queue
captures inability to deliver the monitoring invocation; the Lambda destination queue captures execution
failures after invocation. Monitor Step Functions failures/timeouts and the `telemetry_write_failed` log
signal as well. Configure workload-specific alarms, retention, backup recovery procedures, distributed quotas,
and load testing before accepting production traffic. The stack retains the data table and artifact bucket.

Metadata queries currently paginate the full selected partition/window. Large tenant registries, very high
request rates, or long monitoring windows need bounded APIs and time-partitioned telemetry storage. Start
with a staging workload and measure before expanding.
