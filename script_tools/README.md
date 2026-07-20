# script_tools — AI-Agent access to write sql scripts into an OUTPUT dir

- This module script_tools provides a tool to AI agent to write sql scripts into an OUTPUT dir.
- The write operations are limited to only .sql files with only readonly (select) statements.


## Layout
```
script_tools/
  script_guard.py       # rejects any file write operations that are not sql or unsafe
  script_writer.py      # writes validated sql scripts into OUTPUT dir with header(metadata)
  agent_tool.py         # tool schema + handler for an LLM agent framework
```