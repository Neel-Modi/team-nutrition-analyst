# Streamlit chat page for staff.  Run with:  streamlit run app.py
import asyncio

import streamlit as st

from agent import DB_PATH, MODEL, ask

st.set_page_config(page_title="Team Nutrition Analyst")
st.title("Team Nutrition Analyst")
st.caption(f"Model: {MODEL}  |  Database: {DB_PATH}  |  Read-only. Answers come from SQL you can check below each answer.")

if "history" not in st.session_state:
    st.session_state.history = []


def show(result):
    if result["error"]:
        st.error(result["error"])
    else:
        st.write(result["answer"])
    if result["sql"]:
        with st.expander("SQL used for this answer"):
            for sql in result["sql"]:
                st.code(sql, language="sql")


for item in st.session_state.history:
    with st.chat_message("user"):
        st.write(item["question"])
    with st.chat_message("assistant"):
        show(item)

question = st.chat_input("Ask about the team's meals, for example: who was under their protein target this week?")
if question:
    with st.chat_message("user"):
        st.write(question)
    with st.chat_message("assistant"):
        with st.spinner("Querying the database..."):
            result = asyncio.run(ask(question))
        show(result)
    st.session_state.history.append(result)
