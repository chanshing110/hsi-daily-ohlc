import os
import json
import datetime
import requests
import pytz
import yfinance as yf

HK_TZ = pytz.timezone("Asia/Hong_Kong")
WEBHOOK_URL = os.environ.get("BINBIN_WEBHOOK_URL", "")
# 可選：如果你有 Telegram Bot，填埋呢兩個環境變數即可手機即時響
TG_BOT_TOKEN = os.environ.get("TG_BOT_TOKEN", "")
TG_CHAT_ID = os.environ.get("TG_CHAT_ID", "")


def fetch_latest_hsi():
    """抓取最近 5 個交易日 ^HSI OHLC（防假期/延遲）"""
    df = yf.download("^HSI", period="10d", interval="1d", progress=False)
    if df.empty:
        raise ValueError("無法由 Yahoo Finance 取得 ^HSI 數據")
    if hasattr(df.columns, "levels"):
        df.columns = df.columns.get_level_values(0)
    df = df.dropna(subset=["Open", "High", "Low", "Close"]).sort_index()
    latest = df.iloc[-1]
    prev = df.iloc[-2] if len(df) >= 2 else None
    return {
        "date": df.index[-1].strftime("%Y-%m-%d"),
        "open": round(float(latest["Open"]), 2),
        "high": round(float(latest["High"]), 2),
        "low": round(float(latest["Low"]), 2),
        "close": round(float(latest["Close"]), 2),
        "prev_close": round(float(prev["Close"]), 2) if prev is not None else None,
    }


def evaluate_signal(date_str, t11_2p, t11_3p, t14_2p, t14_3p, t16_2p, t16_3p, hsi_close):
    """計算邊邊系統核心指標與交易訊號"""
    dt = datetime.datetime.strptime(date_str, "%Y-%m-%d")
    dow = dt.isoweekday()  # 1=Mon, 4=Thu, 5=Fri
    dom = dt.day

    drift_3p = round(t16_3p - t11_3p, 2)
    bias_3p = round(hsi_close - t16_3p, 2)
    skew_16 = round(t16_2p - t16_3p, 2)
    six_vals = [t11_2p, t11_3p, t14_2p, t14_3p, t16_2p, t16_3p]
    opt_range = round(max(six_vals) - min(six_vals), 2)
    opt_center = round(sum(six_vals) / 6.0, 2)

    if drift_3p < -300 and bias_3p < -150:
        tag = "S1_雙重超賣狙擊"
        action = "做多"
        note = "歷史勝率 85.7% | SL -200 / TP +250~收市"
    elif drift_3p < -300 and skew_16 > 0:
        tag = "S2_合體1王牌"
        action = "做多"
        note = "歷史勝率 77.8% (TP250) | PF 4.96 | SL -200"
    elif (drift_3p < -300 or bias_3p < -250) and (dow == 4 or dom >= 21):
        tag = "S3_黃金窗口"
        action = "做多"
        note = "歷史勝率 64.8% (TP250) | 週四/月尾共振"
    elif dow == 1 and 11 <= dom <= 20 and bias_3p < -200:
        tag = "X1_月中週一禁區"
        action = "禁做"
        note = "歷史勝率僅 20%，嚴禁搶反彈"
    else:
        tag = "觀望"
        action = "-"
        note = ""

    entry = hsi_close if action == "做多" else None
    sl_200 = round(entry - 200, 2) if entry else None
    tp_250 = round(entry + 250, 2) if entry else None
    tight_200 = opt_range <= 200

    return {
        "date": date_str,
        "dow": dow,
        "dom": dom,
        "t11_2p": t11_2p,
        "t11_3p": t11_3p,
        "t14_2p": t14_2p,
        "t14_3p": t14_3p,
        "t16_2p": t16_2p,
        "t16_3p": t16_3p,
        "hsi_close": hsi_close,
        "drift_3p": drift_3p,
        "bias_3p": bias_3p,
        "skew_16": skew_16,
        "opt_range": opt_range,
        "opt_center": opt_center,
        "tight_200": tight_200,
        "signal_tag": tag,
        "action": action,
        "entry": entry,
        "sl_200": sl_200,
        "tp_250": tp_250,
        "note": note,
    }


def send_telegram(msg):
    if not (TG_BOT_TOKEN and TG_CHAT_ID):
        return
    url = f"https://api.telegram.org/bot{TG_BOT_TOKEN}/sendMessage"
    requests.post(url, json={"chat_id": TG_CHAT_ID, "text": msg}, timeout=15)


def send_to_sheet(payload):
    if not WEBHOOK_URL:
        print("未設定 BINBIN_WEBHOOK_URL，跳過寫入 Google Sheet")
        return
    resp = requests.post(WEBHOOK_URL, json=payload, timeout=20)
    print("Webhook status:", resp.status_code, resp.text)


if __name__ == "__main__":
    # 實際串接時，可從環境變數/田田 JSON 傳入當日 6 個期權均值
    hsi = fetch_latest_hsi()
    print("最新 HSI:", json.dumps(hsi, ensure_ascii=False))

    # 示範：以環境變數讀取當日 6 值（沒有則用示範模式列印）
    if all(os.environ.get(k) for k in ["T11_2P", "T11_3P", "T14_2P", "T14_3P", "T16_2P", "T16_3P"]):
        res = evaluate_signal(
            hsi["date"],
            float(os.environ["T11_2P"]),
            float(os.environ["T11_3P"]),
            float(os.environ["T14_2P"]),
            float(os.environ["T14_3P"]),
            float(os.environ["T16_2P"]),
            float(os.environ["T16_3P"]),
            hsi["close"],
        )
        send_to_sheet(res)
        if res["signal_tag"] != "觀望":
            alert_text = (
                f"【邊邊系統提醒】{res['date']}\n"
                f"訊號：{res['signal_tag']}（{res['action']}）\n"
                f"HSI 收市：{res['hsi_close']}\n"
                f"Drift：{res['drift_3p']} ｜ Bias：{res['bias_3p']} ｜ Skew：{res['skew_16']}\n"
                f"SL -200：{res['sl_200']} ｜ TP +250：{res['tp_250']}\n"
                f"備註：{res['note']}"
            )
            send_telegram(alert_text)
        print("已處理訊號:", res["signal_tag"])
    else:
        print("提示：設定 T11_2P ~ T16_3P 環境變數後即可自動寫入 Google Sheet 並發送提醒。")
