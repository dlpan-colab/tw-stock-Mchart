"""
app_broker_cache.py - 個股分點與大盤八大官股快取組裝模組
(自 app.py 依邏輯職責拆分，開放歷史關注交易日補抓與顯示近 10/20/60/120/180/240 日個股分點逐日明細，
並支援依指定基準日與交易日數逐日增補分點統計與分點日況，以及計算自資料庫首筆起算之固定基準日長期累積買賣超序列、
固定鎖定最後交易日之指定分點近240日序列（精選買超前25名與賣超前25名主力分點並依買賣超張數由大到小排序），
並將分點逐日明細抓取與呈現範圍放寬至買超前10名／賣超前10名；
支援換股加速模式：預設僅載入最近一個有效交易日之分點日況，點擊按鈕後才按需載入歷史關注日與近240日主力分點日況)
版本: 202612120547
"""
import gc
import sqlite3
import time
import streamlit as st
from storage import (
    StockChipStorage,
    is_tw_stock_or_etf,
    is_tw_index_with_gov_brokers,
    _do_sync_db_push,
)
from data_fetcher import (
    fetch_stock_broker_range_ranking,
    fetch_single_broker_daily_series,
    fetch_tw_index_gov_broker_bundle,
    is_broker_daily_data_ready_for_date,
)

MODULE_NAME = "app_broker_cache"
MODULE_VERSION = "202612120547"

BROKER_DAILY_WINDOWS = (10, 20, 60, 120, 180, 240)


def _load_all_broker_cum_maps(storage: StockChipStorage) -> dict:
    """
    【修訂說明 2026-12-04】【修改目的與防呆防錯原因】：
    1. 修改目的：讀取本地 SQLite `broker_daily_trades` 全歷史資料表，針對每個券商分點自其在資料庫的
       「第一筆有效交易日起算」逐日累加買賣超張數，回傳 `{broker_name: {trade_date: cum_net}}`。
    2. 防呆防錯原因：只讀本地既有 SQLite（耗時 < 3ms，零額外網路請求）；若遇空表或異常則安全回傳空字典。
    """
    try:
        with sqlite3.connect(storage.db_path) as conn:
            rows = conn.execute('''
                SELECT broker_name, trade_date, net_sheets
                FROM broker_daily_trades
                ORDER BY broker_name ASC, trade_date ASC
            ''').fetchall()
    except Exception:
        return {}
    if not rows:
        return {}

    cum_maps = {}
    running_by_broker = {}
    for b_name, tr_date, n_sh in rows:
        bn = str(b_name or "").strip()
        td = str(tr_date or "").strip()[:10]
        if not bn or not td:
            continue
        cur_sum = running_by_broker.get(bn, 0) + int(n_sh or 0)
        running_by_broker[bn] = cur_sum
        cum_maps.setdefault(bn, {})[td] = cur_sum
    return cum_maps


def _load_all_broker_daily_maps(storage: StockChipStorage) -> tuple:
    """
    【修訂說明 2026-12-05】【修改目的與防呆防錯原因】：
    1. 修改目的：一次性讀取本地 SQLite `broker_daily_trades` 全歷史逐日買賣超明細，
       同時建立 `daily_maps`（`{broker_name: {trade_date: net_sheets}}`）與 `cum_maps`（自資料庫首筆有效紀錄日起算之固定基準日累積買賣超），
       供動態組裝近 10/20/60/120/180/240 日前 10 大買超／賣超分點與固定鎖定最後交易日之指定分點近 240 日每日柱狀圖與累積折線（零額外網路請求）。
    2. 防呆防錯原因：僅查詢本地已存在之 SQLite，遇空表或異常安全回傳空字典。
    """
    try:
        with sqlite3.connect(storage.db_path) as conn:
            rows = conn.execute('''
                SELECT broker_name, trade_date, net_sheets
                FROM broker_daily_trades
                ORDER BY broker_name ASC, trade_date ASC
            ''').fetchall()
    except Exception:
        return {}, {}
    if not rows:
        return {}, {}

    daily_maps = {}
    cum_maps = {}
    running_by_broker = {}
    for b_name, tr_date, n_sh in rows:
        bn = str(b_name or "").strip()
        td = str(tr_date or "").strip()[:10]
        if not bn or not td:
            continue
        val = int(n_sh or 0)
        daily_maps.setdefault(bn, {})[td] = val
        cur_sum = running_by_broker.get(bn, 0) + val
        running_by_broker[bn] = cur_sum
        cum_maps.setdefault(bn, {})[td] = cur_sum
    return daily_maps, cum_maps


def _build_cum_nets_for_dates(
    dates_list: list,
    nets_list: list,
    broker_cum_map: dict,
    fallback_prefix_sum: int = 0
) -> list:
    """
    依指定交易日陣列 `dates_list` 查詢全歷史累積水位（基準日固定為資料庫首筆有效紀錄日，不因呈現近 N 日而改變）；
    若該分點在 `broker_daily_trades` 尚無更早歷史，則自動退回自該分點已知首筆起算之連續累加值，確保折線連續不斷裂。
    """
    if not dates_list:
        return []
    if broker_cum_map:
        sorted_hist_dates = sorted(broker_cum_map.keys())
        out = []
        last_val = 0
        h_idx = 0
        n_hist = len(sorted_hist_dates)
        for d_str in dates_list:
            dt = str(d_str or "").strip()[:10]
            while h_idx < n_hist and sorted_hist_dates[h_idx] <= dt:
                last_val = int(broker_cum_map[sorted_hist_dates[h_idx]])
                h_idx += 1
            out.append(last_val)
        return out

    out = []
    acc = int(fallback_prefix_sum or 0)
    for v in (nets_list or []):
        acc += int(v or 0)
        out.append(acc)
    return out


