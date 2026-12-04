"""
ftch_broker.py - 富邦券商分點進出排行、逐日明細與全市場分點批次增補模組
(自 data_fetcher.py 依邏輯職責拆分，維持既有 16:00 更新時機點對齊、最後更新日規則校準與批次增補機制，並落實統計表與日況分離略過及本地 SQLite 舊帳本優先查詢去重)
版本: 202612042041
"""

import re
import gc
import time
import requests
import pandas as pd
from bs4 import BeautifulSoup
from datetime import datetime, timedelta
from urllib.parse import urljoin, urlparse, parse_qs, urlencode, urlunparse

from storage import (
    StockChipStorage,
    load_stock_history,
    get_stock_chinese_name,
    is_tw_stock_or_etf,
    sync_db_pull,
    sync_db_push,
)
from strg_cloud_names import is_cloud_db_pull_failed
from ftch_kline_chip import fetch_stock_daily_k

MODULE_NAME = "ftch_broker"
MODULE_VERSION = "202612042041"

MDJ_BASE_DOMAIN = "https://fubon-ebrokerdj.fbs.com.tw"
MDJ_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-TW,zh;q=0.9,en-US;q=0.8,en;q=0.7",
    "Referer": f"{MDJ_BASE_DOMAIN}/"
}

GOV_BROKER_PREFIXES = (
    "合庫", "合作金庫", "土銀", "土地銀行", "台銀", "臺銀", "台灣銀行", "臺灣銀行",
    "台企", "臺企", "台灣企銀", "臺灣企銀", "彰銀", "彰化銀行", "第一金", "兆豐", "華南永昌"
)


def get_default_broker_backfill_base_date(now_dt: datetime = None) -> datetime.date:
    """
    【修訂說明 2026-11-24】富邦券商分點資料以每日 16:00 以後為更新當日時機點；
    台灣時間 16:00 前預設對齊前一交易日，16:00（含）以後才對齊當日。
    """
    now_tw = now_dt if now_dt is not None else (datetime.utcnow() + timedelta(hours=8))
    base_d = now_tw.date()
    if base_d.weekday() == 5:
        base_d -= timedelta(days=1)
    elif base_d.weekday() == 6:
        base_d -= timedelta(days=2)
    elif now_tw.hour < 16:
        base_d -= timedelta(days=1)
    while base_d.weekday() >= 5:
        base_d -= timedelta(days=1)
    return base_d


def is_broker_daily_data_ready_for_date(target_date_str: str, now_dt: datetime = None) -> bool:
    """判斷指定交易日 `target_date_str` 是否已過分點當日更新時機點（台灣時間 16:00）。"""
    d_str = str(target_date_str or "").strip()[:10]
    if not d_str:
        return False
    now_tw = now_dt if now_dt is not None else (datetime.utcnow() + timedelta(hours=8))
    today_str = now_tw.strftime("%Y-%m-%d")
    if d_str < today_str:
        return True
    if d_str == today_str:
        return now_tw.hour >= 16
    return False


def _normalize_mdj_date(raw_str: str) -> str:
    s = str(raw_str or "").strip()
    m = re.search(r'(\d{3,4})[/-](\d{1,2})[/-](\d{1,2})', s)
    if not m:
        return ""
    y = int(m.group(1))
    if y < 1911:
        y += 1911
    return f"{y:04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"


def _parse_int_sheets(val_str: str) -> int:
    s = str(val_str or "").replace(",", "").replace("，", "").replace("+", "").replace("−", "-").replace("－", "-").strip()
    if not s or s in ("-", "--", "—"):
        return 0
    try:
        return int(round(float(s)))
    except Exception:
        return 0


def _classify_broker_system(broker_name: str) -> str:
    name = str(broker_name or "").strip()
    for prefix in GOV_BROKER_PREFIXES:
        if prefix in name:
            return "八大官股"
    return "一般券商"


def _fetch_mdj_html(url: str, timeout: int = 8) -> str:
    try:
        res = requests.get(url, headers=MDJ_HEADERS, timeout=timeout)
        if res.status_code != 200 or not res.content:
            return ""
        raw = res.content
        for enc in ("cp950", "big5", "utf-8"):
            try:
                txt = raw.decode(enc)
                if "分點" in txt or "買超" in txt or "賣超" in txt or "券商" in txt or "日期" in txt:
                    return txt
            except Exception:
                continue
        return raw.decode("utf-8", errors="ignore")
    except Exception:
        return ""


def _resolve_mdj_broker_detail_url(href: str, page_url: str, stock_code: str, start_date: str, end_date: str) -> str:
    if not href or href.lower().startswith("javascript:"):
        return ""
    abs_url = urljoin(page_url, href)
    parsed = urlparse(abs_url)
    qs = parse_qs(parsed.query)
    if "a" not in qs and "A" not in qs:
        qs["a"] = [stock_code]
    qs["c"] = [start_date]
    qs["d"] = [end_date]
    new_query = urlencode(qs, doseq=True)
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path, parsed.params, new_query, parsed.fragment))


