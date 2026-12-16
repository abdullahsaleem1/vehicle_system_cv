"""Database engine and session handling (SQLAlchemy 2.0, PostgreSQL via psycopg 3)."""
from __future__ import annotations

from collections.abc import AsyncIterator

from fastapi import Depends
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import get_settings


class Base(DeclarativeBase):
    pass


_settings = get_settings()
# pool_size + max_overflow > worker_threads (+ the maintenance loop), see config.worker_threads.
engine = create_engine(_settings.database_url, pool_pre_ping=True, pool_size=_settings.worker_threads,
                       max_overflow=10, pool_timeout=10)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


async def get_db() -> AsyncIterator[Session]:
    """Request-scoped session.

    Deliberately an *async* generator even though the session is synchronous: FastAPI runs
    the cleanup of a sync generator dependency in the worker thread pool, so under load a
    finished request would keep its DB connection while queueing for a free thread, and
    new requests holding threads would wait for connections: a deadlock. Closing here, on
    the event loop, returns the connection immediately (a sub-millisecond local call).
    The sync endpoint itself still runs in the thread pool.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# The one database dependency every route uses. Reuse this object (do not write
# Depends(get_db) elsewhere) so they all share one concurrency limit:
#   scope="function"  closes the session as soon as the endpoint returns, before the
#                     response is sent, so a slow client never holds a DB connection;
#   max_concurrency   caps sessions at the thread count. Excess requests wait on the event
#                     loop without holding a thread or a connection, so the pool (sized
#                     above this) can never run dry. Found with scripts/bench_api.py.
DB = Depends(get_db, scope="function", max_concurrency=_settings.worker_threads)