def _build_dynamic_window_top5_series(
    win_dates: list,
    daily_maps: dict,
    cum_maps: dict,
    min_required_days: int = 1,
    top_n: int = 10
) -> tuple:
    """
    【修訂說明 2026-12-05】【修改目的與防呆防錯原因】：
    1. 修改目的：依據本地 SQLite `broker_daily_trades` 已存之逐日明細，於指定交易日視窗 `win_dates`（近 10/20/60/120/180/240 日）
       加總各券商分點區間買賣超，選出買超前 10 名與賣超前 10 名分點，並直接切片該視窗每日買賣超柱狀序列（`nets`）
       與固定以資料庫首筆有效紀錄日為基準日之累積庫存折線（`cum_nets`）。
    2. 防呆防錯原因：若本地資料庫於該視窗內實際有交易紀錄之天數不足 `min_required_days`，回傳空陣列，
       讓前端正確顯示尚無該區間明細之提示，避免以殘缺天數誤導排名。
    """
    if not win_dates or not daily_maps:
        return [], []
    win_set = set(win_dates)
    covered_dates = set()
    broker_totals = []
    for b_name, d_map in daily_maps.items():
        tot = 0
        has_any = False
        for dt, val in d_map.items():
            if dt in win_set:
                tot += int(val)
                has_any = True
                covered_dates.add(dt)
        if has_any and tot != 0:
            broker_totals.append((b_name, tot))

    if len(covered_dates) < max(1, int(min_required_days)):
        return [], []

    limit_n = max(1, int(top_n or 10))
    buy_candidates = sorted([x for x in broker_totals if x[1] > 0], key=lambda item: item[1], reverse=True)[:limit_n]
    sell_candidates = sorted([x for x in broker_totals if x[1] < 0], key=lambda item: item[1])[:limit_n]

    def _pack_list(cands):
        res = []
        for b_nm, tot_v in cands:
            d_map = daily_maps.get(b_nm, {})
            nets_arr = [int(d_map.get(dt, 0)) for dt in win_dates]
            cum_arr = _build_cum_nets_for_dates(win_dates, nets_arr, cum_maps.get(b_nm, {}))
            res.append({
                "name": b_nm,
                "total_net": int(tot_v),
                "dates": list(win_dates),
                "nets": nets_arr,
                "cum_nets": cum_arr,
            })
        return res

    return _pack_list(buy_candidates), _pack_list(sell_candidates)


def _build_custom_broker_240d_list(
    win_dates_240: list,
    daily_maps: dict,
    cum_maps: dict,
    top_side_limit: int = 25
) -> list:
    """
    【修訂說明 2026-12-12 v202612120547】【修改目的與防呆防錯原因】：
    1. 修改目的：固定鎖定最後一個交易日往回 240 個交易日，僅篩選「近 240 日累積買超前 25 名」與
       「近 240 日累積賣超前 25 名」（合計最多 50 大主力分點）組裝每日柱狀圖與長期累積折線，
       並嚴格依帶正負號的買賣超張數「由大到小」排序（買超第 1 名在最上方、賣超第 1 名在最下方）。
    2. 防呆防錯原因：避免將上百個小分點全數序列化進前端 JSON 造成體積膨脹與運算延遲，並修正原先依絕對值排序導致正負交錯的問題。
    """
    if not win_dates_240 or not daily_maps:
        return []
    win_set = set(win_dates_240)
    ranked_brokers = []
    for b_name, d_map in daily_maps.items():
        tot_240 = 0
        has_any_in_240 = False
        for dt, val in d_map.items():
            if dt in win_set:
                tot_240 += int(val)
                has_any_in_240 = True
        if has_any_in_240 and tot_240 != 0:
            ranked_brokers.append((b_name, tot_240))

    lim = max(1, int(top_side_limit or 25))
    buy_top = sorted(
        [x for x in ranked_brokers if x[1] > 0],
        key=lambda item: (item[1], item[0]),
        reverse=True
    )[:lim]
    sell_desc_all = sorted(
        [x for x in ranked_brokers if x[1] < 0],
        key=lambda item: (item[1], item[0]),
        reverse=True
    )
    sell_top = sell_desc_all[-lim:] if len(sell_desc_all) > lim else sell_desc_all
    selected_brokers = buy_top + sell_top

    out_list = []
    for b_nm, tot_v in selected_brokers:
        d_map = daily_maps.get(b_nm, {})
        nets_arr = [int(d_map.get(dt, 0)) for dt in win_dates_240]
        cum_arr = _build_cum_nets_for_dates(win_dates_240, nets_arr, cum_maps.get(b_nm, {}))
        out_list.append({
            "name": b_nm,
            "total_net": int(tot_v),
            "dates": list(win_dates_240),
            "nets": nets_arr,
            "cum_nets": cum_arr,
        })
    return out_list


