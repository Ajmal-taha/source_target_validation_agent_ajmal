from dotenv import load_dotenv
load_dotenv()

from db_tools import run_agent_query

SELECT_QUERY = "SELECT * FROM source_schema.stock_metadata LIMIT 10"
INSERT_QUERY = "INSERT INTO TABLE source_schema.stock_metadata values"

result = run_agent_query(INSERT_QUERY, requested_by="agent-session-42")
if result.success:
    print(result.columns, result.rows)
else:
    print("rejected/failed:", result.error)