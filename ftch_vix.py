"""
ftch_vix.py - 全球主要市場與商品 VIX 波動率（風險）指數及台北氣候變化抓取、SQLite 持久化與時間軸對齊模組
(專責抓取全球 VIX 風險指數與台北氣候變化，儲存於 data_env_vix.db 並與 Google Drive StockApp 雙向同步)
版本: 202611302330
"""

import io
import re
import sqlite3
import threading
import requests
import pandas as pd
import streamlit as st
from pathlib import Path
from datetime import datetime, timedelta
import cloud_sync

MODULE_NAME = "ftch_vix"
MODULE_VERSION = "202611302330"

REQ_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml,application/json,text/csv,*/*;q=0.8",
    "Accept-Language": "zh-TW,zh;q=0.9,en-US;q=0.8,en;q=0.7",
}

WEATHER_SOURCE_URL = "https://open-meteo.com/en/docs/historical-weather-api"
ENV_VIX_DB_NAME = "data_env_vix.db"
ENV_VIX_DB_PATH = Path(ENV_VIX_DB_NAME)
_ENV_DB_LOCK = threading.RLock()
_ENV_DB_PULLED_THIS_SESSION = False
_ENV_DB_CLOUD_UNREACHABLE = False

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


def _split_weather_icons(raw_icon: str, status_text: str = "") -> tuple:
    """
    【修訂說明 2026-11-30】【修改目的與防呆防錯原因】：
    1. 修改目的：將單日氣候圖示拆分為 `(temp_icon, rain_icon)` 兩列，避免同日同時下雨又變冷時雙符號擠向鄰日。
    2. 防呆防錯原因：相容既有資料庫 `icon` 與 `status_text` 欄位，無須更動 SQLite 結構即可分離上下兩列圖示。
    """
    ic = str(raw_icon or "")
    st_s = str(status_text or "")
    t_ic = ""
    r_ic = ""
    if "❄️" in ic or "變冷" in st_s:
        t_ic = "❄️"
    elif "☀️" in ic or "回暖" in st_s:
        t_ic = "☀️"
    if "🌧️" in ic or "🌧" in ic or "下雨" in st_s:
        r_ic = "🌧️"
    elif "🌤️" in ic or "🌤" in ic or "雨停" in st_s:
        r_ic = "🌤️"
    return t_ic, r_ic


def _ensure_env_vix_db_ready() -> sqlite3.Connection:
    """
    【修訂說明 2026-11-29】【修改目的與防呆防錯原因】：
    1. 修改目的：初始化本地 `data_env_vix.db` 並於首次存取時自 Google Drive `StockApp` 拉取既有資料庫，
       自動建立 `env_vix_daily`（各國 VIX 風險指數日線）與 `env_weather_daily`（台北氣候變化日線）資料表。
    2. 防呆防錯原因：透過 `_ENV_DB_CLOUD_UNREACHABLE` 旗標紀錄雲端查詢逾時狀態，避免網路暫時異常時反向以新空庫覆蓋雲端既有資料庫；
       若雲端檔案為手動建立之 0-byte 空檔，`pull_file_detailed` 會安全回傳 `(False, False)` 並重建合法 SQLite 結構。
    """
    global _ENV_DB_PULLED_THIS_SESSION, _ENV_DB_CLOUD_UNREACHABLE
    with _ENV_DB_LOCK:
        if not _ENV_DB_PULLED_THIS_SESSION:
            try:
                pulled_ok, cloud_may_exist = cloud_sync.pull_file_detailed(
                    ENV_VIX_DB_NAME, str(ENV_VIX_DB_PATH), max_retries=3
                )
                if pulled_ok:
                    _ENV_DB_CLOUD_UNREACHABLE = False
                else:
                    _ENV_DB_CLOUD_UNREACHABLE = bool(cloud_may_exist)
            except Exception:
                _ENV_DB_CLOUD_UNREACHABLE = True
            _ENV_DB_PULLED_THIS_SESSION = True

        # 若本地殘留無效空檔，先移除再重建合法 SQLite
        if ENV_VIX_DB_PATH.exists() and ENV_VIX_DB_PATH.stat().st_size < 100:
            try:
                ENV_VIX_DB_PATH.unlink()
            except Exception:
                pass

        conn = sqlite3.connect(str(ENV_VIX_DB_PATH), timeout=15)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS env_vix_daily (
                vix_key TEXT NOT NULL,
                trade_date TEXT NOT NULL,
                close_val REAL NOT NULL,
                updated_at TEXT,
                PRIMARY KEY (vix_key, trade_date)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS env_weather_daily (
                city TEXT NOT NULL,
                trade_date TEXT NOT NULL,
                t_mean REAL NOT NULL,
                rain_mm REAL NOT NULL,
                icon TEXT,
                status_text TEXT,
                updated_at TEXT,
                PRIMARY KEY (city, trade_date)
            )
            """
        )
        conn.commit()
        return conn


def _push_env_vix_db_if_safe():
    """僅在雲端可達（未觸發防覆蓋保護）時，將更新後的 `data_env_vix.db` 推送至 Google Drive。"""
    if _ENV_DB_CLOUD_UNREACHABLE:
        return
    try:
        if ENV_VIX_DB_PATH.exists() and ENV_VIX_DB_PATH.stat().st_size >= 100:
            cloud_sync.push_file(str(ENV_VIX_DB_PATH), ENV_VIX_DB_NAME)
    except Exception:
        pass


def _load_vix_series_from_db(vix_key: str) -> dict:
    out = {}
    try:
        with _ENV_DB_LOCK:
            conn = _ensure_env_vix_db_ready()
            try:
                cur = conn.execute(
                    "SELECT trade_date, close_val FROM env_vix_daily WHERE vix_key = ? ORDER BY trade_date ASC",
                    (vix_key,),
                )
                for d_str, val in cur.fetchall():
                    if d_str and val is not None:
                        out[str(d_str)] = round(float(val), 2)
            finally:
                conn.close()
    except Exception:
        pass
    return out


def _save_vix_series_to_db(vix_key: str, series_map: dict) -> int:
    if not series_map:
        return 0
    now_iso = (datetime.utcnow() + timedelta(hours=8)).strftime("%Y-%m-%d %H:%M:%S")
    inserted_or_changed = 0
    try:
        with _ENV_DB_LOCK:
            conn = _ensure_env_vix_db_ready()
            try:
                existing = {}
                cur = conn.execute(
                    "SELECT trade_date, close_val FROM env_vix_daily WHERE vix_key = ?",
                    (vix_key,),
                )
                for d_str, val in cur.fetchall():
                    existing[str(d_str)] = round(float(val), 2)

                rows_to_upsert = []
                for d_str, val in series_map.items():
                    if val is None:
                        continue
                    r_val = round(float(val), 2)
                    if d_str not in existing or abs(existing[d_str] - r_val) > 1e-4:
                        rows_to_upsert.append((vix_key, str(d_str), r_val, now_iso))

                if rows_to_upsert:
                    conn.executemany(
                        """
                        INSERT INTO env_vix_daily (vix_key, trade_date, close_val, updated_at)
                        VALUES (?, ?, ?, ?)
                        ON CONFLICT(vix_key, trade_date) DO UPDATE SET
                            close_val = excluded.close_val,
                            updated_at = excluded.updated_at
                        """,
                        rows_to_upsert,
                    )
                    conn.commit()
                    inserted_or_changed = len(rows_to_upsert)
            finally:
                conn.close()
    except Exception:
        pass
    return inserted_or_changed


def _load_weather_from_db(city: str = "Taipei") -> dict:
    out = {}
    try:
        with _ENV_DB_LOCK:
            conn = _ensure_env_vix_db_ready()
            try:
                cur = conn.execute(
                    "SELECT trade_date, t_mean, rain_mm, icon, status_text FROM env_weather_daily WHERE city = ? ORDER BY trade_date ASC",
                    (city,),
                )
                for d_str, tm, rn, ic, st_txt in cur.fetchall():
                    if d_str and tm is not None:
                        t_ic, r_ic = _split_weather_icons(ic, st_txt)
                        out[str(d_str)] = {
                            "t_mean": round(float(tm), 1),
                            "rain": round(float(rn or 0.0), 1),
                            "icon": str(ic or ""),
                            "temp_icon": t_ic,
                            "rain_icon": r_ic,
                            "status_text": str(st_txt or "平穩"),
                        }
            finally:
                conn.close()
    except Exception:
        pass
    return out


def _save_weather_to_db(weather_map: dict, city: str = "Taipei") -> int:
    if not weather_map:
        return 0
    now_iso = (datetime.utcnow() + timedelta(hours=8)).strftime("%Y-%m-%d %H:%M:%S")
    changed = 0
    try:
        with _ENV_DB_LOCK:
            conn = _ensure_env_vix_db_ready()
            try:
                existing = {}
                cur = conn.execute(
                    "SELECT trade_date, t_mean, rain_mm, status_text FROM env_weather_daily WHERE city = ?",
                    (city,),
                )
                for d_str, tm, rn, st_txt in cur.fetchall():
                    existing[str(d_str)] = (round(float(tm), 1), round(float(rn or 0.0), 1), str(st_txt or ""))

                rows_to_upsert = []
                for d_str, rec in weather_map.items():
                    tm = round(float(rec["t_mean"]), 1)
                    rn = round(float(rec["rain"]), 1)
                    ic = str(rec.get("icon", ""))
                    st_txt = str(rec.get("status_text", "平穩"))
                    old_tup = existing.get(str(d_str))
                    if old_tup is None or old_tup != (tm, rn, st_txt):
                        rows_to_upsert.append((city, str(d_str), tm, rn, ic, st_txt, now_iso))

                if rows_to_upsert:
                    conn.executemany(
                        """
                        INSERT INTO env_weather_daily (city, trade_date, t_mean, rain_mm, icon, status_text, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(city, trade_date) DO UPDATE SET
                            t_mean = excluded.t_mean,
                            rain_mm = excluded.rain_mm,
                            icon = excluded.icon,
                            status_text = excluded.status_text,
                            updated_at = excluded.updated_at
                        """,
                        rows_to_upsert,
                    )
                    conn.commit()
                    changed = len(rows_to_upsert)
            finally:
                conn.close()
    except Exception:
        pass
    return changed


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
    """從臺灣期貨交易所抓取臺指選擇權波動率指數（VIXTWN）每日收盤值。"""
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
    1. 修改目的：先讀取 `data_env_vix.db` 既有歷史日線，若本地已涵蓋至最近交易日則直接回傳；
       若本地無資料或落後最新日期，則向官方資料源抓取並將新增日期寫入 `data_env_vix.db` 同步上傳至 Google Drive。
    2. 防呆防錯原因：對不支援免費官方歷史源之 `tw_vix`、`kr_vix`、`soy_vix` 直接回傳空字典 `{}`，絕不以其他公式替代。
    """
    meta = VIX_META_BY_KEY.get(vix_key)
    if not meta or not meta.get("supported", False):
        return {}

    db_map = _load_vix_series_from_db(vix_key)
    now_tw = datetime.utcnow() + timedelta(hours=8)
    today_iso = now_tw.strftime("%Y-%m-%d")
    max_db_date = max(db_map.keys()) if db_map else ""

    # 若資料庫已有超過 200 筆歷史且最新日期已在近 2 日內（涵蓋週末），免重抓外部 API
    if len(db_map) >= 200 and max_db_date:
        try:
            gap_days = (datetime.strptime(today_iso, "%Y-%m-%d") - datetime.strptime(max_db_date, "%Y-%m-%d")).days
            if gap_days <= 1 or (now_tw.weekday() in (5, 6) and gap_days <= 2):
                return db_map
        except Exception:
            pass

    s_type = meta.get("source_type")
    symbol = meta.get("symbol", "")
    src_url = meta.get("source_url", "")
    fetched_map = {}

    if s_type == "taifex":
        fetched_map = _fetch_taifex_vix_series(years_back=3)
    elif s_type == "yahoo":
        range_p = "1mo" if len(db_map) >= 200 else "5y"
        fetched_map = _fetch_yahoo_vix_series(symbol, range_str=range_p)
    elif s_type == "cboe_csv":
        fetched_map = _fetch_cboe_csv_vix_series(src_url)
    elif s_type == "nikkei_csv":
        fetched_map = _fetch_nikkei_jniv_series(src_url)

    if fetched_map:
        merged = dict(db_map)
        merged.update(fetched_map)
        changed = _save_vix_series_to_db(vix_key, fetched_map)
        if changed > 0:
            _push_env_vix_db_if_safe()
        return merged

    return db_map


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
            aligned_series.append(
                {
                    "key": k,
                    "label": meta["label"],
                    "code": meta["code"],
                    "full_name": meta["full_name"],
                    "color": meta["color"],
                    "source_url": meta["source_url"],
                    "values": [None] * len(dates_list),
                    "has_data": False,
                }
            )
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

        aligned_series.append(
            {
                "key": k,
                "label": meta["label"],
                "code": meta["code"],
                "full_name": meta["full_name"],
                "color": meta["color"],
                "source_url": meta["source_url"],
                "values": vals,
                "has_data": (valid_cnt > 0),
            }
        )

    return {
        "dates": list(dates_list or []),
        "series": aligned_series,
        "meta_all": VIX_ITEMS_META,
    }


@st.cache_data(ttl=1800, show_spinner=False)
def fetch_taipei_weather_history(years_back: int = 5) -> dict:
    """
    【修訂說明 2026-11-30】【修改目的與防呆防錯原因】：
    1. 修改目的：回傳結果新增獨立 `temp_icon`（上一列：❄️變冷 / ☀️回暖）與 `rain_icon`（下一列：🌧️下雨 / 🌤️雨停），
       供主圖灰色氣候帶上下二列垂直對齊繪製，避免同日雙符號並排擠向鄰日。
    2. 防呆防錯原因：保留原有 `icon` 合併字串與資料庫欄位，確保舊庫快取與歷史資料無縫相容。
    """
    db_weather = _load_weather_from_db(city="Taipei")
    now_tw = datetime.utcnow() + timedelta(hours=8)
    today_iso = now_tw.strftime("%Y-%m-%d")
    max_db_date = max(db_weather.keys()) if db_weather else ""

    # 若資料庫已有超過 300 筆歷史且最新日期已是今日，直接回傳免重抓
    if len(db_weather) >= 300 and max_db_date >= today_iso:
        return db_weather

    raw_daily = {
        d_s: {"t_mean": rec["t_mean"], "rain": rec["rain"]}
        for d_s, rec in db_weather.items()
    }

    # 若資料庫尚無足夠多年歷史，才向 archive API 抓取完整歷史區間
    if len(db_weather) < 300:
        start_str = (now_tw - timedelta(days=max(400, int(years_back) * 366))).strftime("%Y-%m-%d")
        arch_end_str = (now_tw - timedelta(days=2)).strftime("%Y-%m-%d")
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

    # 近期 14 日至當日 API（增補最新日期）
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
        return db_weather

    sorted_dates = sorted(raw_daily.keys())
    out = {}
    prev_t = None
    prev_r = None
    for dt_s in sorted_dates:
        cur_t = raw_daily[dt_s]["t_mean"]
        cur_r = raw_daily[dt_s]["rain"]
        t_ic = ""
        r_ic = ""
        icons = []
        labels = []
        if prev_t is not None:
            dt_diff = cur_t - prev_t
            if dt_diff <= -2.5:
                t_ic = "❄️"
                icons.append("❄️")
                labels.append("❄️變冷")
            elif dt_diff >= 2.5:
                t_ic = "☀️"
                icons.append("☀️")
                labels.append("☀️回暖")
        if cur_r >= 1.0:
            r_ic = "🌧️"
            icons.append("🌧️")
            labels.append("🌧️下雨")
        elif prev_r is not None and prev_r >= 1.0 and cur_r < 1.0:
            r_ic = "🌤️"
            icons.append("🌤️")
            labels.append("🌤️雨停")

        out[dt_s] = {
            "t_mean": round(cur_t, 1),
            "rain": round(cur_r, 1),
            "icon": "".join(icons),
            "temp_icon": t_ic,
            "rain_icon": r_ic,
            "status_text": " ".join(labels) if labels else "平穩",
        }
        prev_t = cur_t
        prev_r = cur_r

    changed = _save_weather_to_db(out, city="Taipei")
    if changed > 0:
        _push_env_vix_db_if_safe()

    return out


def build_aligned_weather_payload(dates_list: list, enabled: bool = True) -> dict:
    """
    【修訂說明 2026-11-30】【修改目的與防呆防錯原因】：
    1. 修改目的：輸出項目包含 `temp_icon`（上一列：❄️變冷 / ☀️回暖）與 `rain_icon`（下一列：🌧️下雨 / 🌤️雨停），
       供前端於灰色氣候帶分上下二列渲染，確保單日雙變化精準對齊該日 K 棒不擠位。
    2. 防呆防錯原因：保留 `icon` 合併字串向後相容；當 `enabled=False` 時直接回傳空列表不發起 API 請求。
    """
    if not enabled:
        return {"enabled": False, "items": [], "source_url": WEATHER_SOURCE_URL}

    w_map = fetch_taipei_weather_history(years_back=5)
    items = []
    for d_iso in (dates_list or []):
        rec = w_map.get(d_iso)
        if rec:
            t_ic = rec.get("temp_icon")
            r_ic = rec.get("rain_icon")
            if t_ic is None or r_ic is None:
                t_ic, r_ic = _split_weather_icons(rec.get("icon", ""), rec.get("status_text", ""))
            items.append(
                {
                    "date": d_iso,
                    "t_mean": rec["t_mean"],
                    "rain": rec["rain"],
                    "icon": rec["icon"],
                    "temp_icon": t_ic,
                    "rain_icon": r_ic,
                    "status_text": rec["status_text"],
                }
            )
        else:
            items.append(
                {
                    "date": d_iso,
                    "t_mean": None,
                    "rain": None,
                    "icon": "",
                    "temp_icon": "",
                    "rain_icon": "",
                    "status_text": "無資料",
                }
            )

    return {
        "enabled": True,
        "items": items,
        "source_url": WEATHER_SOURCE_URL,
    }

## EOF ftch_vix.py
