"""
app_stock_view.py - 主頁籤 2「📈 個股」介面渲染模組
(自 app.py 依邏輯職責拆分，維持上下雙複合選單、共用主圖與子頁籤互動機制，並整合四鍵同列、獨立代號輸入框與
官方雙向元件輕量 trend_lines.json 跨裝置雲端同步及舊資料庫自動救援對齊，修正上下雙下拉選單移除 index 與 key
並存衝突以確保點選立即切換標的並置頂，於代號輸入框旁新增「🔍 查詢」按鈕供手機點擊立即跳轉，並為「清除查詢個股紀錄」
新增二次確認防誤觸機制；支援換股加速架構：預設完整載入分點統計 1/10/20/60 日與最近一個交易日之分點日況，點擊按鈕後才按需載入歷史關注日與近240日全分點日況；
新增第 6 個獨立子頁籤「🔮 型態預測」)
版本: 202612190848
"""

import re
import streamlit as st
import streamlit.components.v1 as components

import cloud_sync
from storage import (
    load_stock_history,
    save_stock_history,
    remove_stocks_from_history,
    update_stock_name_only,
    get_stock_chinese_name,
    is_tw_stock_or_etf,
    is_tw_index_with_gov_brokers,
)
from strg_cloud_names import (
    get_stock_trend_lines,
    save_stock_trend_lines,
)
from frontend import (
    get_legend_html,
    render_top_chart_component,
    get_top_chart_html,
    get_tech_tab_html,
    get_env_vix_tab_html,
    get_chip_tab_html,
    get_broker_stats_tab_html,
    get_broker_daily_tab_html,
)
from app_broker_cache import get_cached_broker_payload
from ftch_broker import ensure_focus_date_broker_daily_series
from ftch_vix import (
    VIX_ITEMS_META,
    WEATHER_SOURCE_URL,
    build_aligned_vix_payload,
    build_aligned_weather_payload,
)
# 【修訂說明 2026-12-19 v202612190848】【修改目的與防呆防錯原因】：
# 匯入獨立新模組 pattern_predictor，提供「🔮 型態預測」頁籤渲染入口，不更動既有資料源與指標計算。
from pattern_predictor import render_pattern_prediction_tab

MODULE_NAME = "app_stock_view"
MODULE_VERSION = "202612190848"


def _apply_direct_code_query() -> bool:
    """
    【修訂說明 2026-12-07】【修改目的與防呆防錯原因】：
    1. 修改目的：供 `st.text_input` 的 `on_change` 與右側「🔍 查詢」按鈕共用，將輸入之股票或指數代號自動轉大寫
       並透過 `app.resolve_ticker_code` 正規化後切換 `st.session_state.stock_id`、設 `promote_to_top = True` 置頂，
       並標記 `clear_direct_code_input = True` 於下一輪渲染前安全清空輸入框。
    2. 防呆防錯原因：嚴禁於回呼內直接改寫已綁定之 `st.session_state.direct_stock_code_input`，
       避免觸發 `StreamlitWidgetAlreadyInstantiatedError` 導致切換標的失敗；若輸入框為空則回傳 False 不動作。
    """
    raw_txt = str(st.session_state.get("direct_stock_code_input", "") or "").strip()
    if not raw_txt:
        return False
    token = raw_txt.split()[0]
    from app import resolve_ticker_code
    new_code = resolve_ticker_code(token)
    if new_code:
        st.session_state.stock_id = new_code
        st.session_state.promote_to_top = True
        st.session_state.confirm_clear_all = False
        st.session_state.confirm_clear_top_stock = False
        st.session_state.clear_direct_code_input = True
        return True
    return False


def _on_direct_code_input_change():
    _apply_direct_code_query()


