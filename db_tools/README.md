# db_tool — read-only AI-agent database access

- This module db_tool provides a tool to AI agent to execute sql queries in the database.
- The sql queries are restricted to readonly i.e. SELECT or WITH ... SELECT.
- This tool mantains a database connection pool of maximum size of 5 open connections


## Layout
```
db_tool/
  config.py           # loads creds from AWS Secrets Manager (prod) or env vars (dev)
  db_pool.py           # connection pool, hardened to READ ONLY + statement_timeout
  sql_guard.py          # rejects anything that isn't a single safe SELECT
  query_executor.py     # ties it together: validate -> execute -> audit log
  agent_tool.py         # example tool schema + handler for an LLM agent framework
```
