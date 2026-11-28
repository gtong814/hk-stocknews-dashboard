import json
from datetime import datetime, timezone, timedelta
import requests
import yfinance as yf
import akshare as ak

# 高息股監察名單（可自行增減，代號需加 .HK）
HIGH_DIVIDEND_STOCKS = [
    {"symbol": "0941.HK", "name": "中國移動", "sector": "電訊"},
    {"symbol": "0005.HK", "name": "匯豐控股", "sector": "銀行"},
    {"symbol": "0939.HK", "name": "建設銀行", "sector": "內銀"},
    {"symbol": "1398.HK", "name": "工商銀行", "sector": "內銀"},
    {"symbol": "0883.HK", "name": "中國海洋石油", "sector": "能源"},
    {"symbol": "0002.HK", "name": "中電控股", "sector": "公用"},
    {"symbol": "0823.HK", "name": "領展房產基金", "sector": "REITs"},
    {"symbol": "0011.HK", "name": "恒生銀行", "sector": "銀行"},
]

def fetch_hibor():
    """從香港金管局 (HKMA) 官方 API 抓取最新 HIBOR 拆息"""
    url = "https://api.hkma.gov.hk/public/market-data-and-statistics/monthly-statistical-bulletin/er-ir/hk-interbank-ir-daily?segment=hibor.fixing"
    try:
        res = requests.get(url, timeout=15)
        res.raise_for_status()
        records = res.json().get("result", {}).get("records", [])
        # 過濾掉未有數據的假期紀錄，取最新一筆及前一筆計算變動
        valid = [r for r in records if r.get("ir_1m") is not None]
        if not valid:
            return None

        latest = valid[0]
        prev = valid[1] if len(valid) > 1 else latest

        def calc_diff(key):
            cur = float(latest.get(key) or 0)
            old = float(prev.get(key) or cur)
            return round(cur, 4), round(cur - old, 4)

        on_val, on_diff = calc_diff("ir_overnight")
        m1_val, m1_diff = calc_diff("ir_1m")
        m3_val, m3_diff = calc_diff("ir_3m")
        m12_val, m12_diff = calc_diff("ir_12m")

        return {
            "date": latest.get("end_of_day"),
            "overnight": {"rate": on_val, "diff": on_diff},
            "1m": {"rate": m1_val, "diff": m1_diff},
            "3m": {"rate": m3_val, "diff": m3_diff},
            "12m": {"rate": m12_val, "diff": m12_diff},
        }
    except Exception as e:
        print("HIBOR fetch error:", e)
        return None


def fetch_southbound_flow():
    """透過 AkShare 抓取近 10 個交易日北水（南向資金）每日淨買入額（億元）"""
    try:
        df = ak.stock_hsgt_hist_em(symbol="南向资金")
        # 找出淨買入欄位（兼容不同版本欄位名稱）
        net_col = next((c for c in df.columns if "净买额" in c or "净流入" in c), None)
        date_col = next((c for c in df.columns if "日期" in c), None)
        if not net_col or not date_col:
            return None

        df = df.dropna(subset=[net_col]).tail(10)
        history = []
        for _, row in df.iterrows():
            history.append({
                "date": str(row[date_col])[-5:],  # 取 MM-DD
                "net_flow": round(float(row[net_col]), 2)  # 單位：億元
            })

        return {
            "latest_date": str(df.iloc[-1][date_col]),
            "latest_net": history[-1]["net_flow"],
            "sum_5d": round(sum(x["net_flow"] for x in history[-5:]), 2),
            "history": history
        }
    except Exception as e:
        print("Southbound fetch error:", e)
        return None


def fetch_high_dividend_stocks():
    """抓取高息股報價、過去 12 個月派息及重算實時股息率"""
    results = []
    for item in HIGH_DIVIDEND_STOCKS:
        try:
            ticker = yf.Ticker(item["symbol"])
            hist = ticker.history(period="1mo")
            if hist.empty or len(hist) < 2:
                continue

            price = float(hist.iloc[-1]["Close"])
            prev_close = float(hist.iloc[-2]["Close"])
            change_pct = ((price - prev_close) / prev_close) * 100
            ma20 = float(hist["Close"].tail(20).mean())

            info = ticker.info or {}
            # 優先用過去 12 個月實際派息金額 (TTM) / 現價計算，最準確
            div_rate = info.get("trailingAnnualDividendRate")
            if div_rate and price > 0:
                div_yield = (float(div_rate) / price) * 100
            else:
                # 備用方案：讀取 Yahoo 預估股息率
                raw_yield = info.get("dividendYield") or 0
                div_yield = float(raw_yield) * 100 if raw_yield < 1 else float(raw_yield)

            results.append({
                "symbol": item["symbol"],
                "name": item["name"],
                "sector": item["sector"],
                "price": round(price, 2),
                "change_pct": round(change_pct, 2),
                "div_rate": round(float(div_rate), 2) if div_rate else None,
                "div_yield": round(div_yield, 2),
                "above_ma20": price >= ma20,
                "pe": round(float(info["trailingPE"]), 1) if info.get("trailingPE") else None
            })
        except Exception as e:
            print(f"Error fetching {item['symbol']}:", e)

    # 按股息率由高至低自動排序
    results.sort(key=lambda x: x["div_yield"], reverse=True)
    return results


def main():
    hk_tz = timezone(timedelta(hours=8))
    now_str = datetime.now(hk_tz).strftime("%Y-%m-%d %H:%M:%S HKT")

    # 讀取舊 data.json（萬一某個 API 臨時失敗，可保留舊數據不會空白）
    try:
        with open("data.json", "r", encoding="utf-8") as f:
            old_data = json.load(f)
    except Exception:
        old_data = {}

    hibor = fetch_hibor() or old_data.get("hibor")
    southbound = fetch_southbound_flow() or old_data.get("southbound")
    div_stocks = fetch_high_dividend_stocks() or old_data.get("high_dividend", [])

    output = {
        "updated_at": now_str,
        "hibor": hibor,
        "southbound": southbound,
        "high_dividend": div_stocks,
    }

    with open("data.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print("Updated data.json at", now_str)


if __name__ == "__main__":
    main()
