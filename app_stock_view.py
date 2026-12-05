"""
app_stock_view.py - 主頁籤 2「📈 個股」介面渲染模組
(自 app.py 依邏輯職責拆分，維持上下雙複合選單、共用主圖與五大子頁籤互動機制，並整合四鍵同列、獨立代號輸入框與無跨域阻擋之輕量 trend_lines.json 跨裝置雲端同步)
版本: 202612051710
"""

import json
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

MODULE_NAME = "app_stock_view"
MODULE_VERSION = "202612051710"


def _on_trendline_bridge_change():
    """
    【修訂說明 2026-12-05】【修改目的與防呆防錯原因】：
    1. 修改目的：接收前端主圖 iframe 透過父頁面 `postMessage` 寫入 `tl_cloud_bridge_input` 之趨勢線異動 JSON
       （格式：`{"code":"6425","lines":[...],"ts":1733389000}`），立即呼叫 `save_stock_trend_lines`
       寫入輕量 `trend_lines.json` 並推送至 Google Drive `StockApp`，實現筆電與手機跨裝置即時同步且不重拉任何 `.db`。
    2. 防呆防錯原因：透過 `last_tl_bridge_ts` 去重並設定 `clear_tl_bridge_input = True` 供下一輪渲染前安全清空輸入框，
       避免重複上傳或觸發 `StreamlitWidgetAlreadyInstantiatedError`。
    """
    raw_val = str(st.session_state.get("tl_cloud_bridge_input", "") or "").strip()
    if not raw_val:
        return
    st.session_state.clear_tl_bridge_input = True
    try:
        obj = json.loads(raw_val)
        if not isinstance(obj, dict):
            return
        tl_code = str(obj.get("code", "")).strip().upper()
        lines_arr = obj.get("lines")
        ts_val = str(obj.get("ts", ""))
        if not tl_code or not isinstance(lines_arr, list):
            return
        if ts_val and ts_val == str(st.session_state.get("last_tl_bridge_ts", "")):
            return
        st.session_state.last_tl_bridge_ts = ts_val
        save_stock_trend_lines(tl_code, lines_arr)
        st.session_state.trend_lines_cloud_pulled = True
    except Exception:
        pass


def _on_direct_code_input_change():
    """
    【修訂說明 2026-11-26】【修改目的與防呆防錯原因】：
    1. 修改目的：獨立 `st.text_input` 輸入股票或指數代號按 Enter 送出時，自動轉大寫並透過 `app.resolve_ticker_code`
       正規化後切換 `st.session_state.stock_id`，並設定 `clear_direct_code_input = True` 供下一輪渲染前安全清空輸入框。
    2. 防呆防錯原因：嚴禁於 `on_change` 回呼內直接改寫已綁定之 `st.session_state.direct_stock_code_input`，
       避免觸發 `StreamlitWidgetAlreadyInstantiatedError` 導致切換標的失敗。
    """
    raw_txt = str(st.session_state.get("direct_stock_code_input", "") or "").strip()
    if not raw_txt:
        return
    token = raw_txt.split()[0]
    from app import resolve_ticker_code
    new_code = resolve_ticker_code(token)
    if new_code:
        st.session_state.stock_id = new_code
        st.session_state.promote_to_top = True
        st.session_state.confirm_clear_all = False
        st.session_state.clear_direct_code_input = True