def _parse_fubon_side_block(cells, a_tags, page_url: str, stock_code: str, start_date: str, end_date: str, is_buy_side: bool):
    if len(cells) < 5:
        return None
    b_name = cells[0].strip()
    if not b_name or any(k in b_name for k in ("買超券商", "賣超券商", "券商名稱", "合計", "總計", "名次", "買進", "賣出")):
        return None
    if re.fullmatch(r'[\d,.\-+%]+', b_name):
        return None

    buy_v = abs(_parse_int_sheets(cells[1]))
    sell_v = abs(_parse_int_sheets(cells[2]))
    raw_net = _parse_int_sheets(cells[3])
    abs_net = abs(raw_net) if raw_net != 0 else abs(buy_v - sell_v)
    if abs_net == 0 and buy_v == 0 and sell_v == 0:
        return None

    net_v = abs_net if is_buy_side else -abs_net
    ratio_v = cells[4].strip() if len(cells) >= 5 else "-"

    detail_url = ""
    for a in a_tags:
        if a.get_text(strip=True) == b_name or b_name in a.get_text(strip=True):
            detail_url = _resolve_mdj_broker_detail_url(a.get("href", ""), page_url, stock_code, start_date, end_date)
            if detail_url:
                break
    if not detail_url and a_tags:
        detail_url = _resolve_mdj_broker_detail_url(a_tags[0].get("href", ""), page_url, stock_code, start_date, end_date)

    return {
        "分點名稱": b_name,
        "體系": _classify_broker_system(b_name),
        "買進(張)": buy_v,
        "賣出(張)": sell_v,
        "買賣超(張)": net_v,
        "佔比": ratio_v,
        "明細網址": detail_url
    }


def _extract_fubon_last_update_info(soup: BeautifulSoup, ref_end_date: str) -> tuple:
    """依據富邦個股分點進出最後更新日解讀規則解析最後更新日與無資料提示。"""
    if soup is None:
        return "", False
    full_txt = re.sub(r'\s+', ' ', soup.get_text(" ", strip=True))
    has_no_data_msg = bool(re.search(r'查無.{0,24}券商分點.{0,8}進出明細', full_txt))

    ref_year = datetime.now().year
    ref_month = datetime.now().month
    if ref_end_date and len(ref_end_date) >= 7 and ref_end_date[:4].isdigit():
        ref_year = int(ref_end_date[:4])
        if ref_end_date[5:7].isdigit():
            ref_month = int(ref_end_date[5:7])

    last_update_iso = ""
    m_ymd = re.search(r'最後更新日[：:\s]*(\d{3,4})[/-](\d{1,2})[/-](\d{1,2})', full_txt)
    if m_ymd:
        last_update_iso = _normalize_mdj_date(f"{m_ymd.group(1)}/{m_ymd.group(2)}/{m_ymd.group(3)}")
    else:
        m_md = re.search(r'最後更新日[：:\s]*(\d{1,2})[/-](\d{1,2})', full_txt)
        if m_md:
            mo_n = int(m_md.group(1))
            da_n = int(m_md.group(2))
            yr_n = ref_year - 1 if (ref_month == 1 and mo_n == 12) else ref_year
            last_update_iso = f"{yr_n:04d}-{mo_n:02d}-{da_n:02d}"

    return last_update_iso, has_no_data_msg


