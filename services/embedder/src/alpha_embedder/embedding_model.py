import logging
from functools import lru_cache
from pathlib import Path

import torch
from huggingface_hub import snapshot_download
from sentence_transformers import SentenceTransformer

from alpha_embedder import config, text_preparation

logger = logging.getLogger(__name__)


def ensure_model_downloaded() -> None:
    model_path = Path(config.MODEL_PATH)
    completion_marker = model_path / ".snapshot-complete"
    if completion_marker.is_file() and completion_marker.read_text() == config.MODEL_REPO_ID:
        return

    logger.info("Downloading %s to %s", config.MODEL_REPO_ID, model_path)
    snapshot_download(repo_id=config.MODEL_REPO_ID, local_dir=model_path)
    completion_marker.write_text(config.MODEL_REPO_ID)


QUERY_PROMPT = (
    "Instruct: Given a Russian business-learning query, retrieve relevant "
    "educational material passages that answer the query.\nQuery: "
)


class EmbeddingModel:
    def __init__(self):
        ensure_model_downloaded()
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        logger.info("Chosen device: %s", self.device)

        model_kwargs = {}
        if self.device == "cuda":
            model_kwargs["torch_dtype"] = torch.float16

        self.model = SentenceTransformer(
            config.MODEL_PATH,
            device=self.device,
            local_files_only=True,
            model_kwargs=model_kwargs,
            tokenizer_kwargs={"padding_side": "left"},
        )
        if config.ADAPTER_PATH:
            self.model.load_adapter(config.ADAPTER_PATH)
        self.model.max_seq_length = config.MAX_INPUT_TOKENS
        self.model.eval()
        self.query_prompt = QUERY_PROMPT
        self.tokenizer = self.model.tokenizer
        self.dimension = self.model.get_sentence_embedding_dimension()
        self.model_version = config.MODEL_VERSION
        logger.info("Model loaded: %s, device=%s", self.model_version, self.device)

    def encode_queries(self, texts):
        return self.model.encode(
            texts,
            prompt=self.query_prompt,
            normalize_embeddings=True,
            convert_to_numpy=True,
            batch_size=config.INFERENCE_BATCH_SIZE,
            show_progress_bar=False,
        )

    def encode_documents(self, texts):
        return self.model.encode(
            texts,
            normalize_embeddings=True,
            convert_to_numpy=True,
            batch_size=config.INFERENCE_BATCH_SIZE,
            show_progress_bar=False,
        )

    def prepare_documents(self, texts: list[str]) -> list[tuple[str, bool]]:
        if not texts:
            return []

        return text_preparation.fit_embedding_texts(
            texts=texts, tokenizer=self.tokenizer, max_tokens=config.MAX_INPUT_TOKENS
        )

    def build_fragment_plan(self, block_texts: list[str]) -> list[dict]:
        """Один RPC. Возвращает план разбиения по индексам блоков."""
        if not block_texts:
            return []

        def fits(text):
            ids = self.tokenizer.encode(text, add_special_tokens=True, truncation=False)
            return len(ids) <= config.MAX_INPUT_TOKENS

        plan = []
        cur = ""
        cur_indexes = []
        cur_truncated = False

        for idx, block_text in enumerate(block_texts):
            candidate = cur + "\n" + block_text if cur else block_text
            if fits(candidate):
                cur = candidate
                cur_indexes.append(idx)
                continue

            if cur:
                plan.append(
                    {
                        "block_indexes": cur_indexes,
                        "text": cur,
                        "truncated": cur_truncated,
                    }
                )
                cur, cur_indexes, cur_truncated = "", [], False

            truncated = False
            if not fits(block_text):
                block_text, truncated = self.prepare_documents([block_text])[0]

            cur = block_text
            cur_indexes = [idx]
            cur_truncated = truncated

        if cur:
            plan.append(
                {
                    "block_indexes": cur_indexes,
                    "text": cur,
                    "truncated": cur_truncated,
                }
            )
        return plan


@lru_cache(maxsize=1)
def get_embedding_model() -> EmbeddingModel:
    return EmbeddingModel()
