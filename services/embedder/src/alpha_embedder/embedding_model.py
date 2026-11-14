from functools import lru_cache

import torch
from sentence_transformers import SentenceTransformer

QUERY_PROMPT = (
    "Instruct: Given a Russian business-learning query, retrieve relevant "
    "educational material passages that answer the query.\nQuery: "
)


class EmbeddingModel:
    def __init__(self):
        self.device = "cuda" if torch.cuda.is_available() else "cpu"

        model_kwargs = {}
        if self.device == "cuda":
            model_kwargs["torch_dtype"] = torch.float16

        self.model = SentenceTransformer(
            "/data/qwen3-embedding-0.6b/base",
            device=self.device,
            local_files_only=True,
            model_kwargs=model_kwargs,
            tokenizer_kwargs={"padding_side": "left"},
        )
        self.model.load_adapter("/data/qwen3-embedding-0.6b/lora")
        self.model.max_seq_length = 1024
        self.model.eval()
        self.query_prompt = QUERY_PROMPT
        self.tokenizer = self.model.tokenizer
        self.dimension = self.model.get_sentence_embedding_dimension()
        self.model_version = "qwen3-embedding-0.6b-hackathon-lora-v1"

    def encode_queries(self, texts):
        return self.model.encode(
            texts,
            prompt=self.query_prompt,
            normalize_embeddings=True,
            convert_to_numpy=True,
            batch_size=8,
            show_progress_bar=False,
        )

    def encode_documents(self, texts):
        return self.model.encode(
            texts,
            normalize_embeddings=True,
            convert_to_numpy=True,
            batch_size=8,
            show_progress_bar=False,
        )


@lru_cache(maxsize=1)
def get_embedding_model() -> EmbeddingModel:
    return EmbeddingModel()
