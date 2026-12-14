import os, csv, io, math, random
from datetime import datetime, timezone
from typing import Optional
import httpx
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

app = FastAPI(title="Quotex AI PRO API", version="2.0.0",
              description="Technical analysis and virtual paper trading only. No real-money execution.")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

# In-memory storage. Data may reset when the server process restarts.
candles = []
settings = {"amount": 5, "payout": 85, "daily_loss_limit": 20, "min_confidence": 80}
latest = None
paper_trades = []

class Settings(BaseModel):
    amount: float = Field(default=5, gt=0, le=100000)
    payout: float = Field(default=85, gt=0, le=100)
    daily_loss_limit: float = Field(default=20, ge=0, le=1000000)
    min_confidence: float = Field(default=80, ge=50, le=99)

def now():
    return datetime.now(timezone.utc).isoformat()

@app.get("/")
def root():
    return {"ok": True, "service": "Quotex AI PRO", "docs": "/docs"}

@app.get("/health")
def health():
    return {"ok": True, "service": "Quotex AI PRO", "time": now(), "candles": len(candles)}

@app.get("/latest")
def get_latest():
    return latest or {"ok": True, "message": "No analysis yet", "candles": len(candles)}

@app.get("/settings")
def get_settings():
    return settings

@app.post("/settings")
def set_settings(value: Settings):
    settings.update(value.model_dump())
    return {"ok": True, "settings": settings}

@app.post("/demo-data")
async def demo_data():
    global candles
    random.seed(42)
    price = 1.085
    rows = []
    for i in range(300):
        drift = 0.000015 * math.sin(i / 17)
        op = price
        close = max(0.5, op + drift + random.uniform(-0.00045, 0.00045))
        hi = max(op, close) + random.uniform(0.00003, 0.00025)
        lo = min(op, close) - random.uniform(0.00003, 0.00025)
        rows.append({"open":round(op,6),"high":round(hi,6),"low":round(lo,6),"close":round(close,6),"volume":random.randint(80,500)})
        price = close
    candles = rows
    return {"ok": True, "rows": len(candles), "note": "Synthetic demonstration data only; not live market data."}

@app.post("/upload-csv")
async def upload_csv(file: UploadFile = File(...)):
    global candles
    raw = await file.read()
    try:
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
        rows = []
        for r in reader:
            rows.append({k: float(r[k]) for k in ("open","high","low","close")} | {"volume":float(r.get("volume") or 0)})
        if not rows: raise ValueError("CSV contains no data rows")
        candles = rows[-2000:]
        return {"ok":True,"rows":len(candles),"note":"CSV data loaded in current server instance only; it may reset when the server restarts."}
    except Exception as e:
        raise HTTPException(400, f"Invalid CSV: {e}")

def ema(values, period):
    if len(values) < period: return sum(values)/len(values)
    k=2/(period+1); out=values[0]
    for v in values[1:]: out=v*k+out*(1-k)
    return out

def rsi(values, period=14):
    if len(values)<period+1: return 50.0
    gains=[]; losses=[]
    for a,b in zip(values[-period-1:-1], values[-period:]):
        gains.append(max(0,b-a)); losses.append(max(0,a-b))
    ag=sum(gains)/period; al=sum(losses)/period
    return 100 if al==0 else 100-(100/(1+ag/al))

@app.post("/analyze")
async def analyze():
    global latest
    if len(candles)<55: raise HTTPException(400,"Not enough candles. Load demo data or upload at least 55 rows.")
    closes=[x["close"] for x in candles]
    e9,e21,e50=ema(closes[-100:],9),ema(closes[-100:],21),ema(closes[-100:],50)
    r=rsi(closes)
    macd=ema(closes[-60:],12)-ema(closes[-60:],26)
    macd_sig=ema([ema(closes[:i+1],12)-ema(closes[:i+1],26) for i in range(max(1,len(closes)-35),len(closes))],9)
    recent=candles[-14:]
    tr=[max(x["high"]-x["low"],abs(x["high"]-closes[max(0,len(closes)-14+i-1)]),abs(x["low"]-closes[max(0,len(closes)-14+i-1)])) for i,x in enumerate(recent)]
    atr=sum(tr)/len(tr)
    mid=sum(closes[-20:])/20
    sd=(sum((x-mid)**2 for x in closes[-20:])/20)**0.5
    bullish=e9>e21>e50 and macd>macd_sig and r>50
    bearish=e9<e21<e50 and macd<macd_sig and r<50
    trend="BULLISH" if e9>e21 else "BEARISH" if e9<e21 else "SIDEWAYS"
    strength=min(95, max(50, 50 + abs(e9-e21)/(atr or 1e-9)*8 + abs(macd-macd_sig)/(atr or 1e-9)*5))
    signal="CALL" if bullish and strength>=settings["min_confidence"] else "PUT" if bearish and strength>=settings["min_confidence"] else "NO_TRADE"
    reason=f"EMA {'bullish' if e9>e21 else 'bearish'} alignment; MACD {'bullish' if macd>macd_sig else 'bearish'}; RSI {r:.1f}; trend {trend}."
    result={"time":now(),"asset":"DEMO","timeframe":"1m","signal":signal,"confidence":round(strength,2),
      "reason":reason,"indicators":{"rsi":round(r,4),"ema9":round(e9,6),"ema21":round(e21,6),"ema50":round(e50,6),
      "macd":round(macd,8),"macd_signal":round(macd_sig,8),"bb_upper":round(mid+2*sd,6),"bb_lower":round(mid-2*sd,6),
      "atr":round(atr,8),"adx":None,"close":closes[-1],"trend":trend},"ai_used":False,"ai_commentary":"AI not requested or unavailable."}
    key=os.getenv("OPENROUTER_API_KEY")
    if key:
        model=os.getenv("OPENROUTER_MODEL","openrouter/free")
        try:
            async with httpx.AsyncClient(timeout=25) as client:
                resp=await client.post("https://openrouter.ai/api/v1/chat/completions",
                  headers={"Authorization":f"Bearer {key}","Content-Type":"application/json",
                           "HTTP-Referer":os.getenv("OPENROUTER_SITE_URL","https://localhost"),
                           "X-Title":"Quotex AI PRO"},
                  json={"model":model,"messages":[{"role":"user","content":"Explain this technical indicator snapshot briefly. Do not claim certainty or predict guaranteed outcomes: "+str(result["indicators"])}],"temperature":0.2})
                resp.raise_for_status()
                result["ai_commentary"]=resp.json()["choices"][0]["message"]["content"]
                result["ai_used"]=True
        except Exception as e:
            result["ai_commentary"]="AI unavailable: "+str(e)[:500]
    latest=result
    return result

@app.post("/paper-trade")
def paper_trade():
    if not latest: raise HTTPException(400,"Run /analyze first")
    if latest["signal"]=="NO_TRADE": return {"ok":False,"message":"NO_TRADE signal; no paper position opened."}
    trade={"id":len(paper_trades)+1,"time":now(),"signal":latest["signal"],"amount":settings["amount"],"status":"OPEN","note":"Virtual paper trade only"}
    paper_trades.append(trade)
    return {"ok":True,"trade":trade}

@app.get("/paper-stats")
def paper_stats():
    return {"trades":len(paper_trades),"open":sum(t["status"]=="OPEN" for t in paper_trades),"history":paper_trades[-100:],"mode":"PAPER_ONLY"}

@app.post("/reset-paper")
def reset_paper():
    paper_trades.clear()
    return {"ok":True,"message":"Paper trade history reset"}
