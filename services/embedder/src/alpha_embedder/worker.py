import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from itertools import count
from time import perf_counter

from fastapi import HTTPException

from alpha_embedder.embedding_model import get_embedding_model

logger = logging.getLogger(__name__)


class EmbeddingWorker:
    def __init__(self):
        self.__executor = ThreadPoolExecutor(max_workers=1)
        self.__queue = asyncio.PriorityQueue(64)
        self.__model = None
        self.__consumer = None
        self.__count = count()

    async def start(self):
        loop = asyncio.get_running_loop()
        self.__model = await loop.run_in_executor(self.__executor, get_embedding_model)

        self.__consumer = asyncio.create_task(self.__consume_jobs())

    async def stop(self):
        await self.__queue.join()  # ожидаем конца обработки всех оставшихся текстов

        if self.__consumer:
            self.__consumer.cancel()  # после завершения - закрываем обработчик

            # Для каждого ожидающего закрытую корутину asyncio выбрасывает CancelledError
            # но если ожидающий нет, питон дает предупреждение о необработанном исключении
            # поэтому мы явно отлавливаем это исключение и игнорируем его
            with suppress(asyncio.CancelledError):
                await self.__consumer

        await asyncio.to_thread(self.__executor.shutdown, wait=True)

    async def submit(self, texts: list[str], mode: str) -> list[list[float]]:
        seq = next(self.__count)
        priority = 0 if mode == "query" else 1

        # Не создаем вручную, т.к. Future должен быть пиривязан к конкретному event loop
        # в некоторых случаях при ручном создании Future привязывается к несуществующему или закрытому event loop
        # а такой подход избавляет от лишних потеницальных проблем
        res_future: asyncio.Future[list[list[float]]] = asyncio.get_running_loop().create_future()

        try:
            logger.debug("Queued job with seq: %d, priority: %d", seq, priority)
            self.__queue.put_nowait((priority, seq, texts, mode, res_future))
        except asyncio.QueueFull:
            raise HTTPException(503, "Queue is full")

        try:
            async with asyncio.timeout(120):
                vectors = await res_future
        except TimeoutError:
            logger.error("Timed out for job with seq: %d, priority: %d", seq, priority)
            raise HTTPException(504, "Embedding request timed out")

        return vectors

    def __encode(self, texts: list[str], mode):
        method = self.__model.encode_queries if mode == "query" else self.__model.encode_documents

        return method(texts).tolist()

    async def __consume_jobs(self):
        loop = asyncio.get_running_loop()

        while True:
            priority, seq, texts, mode, result_future = await self.__queue.get()
            st = perf_counter()
            logger.debug("Processing job with seq: %d, priority: %d", seq, priority)

            try:
                # Если ручка завершилась по таймауту
                if result_future.cancelled():
                    continue

                vectors = await loop.run_in_executor(self.__executor, self.__encode, texts, mode)
            except Exception:
                logger.exception("Failed to process job with seq: %d, priority: %d", seq, priority)

                if not result_future.done():
                    result_future.set_exception(HTTPException(500, "Failed to create embeddings"))
            else:
                if not result_future.done():
                    result_future.set_result(vectors)
                    logger.debug(
                        "Successfully proccessed job with seq: %d, priority: %d. Time elapsed: %.3f",
                        seq,
                        priority,
                        perf_counter() - st,
                    )
                else:
                    logger.warning(
                        "Computed, but result discarded with seq: %d, priority: %d. Time elapsed: %.3f",
                        seq,
                        priority,
                        perf_counter() - st,
                    )

            finally:
                self.__queue.task_done()