def render_stock_tab(
    system_version: str,
    format_options_fn,
    on_top_selector_change_fn,
    on_bottom_selector_change_fn,
    on_index_change_fn,
    get_figures_fn,
):
    """
    【修訂說明 2026-12-12 v202612120519】【修改目的與防呆防錯原因】：
    1. 修改目的：將 `include_60d=True` 設為預設開啟，確保「📊 分點統計」頁籤之 1 日／近 10 日／近 20 日／近 60 日
       四個統計區間在換股時即完整有資料、不出現「無資料」，同時維持「📈 分點日況」預設僅載入最近一個有效交易日之加速架構。
    2. 防呆防錯原因：複用既有 `st.session_state.broker_60d_requests` 集合管理按需載入狀態，無需更動 `app.py` 初始化結構。
    """
    auth_st = cloud_sync.get_auth_status()
    status_icon = "🟡" if auth_st == 2 else ("🔵" if auth_st == 1 else "⚪")
    st.markdown(
        f"<div style='font-size:15px; font-weight:700; color:#1e293b; margin-bottom:2px;'>"
        f"台股技術與籌碼分析 <span style='font-size:12px; color:#64748b;'>v{system_version} {status_icon}</span></div>",
        unsafe_allow_html=True,
    )

    history_records = load_stock_history()
    history_codes = [str(item.get("code")).strip().upper() for item in history_records if item.get("code")]
    selector_options = format_options_fn(history_records)
    cur_code_upper = str(st.session_state.stock_id).strip().upper()
    cur_name_resolved = get_stock_chinese_name(cur_code_upper)
    cur_display_label = next(
        (opt for opt in selector_options if opt.split()[0] == cur_code_upper),
        f"{cur_code_upper} {cur_name_resolved}".strip()
        if (cur_name_resolved and cur_name_resolved != cur_code_upper)
        else cur_code_upper,
    )
    if cur_display_label not in selector_options:
        selector_options = [cur_display_label] + selector_options
    st.session_state["top_stock_selector"] = cur_display_label

    index_options = [
        "主要市場指數...",
        "🇹🇼 台股加權 (^TWII)",
        "🇹🇼 台股櫃買 (^TWOII)",
        "🇺🇸 道瓊工業 (^DJI)",
        "🇺🇸 那斯達克 (^IXIC)",
        "🇺🇸 費城半導體 (^SOX)",
        "🇺🇸 標普500 (^GSPC)",
        "🇯🇵 日經225 (^N225)",
        "🇰🇷 韓國綜合 (^KS11)",
        "🇬🇧 英國富時100 (^FTSE)",
        "🇩🇪 德國DAX (^GDAXI)",
        "🇫🇷 法國CAC40 (^FCHI)",
    ]

    # 第 1 列：四功能同列並排「◀ 上一檔」＋「主要市場指數」＋「個股查詢歷史(純下拉)」＋「下一檔 ▶」
    with st.container():
        st.markdown("<div class='stock-nav-4col-anchor'></div>", unsafe_allow_html=True)
        col_prev, col_idx, col_input, col_next = st.columns([1, 3, 3, 1])
        with col_prev:
            if st.button("◀ 上一檔", key="btn_top_prev", use_container_width=True):
                if history_codes:
                    idx = history_codes.index(cur_code_upper) if cur_code_upper in history_codes else 0
                    prev_code = history_codes[(idx - 1) % len(history_codes)]
                    st.session_state.stock_id = prev_code
                    st.session_state.promote_to_top = False
                    st.session_state.confirm_clear_all = False
                    st.session_state.confirm_clear_top_stock = False
                    st.rerun()
        with col_idx:
            st.selectbox(
                "主要市場指數",
                index_options,
                key="index_select_box",
                on_change=on_index_change_fn,
                label_visibility="collapsed",
            )
        with col_input:
            st.selectbox(
                "個股查詢歷史",
                options=selector_options,
                key="top_stock_selector",
                on_change=on_top_selector_change_fn,
                label_visibility="collapsed",
            )
        with col_next:
            if st.button("下一檔 ▶", key="btn_top_next", use_container_width=True):
                if history_codes:
                    idx = history_codes.index(cur_code_upper) if cur_code_upper in history_codes else 0
                    next_code = history_codes[(idx + 1) % len(history_codes)]
                    st.session_state.stock_id = next_code
                    st.session_state.promote_to_top = False
                    st.session_state.confirm_clear_all = False
                    st.session_state.confirm_clear_top_stock = False
                    st.rerun()

    # 第 2 列：「獨立代號輸入框」＋「🔍 查詢按鈕（手機免按 Enter 直接跳轉）」＋「清除查詢個股紀錄」
    if st.session_state.pop("clear_direct_code_input", False):
        st.session_state.direct_stock_code_input = ""
    with st.container():
        st.markdown("<div class='settings-btn-row-anchor'></div>", unsafe_allow_html=True)
        col_code_box, col_query_btn, col_clr_hist = st.columns([1.15, 0.65, 1.2])
        with col_code_box:
            st.text_input(
                "輸入代號查詢",
                key="direct_stock_code_input",
                on_change=_on_direct_code_input_change,
                placeholder="輸入代號 (如 2330, 00632R)",
                label_visibility="collapsed",
            )
        with col_query_btn:
            if st.button("🔍 查詢", key="btn_direct_code_query", use_container_width=True):
                if _apply_direct_code_query():
                    st.rerun()
        with col_clr_hist:
            if st.button("清除查詢個股紀錄", key="btn_clear_stock_history_row", use_container_width=True):
                st.session_state.confirm_clear_all = False
                if (cur_code_upper not in history_codes and not cur_code_upper.startswith("^")) or history_codes:
                    st.session_state.confirm_clear_top_stock = True
                    st.rerun()

    # 【修訂說明 2026-12-08】清除查詢個股紀錄二次確認提示列（防誤觸）
    if st.session_state.get("confirm_clear_top_stock", False):
        is_unlisted_cur = (cur_code_upper not in history_codes and not cur_code_upper.startswith("^"))
        target_del_code = cur_code_upper if is_unlisted_cur else (history_codes[0] if history_codes else "")
        if target_del_code:
            target_del_name = get_stock_chinese_name(target_del_code)
            target_del_disp = (
                f"{target_del_code} {target_del_name}".strip()
                if (target_del_name and target_del_name != target_del_code)
                else target_del_code
            )
            st.warning(f"⚠️ 確定要清除查詢個股紀錄「**{target_del_disp}**」嗎？")
            c_del_ok, c_del_cancel = st.columns(2)
            with c_del_ok:
                if st.button("✅ 確定刪除", key="btn_confirm_del_top_hist", use_container_width=True):
                    st.session_state.confirm_clear_top_stock = False
                    if is_unlisted_cur:
                        st.session_state.stock_id = history_codes[0] if history_codes else "2330"
                        st.session_state.promote_to_top = False
                        st.rerun()
                    elif history_codes:
                        top_code = history_codes[0]
                        rem_hist = remove_stocks_from_history([top_code])
                        from app_dashboard import get_cached_dashboard_rows
                        get_cached_dashboard_rows.clear()
                        if rem_hist:
                            st.session_state.stock_id = str(rem_hist[0].get("code", "2330")).strip().upper()
                        else:
                            st.session_state.stock_id = "2330"
                        st.session_state.promote_to_top = False
                        st.rerun()
            with c_del_cancel:
                if st.button("✖ 取消", key="btn_cancel_del_top_hist", use_container_width=True):
                    st.session_state.confirm_clear_top_stock = False
                    st.rerun()
        else:
            st.session_state.confirm_clear_top_stock = False

    st.markdown(get_legend_html(), unsafe_allow_html=True)

    current_force = bool(st.session_state.force_refresh)
    active_refresh_cfg = None
    broker_force_days = 0
    broker_base_date = ""
    if current_force:
        st.session_state.force_refresh = False
        raw_cfg = st.session_state.get("force_refresh_cfg")
        if isinstance(raw_cfg, dict):
            active_refresh_cfg = dict(raw_cfg)
        else:
            active_refresh_cfg = {
                "base_date": "",
                "kline_enabled": True, "kline_days": 120,
                "foreign_enabled": True, "foreign_days": 120,
                "trust_enabled": True, "trust_days": 120,
                "dealer_enabled": True, "dealer_days": 120,
                "margin_enabled": True, "margin_days": 120,
                "holding_enabled": True, "holding_weeks": 1,
                "broker_enabled": True, "broker_days": 120,
            }
        broker_base_date = str(active_refresh_cfg.get("base_date", "") or "").strip()
        if active_refresh_cfg.get("broker_enabled", True):
            broker_force_days = max(1, int(active_refresh_cfg.get("broker_days", 120) or 120))
        else:
            broker_force_days = 0

    with st.spinner(f"正在載入 {st.session_state.stock_id} 技術與籌碼數據..."):
        fig_top, fig_btm, df_res, resolved_name, raw_end_idx, raw_disp_n = get_figures_fn(
            st.session_state.stock_id,
            st.session_state.period,
            st.session_state.disp_days,
            st.session_state.target_date_val,
            st.session_state.m1_thresh,
            st.session_state.m2_thresh,
            st.session_state.is_mobile_mode,
            current_force,
            active_refresh_cfg,
        )

    if fig_top is not None and df_res is not None:
        pure_ticker = st.session_state.stock_id.strip().upper()
        if st.session_state.promote_to_top:
            save_stock_history(pure_ticker, resolved_name)
            st.session_state.promote_to_top = False
        elif resolved_name and resolved_name != pure_ticker:
            update_stock_name_only(pure_ticker, resolved_name)

        chart_id = f"mchart_{abs(hash((pure_ticker, str(st.session_state.target_date_val), st.session_state.disp_days, st.session_state.period, st.session_state.m1_thresh, st.session_state.m2_thresh, st.session_state.is_mobile_mode)))}"

        safe_end_idx = len(df_res) - 1
        if st.session_state.target_date_val is not None:
            try:
                t_str = st.session_state.target_date_val.strftime("%Y-%m-%d")
                date_strs_chk = [d.strftime("%Y-%m-%d") for d in df_res.index]
                valid_pos = [i for i, ds in enumerate(date_strs_chk) if ds <= t_str]
                if valid_pos:
                    safe_end_idx = valid_pos[-1]
            except Exception:
                pass

        # 初始化台北氣候變化指示勾選狀態並提前對齊主圖交易日軸（供主圖 K 線 X 軸下方與頂部資訊條顯示）
        if "env_weather_taipei_cb" not in st.session_state:
            st.session_state["env_weather_taipei_cb"] = True
        weather_enabled = bool(st.session_state.get("env_weather_taipei_cb", True))
        trade_dates_list_all = [d.strftime("%Y-%m-%d") for d in df_res.index]
        weather_payload = build_aligned_weather_payload(
            dates_list=trade_dates_list_all,
            enabled=weather_enabled,
        )

        # 僅於本工作階段首次載入時向雲端拉取輕量 trend_lines.json（約 1~2 KB），之後換股零下載延遲並自動對齊日期索引
        need_initial_tl_pull = not bool(st.session_state.get("trend_lines_cloud_pulled", False))
        stored_trend_lines = get_stock_trend_lines(
            pure_ticker,
            force_pull=need_initial_tl_pull,
            trade_dates=trade_dates_list_all,
        )
        if need_initial_tl_pull:
            st.session_state.trend_lines_cloud_pulled = True

        base_top_h = int(
            getattr(getattr(fig_top, "layout", None), "height", None)
            or (296 if st.session_state.is_mobile_mode else 336)
        )
        actual_top_h = base_top_h + (34 if weather_enabled else 0)

        # 上半部共用主圖：優先使用官方標準雙向元件 render_top_chart_component（免跨域阻擋、自動雲端同步）
        comp_ret = render_top_chart_component(
            fig_top=fig_top,
            df=df_res,
            pure_ticker=pure_ticker,
            chart_id=chart_id,
            top_height=actual_top_h,
            initial_disp_days=st.session_state.disp_days,
            initial_end_idx=safe_end_idx,
            weather_payload=weather_payload,
            initial_trend_lines=stored_trend_lines,
            cloud_trend_ready=bool(st.session_state.get("trend_lines_cloud_pulled", False)),
        )
        if isinstance(comp_ret, dict):
            ret_code = str(comp_ret.get("code", "")).strip().upper()
            ret_lines = comp_ret.get("lines")
            ret_ts = str(comp_ret.get("ts", ""))
            if ret_code == pure_ticker and isinstance(ret_lines, list):
                last_handled_ts = str(st.session_state.get("last_tl_comp_ts", ""))
                if not ret_ts or ret_ts != last_handled_ts:
                    st.session_state.last_tl_comp_ts = ret_ts
                    save_ok = save_stock_trend_lines(ret_code, ret_lines)
                    if not save_ok:
                        st.warning("⚠️ 趨勢線寫入雲端 `trend_lines.json` 未確認成功，請檢查 Google Drive `StockApp` 資料夾內是否已有 `trend_lines.json`。")
        elif comp_ret is None:
            # 備援：僅於 mchart_top_component 尚未存在時退回舊版 HTML 渲染
            import os
            comp_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mchart_top_component")
            if not os.path.isdir(comp_dir):
                top_html = get_top_chart_html(
                    fig_top=fig_top,
                    df=df_res,
                    chart_id=chart_id,
                    top_height=actual_top_h,
                    initial_disp_days=st.session_state.disp_days,
                    initial_end_idx=safe_end_idx,
                    weather_payload=weather_payload,
                    initial_trend_lines=stored_trend_lines,
                    cloud_trend_ready=bool(st.session_state.get("trend_lines_cloud_pulled", False)),
                )
                components.html(top_html, height=actual_top_h + (78 if weather_enabled else 62), scrolling=False)

        # 【修訂說明 2026-12-19 v202612190848】【修改目的與防呆防錯原因】：
        # 擴充子頁籤為 6 個，新增「🔮 型態預測」獨立頁籤，既有 5 個頁籤順序與功能 100% 保留。
        tab_tech, tab_chip, tab_broker_stats, tab_broker_daily, tab_env, tab_pattern = st.tabs(
            ["📊 個股指標", "💰 籌碼", "📊 分點統計", "📈 分點日況", "🌍 環境指標", "🔮 型態預測"]
        )

        with tab_tech:
            tech_h = 540 if st.session_state.is_mobile_mode else 580
            tech_html = get_tech_tab_html(
                fig_btm=fig_btm,
                df=df_res,
                chart_id=chart_id,
                tech_height=tech_h,
                initial_disp_days=st.session_state.disp_days,
                initial_end_idx=safe_end_idx,
            )
            components.html(tech_html, height=tech_h + 175, scrolling=False)

        with tab_chip:
            chip_h = 760 if st.session_state.is_mobile_mode else 800
            chip_html = get_chip_tab_html(
                fig_btm=fig_btm,
                df=df_res,
                chart_id=chart_id,
                chip_height=chip_h,
                initial_disp_days=st.session_state.disp_days,
                initial_end_idx=safe_end_idx,
                m1_thresh=st.session_state.m1_thresh,
                m2_thresh=st.session_state.m2_thresh,
            )
            components.html(chip_html, height=chip_h + 235, scrolling=False)

        is_gov_idx = is_tw_index_with_gov_brokers(pure_ticker)
        has_broker_support = (is_tw_stock_or_etf(pure_ticker) and not pure_ticker.startswith("^")) or is_gov_idx
        trade_dates_tuple = tuple(trade_dates_list_all)
        end_date_label = trade_dates_tuple[safe_end_idx] if trade_dates_tuple else ""
        req_key = f"{pure_ticker}_{end_date_label}"
        include_all_daily = req_key in st.session_state.broker_60d_requests

        if has_broker_support:
            spinner_txt = (
                "正在載入加權/櫃買八大官股買賣超統計與日況..."
                if is_gov_idx
                else (
                    "正在載入歷史關注日、近 60 日與近 240 日全分點日況..."
                    if include_all_daily
                    else "正在載入分點統計與最近交易日分點日況..."
                )
            )
            with st.spinner(spinner_txt):
                # 僅在按下按鈕啟用全歷史日況模式（include_all_daily=True）時，才針對指定基準日補齊歷史日況序列
                if not is_gov_idx and end_date_label and include_all_daily:
                    did_backfill_daily = ensure_focus_date_broker_daily_series(
                        pure_code=pure_ticker,
                        focus_date_str=end_date_label,
                        trade_dates_list=list(trade_dates_tuple),
                        include_60d=True,
                    )
                    if did_backfill_daily:
                        get_cached_broker_payload.clear()
                broker_payload = get_cached_broker_payload(
                    stock_id=pure_ticker,
                    trade_dates_tuple=trade_dates_tuple,
                    target_end_idx=safe_end_idx,
                    force_refresh=current_force,
                    include_60d=True,
                    broker_force_days=broker_force_days,
                    broker_base_date=broker_base_date,
                    include_all_daily=include_all_daily,
                )
        else:
            broker_payload = {
                "by_date": {},
                "custom_broker_240d_list": [],
                "all_daily_loaded": False,
                "latest_daily_date": "",
            }

        with tab_broker_stats:
            broker_stats_html = get_broker_stats_tab_html(
                df=df_res,
                chart_id=chart_id,
                broker_payload=broker_payload,
                initial_end_idx=safe_end_idx,
                is_index=(not has_broker_support),
                is_gov_index=is_gov_idx,
                pure_code=pure_ticker,
            )
            components.html(broker_stats_html, height=580, scrolling=True)

        with tab_broker_daily:
            if has_broker_support:
                latest_d_lbl = str(broker_payload.get("latest_daily_date") or end_date_label).strip()
                if not include_all_daily:
                    btn_lbl = (
                        f"📥 載入歷史關注日（{end_date_label}）與近期八大官股日況"
                        if is_gov_idx
                        else f"📥 載入歷史關注日（{end_date_label}）、近 60 日與近 240 日指定分點日況"
                    )
                    if st.button(btn_lbl, key=f"btn_load_all_daily_{chart_id}", use_container_width=True):
                        st.session_state.broker_60d_requests.add(req_key)
                        st.rerun()
                    st.caption(
                        f"⚡ 換股加速模式：目前預設僅載入最近有效交易日（{latest_d_lbl}）之分點日況；點擊上方按鈕可按需載入歷史關注日與全分點明細。"
                    )
                else:
                    st.caption(
                        f"✅ 已載入歷史關注日（{end_date_label}）與完整分點日況明細"
                    )
            broker_daily_html = get_broker_daily_tab_html(
                df=df_res,
                chart_id=chart_id,
                broker_payload=broker_payload,
                initial_end_idx=safe_end_idx,
                is_index=(not has_broker_support),
                is_gov_index=is_gov_idx,
                pure_code=pure_ticker,
            )
            components.html(broker_daily_html, height=1320, scrolling=True)

        with tab_env:
            # 初始化 10 項 VIX 風險指數 Check Box 狀態（跨標的保持不重置）
            for item_meta in VIX_ITEMS_META:
                cb_state_key = f"env_vix_cb_{item_meta['key']}"
                if cb_state_key not in st.session_state:
                    st.session_state[cb_state_key] = (
                        bool(item_meta["default"]) if item_meta.get("supported", False) else False
                    )

            selected_vix_keys = [
                item_meta["key"]
                for item_meta in VIX_ITEMS_META
                if item_meta.get("supported", False)
                and bool(st.session_state.get(f"env_vix_cb_{item_meta['key']}", False))
            ]

            with st.spinner("正在載入已勾選之全球 VIX 風險指數..."):
                vix_payload = build_aligned_vix_payload(
                    dates_list=trade_dates_list_all,
                    selected_keys=selected_vix_keys,
                )

            env_h = 340 if st.session_state.is_mobile_mode else 370
            env_html = get_env_vix_tab_html(
                df=df_res,
                chart_id=chart_id,
                vix_payload=vix_payload,
                env_height=env_h,
                initial_disp_days=st.session_state.disp_days,
                initial_end_idx=safe_end_idx,
            )
            components.html(env_html, height=env_h + 125, scrolling=False)

            st.markdown(
                """
                <style>
                div[data-testid="stVerticalBlock"]:has(.env-vix-cb-wrap) div[data-testid="stCheckbox"] label,
                div[data-testid="stVerticalBlock"]:has(.env-vix-cb-wrap) div[data-testid="stCheckbox"] label p,
                div[data-testid="stVerticalBlock"]:has(.env-vix-cb-wrap) div[data-testid="stCheckbox"] span {
                    font-size: 12px !important;
                    line-height: 1.4 !important;
                }
                </style>
                """,
                unsafe_allow_html=True,
            )

            with st.container():
                st.markdown("<div class='env-vix-cb-wrap'></div>", unsafe_allow_html=True)
                st.markdown(
                    "<div style='font-size:12px; font-weight:700; color:#1e293b; margin:4px 0 4px 0;'>"
                    "☑️ 選擇顯示之全球 VIX 風險（波動率）指數（僅勾選項目顯示折線圖）：</div>",
                    unsafe_allow_html=True,
                )
                # 副圖下方配置 10 個 Check Box（每列 5 個，共 2 列）
                row1_items = VIX_ITEMS_META[:5]
                row2_items = VIX_ITEMS_META[5:10]
                for row_group in (row1_items, row2_items):
                    cols_cb = st.columns(5)
                    for col_box, item_meta in zip(cols_cb, row_group):
                        with col_box:
                            is_sup = bool(item_meta.get("supported", False))
                            cb_lbl = (
                                f"{item_meta['label']} ({item_meta['code']})"
                                if is_sup
                                else f"{item_meta['label']} ({item_meta['code']} 無免費源)"
                            )
                            st.checkbox(
                                cb_lbl,
                                key=f"env_vix_cb_{item_meta['key']}",
                                disabled=(not is_sup),
                            )

                st.checkbox(
                    "氣候變化指示（台北：❄️變冷 / ☀️回暖 / 🌧️下雨 / 🌤️雨停）",
                    key="env_weather_taipei_cb",
                )

            with st.expander("🔗 各風險指數與氣象官方／公開資料源網址一覽", expanded=False):
                src_lines = []
                for item_meta in VIX_ITEMS_META:
                    note_txt = "" if item_meta.get("supported", False) else "（無免費官方歷史源，依約定留空不畫替代指標）"
                    src_lines.append(
                        f"- **{item_meta['label']}（`{item_meta['code']}`）** — {item_meta['full_name']}{note_txt}：[{item_meta['source_url']}]({item_meta['source_url']})"
                    )
                src_lines.append(
                    f"- **台北每日氣候變化（`25.0330, 121.5654`）** — Open-Meteo 歷史與即時每日氣溫及雨量：[{WEATHER_SOURCE_URL}]({WEATHER_SOURCE_URL})"
                )
                st.markdown("\n".join(src_lines))

        # 【修訂說明 2026-12-19 v202612190848】【修改目的與防呆防錯原因】：
        # 掛載「🔮 型態預測」頁籤，直接重用主圖 df_res、safe_end_idx、pure_ticker 與 chart_id，零額外爬蟲呼叫。
        with tab_pattern:
            render_pattern_prediction_tab(
                df_res=df_res,
                end_idx=safe_end_idx,
                pure_ticker=pure_ticker,
                chart_id=chart_id,
                disp_days=st.session_state.disp_days,
            )

        # 底部：「目前關注目標」提示列 ＋「◀ 上一檔」＋「純下拉點選（代號 名稱）」＋「下一檔 ▶」＋ 空白緩衝區避開 [Manage app]
        st.markdown("---")
        latest_hist_list = load_stock_history()
        latest_hist_codes = [str(item.get("code")).strip().upper() for item in latest_hist_list if item.get("code")]
        btm_options = format_options_fn(latest_hist_list)
        btm_name_res = (
            resolved_name
            if (resolved_name and resolved_name != pure_ticker)
            else get_stock_chinese_name(pure_ticker)
        )
        btm_display_label = next(
            (opt for opt in btm_options if opt.split()[0] == pure_ticker),
            f"{pure_ticker} {btm_name_res}".strip()
            if (btm_name_res and btm_name_res != pure_ticker)
            else pure_ticker,
        )
        if btm_display_label not in btm_options:
            btm_options = [btm_display_label] + btm_options
        st.session_state["btm_stock_selector"] = btm_display_label

        st.markdown(
            f"<div style='font-size:12px; color:#475569; margin:4px 0 4px 0;'>"
            f"目前關注目標：<b>{btm_display_label}</b> ｜ 可直接點選切換歷史查詢標的：</div>",
            unsafe_allow_html=True,
        )
        b_col_prev, b_col_sel, b_col_next = st.columns([1.2, 4.6, 1.2])
        with b_col_prev:
            if st.button("◀ 上一檔", key="btn_btm_prev", use_container_width=True):
                if latest_hist_codes:
                    idx = latest_hist_codes.index(pure_ticker) if pure_ticker in latest_hist_codes else 0
                    prev_code = latest_hist_codes[(idx - 1) % len(latest_hist_codes)]
                    st.session_state.stock_id = prev_code
                    st.session_state.promote_to_top = False
                    st.session_state.confirm_clear_all = False
                    st.session_state.confirm_clear_top_stock = False
                    st.rerun()
        with b_col_sel:
            st.selectbox(
                "快速切換歷史查詢標的",
                options=btm_options,
                key="btm_stock_selector",
                on_change=on_bottom_selector_change_fn,
                label_visibility="collapsed",
            )
        with b_col_next:
            if st.button("下一檔 ▶", key="btn_btm_next", use_container_width=True):
                if latest_hist_codes:
                    idx = latest_hist_codes.index(pure_ticker) if pure_ticker in latest_hist_codes else 0
                    next_code = latest_hist_codes[(idx + 1) % len(latest_hist_codes)]
                    st.session_state.stock_id = next_code
                    st.session_state.promote_to_top = False
                    st.session_state.confirm_clear_all = False
                    st.session_state.confirm_clear_top_stock = False
                    st.rerun()

        st.markdown("<div style='height:54px;'></div>", unsafe_allow_html=True)
    else:
        st.warning(f"無法取得 {st.session_state.stock_id} 的股價資料，請確認代號是否正確（如 2330 或 4749）。")

# EOF app_stock_view.py
