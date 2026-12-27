"""Synthesize with: python infrastructure/app.py. Deployment is a separate explicit action."""

import json
import os
import sys
from pathlib import Path

from aws_cdk import App, Environment

sys.path.insert(0, str(Path(__file__).parent))
from stack import DavinciStack

app = App(outdir=os.getenv("CDK_OUTDIR", "cdk.out"))
config_path = os.getenv("DAVINCI_INFRA_CONFIG", "infrastructure/config.example.json")
config = json.loads(Path(config_path).read_text())
DavinciStack(
    app,
    "Davinci",
    config=config,
    env=Environment(account=config["account"], region=config["region"]),
)
app.synth()
