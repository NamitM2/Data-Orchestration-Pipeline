from __future__ import annotations

from abc import ABC, abstractmethod

from sqlalchemy import Column, DateTime, Integer, MetaData, String, Table, func
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.models import DeadLetterAudit

metadata = MetaData()

dead_letter_table = Table(
    "dead_letter_records",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("first_name", String(255), nullable=True),
    Column("last_name", String(255), nullable=True),
    Column("email", String(320), nullable=True),
    Column("error_reason", String(500), nullable=False),
    Column(
        "created_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    ),
)


class DeadLetterRepository(ABC):
    @abstractmethod
    async def store(self, record: DeadLetterAudit) -> None:
        raise NotImplementedError


class NoOpDeadLetterRepository(DeadLetterRepository):
    async def store(self, record: DeadLetterAudit) -> None:
        return None


class SqlAlchemyDeadLetterRepository(DeadLetterRepository):
    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine

    async def initialize(self) -> None:
        async with self.engine.begin() as connection:
            await connection.run_sync(metadata.create_all)

    async def store(self, record: DeadLetterAudit) -> None:
        async with self.engine.begin() as connection:
            await connection.execute(
                dead_letter_table.insert().values(
                    first_name=record.first_name,
                    last_name=record.last_name,
                    email=record.email,
                    error_reason=record.error_reason,
                )
            )


def build_dead_letter_repository(database_url: str | None) -> DeadLetterRepository:
    if not database_url:
        return NoOpDeadLetterRepository()
    engine = create_async_engine(database_url, future=True)
    return SqlAlchemyDeadLetterRepository(engine)