def fetch_stock_broker_range_ranking(pure_code: str, start_date: str, end_date: str):
    """查詢富邦 `zco.djhtm` 指定區間 `[start_date, end_date]` 之買超與賣超排行前 15 名並校準最後更新日。"""
    code = str(pure_code or "").strip().upper()
    if not code or code.startswith("^") or not is_tw_stock_or_etf(code):
        return pd.DataFrame(), pd.DataFrame()

    s_norm = _normalize_mdj_date(start_date) or str(start_date).strip()
    e_norm = _normalize_mdj_date(end_date) or str(end_date).strip()

    candidate_urls = [
        f"{MDJ_BASE_DOMAIN}/z/zc/zco/zco.djhtm?a={code}&e={s_norm}&f={e_norm}",
        f"{MDJ_BASE_DOMAIN}/z/zc/zco/zco.djhtm?a={code}&c={s_norm}&d={e_norm}",
    ]

    buy_rows, sell_rows = [], []
    for url in candidate_urls:
        html = _fetch_mdj_html(url, timeout=8)
        if not html:
            continue
        soup = BeautifulSoup(html, "html.parser")
        last_update_iso, has_no_data_msg = _extract_fubon_last_update_info(soup, e_norm)
        if has_no_data_msg or not last_update_iso:
            continue
        if s_norm == e_norm:
            if last_update_iso != e_norm:
                continue
        else:
            if not (s_norm <= last_update_iso <= e_norm):
                continue

        parsed_buy, parsed_sell = [], []
        for tbl in soup.find_all("table"):
            txt = tbl.get_text()
            if "買超" not in txt and "賣超" not in txt:
                continue
            table_mode = None
            for tr in tbl.find_all("tr"):
                tds = tr.find_all(["td", "th"])
                cells = [re.sub(r'\s+', ' ', td.get_text(strip=True)) for td in tds]
                row_str = "".join(cells)

                if len(cells) >= 10:
                    left_tds = tds[:5]
                    right_tds = tds[5:10]
                    left_links = [a for td in left_tds for a in td.find_all("a", href=True)]
                    right_links = [a for td in right_tds for a in td.find_all("a", href=True)]
                    b_rec = _parse_fubon_side_block(cells[:5], left_links, url, code, s_norm, e_norm, is_buy_side=True)
                    s_rec = _parse_fubon_side_block(cells[5:10], right_links, url, code, s_norm, e_norm, is_buy_side=False)
                    if b_rec:
                        parsed_buy.append(b_rec)
                    if s_rec:
                        parsed_sell.append(s_rec)
                    continue

                if "買超券商" in row_str or ("買超" in row_str and "賣超" not in row_str and len(cells) <= 6):
                    table_mode = "BUY"
                    continue
                if "賣超券商" in row_str or ("賣超" in row_str and "買超" not in row_str and len(cells) <= 6):
                    table_mode = "SELL"
                    continue

                if len(cells) >= 5 and table_mode in ("BUY", "SELL"):
                    row_links = tr.find_all("a", href=True)
                    rec = _parse_fubon_side_block(
                        cells[:5], row_links, url, code, s_norm, e_norm, is_buy_side=(table_mode == "BUY")
                    )
                    if rec:
                        if table_mode == "BUY":
                            parsed_buy.append(rec)
                        else:
                            parsed_sell.append(rec)

        if parsed_buy or parsed_sell:
            buy_rows = parsed_buy
            sell_rows = parsed_sell
            break

    def _finalize_df(rows_list):
        if not rows_list:
            return pd.DataFrame(columns=["名次", "分點名稱", "體系", "買進(張)", "賣出(張)", "買賣超(張)", "佔比", "明細網址"])
        df_out = pd.DataFrame(rows_list).drop_duplicates(subset=["分點名稱"]).head(15).copy()
        df_out.insert(0, "名次", range(1, len(df_out) + 1))
        return df_out

    return _finalize_df(buy_rows), _finalize_df(sell_rows)


def fetch_single_broker_daily_series(detail_url: str, start_date: str, end_date: str) -> pd.DataFrame:
    """
    【修訂說明 2026-11-24】【修改目的與防呆防錯原因】：
    1. 修改目的：富邦單一分點歷史明細（zco0.djhtm）改以自設區間參數 `c=E&d=起始日&e=結束日` 查詢指定日期區間，
       避免舊參數未能正確限定歷史區間之問題。
    2. 防呆防錯原因：固定解析 5 欄結構（日期、買進、賣出、買賣總額、買賣超），第 5 欄（cells[4]）為買賣超張數。
    """
    empty_df = pd.DataFrame(columns=["日期", "買進(張)", "賣出(張)", "買賣超(張)"])
    if not detail_url:
        return empty_df

    s_norm = _normalize_mdj_date(start_date) or str(start_date).strip()
    e_norm = _normalize_mdj_date(end_date) or str(end_date).strip()

    parsed = urlparse(detail_url)
    qs = parse_qs(parsed.query)
    qs["c"] = ["E"]
    qs["d"] = [s_norm]
    qs["e"] = [e_norm]
    target_url = urlunparse((parsed.scheme, parsed.netloc, parsed.path, parsed.params, urlencode(qs, doseq=True), parsed.fragment))

    html = _fetch_mdj_html(target_url, timeout=8)
    if not html:
        return empty_df

    soup = BeautifulSoup(html, "html.parser")
    daily_records = []
    for tr in soup.find_all("tr"):
        cells = [re.sub(r'\s+', ' ', td.get_text(strip=True)) for td in tr.find_all(["td", "th"])]
        if len(cells) != 5:
            continue
        d_iso = _normalize_mdj_date(cells[0])
        if not d_iso:
            continue
        if s_norm and d_iso < s_norm:
            continue
        if e_norm and d_iso > e_norm:
            continue
        buy_v = _parse_int_sheets(cells[1])
        sell_v = _parse_int_sheets(cells[2])
        net_v = _parse_int_sheets(cells[4])
        if net_v == 0 and (buy_v != 0 or sell_v != 0):
            net_v = buy_v - sell_v
        daily_records.append({
            "日期": d_iso,
            "買進(張)": buy_v,
            "賣出(張)": sell_v,
            "買賣超(張)": net_v
        })

    if not daily_records:
        return empty_df
    df_res = pd.DataFrame(daily_records).drop_duplicates(subset=["日期"]).sort_values("日期").reset_index(drop=True)
    return df_res


