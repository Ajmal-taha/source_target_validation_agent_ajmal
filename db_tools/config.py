"""
Configuration loader for the AI-agent DB tool.

In production, credentials are pulled from AWS Secrets Manager.
Locally this falls back to env vars.
"""
import json
import logging
import os
from dataclasses import dataclass
from functools import lru_cache

# creating a logger object scoped to this specific module
logger = logging.getLogger(__name__)

# a data class to store the database configs
# frozen=True to make it immutable object
@dataclass(frozen=True)
class DBConfig:
    host: str
    port: int
    dbname: str
    user: str
    password: str
    sslmode: str = "require"  # RDS supports SSL by default — always use it


# cache the result using lru
# returns the same cached result throughout the life span of the process
@lru_cache(maxsize=1)
def get_db_config() -> DBConfig:
    """
    Load DB config once per process and cache it, so we don't hit
    Secrets Manager on every single query.
    """
    secret_arn = os.environ.get("DB_SECRET_ARN")
    if secret_arn:
        return _load_from_secrets_manager(secret_arn)

    # logging the warnings
    logger.warning("DB_SECRET_ARN not set — loading DB config from env vars (dev mode)")

    return DBConfig(
        host=os.environ["DB_HOST"],
        port=int(os.environ.get("DB_PORT", 5432)),
        dbname=os.environ["DB_NAME"],
        user=os.environ.get("DB_USER", "llm_readonly"),
        password=os.environ["DB_PASSWORD"],
        sslmode=os.environ.get("DB_SSLMODE", "require"),
    )


def _load_from_secrets_manager(secret_arn: str) -> DBConfig:
    """
    Pull the database credentials from AWS secrets manager.
    Called only when there is secret arn is present in .env
    """
    import boto3  # imported lazily so boto3 isn't a hard dependency for local dev

    client = boto3.client("secretsmanager")
    resp = client.get_secret_value(SecretId=secret_arn)
    secret = json.loads(resp["SecretString"])
    return DBConfig(
        host=secret["host"],
        port=int(secret.get("port", 5432)),
        dbname=secret["dbname"],
        user=secret["username"],
        password=secret["password"],
        sslmode=secret.get("sslmode", "require"),
    )
