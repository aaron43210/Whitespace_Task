# Database access: one pool, and every request runs in a transaction with its identity set,
# so Postgres row-level security filters every row (layer 2 of 3).
from contextlib import asynccontextmanager

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from app import config

pool = AsyncConnectionPool(config.DATABASE_URL, min_size=2, max_size=10, open=False,
                           kwargs={"row_factory": dict_row, "options": "-c statement_timeout=2000"})


@asynccontextmanager
async def identity_tx(identity):
    """Purpose: open a transaction with app.tenant / app.role / app.subject set (transaction-local).
    Arguments: identity - dict from auth.verify_token.
    Yields: an async connection whose queries are filtered by RLS."""
    async with pool.connection() as conn:
        async with conn.transaction():
            await conn.execute(
                "SELECT set_config('app.tenant', %s, true), set_config('app.role', %s, true), set_config('app.subject', %s, true)",
                (identity["tenant"], identity["role"], identity["subject"]))
            yield conn


async def fetch_all(conn, sql, params=()):
    cur = await conn.execute(sql, params)
    return await cur.fetchall()


async def fetch_one(conn, sql, params=()):
    cur = await conn.execute(sql, params)
    return await cur.fetchone()