def render_stock_tab(
    system_version: str,
    format_options_fn,
    on_top_selector_change_fn,
    on_bottom_selector_change_fn,
    on_index_change_fn,
    get_figures_fn,
):
    """
    【修訂說明 2026-12-05】【修改目的與防呆防錯原因】：
    1. 修改目的：
       - 於頁面初次載入時自雲端拉取輕量 `trend_lines.json`（僅約 1～2 KB，換股時直接讀取本地快取零下載延遲），
         並建立隱藏原生同步橋接輸入框接收前端 K 線圖 `MCHART_TRENDLINES_SYNC` 訊息寫回雲端。
    2. 防呆防錯原因：完整保留台北氣候變化燈號、五大獨立子頁籤與所有既有多空指標功能 100% 不變。
    """
    auth_st = cloud_sync.get_auth_status()
    status_icon = "🟡" if auth_st == 2 else ("🔵" if auth_st == 1 else "⚪")
    st.markdown(
        f"<div style='font-size:15px; font-weight:700; color:#1e293b; margin-bottom:2px;'>"
        f"台股技術與籌碼分析 <span style='font-size:12px; color:#64748b;'>v{system_version} {status_icon}</span></div>",
        unsafe_allow_html=True,
    )

    # 隱藏趨勢線雲端同步橋接輸入框（僅佔 0px 高度，接收主圖 iframe postMessage 寫入並觸發 Enter 送出）
    if st.session_state.pop("clear_tl_bridge_input", False):
        st.session_state.tl_cloud_bridge_input = ""
    st.markdown(
        """
        <style>
        div[data-testid="stVerticalBlock"]:has(.tl-bridge-anchor) {
            position: fixed !important;
            left: -9999px !important;
            top: -9999px !important;
            width: 1px !important;
            height: 1px !important;
            overflow: hidden !important;
            opacity: 0 !important;
            pointer-events: none !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
    with st.container():
        st.markdown("<div class='tl-bridge-anchor'></div>", unsafe_allow_html=True)
        st.text_input(
            "TL_CLOUD_BRIDGE_SYNC",
            key="tl_cloud_bridge_input",
            on_change=_on_trendline_bridge_change,
            label_visibility="collapsed",
        )
    components.html(
        """
        <script>
        (function(){
            try {
                var pWin = window.parent;
                if (!pWin || pWin.__mchartTlBridgeBound) return;
                pWin.__mchartTlBridgeBound = true;
                pWin.addEventListener('message', function(ev) {
                    var msg = ev.data || {};
                    if (msg.type !== 'MCHART_TRENDLINES_SYNC') return;
                    var doc = pWin.document;
                    if (!doc) return;
                    var inp = doc.querySelector('input[aria-label="TL_CLOUD_BRIDGE_SYNC"]');
                    if (!inp) return;
                    var payloadStr = JSON.stringify({
                        code: msg.code || '',
                        lines: Array.isArray(msg.lines) ? msg.lines : [],
                        ts: msg.ts || Date.now()
                    });
                    var nativeSetter = Object.getOwnPropertyDescriptor(pWin.HTMLInputElement.prototype, 'value').set;
                    nativeSetter.call(inp, payloadStr);
                    inp.dispatchEvent(new Event('input', { bubbles: true }));
                    inp.dispatchEvent(new Event('change', { bubbles: true }));
                    setTimeout(function() {
                        inp.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true }));
                        inp.dispatchEvent(new KeyboardEvent('keyup', { key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true }));
                    }, 30);
                });
            } catch (e) {}
        })();
        </script>
        """,
        height=0,
    )

    history_records = load_stock_history()
    history_codes = [str(item.get("code")).strip().upper() for item in history_records if item.get("code")]
    selector_options = format_options_fn(history_records)
    cur_code_upper = str(st.session_state.stock_id).strip().upper()
    cur_name_resolved = get_stock_chinese_name(cur_code_upper)
    cur_display_label = next(
        (opt for opt in selector_options if opt.split()[0] == cur_code_upper),
        f"{cur_code_upper} {cur_name_resolved}".strip() if (cur_name_resolved and cur_name_resolved != cur_code_upper) else cur_code_upper,
    )
    if cur_display_label not in selector_options:
        selector_options = [cur_display_label] + selector_options
    cur_sel_idx = selector_options.index(cur_display_label)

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
                index=cur_sel_idx,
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
                    st.rerun()

    # 第 2 列：左側「獨立代號輸入框（防 Android 鍵盤游標反轉）」＋ 右側「清除查詢個股紀錄」
    if st.session_state.pop("clear_direct_code_input", False):
        st.session_state.direct_stock_code_input = ""
    with st.container():
        st.markdown("<div class='settings-btn-row-anchor'></div>", unsafe_allow_html=True)
        col_code_box, col_clr_hist = st.columns([1, 1])
        with col_code_box:
            st.text_input(
                "輸入代號查詢",
                key="direct_stock_code_input",
                on_change=_on_direct_code_input_change,
                placeholder="輸入代號按Enter (如 2330, 00632R)",
                label_visibility="collapsed",
            )
        with col_clr_hist:
            if st.button("清除查詢個股紀錄", key="btn_clear_stock_history_row", use_container_width=True):
                st.session_state.confirm_clear_all = False
                if cur_code_upper not in history_codes and not cur_code_upper.startswith("^"):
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

        # 僅於本工作階段首次載入時向雲端拉取輕量 trend_lines.json（約 1~2 KB），之後換股零下載延遲
        need_initial_tl_pull = not bool(st.session_state.get("trend_lines_cloud_pulled", False))
        stored_trend_lines = get_stock_trend_lines(pure_ticker, force_pull=need_initial_tl_pull)
        if need_initial_tl_pull:
            st.session_state.trend_lines_cloud_pulled = True

        base_top_h = int(
            getattr(getattr(fig_top, "layout", None), "height", None)
            or (296 if st.session_state.is_mobile_mode else 336)
        )
        actual_top_h = base_top_h + (34 if weather_enabled else 0)

        # 上半部共用主圖（含台北氣候變化燈號、頂部氣候資訊條與無跨域阻擋雲端同步趨勢線）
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

        # 五大獨立子頁籤：個股指標 / 籌碼 / 分點統計 / 分點日況 / 環境指標
        tab_tech, tab_chip, tab_broker_stats, tab_broker_daily, tab_env = st.tabs(
            ["📊 個股指標", "💰 籌碼", "📊 分點統計", "📈 分點日況", "🌍 環境指標"]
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
        include_60d = req_key in st.session_state.broker_60d_requests

        if has_broker_support:
            if not is_gov_idx:
                if not include_60d:
                    if st.button(
                        f"📥 載入近 60 日分點統計與明細（基準日 {end_date_label}）",
                        key=f"btn_load_60d_{chart_id}",
                        use_container_width=True,
                    ):
                        st.session_state.broker_60d_requests.add(req_key)
                        st.rerun()
                else:
                    st.caption(f"✅ 已載入近 1 / 10 / 20 / 60 日分點統計與逐日明細（基準日 {end_date_label}）")

            spinner_txt = (
                "正在載入加權/櫃買八大官股買賣超統計與日況..."
                if is_gov_idx
                else "正在載入雲端與最新券商分點統計與逐日進出序列..."
            )
            with st.spinner(spinner_txt):
                if not is_gov_idx and end_date_label:
                    did_backfill_daily = ensure_focus_date_broker_daily_series(
                        pure_code=pure_ticker,
                        focus_date_str=end_date_label,
                        trade_dates_list=list(trade_dates_tuple),
                        include_60d=include_60d,
                    )
                    if did_backfill_daily:
                        get_cached_broker_payload.clear()
                broker_payload = get_cached_broker_payload(
                    stock_id=pure_ticker,
                    trade_dates_tuple=trade_dates_tuple,
                    target_end_idx=safe_end_idx,
                    force_refresh=current_force,
                    include_60d=include_60d,
                    broker_force_days=broker_force_days,
                    broker_base_date=broker_base_date,
                )
        else:
            broker_payload = {"by_date": {}}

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
                    st.session_state[cb_state_key] = bool(item_meta["default"]) if item_meta.get("supported", False) else False

            selected_vix_keys = [
                item_meta["key"]
                for item_meta in VIX_ITEMS_META
                if item_meta.get("supported", False) and bool(st.session_state.get(f"env_vix_cb_{item_meta['key']}", False))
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
        btm_cur_label = next(
            (opt for opt in btm_options if opt.split()[0] == pure_ticker),
            f"{pure_ticker} {btm_name_res}".strip() if (btm_name_res and btm_name_res != pure_ticker) else pure_ticker,
        )
        if btm_cur_label not in btm_options:
            btm_options = [btm_cur_label] + btm_options
        btm_sel_idx = btm_options.index(btm_cur_label)

        focus_mkt = "指數" if pure_ticker.startswith("^") else "上市"
        try:
            raw_title_txt = str(getattr(getattr(getattr(fig_top, "layout", None), "title", None), "text", "") or "")
            mkt_matches = re.findall(r'\((上市|上櫃|指數|海外)\)', raw_title_txt)
            if mkt_matches:
                focus_mkt = mkt_matches[-1]
        except Exception:
            pass

        focus_name_display = btm_name_res if (btm_name_res and btm_name_res != pure_ticker) else pure_ticker
        st.markdown(
            f"<div style='font-size:13.5px; font-weight:700; color:#1e3a8a; margin-bottom:6px;'>"
            f"目前關注目標：{focus_name_display} {pure_ticker} ({focus_mkt})</div>",
            unsafe_allow_html=True,
        )

        with st.container():
            st.markdown("<div class='stock-nav-anchor'></div>", unsafe_allow_html=True)
            btm_prev, btm_sel, btm_next = st.columns([1, 6, 1])
            with btm_prev:
                if st.button("◀ 上一檔", key="btn_btm_prev", use_container_width=True):
                    if latest_hist_codes:
                        idx = latest_hist_codes.index(pure_ticker) if pure_ticker in latest_hist_codes else 0
                        prev_code = latest_hist_codes[(idx - 1) % len(latest_hist_codes)]
                        st.session_state.stock_id = prev_code
                        st.session_state.promote_to_top = False
                        st.session_state.confirm_clear_all = False
                        st.rerun()
            with btm_sel:
                st.selectbox(
                    "關注標的",
                    options=btm_options,
                    index=btm_sel_idx,
                    key="bottom_stock_selector",
                    on_change=on_bottom_selector_change_fn,
                    label_visibility="collapsed",
                )
            with btm_next:
                if st.button("下一檔 ▶", key="btn_btm_next", use_container_width=True):
                    if latest_hist_codes:
                        idx = latest_hist_codes.index(pure_ticker) if pure_ticker in latest_hist_codes else 0
                        next_code = latest_hist_codes[(idx + 1) % len(latest_hist_codes)]
                        st.session_state.stock_id = next_code
                        st.session_state.promote_to_top = False
                        st.session_state.confirm_clear_all = False
                        st.rerun()

        st.markdown("<div style='height: 54px;'></div>", unsafe_allow_html=True)
    else:
        st.error(f"無法取得 {st.session_state.stock_id} 的資料，請確認輸入的代號是否正確。")

## EOF app_stock_view.py