def _attach_gov_8bank_cum_series(
    storage: StockChipStorage,
    gov_bundle: dict,
    end_date_str: str,
    df_all_gov_preloaded=None
) -> dict:
    """
    【修訂說明 2026-12-11 v202612110002】【修改目的與防呆防錯原因】：
    1. 修改目的：支援接收外部已預載之 `df_all_gov_preloaded`（若未傳入才查詢資料庫），為大盤加權（^TWII）
       與櫃買（^TWOII）八大官股個股之 8 家行庫序列補上累積買賣超水位（`cum_nets`，單位：萬元）。
    2. 防呆防錯原因：避免在多日迴圈中重複全表掃描 SQLite 與大量配置 DataFrame 造成 Streamlit Cloud OOM。
    """
    if not isinstance(gov_bundle, dict):
        return gov_bundle
    bank_col_map = {
        "合庫": "b_heku", "合作金庫": "b_heku",
        "土銀": "b_land", "土地銀行": "b_land",
        "台銀": "b_bot", "臺銀": "b_bot", "台灣銀行": "b_bot", "臺灣銀行": "b_bot",
        "台企": "b_tbb", "臺企": "b_tbb", "台灣企銀": "b_tbb", "臺灣企銀": "b_tbb",
        "彰銀": "b_ccb", "彰化銀行": "b_ccb",
        "第一金": "b_first",
        "兆豐銀": "b_mega",
        "華南永昌": "b_hncb",
    }
    needed_stocks = set()
    for w in BROKER_DAILY_WINDOWS:
        w_obj = gov_bundle.get(f"w{w}")
        if isinstance(w_obj, dict) and isinstance(w_obj.get("stock_8bank_series"), dict):
            needed_stocks.update(w_obj["stock_8bank_series"].keys())
    if not needed_stocks:
        return gov_bundle

    end_cut = str(end_date_str)[:10]
    if df_all_gov_preloaded is not None and not df_all_gov_preloaded.empty:
        df_all_gov = df_all_gov_preloaded[df_all_gov_preloaded["trade_date"].astype(str).str[:10] <= end_cut]
    else:
        df_all_gov = storage.load_gov_index_stock_daily_range("2000-01-01", end_cut)
    if df_all_gov is None or df_all_gov.empty:
        return gov_bundle

    df_sub = df_all_gov[df_all_gov["stock_name"].isin(needed_stocks)].copy()
    if df_sub.empty:
        return gov_bundle

    df_sub = df_sub.sort_values(["stock_name", "trade_date"])
    stk_bank_cum = {}
    for stk_nm, grp in df_sub.groupby("stock_name", sort=False):
        col_cum = {}
        for col in ("b_heku", "b_land", "b_bot", "b_tbb", "b_ccb", "b_first", "b_mega", "b_hncb"):
            if col not in grp.columns:
                continue
            vals = grp[col].fillna(0.0).tolist()
            dts = [str(x)[:10] for x in grp["trade_date"].tolist()]
            acc = 0.0
            d_map = {}
            for dt, v in zip(dts, vals):
                acc += float(v)
                d_map[dt] = round(acc, 1)
            col_cum[col] = d_map
        stk_bank_cum[str(stk_nm)] = col_cum

    for w in BROKER_DAILY_WINDOWS:
        w_obj = gov_bundle.get(f"w{w}")
        if not isinstance(w_obj, dict) or not isinstance(w_obj.get("stock_8bank_series"), dict):
            continue
        s_map = w_obj["stock_8bank_series"]
        for stk_nm, bank_items in s_map.items():
            col_cum = stk_bank_cum.get(str(stk_nm), {})
            if not isinstance(bank_items, list):
                continue
            for item in bank_items:
                if not isinstance(item, dict):
                    continue
                b_label = str(item.get("bank", "")).strip()
                matched_col = None
                for prefix, c_name in bank_col_map.items():
                    if prefix in b_label:
                        matched_col = c_name
                        break
                d_arr = item.get("dates") or []
                n_arr = item.get("nets") or []
                d_map = col_cum.get(matched_col, {}) if matched_col else {}
                item["cum_nets"] = _build_cum_nets_for_dates(d_arr, n_arr, d_map)
    return gov_bundle


def _has_valid_gov_8bank_series(bundle_obj: dict) -> bool:
    """
    【修訂說明 2026-12-10 v202612102352】【修改目的與防呆防錯原因】：
    1. 修改目的：檢核大盤／櫃買既有 `broker_range_rank` 快取包裹是否已具備完整 `w10`／`w20` 之 `stock_8bank_series`
       （8 家官股行庫逐日序列），避免沿用批次增補前所存「僅有排名、無 8 行庫日況序列」之殘缺舊快取。
    2. 防呆防錯原因：只要 `w10` 或 `w20` 任一視窗具備非空 `stock_8bank_series` 且至少 1 檔個股之首家行庫具備非空 `dates`，
       即判定為完整有效快取；否則觸發由 `gov_index_stock_daily` 重建並覆寫快取。
    """
    if not isinstance(bundle_obj, dict) or not bundle_obj.get("w1"):
        return False
    for w_num in (10, 20):
        w_obj = bundle_obj.get(f"w{w_num}")
        if not isinstance(w_obj, dict):
            continue
        s_map = w_obj.get("stock_8bank_series")
        if isinstance(s_map, dict) and len(s_map) > 0:
            for bank_items in s_map.values():
                if isinstance(bank_items, list) and len(bank_items) > 0:
                    first_b = bank_items[0]
                    if isinstance(first_b, dict) and len(first_b.get("dates") or []) > 0:
                        return True
    return False


