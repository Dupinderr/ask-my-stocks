import os

import streamlit as st

st.set_page_config(page_title="Financial Insight Copilot", layout="centered")

# Streamlit Cloud exposes secrets as env vars, but set it explicitly so the
# import below finds the key whether it came from secrets or a local .env.
try:
    if "GROQ_API_KEY" in st.secrets:
        os.environ["GROQ_API_KEY"] = st.secrets["GROQ_API_KEY"]
except FileNotFoundError:
    pass  # no secrets.toml locally — .env supplies the key instead

# Imported after the key is in the environment: app.py builds the Groq
# client at import time. Calling these directly means there's no FastAPI
# backend to run — the whole thing works as a single Streamlit process.
from app import explain_result, generate_sql_with_retry

st.title("📊 Financial Insight Copilot")
st.caption("Ask questions about NSE stock data in plain English.")

if not os.getenv("GROQ_API_KEY"):
    st.error("GROQ_API_KEY is not set. Add it to this app's secrets, or to a local `.env`.")
    st.stop()

if "history" not in st.session_state:
    st.session_state.history = []

question = st.text_input("Ask a question", placeholder="Which sector had the highest average volatility?")

if st.button("Ask") and question:
    with st.spinner("Thinking..."):
        try:
            sql, result_df, error = generate_sql_with_retry(question)
            if error:
                entry = {"question": question, "generated_sql": sql, "error": error}
            else:
                entry = {
                    "question": question,
                    "generated_sql": sql,
                    "result_preview": result_df.head(10).to_dict(orient="records"),
                    "answer": explain_result(question, result_df),
                }
            st.session_state.history.append(entry)
        except Exception as e:
            st.error(f"Request failed: {e}")

for entry in reversed(st.session_state.history):
    st.markdown(f"**Q: {entry['question']}**")

    if "error" in entry:
        st.error(f"SQL execution failed: {entry['error']}")
        with st.expander("Attempted SQL"):
            st.code(entry["generated_sql"], language="sql")
    else:
        st.write(entry["answer"])
        with st.expander("Generated SQL + raw result"):
            st.code(entry["generated_sql"], language="sql")
            if entry["result_preview"]:
                st.dataframe(entry["result_preview"])
            else:
                st.write("No rows returned.")
    st.divider()
