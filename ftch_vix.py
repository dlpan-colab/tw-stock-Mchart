"""
ftch_vix.py - 全球主要市場與商品 VIX 波動率（風險）指數及台北氣候變化抓取與時間軸對齊模組
(專責抓取台指期、道瓊、費半、納斯達克、S&P、韓股、日經、石油、黃金、大豆之官方 VIX 風險指數與台北氣候變化並快取)
版本: 202611291505
"""

import io
import re
import requests
import pandas as pd
import streamlit as st
from datetime import datetime, timedelta

MODULE_NAME = "ftch_vix"
MODULE_VERSION = "202611291505"

REQ_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml,application/json,text/csv,*/*;q=0.8",
    "Accept-Language": "zh-TW,zh;q=0.9,en-US;q=0.8,en;q=0.7",
}

WEATHER_SOURCE_URL = "https://open-meteo.com/en/docs/historical-weather-api"

# 【修訂說明 2026-11-29】【修改目的與防呆防錯原因】：
# 1. 修改目的：定義 10 項全球主要市場與商品官方 VIX 風險指數（非交易價格/成交值）之設定、預設勾選狀態與官方資料源網址；
#    並將已實測確認無免費公開歷史日線 API 之台指期（VIXTWN）與大豆（^CIV）比照韓股（VKOSPI）設為 `supported=False` 停用留空。
# 2. 防呆防錯原因：避免海外主機連線期交所逾時與 CBOE/Yahoo 無授權 403/404 請求，且絕不以其他公式替代無免費源項目；
#    其餘 7 項已驗證之官方歷史日線來源（道瓊、費半、納斯達克、S&P、日經、石油、黃金）完整保留。
VIX_ITEMS_META = [
    {
        "key": "tw_vix",
        "label": "台指期",
        "code": "VIXTWN",
        "full_name": "臺指選擇權波動率指數（無免費公開歷史日線源）",
        "color": "#e11d48",
        "default": False,
        "supported": False,
        "source_type": "none",
        "symbol": "VIXTWN",
        "source_url": "https://www.taifex.com.tw/cht/7/vixDaily3MNew",
    },
    {
        "key": "dji_vix",
        "label": "道瓊",
        "code": "^VXD",
        "full_name": "CBOE 道瓊波動率指數",
        "color": "#2563eb",
        "default": True,
        "supported": True,
        "source_type": "yahoo",
        "symbol": "^VXD",
        "source_url": "https://finance.yahoo.com/quote/%5EVXD",
    },
    {
        "key": "sox_vix",
        "label": "費半",
        "code": "VXSMH",
        "full_name": "CBOE 半導體 ETF 波動率指數",
        "color": "#7c3aed",
        "default": True,
        "supported": True,
        "source_type": "cboe_csv",
        "symbol": "VXSMH",
        "source_url": "https://cdn.cboe.com/api/global/us_indices/daily_prices/VXSMH_History.csv",
    },
    {
        "key": "ndx_vix",
        "label": "納斯達克",
        "code": "^VXN",
        "full_name": "CBOE 那斯達克 100 波動率指數",
        "color": "#0891b2",
        "default": False,
        "supported": True,
        "source_type": "yahoo",
        "symbol": "^VXN",
        "source_url": "https://finance.yahoo.com/quote/%5EVXN",
    },
    {
        "key": "sp_vix",
        "label": "S&P",
        "code": "^VIX",
        "full_name": "CBOE 標普 500 波動率指數",
        "color": "#d97706",
        "default": True,
        "supported": True,
        "source_type": "yahoo",
        "symbol": "^VIX",
        "source_url": "https://finance.yahoo.com/quote/%5EVIX",
    },
    {
        "key": "kr_vix",
        "label": "韓股",
        "code": "VKOSPI",
        "full_name": "韓國 KOSPI 200 波動率指數（無免費官方歷史源）",
        "color": "#64748b",
        "default": False,
        "supported": False,
        "source_type": "none",
        "symbol": "VKOSPI",
        "source_url": "https://tw.tradingview.com/symbols/KRX-VKOSPI/",
    },
    {
        "key": "nk_vix",
        "label": "日經",
        "code": "JNIV",
        "full_name": "日經平均波動率指數",
        "color": "#059669",
        "default": True,
        "supported": True,
        "source_type": "nikkei_csv",
        "symbol": "JNIV",
        "source_url": "https://indexes.nikkei.co.jp/nkave/historical/nikkei_stock_average_vi_daily_en.csv",
    },
    {
        "key": "oil_vix",
        "label": "石油",
        "code": "^OVX",
        "full_name": "CBOE 原油 ETF 波動率指數",
        "color": "#1e293b",
        "default": True,
        "supported": True,
        "source_type": "yahoo",
        "symbol": "^OVX",
        "source_url": "https://finance.yahoo.com/quote/%5EOVX",
    },
    {
        "key": "gold_vix",
        "label": "黃金",
        "code": "^GVZ",
        "full_name": "CBOE 黃金 ETF 波動率指數",
        "color": "#ca8a04",
        "default": False,
        "supported": True,
        "source_type": "yahoo",
        "symbol": "^GVZ",
        "source_url": "https://finance.yahoo.com/quote/%5EGVZ",
    },
    {
        "key": "soy_vix",
        "label": "大豆",
        "code": "^CIV",
        "full_name": "CBOE 大豆波動率指數（無免費官方歷史源）",
        "color": "#65a30d",
        "default": False,
        "supported": False,
        "source_type": "none",
        "symbol": "CIV",
        "source_url": "https://cdn.cboe.com/api/global/us_indices/daily_prices/CIV_History.csv",
    },
]

VIX_META_BY_KEY = {item["key"]: item for item in VIX_ITEMS_META}


def _norm_date_iso(raw_val) -> str:
    s = str(raw_val or "").strip()
    if not s:
        return ""
    m = re.search(r'(\d{3,4})[/-](\d{1,2})[/-](\d{1,2})', s)
    if m:
        y = int(m.group(1))
        if y < 1911:
            y += 1911
        return f"{y:04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    m8 = re.fullmatch(r'(\d{4})(\d{2})(\d{2})', s)
    if m8:
        return f"{m8.group(1)}-{m8.group(2)}-{m8.group(3)}"
    try:
        ts = pd.to_datetime(s, errors="coerce")
        if pd.notna(ts):
            return ts.strftime("%Y-%m-%d")
    except Exception:
        pass
    return ""


def _fetch_yahoo_vix_series(symbol: str, range_str: str = "5y") -> dict:
    """從 Yahoo Finance v8 Chart API 抓取指定 VIX 指數收盤日線序列。"""
    out = {}
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range={range_str}&interval=1d"
    try:
        res = requests.get(url, headers=REQ_HEADERS, timeout=10)
        if res.status_code != 200:
            return out
        payload = res.json()
        result_list = (payload.get("chart") or {}).get("result") or []
        if not result_list:
            return out
        node = result_list[0]
        timestamps = node.get("timestamp") or []
        quotes = ((node.get("indicators") or {}).get("quote") or [{}])[0]
        closes = quotes.get("close") or []
        for ts, val in zip(timestamps, closes):
            if ts is None or val is None:
                continue
            try:
                f_val = float(val)
                if f_val <= 0 or pd.isna(f_val):
                    continue
                d_iso = datetime.utcfromtimestamp(int(ts)).strftime("%Y-%m-%d")
                out[d_iso] = round(f_val, 2)
            except Exception:
                continue
    except Exception:
        pass
    return out


def _fetch_cboe_csv_vix_series(csv_url: str) -> dict:
    """從 CBOE 官方每日歷史 CSV（DATE, OPEN, HIGH, LOW, CLOSE）抓取 VIX 收盤序列。"""
    out = {}
    try:
        res = requests.get(csv_url, headers=REQ_HEADERS, timeout=12)
        if res.status_code != 200 or not res.text:
            return out
        df = pd.read_csv(io.StringIO(res.text))
        if df is None or df.empty:
            return out
        cols_upper = {str(c).strip().upper(): c for c in df.columns}
        date_col = cols_upper.get("DATE") or df.columns[0]
        close_col = cols_upper.get("CLOSE") or cols_upper.get("LAST") or df.columns[-1]
        for _, row in df.iterrows():
            d_iso = _norm_date_iso(row.get(date_col))
            if not d_iso:
                continue
            try:
                v = float(str(row.get(close_col, "")).replace(",", "").strip())
                if v > 0 and not pd.isna(v):
                    out[d_iso] = round(v, 2)
            except Exception:
                continue
    except Exception:
        pass
    return out


def _fetch_nikkei_jniv_series(csv_url: str) -> dict:
    """從日經官方 CSV 抓取日經平均波動率指數（JNIV）收盤序列。"""
    out = {}
    try:
        res = requests.get(csv_url, headers=REQ_HEADERS, timeout=12)
        if res.status_code != 200 or not res.content:
            return out
        txt = None
        for enc in ("utf-8-sig", "utf-8", "cp932", "shift_jis"):
            try:
                txt = res.content.decode(enc)
                break
            except Exception:
                continue
        if not txt:
            return out
        df = pd.read_csv(io.StringIO(txt))
        if df is None or df.empty:
            return out
        cols_upper = {str(c).strip().upper(): c for c in df.columns}
        date_col = cols_upper.get("DATE") or df.columns[0]
        close_col = cols_upper.get("CLOSE") or (df.columns[1] if len(df.columns) > 1 else df.columns[0])
        for _, row in df.iterrows():
            d_iso = _norm_date_iso(row.get(date_col))
            if not d_iso:
                continue
            try:
                v = float(str(row.get(close_col, "")).replace(",", "").strip())
                if v > 0 and not pd.isna(v):
                    out[d_iso] = round(v, 2)
            except Exception:
                continue
    except Exception:
        pass
    return out


def _fetch_taifex_vix_series(years_back: int = 2) -> dict:
    """
    從臺灣期貨交易所抓取臺指選擇權波動率指數（VIXTWN）每日收盤值。
    支援期交所 getVixData / vixDataDown 查詢介面，解析每日最後一筆（收盤）波動率指數。
    """
    out = {}
    now_tw = datetime.utcnow() + timedelta(hours=8)
    start_dt = now_tw - timedelta(days=max(400, int(years_back) * 370))
    cur_end = now_tw.date()
    min_start = start_dt.date()
    while cur_end >= min_start:
        cur_start = max(min_start, cur_end - timedelta(days=175))
        s_str = cur_start.strftime("%Y/%m/%d")
        e_str = cur_end.strftime("%Y/%m/%d")
        fetched_chunk = False
        try:
            res_csv = requests.post(
                "https://www.taifex.com.tw/cht/3/vixDataDown",
                data={"queryStartDate": s_str, "queryEndDate": e_str},
                headers={**REQ_HEADERS, "Referer": "https://www.taifex.com.tw/cht/3/getVixData"},
                timeout=10,
            )
            if res_csv.status_code == 200 and res_csv.content:
                raw_txt = ""
                for enc in ("cp950", "big5", "utf-8-sig", "utf-8"):
                    try:
                        raw_txt = res_csv.content.decode(enc)
                        if "日期" in raw_txt or "波動率" in raw_txt or "/" in raw_txt:
                            break
                    except Exception:
                        continue
                for line in raw_txt.splitlines():
                    parts = [p.strip().strip('"') for p in line.split(",")]
                    if len(parts) < 2:
                        continue
                    d_iso = _norm_date_iso(parts[0])
                    if not d_iso:
                        continue
                    num_vals = []
                    for cell in parts[1:]:
                        try:
                            fv = float(cell.replace(",", ""))
                            if 1.0 <= fv <= 250.0:
                                num_vals.append(fv)
                        except Exception:
                            continue
                    if num_vals:
                        out[d_iso] = round(num_vals[-1], 2)
                        fetched_chunk = True
        except Exception:
            pass

        if not fetched_chunk:
            try:
                res_html = requests.post(
                    "https://www.taifex.com.tw/cht/3/getVixData",
                    data={"queryStartDate": s_str, "queryEndDate": e_str},
                    headers={**REQ_HEADERS, "Referer": "https://www.taifex.com.tw/cht/3/getVixData"},
                    timeout=10,
                )
                if res_html.status_code == 200 and res_html.text:
                    tables = pd.read_html(io.StringIO(res_html.text))
                    for tbl in tables:
                        if tbl is None or tbl.empty or tbl.shape[1] < 2:
                            continue
                        for _, row in tbl.iterrows():
                            d_iso = _norm_date_iso(row.iloc[0])
                            if not d_iso:
                                continue
                            num_vals = []
                            for cell in row.iloc[1:]:
                                try:
                                    fv = float(str(cell).replace(",", "").strip())
                                    if 1.0 <= fv <= 250.0:
                                        num_vals.append(fv)
                                except Exception:
                                    continue
                            if num_vals:
                                out[d_iso] = round(num_vals[-1], 2)
            except Exception:
                pass

        cur_end = cur_start - timedelta(days=1)
    return out


@st.cache_data(ttl=1800, show_spinner=False)
def fetch_single_vix_history(vix_key: str) -> dict:
    """
    【修訂說明 2026-11-29】【修改目的與防呆防錯原因】：
    1. 修改目的：依單一 VIX 項目鍵值抓取並快取（TTL 30 分鐘），確保切換查詢個股或指數時不重複抓取、
       且僅在使用者實際勾選該 Check Box 時才觸發對應項目抓取。
    2. 防呆防錯原因：對不支援免費官方歷史源之 `tw_vix`、`kr_vix`、`soy_vix` 直接回傳空字典 `{}`，絕不以其他公式替代。
    """
    meta = VIX_META_BY_KEY.get(vix_key)
    if not meta or not meta.get("supported", False):
        return {}
    s_type = meta.get("source_type")
    symbol = meta.get("symbol", "")
    src_url = meta.get("source_url", "")
    if s_type == "taifex":
        return _fetch_taifex_vix_series(years_back=3)
    if s_type == "yahoo":
        return _fetch_yahoo_vix_series(symbol, range_str="5y")
    if s_type == "cboe_csv":
        return _fetch_cboe_csv_vix_series(src_url)
    if s_type == "nikkei_csv":
        return _fetch_nikkei_jniv_series(src_url)
    return {}


def build_aligned_vix_payload(dates_list: list, selected_keys: list) -> dict:
    """
    將使用者勾選之 VIX 風險指數序列對齊主圖 K 線交易日軸 `dates_list`：
    - 遇跨市場不同步休市日，沿用最近前一有效交易日數值（forward-fill），避免折線中斷。
    - 未勾選項目完全不抓取、不放入 `series` 中，確保前端僅繪製已勾選折線圖。
    """
    selected_set = set(selected_keys or [])
    aligned_series = []
    for meta in VIX_ITEMS_META:
        k = meta["key"]
        if k not in selected_set or not meta.get("supported", False):
            continue
        raw_map = fetch_single_vix_history(k)
        if not raw_map:
            aligned_series.append({
                "key": k,
                "label": meta["label"],
                "code": meta["code"],
                "full_name": meta["full_name"],
                "color": meta["color"],
                "source_url": meta["source_url"],
                "values": [None] * len(dates_list),
                "has_data": False,
            })
            continue

        sorted_hist_dates = sorted(raw_map.keys())
        first_d = dates_list[0] if dates_list else ""
        last_val = None
        for hd in sorted_hist_dates:
            if hd <= first_d:
                last_val = raw_map[hd]
            else:
                break

        vals = []
        valid_cnt = 0
        for d_iso in dates_list:
            if d_iso in raw_map:
                last_val = raw_map[d_iso]
            vals.append(last_val)
            if last_val is not None:
                valid_cnt += 1

        aligned_series.append({
            "key": k,
            "label": meta["label"],
            "code": meta["code"],
            "full_name": meta["full_name"],
            "color": meta["color"],
            "source_url": meta["source_url"],
            "values": vals,
            "has_data": (valid_cnt > 0),
        })

    return {
        "dates": list(dates_list or []),
        "series": aligned_series,
        "meta_all": VIX_ITEMS_META,
    }


@st.cache_data(ttl=1800, show_spinner=False)
def fetch_taipei_weather_history(years_back: int = 5) -> dict:
    """
    【修訂說明 2026-11-29】【修改目的與防呆防錯原因】：
    1. 修改目的：從 Open-Meteo 抓取台北（25.0330, 121.5654，timezone=Asia/Taipei）歷史及近期日均溫與累積雨量，
       依連續日曆日計算每日氣候變化 Emoji 指示（❄️變冷、☀️回暖、🌧️下雨、🌤️雨停）並快取 30 分鐘。
    2. 防呆防錯原因：合併 `archive-api.open-meteo.com/v1/archive`（多年歷史）與 `api.open-meteo.com/v1/forecast?past_days=14&forecast_days=1`（近期至當日），
       以連續日曆日計算前日溫差（<= -2.5°C 變冷、>= +2.5°C 回暖）與前日雨量轉晴（前日 >= 1.0mm 且當日 < 1.0mm 雨停），避免跨週末交易日跳空誤判。
    """
    raw_daily = {}
    now_tw = datetime.utcnow() + timedelta(hours=8)
    start_str = (now_tw - timedelta(days=max(400, int(years_back) * 366))).strftime("%Y-%m-%d")
    arch_end_str = (now_tw - timedelta(days=2)).strftime("%Y-%m-%d")

    # 1. 歷史歸檔 API
    try:
        arch_url = (
            f"https://archive-api.open-meteo.com/v1/archive?"
            f"latitude=25.0330&longitude=121.5654&start_date={start_str}&end_date={arch_end_str}"
            f"&daily=temperature_2m_mean,precipitation_sum&timezone=Asia%2FTaipei"
        )
        res_a = requests.get(arch_url, headers=REQ_HEADERS, timeout=12)
        if res_a.status_code == 200:
            d_obj = (res_a.json() or {}).get("daily") or {}
            times = d_obj.get("time") or []
            t_means = d_obj.get("temperature_2m_mean") or []
            rains = d_obj.get("precipitation_sum") or []
            for dt_s, tm, rn in zip(times, t_means, rains):
                if dt_s and tm is not None:
                    raw_daily[str(dt_s)] = {
                        "t_mean": float(tm),
                        "rain": float(rn) if rn is not None else 0.0,
                    }
    except Exception:
        pass

    # 2. 近期 14 日至當日 API（覆蓋補齊最新日期）
    try:
        fc_url = (
            "https://api.open-meteo.com/v1/forecast?"
            "latitude=25.0330&longitude=121.5654&daily=temperature_2m_mean,precipitation_sum"
            "&timezone=Asia%2FTaipei&past_days=14&forecast_days=1"
        )
        res_f = requests.get(fc_url, headers=REQ_HEADERS, timeout=10)
        if res_f.status_code == 200:
            d_obj = (res_f.json() or {}).get("daily") or {}
            times = d_obj.get("time") or []
            t_means = d_obj.get("temperature_2m_mean") or []
            rains = d_obj.get("precipitation_sum") or []
            for dt_s, tm, rn in zip(times, t_means, rains):
                if dt_s and tm is not None:
                    raw_daily[str(dt_s)] = {
                        "t_mean": float(tm),
                        "rain": float(rn) if rn is not None else 0.0,
                    }
    except Exception:
        pass

    if not raw_daily:
        return {}

    sorted_dates = sorted(raw_daily.keys())
    out = {}
    prev_t = None
    prev_r = None
    for dt_s in sorted_dates:
        cur_t = raw_daily[dt_s]["t_mean"]
        cur_r = raw_daily[dt_s]["rain"]
        icons = []
        labels = []
        if prev_t is not None:
            dt_diff = cur_t - prev_t
            if dt_diff <= -2.5:
                icons.append("❄️")
                labels.append("❄️變冷")
            elif dt_diff >= 2.5:
                icons.append("☀️")
                labels.append("☀️回暖")
        if cur_r >= 1.0:
            icons.append("🌧️")
            labels.append("🌧️下雨")
        elif prev_r is not None and prev_r >= 1.0 and cur_r < 1.0:
            icons.append("🌤️")
            labels.append("🌤️雨停")

        out[dt_s] = {
            "t_mean": round(cur_t, 1),
            "rain": round(cur_r, 1),
            "icon": "".join(icons),
            "status_text": " ".join(labels) if labels else "平穩",
        }
        prev_t = cur_t
        prev_r = cur_r

    return out


def build_aligned_weather_payload(dates_list: list, enabled: bool = True) -> dict:
    """
    【修訂說明 2026-11-29】【修改目的與防呆防錯原因】：
    1. 修改目的：將台北每日氣候變化資料對齊主圖 K 線交易日軸 `dates_list`，供前端於環境指標副圖底部繪製 Emoji 標記與資訊條顯示。
    2. 防呆防錯原因：當 `enabled=False`（未勾選氣候變化指示）時直接回傳 `enabled: False` 與空列表，不觸發任何 API 請求與繪圖。
    """
    if not enabled:
        return {"enabled": False, "items": [], "source_url": WEATHER_SOURCE_URL}

    w_map = fetch_taipei_weather_history(years_back=5)
    items = []
    for d_iso in (dates_list or []):
        rec = w_map.get(d_iso)
        if rec:
            items.append({
                "date": d_iso,
                "t_mean": rec["t_mean"],
                "rain": rec["rain"],
                "icon": rec["icon"],
                "status_text": rec["status_text"],
            })
        else:
            items.append({
                "date": d_iso,
                "t_mean": None,
                "rain": None,
                "icon": "",
                "status_text": "無資料",
            })

    return {
        "enabled": True,
        "items": items,
        "source_url": WEATHER_SOURCE_URL,
    }

## EOF ftch_vix.py