def _series_reaches_target_date(series_list: list, target_date_str: str) -> bool:
    if not isinstance(series_list, list) or not series_list or not target_date_str:
        return False
    for item in series_list:
        if not isinstance(item, dict):
            continue
        d_arr = item.get("dates") or []
        if d_arr:
            max_d = max(str(x)[:10] for x in d_arr if x)
            if max_d >= target_date_str:
                return True
    return False


def _is_focus_series_complete(series_list: list, expected_start_str: str, target_date_str: str) -> bool:
    """
    【修訂說明 2026-11-28】【修改目的與防呆防錯原因】：
    1. 修改目的：修正 `strg_broker_mixin.py`（`load_all_broker_focus_daily_series`）回傳字典鍵名為 `"nets"`，
       而原先此函式誤讀 `"net_values"` 導致永遠為空陣列、永遠回傳 `False` 並重複重抓所有已存月份的重大缺陷。
    2. 防呆防錯原因：同時相容讀取 `"nets"` 與 `"net_values"`，只要至少 1 筆有效分點序列具備非空 `dates` 與買賣超序列（長度一致且 `>= 1`），
       即確認該視窗分點日況序列已存在於資料庫，直接略過不重抓。
    """
    if not isinstance(series_list, list) or not series_list:
        return False
    valid_cnt = 0
    for item in series_list:
        if not isinstance(item, dict):
            continue
        d_arr = [str(x)[:10] for x in (item.get("dates") or []) if x]
        v_arr = item.get("nets") if item.get("nets") is not None else (item.get("net_values") or [])
        if len(d_arr) >= 1 and len(d_arr) == len(v_arr):
            valid_cnt += 1
    return valid_cnt >= 1


def _get_or_fetch_broker_df(
    storage: StockChipStorage,
    broker_df_cache: dict,
    broker_name: str,
    detail_url: str,
    req_start: str,
    req_end: str,
    global_fetch_start: str,
    global_fetch_end: str,
    sleep_sec: float = 0.05
) -> pd.DataFrame:
    """
    【修訂說明 2026-12-04】【修改目的與防呆防錯原因】：
    1. 修改目的：補抓單一分點逐日明細前，先查當次記憶體快取，再查本地 SQLite `broker_daily_trades` 舊帳本；
       只要本地資料庫已涵蓋 `[req_start, req_end]` 區間的紀錄，直接回傳本地切片（零上網請求），
       唯有本地資料庫真的缺漏時才連線富邦 `zco0.djhtm` 下載並存入 SQLite 供後續日期共用。
    2. 防呆防錯原因：若單一分點本身沒有明細網址或網站回傳空表，則暫存空表於當次記憶體，避免同一輪內重試浪費時間。
    """
    b_name = str(broker_name or "").strip()
    if not b_name:
        return pd.DataFrame(columns=["日期", "買進(張)", "賣出(張)", "買賣超(張)"])

    df_mem = broker_df_cache.get(b_name)
    if df_mem is not None and not df_mem.empty:
        min_m = str(df_mem["日期"].min())[:10]
        max_m = str(df_mem["日期"].max())[:10]
        if min_m <= req_start and max_m >= req_end:
            return df_mem

    df_db = storage.load_broker_daily_series(b_name, req_start, req_end)
    if df_db is not None and not df_db.empty:
        # 只要本地 SQLite 已有該分點於此區間的交易明細，直接載入該分點完整本地歷史快取並直接回傳，零上網請求
        df_db_full = storage.load_broker_daily_series(b_name, global_fetch_start, global_fetch_end)
        if df_db_full is not None and not df_db_full.empty:
            broker_df_cache[b_name] = df_db_full
            return df_db_full
        broker_df_cache[b_name] = df_db
        return df_db

    if not detail_url:
        return pd.DataFrame(columns=["日期", "買進(張)", "賣出(張)", "買賣超(張)"])

    df_fresh = fetch_single_broker_daily_series(detail_url, global_fetch_start, global_fetch_end)
    if df_fresh is not None and not df_fresh.empty:
        storage.save_broker_daily_trades(b_name, df_fresh, sync_cloud=False)
        df_merged = storage.load_broker_daily_series(b_name, global_fetch_start, global_fetch_end)
        broker_df_cache[b_name] = df_merged if (df_merged is not None and not df_merged.empty) else df_fresh
    else:
        broker_df_cache[b_name] = pd.DataFrame(columns=["日期", "買進(張)", "賣出(張)", "買賣超(張)"])
    if sleep_sec > 0:
        time.sleep(sleep_sec)
    return broker_df_cache[b_name]


