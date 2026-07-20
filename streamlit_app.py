"""
Streamlit chat frontend for the validation-script agent.

Run with:
    streamlit run streamlit_app.py

Each browser tab gets its own session_id (via st.session_state, which
Streamlit keeps per browser session), which maps 1:1 onto the agent's own
_SESSIONS memory in groq_agent.py — so two people using the app at once
won't see each other's conversations or in-progress validation tasks.
"""
import json
import os

import streamlit as st
from dotenv import load_dotenv

from groq_agent import reset_session, run_agent

load_dotenv()

st.set_page_config(page_title="SQL Validation Assistant", page_icon="🛠️", layout="centered")


def _init_session_state() -> None:
    if "session_id" not in st.session_state:
        import uuid

        st.session_state.session_id = str(uuid.uuid4())
    if "chat_history" not in st.session_state:
        # Our own display-only history: [{"role": "user"/"assistant", "content": str,
        # "tool_events": [(name, args_json, result_json), ...]}]
        # Kept separate from the agent's internal message list (groq_agent._SESSIONS)
        # since that one also holds system/tool-role messages we don't want to render
        # as chat bubbles.
        st.session_state.chat_history = []


def _render_tool_events(tool_events: list) -> None:
    if not tool_events:
        return
    with st.expander(f"🔧 {len(tool_events)} tool call(s) this turn"):
        for name, args_json, result_json in tool_events:
            st.markdown(f"**{name}**")
            try:
                st.code(json.dumps(json.loads(args_json), indent=2), language="json")
            except (json.JSONDecodeError, TypeError):
                st.code(str(args_json))
            try:
                st.code(json.dumps(json.loads(result_json), indent=2)[:2000], language="json")
            except (json.JSONDecodeError, TypeError):
                st.code(str(result_json)[:2000])


def main() -> None:
    _init_session_state()

    st.title("🛠️ SQL Validation Assistant")
    st.caption(
        "Describe a source/target table pair and I'll inspect the schema, "
        "propose natural keys, and write a validation script once you confirm."
    )

    with st.sidebar:
        st.header("Session")
        st.caption(f"ID: `{st.session_state.session_id[:8]}…`")
        if st.button("🔄 Reset conversation", use_container_width=True):
            reset_session(st.session_state.session_id)
            st.session_state.chat_history = []
            st.rerun()

        if not os.environ.get("GROQ_API_KEY"):
            st.warning("GROQ_API_KEY is not set. Add it to your .env file.", icon="⚠️")

    # Replay prior turns
    for turn in st.session_state.chat_history:
        with st.chat_message(turn["role"]):
            st.markdown(turn["content"])
            if turn["role"] == "assistant":
                _render_tool_events(turn.get("tool_events", []))

    # Handle new input
    prompt = st.chat_input("Ask about your database or describe a validation task…")
    if not prompt:
        return

    st.session_state.chat_history.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant"):
        tool_events: list = []

        def _on_tool_call(name: str, args_json: str, result_json: str) -> None:
            tool_events.append((name, args_json, result_json))

        placeholder = st.empty()
        with st.spinner("Working…"):
            try:
                answer = run_agent(
                    prompt,
                    session_id=st.session_state.session_id,
                    on_tool_call=_on_tool_call,
                )
            except Exception as e:  # Groq API errors, network issues, etc.
                answer = None
                st.error(f"Something went wrong: {e}")

        if answer is not None:
            placeholder.markdown(answer)
            _render_tool_events(tool_events)
            st.session_state.chat_history.append(
                {"role": "assistant", "content": answer, "tool_events": tool_events}
            )


if __name__ == "__main__":
    main()