"""Local endpoint for the smoke test; this is not a trained model."""

from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI()


class Payload(BaseModel):
    text: str


@app.post("/predict")
def predict(payload: Payload):
    return {"length": len(payload.text)}
