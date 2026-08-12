# ask-my-stocks

Ask questions about Indian stock market data in plain English. An LLM writes the SQL, SQLite runs it, and the LLM turns the rows back into a sentence.

> *"Which sector had the highest average volatility?"*
> → generates `SELECT sector, AVG(volatility_30d) ... GROUP BY sector ORDER BY ... LIMIT 1`
> → *"Auto had the highest average 30-day volatility at 0.0142."*

## Data

Daily OHLCV for six NSE tickers, one per sector, from 2022-01-01 to 2026-07-27:

| Ticker | Sector |
| --- | --- |
| RELIANCE.NS | Energy |
| TCS.NS | IT |
| HDFCBANK.NS | Banking |
| SUNPHARMA.NS | Pharma |
| MARUTI.NS | Auto |
| ITC.NS | FMCG |

## How it works

**`data_pipeline.py`** — downloads OHLCV from yfinance (with retries), tags each row with ticker and sector, computes `daily_return`, and flags outliers with a per-ticker IQR fence at 3×IQR. Writes the `stocks` table to `financial_data.db`.

**`features.py`** — reads `stocks` back and adds `ma_7`, `ma_30`, `volatility_30d` (30-day rolling std of returns) and `rsi_14`. Every window is computed per ticker so nothing bleeds across symbols. Writes `stocks_with_features`, the table everything downstream queries.

**`eda.py`** — one-shot exploratory plots: price trends, sector volatility ranking, cross-ticker correlation heatmap, monthly return seasonality.

**`app.py`** — FastAPI backend with a single `POST /ask`:

1. Send the schema description + question to Groq (`llama-3.3-70b-versatile`), strip any markdown fences off the reply.
2. Execute the SQL against SQLite.
3. If it fails, feed the error and the failed query back to the model once for a repair attempt.
4. Second LLM call summarises the result rows in one or two sentences.

**`streamlit_app.py`** — the UI. Calls the same functions directly rather than over HTTP, so it runs as a single process with no separate backend. Shows the answer, with the generated SQL and raw rows behind an expander, plus a session history.

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env   # then add your Groq API key
```

`financial_data.db` is committed, so you can skip straight to running the app. To rebuild it from scratch:

```bash
python data_pipeline.py && python features.py
```

## Running

The UI calls the query functions in-process, so this is all you need:

```bash
streamlit run streamlit_app.py
```

`app.py` also stands alone as a FastAPI service if you want the HTTP endpoint:

```bash
python app.py   # POST /ask on port 8000
```

Deployed on Streamlit Community Cloud, only `streamlit_app.py` runs — set `GROQ_API_KEY` in the app's secrets and nothing else is required.

## Notes

- The schema prompt in `app.py` is less a schema than a rulebook — it forces `GROUP BY` alongside aggregate `ORDER BY`, requires `ORDER BY Date DESC LIMIT 1` for "current" questions, and insists that "top X" queries select the metric alongside the identifying column. Each rule exists because the model got it wrong without it.
- Both prompts state emphatically that the data is historical. The set runs to 2026, and without that the model treats the later rows as speculation about the future and hedges or refuses.
- Generated SQL is executed directly, with no read-only connection or statement-type check. Fine for a local single-user tool; it would need guardrails before being exposed to anyone else.
