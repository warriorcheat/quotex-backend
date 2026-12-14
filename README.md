# Quotex AI PRO Backend

FastAPI backend for technical analysis and virtual paper trading. It does NOT place real-money trades.

## Local run (Windows)
1. Install Python 3.11+.
2. Open this folder in CMD.
3. `py -m venv .venv`
4. `.venv\Scripts\activate`
5. `pip install -r requirements.txt`
6. `uvicorn index:app --reload`
7. Open http://127.0.0.1:8000/docs

## Vercel
1. Push the contents of this `backend` folder to a GitHub repository.
2. In Vercel choose Add New > Project and import the repository.
3. Set Root Directory to `backend` if the whole project repo is used.
4. Deploy. Test `https://YOUR-APP.vercel.app/health` and `/docs`.
5. Add environment variables in Vercel Project Settings > Environment Variables, then redeploy:
   - OPENROUTER_API_KEY
   - OPENROUTER_MODEL (start with `openrouter/free`; available model routing can change)
   - OPENROUTER_SITE_URL

## Notes
- `/demo-data` creates synthetic demonstration candles, not live market prices.
- CSV accepts columns: open, high, low, close; volume optional.
- Candle data and paper-trade history are kept in process memory. Vercel serverless instances can restart, so this starter does not provide durable persistence.
- This is an educational analysis / paper-trading project, not financial advice. Confidence is not a verified win probability.
