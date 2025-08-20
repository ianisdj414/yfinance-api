from fastapi import FastAPI, HTTPException
import yfinance as yf
from datetime import datetime, timezone

app = FastAPI()

def to_float(v):
    try:
        if v is None: 
            return None
        return float(v)
    except Exception:
        return None

def get_from_history(symbol: str):
    """
    Yahoo 側の fast_info が空のとき用の堅牢フォールバック。
    直近営業日の終値と前営業日の終値から前日比%を出します。
    土日・祝日・長期休場でも 7営業日ぶん見て安全に拾う。
    """
    # 7日・日足で取得（休場でデータが薄いケースに備えて）
    hist = yf.download(symbol, period="7d", interval="1d", auto_adjust=False, progress=False)
    if hist is None or hist.empty:
        raise ValueError("history empty")

    closes = hist["Close"].dropna()
    if len(closes) == 0:
        raise ValueError("no close data")

    last_close = float(closes.iloc[-1])
    prev_close = float(closes.iloc[-2]) if len(closes) >= 2 else last_close
    return last_close, prev_close

@app.get("/quote")
def quote(symbol: str = "8233.T"):
    """
    例: /quote?symbol=8233.T   # 高島屋
    返却: {symbol, price, changePercent, currency, updated}
    """
    try:
        t = yf.Ticker(symbol)

        # 1) まず fast_info を試す
        price = prev_close = None
        currency = "JPY"  # 日本株なら JPY を仮定（fast_info にあれば上書き）
        info = getattr(t, "fast_info", None)
        if info:
            price = to_float(info.get("last_price"))
            prev_close = to_float(info.get("previous_close"))
            currency = info.get("currency") or currency

        # 2) fast_info が欠落/0 のときはヒストリにフォールバック
        if price is None or price <= 0:
            last_close, prev_from_hist = get_from_history(symbol)
            price = last_close
            if prev_close is None or prev_close <= 0:
                prev_close = prev_from_hist

        # 3) 最終チェック
        if price is None or prev_close is None:
            raise ValueError("no valid price/prev_close")

        change = price - prev_close
        pct = (change / prev_close * 100.0) if prev_close else 0.0

        return {
            "symbol": symbol,
            "price": round(price, 2),
            "changePercent": round(pct, 2),
            "currency": currency,
            "updated": datetime.now(timezone.utc).isoformat()
        }
    except Exception as e:
        # エラーは 500 で詳細返す（Render のログで原因追跡しやすい）
        raise HTTPException(status_code=500, detail=str(e))