def ensure_focus_date_broker_daily_series(
    pure_code: str,
    focus_date_str: str,
    trade_dates_list: list,
    include_60d: bool = False,
) -> bool:
    """
    【修訂說明 2026-12-04】【修改目的與防呆防錯原因】：
    1. 修改目的：補抓指定關注日缺少的分點日況時，優先沿用資料庫已存在的 `broker_range_rank` 統計排行
       （不重抓 `zco.djhtm`），且抓單一分點明細前透過 `_get_or_fetch_broker_df` 先查本地 SQLite `broker_daily_trades`。
    2. 防呆防錯原因：使用 `_is_focus_series_complete` 檢核，避免空陣列佔位誤判；一旦寫入資料庫，後續重複點擊秒開。
    """
    code = str(pure_code or "").strip().upper()
    f_date = _normalize_mdj_date(focus_date_str) or str(focus_date_str or "").strip()[:10]
    if not code or code.startswith("^") or not is_tw_stock_or_etf(code) or not f_date:
        return False
    if not trade_dates_list or f_date not in trade_dates_list:
        return False

    t_idx = trade_dates_list.index(f_date)
    storage = StockChipStorage(code)
    all_focus_map = storage.load_all_broker_focus_daily_series()
    day_focus = all_focus_map.get(f_date, {})

    target_windows = [10, 20] + ([60] if include_60d else [])
    missing_windows = []
    for w in target_windows:
        w_key = f"w{w}"
        w_start = trade_dates_list[max(0, t_idx - w + 1)]
        w_obj = day_focus.get(w_key, {}) if isinstance(day_focus, dict) else {}
        b_ser = w_obj.get("top5_buy_series") or []
        s_ser = w_obj.get("top5_sell_series") or []
        has_b = _is_focus_series_complete(b_ser, w_start, f_date)
        has_s = _is_focus_series_complete(s_ser, w_start, f_date)
        if not has_b and not has_s:
            missing_windows.append(w)

    if not missing_windows:
        return False

    win_starts = {
        w: trade_dates_list[max(0, t_idx - w + 1)]
        for w in missing_windows
    }
    earliest_w_start = trade_dates_list[max(0, t_idx - max(max(missing_windows), 120) + 1)]

    rank_dfs = {}
    for w in missing_windows:
        df_b, df_s = fetch_stock_broker_range_ranking(code, win_starts[w], f_date)
        if (df_b is None or df_b.empty) and (df_s is None or df_s.empty):
            time.sleep(0.10)
            df_b, df_s = fetch_stock_broker_range_ranking(code, win_starts[w], f_date)
        rank_dfs[w] = (df_b, df_s)
        time.sleep(0.05)

    broker_df_cache = {}
    wrote_any = False
    for w in missing_windows:
        s_start = win_starts[w]
        df_b, df_s = rank_dfs.get(w, (None, None))
        for side_key, df_side in (("buy", df_b), ("sell", df_s)):
            if df_side is None or df_side.empty:
                continue
            for rank_idx, (_, row) in enumerate(df_side.head(5).iterrows(), start=1):
                b_name = str(row.get("分點名稱", "")).strip()
                d_url = str(row.get("明細網址", "")).strip()
                tot_net = int(row.get("買賣超(張)", 0) or 0)
                if not b_name:
                    continue
                df_cached_b = _get_or_fetch_broker_df(
                    storage=storage,
                    broker_df_cache=broker_df_cache,
                    broker_name=b_name,
                    detail_url=d_url,
                    req_start=s_start,
                    req_end=f_date,
                    global_fetch_start=earliest_w_start,
                    global_fetch_end=f_date,
                    sleep_sec=0.04,
                )
                if df_cached_b is not None and not df_cached_b.empty:
                    df_win = df_cached_b[
                        (df_cached_b["日期"] >= s_start) & (df_cached_b["日期"] <= f_date)
                    ].copy()
                    if not df_win.empty:
                        storage.save_broker_focus_daily_series(
                            focus_date=f_date,
                            window_days=w,
                            side=side_key,
                            rank_no=rank_idx,
                            broker_name=b_name,
                            total_net=tot_net,
                            df_trades=df_win,
                            sync_cloud=False
                        )
                        wrote_any = True

    broker_df_cache.clear()
    if wrote_any and not is_cloud_db_pull_failed(code):
        sync_db_push(code)
    return wrote_any


