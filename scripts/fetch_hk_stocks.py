import json
import os
from datetime import datetime, timezone, timedelta
import yfinance as yf

# 監察名單（可自行增減，港股代號需加 .HK）
WATCHLIST = {
    "indices": [
        {"symbol": "^HSI", "name": "恒生指數", "desc": "反映香港股市整體表現的核心基準指數"},
        {"symbol": "^HSTECH", "name": "恒生科技指數", "desc": "追蹤香港上市最大 30 間科技主題企業"},
        {"symbol": "^HSCE", "name": "國企指數", "desc": "反映在港上市中國內地企業整體表現"},
    ],
    "stocks": [
        {"symbol": "0700.HK", "name": "騰訊控股"},
        {"symbol": "9988.HK", "name": "阿里巴巴-W"},
        {"symbol": "0005.HK", "name": "匯豐控股"},
        {"symbol": "3690.HK", "name": "美團-W"},
        {"symbol": "1299.HK", "name": "友邦保險"},
        {"symbol": "0941.HK", "name": "中國移動"},
    ]
}

def fetch_quote(symbol):
    ticker = yf.Ticker(symbol)
    hist = ticker.history(period="1mo")
    if hist.empty or len(hist) < 2:
        return None

    latest = hist.iloc[-1]
    prev = hist.iloc[-2]
    price = float(latest["Close"])
    prev_close = float(prev["Close"])
    change = price - prev_close
    change_pct = (change / prev_close) * 100

    # 計算 20 日移動平均線 (MA20) 作簡易強弱參考
    ma20 = float(hist["Close"].tail(20).mean())
    above_ma20 = price >= ma20

    # 過去 10 個交易日收市價供走勢圖使用
    sparkline = [round(float(x), 2) for x in hist["Close"].tail(10).tolist()]
    dates = [d.strftime("%m-%d") for d in hist.tail(10).index]

    return {
        "price": round(price, 2),
        "change": round(change, 2),
        "change_pct": round(change_pct, 2),
        "ma20": round(ma20, 2),
        "above_ma20": above_ma20,
        "volume": int(latest["Volume"]),
        "sparkline": sparkline,
        "dates": dates
    }

def main():
    hk_tz = timezone(timedelta(hours=8))
    now_str = datetime.now(hk_tz).strftime("%Y-%m-%d %H:%M:%S HKT")

    output = {
        "updated_at": now_str,
        "indices": [],
        "stocks": [],
        "market_status": "中性觀望"
    }

    hsi_above_ma20 = False

    for item in WATCHLIST["indices"]:
        q = fetch_quote(item["symbol"])
        if q:
            if item["symbol"] == "^HSI":
                hsi_above_ma20 = q["above_ma20"]
            output["indices"].append({**item, **q})

    bullish_count = 0
    for item in WATCHLIST["stocks"]:
        q = fetch_quote(item["symbol"])
        if q:
            if q["above_ma20"]:
                bullish_count += 1
            output["stocks"].append({**item, **q})

    # 簡易市場燈號邏輯
    if hsi_above_ma20 and bullish_count >= len(output["stocks"]) * 0.6:
        output["market_status"] = "偏強 (多數高於 20 天線)"
        output["status_color"] = "green"
    elif not hsi_above_ma20 and bullish_count <= len(output["stocks"]) * 0.4:
        output["market_status"] = "偏弱 (注意風險)"
        output["status_color"] = "red"
    else:
        output["market_status"] = "震盪整固"
        output["status_color"] = "yellow"

    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print("data.json updated successfully at", now_str)

if __name__ == "__main__":
    main()
