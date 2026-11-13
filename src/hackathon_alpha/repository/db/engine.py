from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from hackathon_alpha.config import settings

engine = create_async_engine(
    settings.database_url,
    echo=False,  # Выводить ли выполняемые SQL ,TODO - поставить false
    pool_pre_ping=True,  # Проверить соединение перед повторным использованием (может быть разорвано)
)

sessionLocal = async_sessionmaker(bind=engine, expire_on_commit=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    async with sessionLocal() as session:
        yield session