def batch_sync_all_stocks_brokers(
    base_date_str: str,
    lookback_days: int = 1,
    progress_callback=None
) -> str:
    """
    【修訂說明 2026-12-04】【修改目的與防呆防錯原因】：
    1. 修改目的：徹底解決重複上網下載已存分點資料的三項根因：
       (a) 統計排行（`broker_range_rank`）與分點日況（`broker_focus_daily_series`）分離檢查：
           若該交易日 1/10/20 日統計排行已存在資料庫，直接沿用舊紀錄、絕不再上網重抓 `zco.djhtm` 統計表。
       (b) 放寬日況完成門檻：只要 `w10` 與 `w20` 各自在買超或賣超任一邊已有有效序列，且統計排行也齊全，
           直接略過該日（零網路請求）。
       (c) 補抓前先翻本地 SQLite 舊帳本：透過 `_get_or_fetch_broker_df` 先查 `broker_daily_trades`，
           本地資料庫已涵蓋該分點區間時直接切片寫入（零上網請求），唯有本地資料庫缺漏時才向富邦抓 120 日明細。
    2. 防呆防錯原因：維持雲端庫下載失敗防覆蓋保護，且僅在實際寫入新資料時才推送雲端。
    """
    hist_list = load_stock_history()
    stock_items = []
    seen_codes = set()
    for item in hist_list:
        code = str(item.get("code", "")).strip().upper()
        if not code or code.startswith("^") or code in seen_codes:
            continue
        if not is_tw_stock_or_etf(code):
            continue
        seen_codes.add(code)
        c_name = str(item.get("name", "")).strip() or get_stock_chinese_name(code)
        stock_items.append((code, c_name))

    if not stock_items:
        return "目前查詢歷史清單無可增補之上市／上櫃個股或 ETF。"

    tot_n = len(stock_items)
    n_days = max(1, int(lookback_days or 1))
    b_norm = _normalize_mdj_date(base_date_str) or str(base_date_str).strip()[:10]

    def _df_to_rank_recs(df_rank):
        if df_rank is None or df_rank.empty:
            return []
        recs = []
        for _, r in df_rank.head(10).iterrows():
            recs.append({
                "name": str(r.get("分點名稱", "")),
                "sys": str(r.get("體系", "")),
                "buy": int(r.get("買進(張)", 0)),
                "sell": int(r.get("賣出(張)", 0)),
                "net": int(r.get("買賣超(張)", 0)),
                "ratio": str(r.get("佔比", "-")),
            })
        return recs

    def _recs_to_df(recs_list):
        if not recs_list:
            return pd.DataFrame(columns=["名次", "分點名稱", "體系", "買進(張)", "賣出(張)", "買賣超(張)", "佔比", "明細網址"])
        rows = []
        for idx_r, r in enumerate(recs_list[:10], start=1):
            rows.append({
                "名次": idx_r,
                "分點名稱": str(r.get("name", "")).strip(),
                "體系": str(r.get("sys", "")),
                "買進(張)": int(r.get("buy", 0) or 0),
                "賣出(張)": int(r.get("sell", 0) or 0),
                "買賣超(張)": int(r.get("net", 0) or 0),
                "佔比": str(r.get("ratio", "-")),
                "明細網址": "",
            })
        return pd.DataFrame(rows)

    updated_stocks = 0
    updated_days_total = 0
    updated_focus_days_total = 0
    skipped_days_total = 0
    pull_failed_stocks = []

    for idx_s, (code, c_name) in enumerate(stock_items, start=1):
        if progress_callback:
            progress_callback(idx_s, tot_n, code, c_name, "檢查雲端庫與交易日序列...")

        def _on_pull_retry(attempt_no, max_tries, retry_msg, _i=idx_s, _c=code, _n=c_name):
            if progress_callback:
                progress_callback(_i, tot_n, _c, _n, f"檢查交易日序列（{retry_msg}）")

        sync_db_pull(code, status_callback=_on_pull_retry)
        if is_cloud_db_pull_failed(code):
            pull_failed_stocks.append(f"{code} {c_name}".strip())
            if progress_callback:
                progress_callback(idx_s, tot_n, code, c_name, "⚠️ 雲端庫下載重試3次仍失敗，已啟動防覆蓋保護並略過此檔")
            time.sleep(0.25)
            continue

        storage = StockChipStorage(code)
        df_k = storage.load_daily_k_df()
        if df_k is None or df_k.empty:
            k_res = fetch_stock_daily_k(code, period="1y")
            if k_res and len(k_res) >= 1 and k_res[0] is not None and not k_res[0].empty:
                df_k = k_res[0]
                storage.save_daily_k_df(df_k)
        if df_k is None or df_k.empty:
            if progress_callback:
                progress_callback(idx_s, tot_n, code, c_name, "無日K交易日資料，略過")
            continue

        trade_dates = [
            idx.strftime('%Y-%m-%d') if hasattr(idx, 'strftime') else str(idx)[:10]
            for idx in df_k.index
        ]
        if not trade_dates:
            continue

        valid_indices = [i for i, d in enumerate(trade_dates) if d <= b_norm]
        if not valid_indices:
            if progress_callback:
                progress_callback(idx_s, tot_n, code, c_name, f"無 <= {b_norm} 之交易日，略過")
            continue

        anchor_idx = valid_indices[-1]
        start_idx = max(0, anchor_idx - n_days + 1)
        earliest_global_start = trade_dates[max(0, start_idx - 120 + 1)]
        anchor_end_str = trade_dates[anchor_idx]

        existing_ranks = storage.load_all_broker_range_ranks()
        existing_focus = storage.load_all_broker_focus_daily_series()

        stock_wrote_any = False
        broker_df_cache = {}
        day_positions = list(range(start_idx, anchor_idx + 1))
        tot_days_this_stock = len(day_positions)

        for d_step, t_idx in enumerate(day_positions, start=1):
            f_date = trade_dates[t_idx]
            win_starts = {
                1: f_date,
                10: trade_dates[max(0, t_idx - 10 + 1)],
                20: trade_dates[max(0, t_idx - 20 + 1)],
            }

            day_rank_obj = existing_ranks.get(f_date) if isinstance(existing_ranks, dict) else None
            has_rank_1 = bool(
                isinstance(day_rank_obj, dict)
                and isinstance(day_rank_obj.get("w1"), dict)
                and (day_rank_obj["w1"].get("buy") or day_rank_obj["w1"].get("sell"))
            )
            has_rank_10 = bool(
                isinstance(day_rank_obj, dict)
                and isinstance(day_rank_obj.get("w10"), dict)
                and (day_rank_obj["w10"].get("buy") or day_rank_obj["w10"].get("sell"))
            )
            has_rank_20 = bool(
                isinstance(day_rank_obj, dict)
                and isinstance(day_rank_obj.get("w20"), dict)
                and (day_rank_obj["w20"].get("buy") or day_rank_obj["w20"].get("sell"))
            )
            all_ranks_exist = has_rank_1 and has_rank_10 and has_rank_20

            day_f = existing_focus.get(f_date, {}) if isinstance(existing_focus, dict) else {}
            w10_obj = day_f.get("w10", {})
            w20_obj = day_f.get("w20", {})
            w10_b_ok = _is_focus_series_complete(w10_obj.get("top5_buy_series") or [], win_starts[10], f_date)
            w10_s_ok = _is_focus_series_complete(w10_obj.get("top5_sell_series") or [], win_starts[10], f_date)
            w20_b_ok = _is_focus_series_complete(w20_obj.get("top5_buy_series") or [], win_starts[20], f_date)
            w20_s_ok = _is_focus_series_complete(w20_obj.get("top5_sell_series") or [], win_starts[20], f_date)

            # 放寬完成門檻：只要統計表齊全，且 w10、w20 各自在買超或賣超任一邊已有有效序列即直接略過
            w10_ok = w10_b_ok or w10_s_ok
            w20_ok = w20_b_ok or w20_s_ok
            if all_ranks_exist and w10_ok and w20_ok:
                skipped_days_total += 1
                continue

            if progress_callback:
                progress_callback(
                    idx_s, tot_n, code, c_name,
                    f"補齊 {f_date}（{d_step}/{tot_days_this_stock}）..."
                )

            # 1. 統計排行（1/10/20日）：僅抓資料庫缺少的視窗，已存在的直接沿用舊紀錄，不重抓 zco.djhtm
            rank_dfs = {}
            need_save_rank = False
            for w in (1, 10, 20):
                s_str = win_starts[w]
                w_exists = (w == 1 and has_rank_1) or (w == 10 and has_rank_10) or (w == 20 and has_rank_20)
                if w_exists:
                    w_old = day_rank_obj.get(f"w{w}", {})
                    rank_dfs[w] = (_recs_to_df(w_old.get("buy") or []), _recs_to_df(w_old.get("sell") or []))
                    continue
                df_b, df_s = fetch_stock_broker_range_ranking(code, s_str, f_date)
                if (df_b is None or df_b.empty) and (df_s is None or df_s.empty):
                    time.sleep(0.18)
                    df_b, df_s = fetch_stock_broker_range_ranking(code, s_str, f_date)
                rank_dfs[w] = (df_b, df_s)
                need_save_rank = True
                time.sleep(0.05)

            if need_save_rank:
                bundle = dict(day_rank_obj) if isinstance(day_rank_obj, dict) else {}
                has_any_rank = False
                for w in (1, 10, 20):
                    s_str = win_starts[w]
                    df_b, df_s = rank_dfs.get(w, (None, None))
                    b_recs = _df_to_rank_recs(df_b)
                    s_recs = _df_to_rank_recs(df_s)
                    if b_recs or s_recs:
                        has_any_rank = True
                        lbl = f_date if w == 1 else f"{s_str} ~ {f_date}"
                        bundle[f"w{w}"] = {
                            "range_label": lbl,
                            "buy": b_recs,
                            "sell": s_recs,
                        }
                if has_any_rank:
                    storage.save_broker_range_rank(f_date, bundle, sync_cloud=False)
                    existing_ranks[f_date] = bundle
                    updated_days_total += 1
                    stock_wrote_any = True

            # 2. 分點日況（w10 與 w20 前 5 名）：先翻本地 SQLite broker_daily_trades，缺的才抓網站
            focus_wrote_this_day = False
            for w in (10, 20):
                if (w == 10 and w10_ok) or (w == 20 and w20_ok):
                    continue
                s_str = win_starts[w]
                df_b, df_s = rank_dfs.get(w, (None, None))
                # 若統計表是從舊紀錄載入而無明細網址，且本地 SQLite 也缺某分點時，才按需補查一次排行網址
                need_url_lookup = True
                for side_key, df_side in (("buy", df_b), ("sell", df_s)):
                    if df_side is None or df_side.empty:
                        continue
                    for rank_idx, (_, row) in enumerate(df_side.head(5).iterrows(), start=1):
                        b_name = str(row.get("分點名稱", "")).strip()
                        d_url = str(row.get("明細網址", "")).strip()
                        tot_net = int(row.get("買賣超(張)", 0) or 0)
                        if not b_name:
                            continue
                        if not d_url and need_url_lookup:
                            df_chk = storage.load_broker_daily_series(b_name, s_str, f_date)
                            if (df_chk is None or df_chk.empty) and b_name not in broker_df_cache:
                                df_b_u, df_s_u = fetch_stock_broker_range_ranking(code, s_str, f_date)
                                rank_dfs[w] = (df_b_u, df_s_u)
                                df_cur_side = df_b_u if side_key == "buy" else df_s_u
                                if df_cur_side is not None and not df_cur_side.empty:
                                    m_rows = df_cur_side[df_cur_side["分點名稱"] == b_name]
                                    if not m_rows.empty:
                                        d_url = str(m_rows.iloc[0].get("明細網址", "")).strip()
                                need_url_lookup = False

                        df_cached_b = _get_or_fetch_broker_df(
                            storage=storage,
                            broker_df_cache=broker_df_cache,
                            broker_name=b_name,
                            detail_url=d_url,
                            req_start=s_str,
                            req_end=f_date,
                            global_fetch_start=earliest_global_start,
                            global_fetch_end=anchor_end_str,
                            sleep_sec=0.05,
                        )
                        if df_cached_b is not None and not df_cached_b.empty:
                            df_win = df_cached_b[
                                (df_cached_b["日期"] >= s_str) & (df_cached_b["日期"] <= f_date)
                            ].copy()
                            if not df_win.empty:
                                storage.save_broker_focus_daily_series(
                                    focus_date=f_date,
                                    window_days=w,
                                    side=side_key,
                                    rank_no=rank_idx,
                                    broker_name=b_name,
                                    total_net=tot_net,
                                    df_trades=df_win,
                                    sync_cloud=False
                                )
                                focus_wrote_this_day = True
                                stock_wrote_any = True

            if focus_wrote_this_day:
                updated_focus_days_total += 1

        broker_df_cache.clear()
        if stock_wrote_any:
            updated_stocks += 1
            if progress_callback:
                progress_callback(idx_s, tot_n, code, c_name, "同步上傳分點統計與分點日況至雲端...")
            sync_db_push(code)
        else:
            if progress_callback:
                progress_callback(idx_s, tot_n, code, c_name, "統計與分點日況皆已完整，略過")

        gc.collect()
        time.sleep(0.05)

    warn_suffix = ""
    if pull_failed_stocks:
        warn_suffix = f"；⚠️ 雲端庫下載失敗已略過防覆蓋（{len(pull_failed_stocks)} 檔）：{'、'.join(pull_failed_stocks)}"

    return (
        f"全市場個股分點統計與日況批次增補完成！基準日：{b_norm}（往前 {n_days} 個交易日），"
        f"共處理 {tot_n} 檔個股，實際增補 {updated_stocks} 檔（新增統計日 {updated_days_total} 日、新增日況日 {updated_focus_days_total} 日），"
        f"自動略過已完整交易日 {skipped_days_total} 日{warn_suffix}。"
    )
## EOF ftch_broker.py
