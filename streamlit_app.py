import streamlit as st
import requests

st.set_page_config(page_title="Financial Insight Copilot", layout="centered")

st.title("📊 Financial Insight Copilot")
st.caption("Ask questions about NSE stock data in plain English.")

API_URL = "http://localhost:8000/ask"

if "history" not in st.session_state:
    st.session_state.history = []

question = st.text_input("Ask a question", placeholder="Which sector had the highest average volatility?")

if st.button("Ask") and question:
    with st.spinner("Thinking..."):
        try:
            response = requests.post(API_URL, json={"question": question}, timeout=60)
            data = response.json()
            st.session_state.history.append(data)
        except requests.exceptions.ConnectionError:
            st.error("Can't reach the backend. Make sure `app.py` is running on port 8000.")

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