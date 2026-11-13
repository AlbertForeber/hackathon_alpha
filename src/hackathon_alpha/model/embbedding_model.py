from functools import lru_cache


class EmbbeddingModel:
    def __init__(self):
        # Здесь будет инициализация токенизатора.
        self.embedding_model = ""


@lru_cache(maxsize=1)
def get_embedding_model() -> EmbbeddingModel:
    return EmbbeddingModel()
