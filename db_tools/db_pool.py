"""
Connection pool for the llm_readonly role.

- A small fixed-size pool (maxconn=5). AI agent traffic is bursty but low
  concurrency — you don't want a buggy agent loop opening hundreds of
  connections against RDS and eating your max_connections budget.
- Every connection is re-hardened at checkout time:
    * SET default_transaction_read_only = on   -> defense-in-depth on top
      of the llm_readonly GRANTs you already applied
    * SET statement_timeout                    -> defense-in-depth on top
      of ALTER ROLE llm_readonly SET statement_timeout = '15s'
    * search_path locked to source_schema/target_schema only, so the agent
      can't accidentally (or via prompt injection) reference something
      outside what it was scoped to
- Broken connections are closed and dropped instead of returned to the pool, so one
  bad connection can't poison future requests.
"""
import logging
import threading
from contextlib import contextmanager
from typing import Iterator, Optional

import psycopg2
import psycopg2.pool

# importing the get_db_config from config module
from .config import get_db_config

# creating a logger object scoped to this specific module
logger = logging.getLogger(__name__)

# harcoding the allowed schemas to be queried
_ALLOWED_SCHEMAS = "source_schema,target_schema"
# hardcoding the timeout(15 secs)
_STATEMENT_TIMEOUT_MS = 15_000  # keep this in sync with the ALTER ROLE setting

# thread lock used for accessing the database connection pool
_pool_lock = threading.Lock()
# the the database connection pool
_pool: Optional[psycopg2.pool.ThreadedConnectionPool] = None


def _init_pool() -> psycopg2.pool.ThreadedConnectionPool:
    """
    Initializing a database connection pool containing
    maximum 5 connections or atleast 1 connection
    using psycopg2.pool
    """

    # database config
    cfg = get_db_config()


    return psycopg2.pool.ThreadedConnectionPool(
        minconn=1,
        maxconn=5,
        host=cfg.host,
        port=cfg.port,
        dbname=cfg.dbname,
        user=cfg.user,
        password=cfg.password,
        sslmode=cfg.sslmode,
        connect_timeout=5,  # fail fast if RDS is unreachable, don't hang the agent
        options=f"-c search_path={_ALLOWED_SCHEMAS}",
    )


def _get_pool() -> psycopg2.pool.ThreadedConnectionPool:
    """
    creates the pool object once (first time), then reuse the same object 
    for every future call
    need for lock usage:
        - multiple agents can call _get_pool() concurrently using different threads.
        - this can cause concurrency error when more than one thread is trying to 
            get the connection pool and its empty and trying to initialize it.
        - as a result pool may be initialized more than one time causing overwriting and 
            unused extra pool connections being leaked.
        - thus using locks to allow only one thread at a time to check and initialize pool
    """

    # use global _pool instead of creating a new local one
    global _pool

    # checking if _pool is empty and needs to be created or not
    if _pool is None:
        # acquiring lock so that only one thread can proceed
        with _pool_lock:
            # lock acquired and checking if the pool is still empty and need to be created
            if _pool is None:  # double-checked locking for thread safety
                # finally creating the pool
                _pool = _init_pool()
                logger.info("DB connection pool initialized")

    # return the database connection pool
    return _pool


@contextmanager
def get_connection() -> Iterator["psycopg2.extensions.connection"]:
    """
    A context manager to handle database connection requests.(checkout the end to undestand context manager)
    Returns a iterator to database connection pool using yeild.
    Checkout a connection, harden it, yield it, and always return it
    (or discard it if it came back in a bad state i.e. aborted tx, network blip).
    """
    
    # getting database connection pool
    pool = _get_pool()
    # checkout one single connection from pool
    conn = pool.getconn()

    try:
        # every transaction must be commited or rollbacked manually
        conn.autocommit = False

        # hardening the connection by setting timeout and allow readonly transactions only
        with conn.cursor() as cur:
            cur.execute(f"SET statement_timeout = {_STATEMENT_TIMEOUT_MS}")
            cur.execute("SET default_transaction_read_only = on")

        # yeilding the transaction
        yield conn
    except psycopg2.Error:
        # connection may be in a bad state (aborted tx, network blip).
        # instead of returning a poisoned connection to the pool ask the
        # pool to close the connection and drop it.
        pool.putconn(conn, close=True)

        # raising the same exception
        raise
    else:
        # if try block succeeds
        # never commit, only rollback since we are only performing read onyl operations
        conn.rollback()  
        # put connection back in pool.
        pool.putconn(conn)

"""
Context manager is used along 'with' statement.
ex: 1)with conn.cursor() as cur:
    2) with FILE as file:
it guarantees clean up code when exiting the block.
usually written in a class with __enter__ and/or __exit__ methods
shorter way: @context_manager + 'yeild'

mental model:

- Everything before the yield = the code that runs when you write 
    'with get_connection() as conn:' — i.e. the "setup" / __enter__ phase.
- The value passed to yield = the thing that gets bound to 'conn' in 'as conn:'.
- Everything after the yield = the "cleanup" / __exit__ phase .
    this runs when the with block ends, whether it ended normally or via an exception.
"""