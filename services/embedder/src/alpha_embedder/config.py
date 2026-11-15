import os

MODEL_REPO_ID = os.environ.get("MODEL_REPO_ID", "Qwen/Qwen3-Embedding-0.6B")
MODEL_PATH = os.environ.get("MODEL_PATH", "data/qwen3-embedding-0.6B/base")
ADAPTER_PATH = os.environ.get("ADAPTER_PATH") or None
MAX_INPUT_TOKENS = 1024
INFERENCE_BATCH_SIZE = 2
MODEL_VERSION = os.environ.get(
    "MODEL_VERSION",
    "qwen-embedding-0.6b-hackathon-lora-v1" if ADAPTER_PATH else "qwen3-embedding-0.6b-base-v1",
)
PREPARATION_VERSION = "text-preparation-v1"