def _strip_gov_8bank_series_only(bundle_obj: dict) -> dict:
    """移除大盤／櫃買快取包裹中的 stock_8bank_series，僅保留排行榜統計供輕量換股模式使用"""
    if not isinstance(bundle_obj, dict):
        return {}
    out = {}
    for k, v in bundle_obj.items():
        if isinstance(v, dict):
            sub = dict(v)
            sub.pop("stock_8bank_series", None)
            out[k] = sub
        else:
            out[k] = v
    return out


@st.cache_data(ttl=600, show_spinner=False)
def get_cached_broker_payload(
    stock_id: str,
    trade_dates_tuple: tuple,
    target_end_idx: int,
    force_refresh: bool = False,
    include_60d: bool = False,
    broker_force_days: int = 0,
    broker_base_date: str = "",
    include_all_daily: bool = False,
) -> dict:
    """
    【修訂說明 2026-12-12 v202612120547】【修改目的與防呆防錯原因】：
    1. 修改目的：將 `eff_all_daily` 修正為 `bool(include_all_daily or eff_force)`，解除與 `include_60d` 的連動綁定，
       並於按需載入模式（`eff_all_daily=True`）組裝近 240 日買超前 25 名＋賣超前 25 名主力分點清單（依買賣超張數由大到小排序）。
    2. 防呆防錯原因：資料庫已有 `w60` 時直接秒開；僅資料庫尚無 `w60` 時才補抓 1 次 60 日區間排行並寫入資料庫。
    """
    code = str(stock_id).strip().upper()
    is_gov_idx = is_tw_index_with_gov_brokers(code)
    is_stk = is_tw_stock_or_etf(code)
    if not code or (not is_stk and not is_gov_idx) or not trade_dates_tuple:
        return {
            "by_date": {},
            "custom_broker_240d_list": [],
            "all_daily_loaded": bool(include_all_daily),
            "latest_daily_date": "",
        }

    n_dates = len(trade_dates_tuple)
    safe_idx = min(max(0, int(target_end_idx)), n_dates - 1)
    end_date_str = trade_dates_tuple[safe_idx]
    storage = StockChipStorage(code)
    eff_force = bool(force_refresh and int(broker_force_days or 0) > 0)
    eff_all_daily = bool(include_all_daily or eff_force)

    # 解析「資料維護基準日」對應之交易日索引 anchor_idx
    anchor_idx = safe_idx
    if broker_base_date:
        b_norm = str(broker_base_date).strip()[:10]
        valid_positions = [i for i, d in enumerate(trade_dates_tuple) if str(d)[:10] <= b_norm]
        if valid_positions:
            anchor_idx = valid_positions[-1]

    # -----------------------------------------------------------------
    # 分支 A：大盤加權（^TWII）與櫃買（^TWOII）八大官股個股統計與8行庫日況
    # -----------------------------------------------------------------
    if is_gov_idx:
        lookback_start_idx = max(0, safe_idx - 150)
        lookback_start_str = str(trade_dates_tuple[lookback_start_idx])[:10]
        df_gov_avail = storage.load_gov_index_stock_daily_range(lookback_start_str, end_date_str)
        avail_gov_dates = set()
        if df_gov_avail is not None and not df_gov_avail.empty and "trade_date" in df_gov_avail.columns:
            avail_gov_dates = {str(d)[:10] for d in df_gov_avail["trade_date"].tolist() if d}
        sorted_avail_dates = sorted(avail_gov_dates)
        latest_gov_date = sorted_avail_dates[-1] if sorted_avail_dates else ""

        by_date_map = {}
        all_stored_ranks = storage.load_all_broker_range_ranks()
        for hist_date_str, hist_bundle in all_stored_ranks.items():
            if not eff_force and hist_date_str in avail_gov_dates:
                if eff_all_daily:
                    if _has_valid_gov_8bank_series(hist_bundle):
                        by_date_map[hist_date_str] = dict(hist_bundle)
                else:
                    if hist_date_str == latest_gov_date and _has_valid_gov_8bank_series(hist_bundle):
                        by_date_map[hist_date_str] = dict(hist_bundle)
                    elif isinstance(hist_bundle, dict) and hist_bundle.get("w1"):
                        by_date_map[hist_date_str] = _strip_gov_8bank_series_only(hist_bundle)

        date_to_idx = {str(d)[:10]: i for i, d in enumerate(trade_dates_tuple)}
        if eff_all_daily:
            recent_slice = sorted_avail_dates[-10:] if len(sorted_avail_dates) > 10 else sorted_avail_dates
            priority_dates = []
            if end_date_str in avail_gov_dates:
                priority_dates.append(end_date_str)
            for d_rec in recent_slice:
                if d_rec not in priority_dates:
                    priority_dates.append(d_rec)
        else:
            # 換股預設僅確保「最近一個有效交易日」具備完整 8 行庫日況
            priority_dates = [latest_gov_date] if latest_gov_date else []

        df_all_gov_pre = None
        for d_avail in priority_dates:
            if not eff_force and d_avail in by_date_map and _has_valid_gov_8bank_series(by_date_map[d_avail]):
                continue
            d_idx = date_to_idx.get(d_avail)
            if d_idx is not None:
                hist_gov_bundle, _ = fetch_tw_index_gov_broker_bundle(
                    pure_code=code,
                    trade_dates_tuple=trade_dates_tuple,
                    target_end_idx=d_idx,
                    include_60d=True
                )
                if hist_gov_bundle:
                    if df_all_gov_pre is None:
                        df_all_gov_pre = storage.load_gov_index_stock_daily_range("2000-01-01", end_date_str)
                    hist_gov_bundle = _attach_gov_8bank_cum_series(
                        storage, hist_gov_bundle, d_avail, df_all_gov_preloaded=df_all_gov_pre
                    )
                    by_date_map[d_avail] = hist_gov_bundle
                    storage.save_broker_range_rank(d_avail, hist_gov_bundle, sync_cloud=False)
                gc.collect()
        if df_all_gov_pre is not None:
            del df_all_gov_pre
        gc.collect()
        return {
            "by_date": by_date_map,
            "custom_broker_240d_list": [],
            "all_daily_loaded": eff_all_daily,
            "latest_daily_date": latest_gov_date,
        }

    # -----------------------------------------------------------------
    # 分支 B：台股個股 / ETF 富邦券商分點統計與日況
    # -----------------------------------------------------------------
    def _has_valid_win(bundle_obj: dict, w_num: int) -> bool:
        if not isinstance(bundle_obj, dict):
            return False
        w_item = bundle_obj.get(f"w{w_num}")
        if not isinstance(w_item, dict):
            return False
        return bool(w_item.get("buy") or w_item.get("sell"))

    # 決定「最近一個有效分點交易日」
    latest_valid_idx = len(trade_dates_tuple) - 1
    while latest_valid_idx > 0 and not is_broker_daily_data_ready_for_date(trade_dates_tuple[latest_valid_idx]):
        latest_valid_idx -= 1
    latest_valid_date_str = str(trade_dates_tuple[latest_valid_idx])[:10]

    date_to_idx_map = {str(d)[:10]: i for i, d in enumerate(trade_dates_tuple)}
    all_stored_ranks = storage.load_all_broker_range_ranks()
    # 找出資料庫中已存的最新有效分點統計日期作為預設日況錨點
    stored_valid_dates = sorted([d for d in all_stored_ranks.keys() if d <= latest_valid_date_str])
    default_daily_anchor_date = stored_valid_dates[-1] if stored_valid_dates else latest_valid_date_str

    # 換股預設僅查詢「最近一個有效交易日」之關注日序列；按需載入模式才全表讀取
    if eff_all_daily:
        all_focus_series = storage.load_all_broker_focus_daily_series()
        all_broker_daily_maps, all_broker_cum_maps = _load_all_broker_daily_maps(storage)
    else:
        all_focus_series = storage.load_broker_focus_daily_series_for_dates(
            [default_daily_anchor_date, latest_valid_date_str]
        )
        all_broker_daily_maps, all_broker_cum_maps = {}, {}

    def _build_fixed_latest_custom_240d(d_maps: dict, c_maps: dict) -> list:
        """固定以最後一個交易日往回 240 個交易日建立買超前25名＋賣超前25名主力分點查詢清單"""
        if not eff_all_daily or not trade_dates_tuple or not d_maps:
            return []
        last_pos = len(trade_dates_tuple) - 1
        w240_start = max(0, last_pos - 240 + 1)
        win_dts_240 = [str(trade_dates_tuple[k])[:10] for k in range(w240_start, last_pos + 1)]
        return _build_custom_broker_240d_list(
            win_dates_240=win_dts_240,
            daily_maps=d_maps,
            cum_maps=c_maps,
            top_side_limit=25,
        )

    def attach_focus_series_to_bundle(bundle: dict, target_date_str: str, allow_daily: bool = True) -> dict:
        if not allow_daily:
            for w in BROKER_DAILY_WINDOWS:
                w_key = f"w{w}"
                w_obj = bundle.get(w_key)
                if isinstance(w_obj, dict):
                    w_obj.pop("top5_buy_series", None)
                    w_obj.pop("top5_sell_series", None)
            return bundle

        focus_day_obj = all_focus_series.get(target_date_str, {})
        t_pos = date_to_idx_map.get(str(target_date_str)[:10])
        for w in BROKER_DAILY_WINDOWS:
            w_key = f"w{w}"
            w_obj = bundle.get(w_key)
            if not isinstance(w_obj, dict):
                w_obj = {}
                bundle[w_key] = w_obj
            w_focus = focus_day_obj.get(w_key, {})
            buy_list = [dict(x) for x in (w_focus.get("top5_buy_series") or []) if isinstance(x, dict)][:10]
            sell_list = [dict(x) for x in (w_focus.get("top5_sell_series") or []) if isinstance(x, dict)][:10]

            # 若預存小包裹為空或僅有舊版前 5 名（<=5），嘗試直接由本地 SQLite broker_daily_trades 組裝完整前 10 名
            if eff_all_daily and t_pos is not None and all_broker_daily_maps and (len(buy_list) <= 5 or len(sell_list) <= 5):
                w_start_pos = max(0, t_pos - w + 1)
                win_dts = [str(trade_dates_tuple[k])[:10] for k in range(w_start_pos, t_pos + 1)]
                min_req = 1 if w <= 20 else max(1, int(len(win_dts) * 0.6))
                dyn_buy, dyn_sell = _build_dynamic_window_top5_series(
                    win_dates=win_dts,
                    daily_maps=all_broker_daily_maps,
                    cum_maps=all_broker_cum_maps,
                    min_required_days=min_req,
                    top_n=10,
                )
                if len(dyn_buy) > len(buy_list) or len(dyn_sell) > len(sell_list):
                    w_obj["top5_buy_series"] = dyn_buy if dyn_buy else buy_list
                    w_obj["top5_sell_series"] = dyn_sell if dyn_sell else sell_list
                    continue

            for s_item in buy_list:
                b_nm = str(s_item.get("name", "")).strip()
                s_item["cum_nets"] = _build_cum_nets_for_dates(
                    s_item.get("dates") or [],
                    s_item.get("nets") or [],
                    all_broker_cum_maps.get(b_nm, {})
                )
            for s_item in sell_list:
                b_nm = str(s_item.get("name", "")).strip()
                s_item["cum_nets"] = _build_cum_nets_for_dates(
                    s_item.get("dates") or [],
                    s_item.get("nets") or [],
                    all_broker_cum_maps.get(b_nm, {})
                )
            w_obj["top5_buy_series"] = buy_list
            w_obj["top5_sell_series"] = sell_list
        return bundle

    def df_to_rank_records(df_rank):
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

    def _calc_win_starts(idx_pos: int) -> dict:
        anchor_d = trade_dates_tuple[idx_pos]
        return {
            1: anchor_d,
            10: trade_dates_tuple[max(0, idx_pos - 10 + 1)],
            20: trade_dates_tuple[max(0, idx_pos - 20 + 1)],
            60: trade_dates_tuple[max(0, idx_pos - 60 + 1)],
        }

    by_date_map = {}
    for hist_date_str, hist_bundle in all_stored_ranks.items():
        allow_this_daily = eff_all_daily or (hist_date_str in (default_daily_anchor_date, latest_valid_date_str))
        by_date_map[hist_date_str] = attach_focus_series_to_bundle(
            dict(hist_bundle), hist_date_str, allow_daily=allow_this_daily
        )

    # 若為「強制重抓模式」但使用者未勾選分點（broker_force_days <= 0），直接沿用既有分點資料
    if force_refresh and not eff_force:
        return {
            "by_date": by_date_map,
            "custom_broker_240d_list": _build_fixed_latest_custom_240d(all_broker_daily_maps, all_broker_cum_maps),
            "all_daily_loaded": eff_all_daily,
            "latest_daily_date": default_daily_anchor_date,
        }

    # 若為「強制重抓模式」且有勾選分點：自 anchor_idx 往前 broker_force_days 個交易日，
    # 逐日重抓「分點統計（1/10/20日）」＋「前10名買賣超分點逐日明細（分點日況）」
    if eff_force:
        n_force_days = max(1, int(broker_force_days))
        start_hist_idx = max(0, anchor_idx - n_force_days + 1)
        earliest_global_start = trade_dates_tuple[max(0, start_hist_idx - 120 + 1)]
        anchor_end_str = trade_dates_tuple[anchor_idx]
        shared_broker_df_cache = {}
        for h_idx in range(start_hist_idx, anchor_idx + 1):
            h_dt_str = trade_dates_tuple[h_idx]
            h_starts = _calc_win_starts(h_idx)
            h_rank_dfs = {}
            for w in (1, 10, 20):
                s_str = h_starts[w]
                df_b, df_s = fetch_stock_broker_range_ranking(code, s_str, h_dt_str)
                if (df_b is None or df_b.empty) and (df_s is None or df_s.empty):
                    time.sleep(0.25)
                    df_b, df_s = fetch_stock_broker_range_ranking(code, s_str, h_dt_str)
                h_rank_dfs[w] = (df_b, df_s)
                time.sleep(0.06)

            for w in (10, 20):
                s_str = h_starts[w]
                df_b, df_s = h_rank_dfs.get(w, (None, None))
                for side_key, df_side in (("buy", df_b), ("sell", df_s)):
                    if df_side is None or df_side.empty:
                        continue
                    for rank_idx, (_, row) in enumerate(df_side.head(10).iterrows(), start=1):
                        b_name = str(row.get("分點名稱", "")).strip()
                        d_url = str(row.get("明細網址", "")).strip()
                        tot_net = int(row.get("買賣超(張)", 0) or 0)
                        if not b_name or not d_url:
                            continue
                        if b_name not in shared_broker_df_cache:
                            df_fresh = fetch_single_broker_daily_series(
                                d_url, earliest_global_start, anchor_end_str
                            )
                            shared_broker_df_cache[b_name] = df_fresh
                            if df_fresh is not None and not df_fresh.empty:
                                storage.save_broker_daily_trades(b_name, df_fresh, sync_cloud=False)
                            time.sleep(0.06)
                        df_cached_b = shared_broker_df_cache.get(b_name)
                        if df_cached_b is not None and not df_cached_b.empty:
                            df_win = df_cached_b[
                                (df_cached_b["日期"] >= s_str) & (df_cached_b["日期"] <= h_dt_str)
                            ].copy()
                            if not df_win.empty:
                                storage.save_broker_focus_daily_series(
                                    focus_date=h_dt_str,
                                    window_days=w,
                                    side=side_key,
                                    rank_no=rank_idx,
                                    broker_name=b_name,
                                    total_net=tot_net,
                                    df_trades=df_win,
                                    sync_cloud=False
                                )

            h_bundle = {}
            for w in (1, 10, 20):
                s_str = h_starts[w]
                df_b, df_s = h_rank_dfs.get(w, (None, None))
                rng_lbl = s_str if w == 1 else f"{s_str} ~ {h_dt_str}"
                h_bundle[f"w{w}"] = {
                    "buy": df_to_rank_records(df_b),
                    "sell": df_to_rank_records(df_s),
                    "range_label": rng_lbl,
                }
            if h_bundle.get("w1", {}).get("buy") or h_bundle.get("w1", {}).get("sell"):
                storage.save_broker_range_rank(h_dt_str, h_bundle, sync_cloud=False)

        _do_sync_db_push(code)
        all_focus_series = storage.load_all_broker_focus_daily_series()
        all_broker_daily_maps, all_broker_cum_maps = _load_all_broker_daily_maps(storage)
        all_stored_ranks = storage.load_all_broker_range_ranks()
        by_date_map = {}
        for hist_date_str, hist_bundle in all_stored_ranks.items():
            by_date_map[hist_date_str] = attach_focus_series_to_bundle(
                dict(hist_bundle), hist_date_str, allow_daily=True
            )
        return {
            "by_date": by_date_map,
            "custom_broker_240d_list": _build_fixed_latest_custom_240d(all_broker_daily_maps, all_broker_cum_maps),
            "all_daily_loaded": True,
            "latest_daily_date": default_daily_anchor_date,
        }

    # 非強制重抓模式：
    # - 換股預設（eff_all_daily=False）僅檢核並確保「最近一個有效交易日」具備完整統計與日況
    # - 全歷史日況模式（eff_all_daily=True）則檢核當前選取日 `end_date_str`
    target_check_idx = safe_idx if eff_all_daily else latest_valid_idx
    target_check_str = trade_dates_tuple[target_check_idx]
    existing_bundle = by_date_map.get(target_check_str, {})
    has_w1 = _has_valid_win(existing_bundle, 1)
    has_w10 = _has_valid_win(existing_bundle, 10)
    has_w20 = _has_valid_win(existing_bundle, 20)
    has_w60 = _has_valid_win(existing_bundle, 60)

    w10_obj = existing_bundle.get("w10", {}) if isinstance(existing_bundle, dict) else {}
    w20_obj = existing_bundle.get("w20", {}) if isinstance(existing_bundle, dict) else {}
    has_10d_series = bool(w10_obj.get("top5_buy_series") or w10_obj.get("top5_sell_series"))
    has_20d_series = bool(w20_obj.get("top5_buy_series") or w20_obj.get("top5_sell_series"))

    need_basic = not (has_w1 and has_w10 and has_w20 and has_10d_series and has_20d_series)
    need_60d = bool(include_60d and not has_w60)

    if not need_basic and not need_60d:
        return {
            "by_date": by_date_map,
            "custom_broker_240d_list": _build_fixed_latest_custom_240d(all_broker_daily_maps, all_broker_cum_maps),
            "all_daily_loaded": eff_all_daily,
            "latest_daily_date": default_daily_anchor_date,
        }

    # 若選取日尚未過當日更新時機點，退回前一個有效交易日對齊
    effective_idx = target_check_idx
    while effective_idx > 0 and not is_broker_daily_data_ready_for_date(trade_dates_tuple[effective_idx]):
        effective_idx -= 1

    eff_date_str = trade_dates_tuple[effective_idx]
    eff_bundle = by_date_map.get(eff_date_str, {})
    eff_has_w1 = _has_valid_win(eff_bundle, 1)
    eff_has_w10 = _has_valid_win(eff_bundle, 10)
    eff_has_w20 = _has_valid_win(eff_bundle, 20)
    eff_has_w60 = _has_valid_win(eff_bundle, 60)
    eff_w10 = eff_bundle.get("w10", {}) if isinstance(eff_bundle, dict) else {}
    eff_w20 = eff_bundle.get("w20", {}) if isinstance(eff_bundle, dict) else {}
    eff_has_series = bool(
        (eff_w10.get("top5_buy_series") or eff_w10.get("top5_sell_series"))
        and (eff_w20.get("top5_buy_series") or eff_w20.get("top5_sell_series"))
    )

    if eff_has_w1 and eff_has_w10 and eff_has_w20 and eff_has_series and (not include_60d or eff_has_w60):
        return {
            "by_date": by_date_map,
            "custom_broker_240d_list": _build_fixed_latest_custom_240d(all_broker_daily_maps, all_broker_cum_maps),
            "all_daily_loaded": eff_all_daily,
            "latest_daily_date": eff_date_str,
        }

    win_starts = _calc_win_starts(effective_idx)
    earliest_global_start = trade_dates_tuple[max(0, effective_idx - 120 + 1)]
    windows_to_fetch = []
    if not eff_has_w1:
        windows_to_fetch.append(1)
    if not eff_has_w10 or not eff_has_series:
        windows_to_fetch.append(10)
    if not eff_has_w20 or not eff_has_series:
        windows_to_fetch.append(20)
    if include_60d and not eff_has_w60:
        windows_to_fetch.append(60)

    rank_dfs = {}
    for w in windows_to_fetch:
        s_str = win_starts[w]
        df_b, df_s = fetch_stock_broker_range_ranking(code, s_str, eff_date_str)
        if (df_b is None or df_b.empty) and (df_s is None or df_s.empty):
            time.sleep(0.25)
            df_b, df_s = fetch_stock_broker_range_ranking(code, s_str, eff_date_str)
        rank_dfs[w] = (df_b, df_s)
        time.sleep(0.06)

    # 若選取日期（如盤中未更新之當日）仍抓無當日 w1 分點統計，自動往前回退最近一個已更新之有效交易日（最多回退 5 日）
    if 1 in rank_dfs:
        df_b1, df_s1 = rank_dfs[1]
        if (df_b1 is None or df_b1.empty) and (df_s1 is None or df_s1.empty) and effective_idx > 0:
            for back_step in range(1, min(6, effective_idx + 1)):
                fb_idx = effective_idx - back_step
                fb_date_str = trade_dates_tuple[fb_idx]
                fb_bundle = by_date_map.get(fb_date_str, {})
                if _has_valid_win(fb_bundle, 1) and _has_valid_win(fb_bundle, 10) and _has_valid_win(fb_bundle, 20):
                    return {
                        "by_date": by_date_map,
                        "custom_broker_240d_list": _build_fixed_latest_custom_240d(all_broker_daily_maps, all_broker_cum_maps),
                        "all_daily_loaded": eff_all_daily,
                        "latest_daily_date": fb_date_str,
                    }
                fb_b1, fb_s1 = fetch_stock_broker_range_ranking(code, fb_date_str, fb_date_str)
                if (fb_b1 is not None and not fb_b1.empty) or (fb_s1 is not None and not fb_s1.empty):
                    effective_idx = fb_idx
                    eff_date_str = fb_date_str
                    eff_bundle = by_date_map.get(eff_date_str, {})
                    win_starts = _calc_win_starts(effective_idx)
                    earliest_global_start = trade_dates_tuple[max(0, effective_idx - 120 + 1)]
                    rank_dfs = {1: (fb_b1, fb_s1)}
                    for w_rem in ([10, 20] + ([60] if include_60d else [])):
                        s_rem = win_starts[w_rem]
                        rb, rs = fetch_stock_broker_range_ranking(code, s_rem, eff_date_str)
                        rank_dfs[w_rem] = (rb, rs)
                        time.sleep(0.06)
                    windows_to_fetch = list(rank_dfs.keys())
                    break
                time.sleep(0.08)

    shared_broker_df_cache = {}
    for w in (10, 20):
        if w not in rank_dfs:
            continue
        s_str = win_starts[w]
        df_b, df_s = rank_dfs.get(w, (None, None))
        for side_key, df_side in (("buy", df_b), ("sell", df_s)):
            if df_side is None or df_side.empty:
                continue
            for rank_idx, (_, row) in enumerate(df_side.head(10).iterrows(), start=1):
                b_name = str(row.get("分點名稱", "")).strip()
                d_url = str(row.get("明細網址", "")).strip()
                tot_net = int(row.get("買賣超(張)", 0) or 0)
                if not b_name or not d_url:
                    continue
                if b_name not in shared_broker_df_cache:
                    df_fresh = fetch_single_broker_daily_series(
                        d_url, earliest_global_start, eff_date_str
                    )
                    shared_broker_df_cache[b_name] = df_fresh
                    if df_fresh is not None and not df_fresh.empty:
                        storage.save_broker_daily_trades(b_name, df_fresh, sync_cloud=False)
                    time.sleep(0.06)
                df_cached_b = shared_broker_df_cache.get(b_name)
                if df_cached_b is not None and not df_cached_b.empty:
                    df_win = df_cached_b[
                        (df_cached_b["日期"] >= s_str) & (df_cached_b["日期"] <= eff_date_str)
                    ].copy()
                    if not df_win.empty:
                        storage.save_broker_focus_daily_series(
                            focus_date=eff_date_str,
                            window_days=w,
                            side=side_key,
                            rank_no=rank_idx,
                            broker_name=b_name,
                            total_net=tot_net,
                            df_trades=df_win,
                            sync_cloud=False
                        )

    merged_bundle = dict(eff_bundle) if isinstance(eff_bundle, dict) else {}
    for w in windows_to_fetch:
        s_str = win_starts[w]
        df_b, df_s = rank_dfs.get(w, (None, None))
        rng_lbl = s_str if w == 1 else f"{s_str} ~ {eff_date_str}"
        merged_bundle[f"w{w}"] = {
            "buy": df_to_rank_records(df_b),
            "sell": df_to_rank_records(df_s),
            "range_label": rng_lbl,
        }

    if merged_bundle.get("w1", {}).get("buy") or merged_bundle.get("w1", {}).get("sell"):
        storage.save_broker_range_rank(eff_date_str, merged_bundle, sync_cloud=False)
    _do_sync_db_push(code)

    if eff_all_daily:
        all_focus_series = storage.load_all_broker_focus_daily_series()
        all_broker_daily_maps, all_broker_cum_maps = _load_all_broker_daily_maps(storage)
    else:
        all_focus_series = storage.load_broker_focus_daily_series_for_dates([eff_date_str])
    merged_bundle = attach_focus_series_to_bundle(merged_bundle, eff_date_str, allow_daily=True)
    by_date_map[eff_date_str] = merged_bundle

    return {
        "by_date": by_date_map,
        "custom_broker_240d_list": _build_fixed_latest_custom_240d(all_broker_daily_maps, all_broker_cum_maps),
        "all_daily_loaded": eff_all_daily,
        "latest_daily_date": eff_date_str,
    }

# EOF app_broker_cache.py
