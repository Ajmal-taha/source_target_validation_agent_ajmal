# Source-and-Target table validation Agent

## Layout
```
db_tool/
  config.py           # loads creds from AWS Secrets Manager (prod) or env vars (dev)
  db_pool.py           # connection pool, hardened to READ ONLY + statement_timeout
  sql_guard.py          # rejects anything that isn't a single safe SELECT
  query_executor.py     # ties it together: validate -> execute -> audit log
  agent_tool.py         # example tool schema + handler for an LLM agent framework
script_tools/
  script_guard.py       # rejects any file write operations that are not sql or unsafe
  script_writer.py      # writes validated sql scripts into OUTPUT dir with header(metadata)
  agent_tool.py         # tool schema + handler for an LLM agent framework
groq_agent.py           # uses the groq api and connects tool with an LLM (openAI gpt)
streamlit_app.py        # provides an UI interface to interact with the AI agent
```

## Setup

```bash
pip install -r requirements.txt
```

Local dev env vars (or wire up `DB_SECRET_ARN` for prod, pointing at a
Secrets Manager secret with keys: host, port, dbname, username, password):

```bash
export DB_HOST=your-rds-endpoint.rds.amazonaws.com
export DB_PORT=5432
export DB_NAME=source_target_db
export DB_USER=llm_readonly
export DB_PASSWORD= 
export DB_SSLMODE=require

export GROQ_API_KEY=your_groq_api_key

export VALIDATION_SCRIPTS_DIR=generated_sql_scripts # optional
```

## Using it

```python
streamlit run streamlit_app.py
```

go to localhost:8501 if not redirected.
