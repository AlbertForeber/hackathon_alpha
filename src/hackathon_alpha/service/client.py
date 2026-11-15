import httpx

from hackathon_alpha.config import settings


class MainSystemClient:
    def __init__(self):
        self.client = httpx.AsyncClient(base_url=settings.embedder_url, timeout=120)

    async def fit_texts(self, texts: list[str]) -> list[tuple[str, bool]]:
        response = await self.client.post("/fit_texts", json=texts)
        response.raise_for_status()

        return response.json()

    async def build_plan(self, block_texts: list[str]) -> list[dict]:
        response = await self.client.post("/build_plan", json=block_texts)
        response.raise_for_status()

        return response.json()

    async def create_embeddings_docs(self, texts: list[str]) -> list[list[float]]:
        response = await self.client.post("/embeddings", json={"texts": texts, "mode": "document"})
        response.raise_for_status()

        return response.json()

    async def create_embedding_query(self, query: str) -> list[float]:
        response = await self.client.post("/embeddings", json={"texts": [query], "mode": "query"})
        response.raise_for_status()

        return response.json()[0]

    async def close(self) -> None:
        await self.client.aclose()

    # то, что я хочу проверить
    async def build_plans(
        self,
        materials: dict[str, list[str]],
    ) -> dict[str, list[dict]]:
        response = await self.client.post(
            "/build_plans",
            json=materials,
        )
        response.raise_for_status()
        return response.json()


main_system_client = MainSystemClient()
