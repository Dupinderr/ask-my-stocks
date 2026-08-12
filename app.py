import os
import re
import pandas as pd
from dotenv import load_dotenv
from groq import Groq
from sqlalchemy import create_engine, text
from fastapi import FastAPI
from pydantic import BaseModel

load_dotenv()

app = FastAPI(title="Financial Insight Copilot")

client = Groq(api_key=os.getenv("GROQ_API_KEY"))
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "financial_data.db")
engine = create_engine(f"sqlite:///{DB_PATH}")

MODEL = "llama-3.3-70b-versatile"

SCHEMA_DESCRIPTION = """
Table: stocks_with_features
Columns:
- Date (date): trading date. Data spans 2022-01-01 to 2026-07-27, one row per ticker per trading day.
- ticker (text): stock symbol, e.g. 'RELIANCE.NS', 'TCS.NS', 'HDFCBANK.NS', 'SUNPHARMA.NS', 'MARUTI.NS', 'ITC.NS'
- sector (text): one of 'Energy', 'IT', 'Banking', 'Pharma', 'Auto', 'FMCG'
- Open, High, Low, Close (float): daily price in INR
- Volume (integer): shares traded
- daily_return (float): day-over-day % change in Close
- is_outlier (boolean): flagged unusual daily_return
- ma_7, ma_30 (float): 7-day and 30-day moving average of Close
- volatility_30d (float): 30-day rolling std of daily_return
- rsi_14 (float): 14-day Relative Strength Index (0-100; >70 overbought, <30 oversold)

IMPORTANT RULES:
- All data is historical, already-recorded market data — never treat any date in it as "the future."
- For questions about "current" or "latest" status (e.g. current RSI, current price), always add
  `ORDER BY Date DESC LIMIT 1` filtered to the relevant ticker, to get only the most recent row.
- When using aggregate functions (COUNT, SUM, AVG) combined with ORDER BY on the aggregate,
  you MUST include a GROUP BY clause. Example:
  SELECT ticker, COUNT(*) as cnt FROM stocks_with_features WHERE is_outlier = 1
  GROUP BY ticker ORDER BY cnt DESC LIMIT 1
- Always alias computed/CASE columns with a clear name using AS, e.g. `AS status`, `AS avg_price`.
- When a query is meant to identify a single "top" item (most/highest/least), always SELECT
  both the identifying column AND the relevant metric (e.g. SELECT ticker, COUNT(*) as outlier_count),
  not just the identifying column alone.
"""


class Question(BaseModel):
    question: str


def _clean_sql(raw_sql: str) -> str:
    raw_sql = re.sub(r"^```sql\s*|```$", "", raw_sql, flags=re.MULTILINE).strip()
    return raw_sql


def generate_sql(question: str, previous_error: str = None, previous_sql: str = None) -> str:
    if previous_error:
        prompt = f"""You are a SQL expert. Your previous SQLite query failed. Fix it.

{SCHEMA_DESCRIPTION}

Question: {question}
Previous (failed) SQL: {previous_sql}
Error: {previous_error}

Return ONLY the corrected SQL query, no explanation, no markdown formatting.

SQL:"""
    else:
        prompt = f"""You are a SQL expert. Given this table schema, write a single SQLite query that answers the question.
Return ONLY the SQL query, no explanation, no markdown formatting.

{SCHEMA_DESCRIPTION}

Question: {question}

SQL:"""

    response = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": prompt}],
        max_tokens=250,
    )
    return _clean_sql(response.choices[0].message.content.strip())


def run_sql(sql: str) -> pd.DataFrame:
    with engine.connect() as conn:
        result = conn.execute(text(sql))
        rows = result.fetchall()
        columns = result.keys()
    return pd.DataFrame(rows, columns=columns)


def generate_sql_with_retry(question: str, max_retries: int = 1):
    sql = generate_sql(question)
    for attempt in range(max_retries + 1):
        try:
            result_df = run_sql(sql)
            return sql, result_df, None
        except Exception as e:
            if attempt < max_retries:
                sql = generate_sql(question, previous_error=str(e), previous_sql=sql)
            else:
                return sql, None, str(e)


def explain_result(question: str, result_df: pd.DataFrame) -> str:
    result_str = result_df.to_string(index=False) if not result_df.empty else "No rows returned."

    prompt = f"""This is a SQL query result from a database of REAL, ALREADY-RECORDED historical stock market data (2022-2026). None of these dates are in the future — treat every date as historical fact.

Question: {question}
SQL result:
{result_str}

Give a short, clear, one-to-two sentence natural language answer based ONLY on the exact values shown in the SQL result above. Do not contradict the data. Do not refuse or mention future predictions — this is historical data analysis. The SQL result is complete and sufficient to answer the question — never ask for more data or say information is missing."""

    response = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": prompt}],
        max_tokens=150,
    )
    return response.choices[0].message.content.strip()


@app.post("/ask")
def ask(q: Question):
    sql, result_df, error = generate_sql_with_retry(q.question)

    if error:
        return {"question": q.question, "generated_sql": sql, "error": error}

    answer = explain_result(q.question, result_df)

    return {
        "question": q.question,
        "generated_sql": sql,
        "result_preview": result_df.head(10).to_dict(orient="records"),
        "answer": answer,
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)