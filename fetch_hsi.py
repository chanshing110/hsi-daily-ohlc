import os
from datetime import datetime
from zoneinfo import ZoneInfo
import requests
import yfinance as yf

HKT = ZoneInfo("Asia/Hong_Kong")
WEBHOOK_URL = os.environ["HSI_WEBHOOK_URL"]

def main():
    df = yf.Ticker("^HSI").history(period="10d", interval="1d", auto_adjust=False)
    df = df.dropna(subset=["Open", "High", "Low", "Close"])
    if df.empty:
        raise RuntimeError("No HSI data returned from yfinance")

    records = []
    for idx, row in df.tail(5).iterrows():
        records.append({
            "date": idx.strftime("%Y-%m-%d"),
            "open": round(float(row["Open"]), 2),
            "high": round(float(row["High"]), 2),
            "low": round(float(row["Low"]), 2),
            "close": round(float(row["Close"]), 2),
        })

    payload = {
        "today_hkt": datetime.now(HKT).strftime("%Y-%m-%d"),
        "timestamp_hkt": datetime.now(HKT).strftime("%Y-%m-%d %H:%M:%S"),
        "records": records,
    }
    resp = requests.post(WEBHOOK_URL, json=payload, timeout=30)
    resp.raise_for_status()
    print(resp.text)

if __name__ == "__main__":
    main()
