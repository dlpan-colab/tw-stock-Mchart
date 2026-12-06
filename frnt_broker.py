"""
frnt_broker.py - 分點統計排行榜與分點日況（含八大官股8行庫）前端 HTML/JS 渲染模組
(自 frontend.py 依邏輯職責拆分，並將八大官股分點日況8子圖標題改為藍色字體、字體大小同統計區間天數，以及於分點日況柱狀圖副Y軸疊加固定基準日長期累積買賣超折線圖並支援近 10/20/60/120/180/240 日切換、各分點柱狀圖標籤字體放大1號，以及新增固定鎖定最後交易日之指定分點下拉查詢近240日每日買賣超柱狀圖及累積折線圖，並預設自動帶出買超第 1 名分點圖表，且將區間買超／賣超分點日況圖表放寬至前 10 名)
版本: 202612061735
"""

import json
import pandas as pd

MODULE_NAME = "frnt_broker"
MODULE_VERSION = "202612061735"

# 【修訂說明 2026-11-27】【修改目的與防呆防錯原因】：
# 1. 修改目的：於 `.touch-plot-box` 與圖表內層 SVG 文字（`svg,svg text`）加入 `-webkit-touch-callout:none!important` 與 `user-select:none!important`，
#    防止手機瀏覽器長按圖表時觸發震動選取選單與進入 Plotly 內建 SVG 文字編輯輸入框。
# 2. 防呆防錯原因：維持 `.pane-info-bar` 資訊條可正常顯示與自動折行，不影響既有觸控滑動與拖曳平移操作。
COMMON_CSS = """<style>
html,body{margin:0;padding:0;background:transparent;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif}
.frame-root{position:relative;width:100%;box-sizing:border-box;padding-bottom:4px}
.touch-plot-box{position:relative;touch-action:pan-y!important;user-select:none!important;-webkit-user-select:none!important;-webkit-touch-callout:none!important;width:100%!important;overflow:hidden}
.touch-plot-box svg,.touch-plot-box svg text{user-select:none!important;-webkit-user-select:none!important;-webkit-touch-callout:none!important}
.pane-info-bar{font-size:13px;color:#2c3e50;background:#f8fafc;padding:4px 6px;border-radius:4px;border:1px solid #e2e8f0;white-space:normal;line-height:1.38;overflow-x:auto}
@media(max-width:720px){.pane-info-bar{font-size:11.5px;line-height:1.32;padding:3px 5px}}
.val-up{color:#eb4d4b!important;font-weight:bold}.val-dn{color:#16a085!important;font-weight:bold}.tag-lbl{margin-right:4px}
.sync-crosshair-line{position:absolute;top:0;bottom:0;width:1px;border-left:1px dashed rgba(44,62,80,.85);pointer-events:none;display:none;z-index:999}
.sync-price-line{position:absolute;left:80px;right:15px;height:1px;border-top:1px dashed rgba(44,62,80,.75);pointer-events:none;display:none;z-index:999}
</style>"""

BROKER_SHARED_CSS = """<style>
.b-card{background:#fff;border:1px solid #e2e8f0;border-radius:6px;padding:6px;margin-bottom:8px;width:100%;box-sizing:border-box}
.b-title{font-size:13px;font-weight:bold;color:#1e293b;background:#f1f5f9;padding:4px 8px;border-radius:4px;margin-bottom:6px;border-left:3px solid #2c3e50}
.b-grid{display:grid;grid-template-columns:1fr 1fr;gap:6px;width:100%}@media(max-width:720px){.b-grid{grid-template-columns:1fr}}
.b-grid>div{min-width:0;width:100%}
.b-wrap{overflow-x:auto;border:1px solid #e2e8f0;border-radius:4px;max-height:520px;overflow-y:auto}
.b-tbl{width:100%;border-collapse:collapse;font-size:11.5px;text-align:right;white-space:nowrap}
.b-tbl th{position:sticky;top:0;z-index:2;background:#f8fafc;color:#334155;font-weight:700;padding:4px 5px;border-bottom:1px solid #cbd5e1}
.b-tbl td{padding:3px 5px;border-bottom:1px solid #f1f5f9;color:#1e293b}
.b-tbl td.val-up{color:#eb4d4b!important;font-weight:bold!important}
.b-tbl td.val-dn{color:#16a085!important;font-weight:bold!important}
.b-tbl th:nth-child(1),.b-tbl td:nth-child(1),.b-tbl th:nth-child(2),.b-tbl td:nth-child(2){text-align:left}
.gov-badge{display:inline-block;background:#fef3c7;color:#92400e;font-size:10px;padding:0 3px;border-radius:3px;margin-left:3px;border:1px solid #f59e0b}
.b-bar{width:100%;max-width:100%;box-sizing:border-box;overflow:hidden;height:190px;border:1px solid #e2e8f0;border-radius:4px;margin-bottom:6px;background:#fff;pointer-events:none!important;touch-action:pan-y!important;user-select:none!important;-webkit-user-select:none!important}
.b-bar-custom{width:100%;max-width:100%;box-sizing:border-box;overflow:hidden;height:215px;border:1.5px solid #93c5fd;border-radius:5px;margin-bottom:8px;background:#fff;pointer-events:none!important;touch-action:pan-y!important;user-select:none!important;-webkit-user-select:none!important}
</style>"""


def _extract_dates_list(df: pd.DataFrame) -> list:
    s = df['Date'] if 'Date' in df.columns else df.index
    return s.strftime('%Y-%m-%d').tolist() if hasattr(s, 'strftime') else [str(x)[:10] for x in s]


def _detect_gov_index_unit(
    df: pd.DataFrame,
    chart_id: str,
    is_index: bool,
    is_gov_index: bool = None,
    pure_code: str = None
) -> tuple:
    """
    優先採用 app.py 明確傳入之 `is_gov_index` 與 `pure_code` 判定是否為大盤加權（^TWII）或櫃買（^TWOII）八大官股模式，
    回傳 (is_gov_index, unit_label, title_prefix)。上市加權與上櫃櫃買八大官股單位皆為「萬元」。
    """
    if is_index:
        return False, "張", "券商分點"

    code_up = str(pure_code or "").strip().upper()
    if is_gov_index is not None:
        if not bool(is_gov_index):
            return False, "張", "券商分點"
        is_twoii = (code_up == "^TWOII") or (
            ('Margin_Money_Bal' in df.columns and (df['Margin_Money_Bal'].fillna(0) != 0).any())
            and ('Margin_Bal' not in df.columns or (df['Margin_Bal'].fillna(0) == 0).all())
        )
        return (True, "萬元", "上櫃八大官股") if is_twoii else (True, "萬元", "上市八大官股")

    if code_up in ("^TWII", "^TWOII"):
        return (True, "萬元", "上櫃八大官股") if code_up == "^TWOII" else (True, "萬元", "上市八大官股")

    cid_up = str(chart_id or "").upper()
    has_short_maint = ('Short_Maint_Pct' in df.columns and not df['Short_Maint_Pct'].dropna().empty)
    no_inst_flow = (
        ('Foreign_Net' not in df.columns or (df['Foreign_Net'].fillna(0) == 0).all())
        and ('Trust_Net' not in df.columns or (df['Trust_Net'].fillna(0) == 0).all())
        and ('Dealer_Net' not in df.columns or (df['Dealer_Net'].fillna(0) == 0).all())
    )
    has_money_bal = ('Margin_Money_Bal' in df.columns and (df['Margin_Money_Bal'].fillna(0) != 0).any())
    zero_margin_bal = ('Margin_Bal' not in df.columns or (df['Margin_Bal'].fillna(0) == 0).all())

    is_twoii = ("^TWOII" in cid_up) or (has_short_maint and no_inst_flow and has_money_bal and zero_margin_bal)
    is_twii = ("^TWII" in cid_up) or (has_short_maint and no_inst_flow and not is_twoii)
    if is_twoii:
        return True, "萬元", "上櫃八大官股"
    if is_twii:
        return True, "萬元", "上市八大官股"
    return False, "張", "券商分點"


def get_broker_stats_tab_html(
    df: pd.DataFrame,
    broker_payload: dict = None,
    chart_id: str = "mchart_broker_stats",
    end_idx: int = None,
    disp_days: int = 20,
    is_mobile: bool = False,
    initial_end_idx: int = None,
    is_index: bool = None,
    is_gov_index: bool = None,
    pure_code: str = None
) -> str:
    """
    【修訂說明 2026-12-04】【修改目的與防呆防錯原因】：
    1. 修改目的：落實選項 1，當關注交易日 `dStr` 在 `payload.by_date` 無資料，或 `w1` 當日買賣超皆為空陣列時，
       直接呈現「尚無 `dStr` 之上市／上櫃八大官股（或券商分點）統計資料」，不顯示空表框亦不以他日替補。
    2. 防呆防錯原因：維持既有表格欄位、買賣超紅綠配色與框架高度自動回報機制。
    """
    n_pts = len(df)
    resolved_end = end_idx if end_idx is not None else (initial_end_idx if initial_end_idx is not None else (n_pts - 1))
    dates_list = _extract_dates_list(df)
    if is_index is None:
        is_index = len(dates_list) == 0 or (df['Turnover_Rate'].max() == 0 and df['Foreign_Net'].abs().max() == 0)
    safe_payload = broker_payload if isinstance(broker_payload, dict) else {"by_date": {}}
    is_gov_idx, unit_lbl, title_prefix = _detect_gov_index_unit(
        df, chart_id, bool(is_index), is_gov_index=is_gov_index, pure_code=pure_code
    )

    tpl = COMMON_CSS + BROKER_SHARED_CSS + """
    <div class="frame-root" id="__CID___broker_stats_root">
        <div id="__CID___b_hdr" class="pane-info-bar" style="margin-bottom:6px;"></div>
        <div id="__CID___b_tbls"></div>
    </div>
    <script>(function(){var dates=__DATES__,isIndex=__IS_IDX__,isGovIdx=__IS_GOV_IDX__,unitLbl=__UNIT_LBL__,titlePrefix=__TITLE_PREFIX__,payload=__BROKER_JSON__,curIdx=__INIT_END__;
    var rootEl=document.getElementById('__CID___broker_stats_root'),hdrEl=document.getElementById('__CID___b_hdr'),tblsEl=document.getElementById('__CID___b_tbls');
    var MSG_60D_ON_DEMAND='尚未載入近 60 日統計（預設僅載入至 20 日；請點擊上方「📥 載入近 60 日分點統計與明細」按鈕按需抓取）';
    function pushH(){if(!rootEl)return;var h=Math.ceil(rootEl.scrollHeight)+16;if(window.parent&&window.parent!==window)window.parent.postMessage({isStreamlitMessage:true,type:"streamlit:setFrameHeight",height:h},"*");}
    if(typeof ResizeObserver!=='undefined'&&rootEl){new ResizeObserver(function(){pushH();}).observe(rootEl);}
    function fmtI(v){var n=Number(v)||0;return n.toLocaleString('en-US');}
    function fmtNet(v,isBuySide){var n=Number(v)||0;if(isBuySide){var a=Math.abs(n);return a>0?'+'+a.toLocaleString('en-US'):'0';}else{var b=Math.abs(n);return b>0?'-'+b.toLocaleString('en-US'):'0';}}
    function buildSideTable(title,rows,isBuySide){var h='<div style="border:1px solid #cbd5e1;border-radius:5px;padding:4px;background:#fff;"><div style="font-size:12px;font-weight:bold;margin-bottom:4px;color:'+(isBuySide?'#eb4d4b':'#16a085')+';">'+title+'</div><div class="b-wrap"><table class="b-tbl"><thead><tr><th>名次</th><th>'+(isGovIdx?'股票名稱':'分點名稱')+'</th><th>買進</th><th>賣出</th><th>買賣超</th><th>佔比</th></tr></thead><tbody>';
        if(!rows||rows.length===0){h+='<tr><td colspan="6" style="text-align:center;color:#94a3b8;padding:10px;">查無明細資料</td></tr>';}
        else{for(var i=0;i<rows.length;i++){var r=rows[i],badge=(!isGovIdx&&(r.sys==='官股'||r.sys==='八大官股'))?'<span class="gov-badge">官股</span>':'',cls=isBuySide?'val-up':'val-dn';
            h+='<tr><td>'+(i+1)+'</td><td><b>'+r.name+'</b>'+badge+'</td><td>'+fmtI(r.buy)+'</td><td>'+fmtI(r.sell)+'</td><td class="'+cls+'">'+fmtNet(r.net,isBuySide)+'</td><td>'+(r.ratio||'-')+'</td></tr>';}}
        return h+'</tbody></table></div></div>';
    }
    function renderStats(idx){if(idx<0||idx>=dates.length)return;curIdx=idx;var dStr=dates[curIdx]||'';
        if(isIndex){hdrEl.innerHTML='<b>📊 券商分點買賣超統計（'+dStr+'）</b> ｜ <span style="color:#64748b;">海外市場指數無單一券商分點明細</span>';tblsEl.innerHTML='';pushH();return;}
        var dayObj=(payload.by_date&&payload.by_date[dStr])?payload.by_date[dStr]:null;
        if(isGovIdx){hdrEl.innerHTML='<b>📊 '+titlePrefix+'買賣超個股統計（前50大）</b> ｜ 關注交易日：<b>'+dStr+'</b> <span style="color:#64748b;font-size:11.5px;">（買超紅字＋號、賣超綠字－號；單位：'+unitLbl+'）</span>';
        }else{hdrEl.innerHTML='<b>📊 券商分點買賣超統計</b> ｜ 關注交易日：<b>'+dStr+'</b> <span style="color:#64748b;font-size:11.5px;">（買超紅字＋號、賣超綠字－號；15:00前預設對齊前一交易日）</span>';
        }
        var w1Obj=(dayObj&&dayObj.w1)?dayObj.w1:null;
        var hasW1=Boolean(w1Obj&&((Array.isArray(w1Obj.buy)&&w1Obj.buy.length>0)||(Array.isArray(w1Obj.sell)&&w1Obj.sell.length>0)));
        if(!dayObj||!hasW1){tblsEl.innerHTML='<div class="b-card" style="color:#64748b;font-size:12.5px;padding:12px;">尚無 <b>'+dStr+'</b> 之'+titlePrefix+'統計資料（可能為非交易日或尚未載入該日資料）。</div>';pushH();return;}
        var secs=[{k:'w1',t:'1. 當日買賣超排行'},{k:'w10',t:'2. 近 10 日買賣超排行'},{k:'w20',t:'3. 近 20 日買賣超排行'},{k:'w60',t:'4. 近 60 日買賣超排行'}];
        var h='';
        for(var s=0;s<secs.length;s++){var obj=dayObj[secs[s].k]||{};var rng=obj.range_label?' <span style="font-weight:normal;color:#475569;font-size:11.5px;">（區間：'+obj.range_label+'）</span>':'';
            h+='<div class="b-card"><div class="b-title">'+secs[s].t+rng+'</div>';
            if(secs[s].k==='w60'&&(!obj.buy||obj.buy.length===0)&&(!obj.sell||obj.sell.length===0)&&!isGovIdx){h+='<div style="color:#64748b;font-size:12px;padding:8px 10px;background:#f8fafc;border-radius:4px;border:1px dashed #cbd5e1;">'+MSG_60D_ON_DEMAND+'</div></div>';
            }else{h+='<div class="b-grid">'+buildSideTable('🔴 買超排行（'+unitLbl+'）',obj.buy||[],true)+buildSideTable('🟢 賣超排行（'+unitLbl+'）',obj.sell||[],false)+'</div></div>';
            }
        }
        tblsEl.innerHTML=h;setTimeout(pushH,60);
    }
    window.addEventListener('message',function(ev){var msg=ev.data||{};if(msg.type==='MCHART_SYNC_FOCUS'&&msg.idx>=0)renderStats(msg.idx);});
    renderStats(curIdx);
    })();</script>"""
    return (tpl.replace("__CID__", chart_id)
            .replace("__DATES__", json.dumps(dates_list))
            .replace("__IS_IDX__", "true" if is_index else "false")
            .replace("__IS_GOV_IDX__", "true" if is_gov_idx else "false")
            .replace("__UNIT_LBL__", json.dumps(unit_lbl, ensure_ascii=False))
            .replace("__TITLE_PREFIX__", json.dumps(title_prefix, ensure_ascii=False))
            .replace("__BROKER_JSON__", json.dumps(safe_payload, ensure_ascii=False))
            .replace("__INIT_END__", str(resolved_end))
            )


def get_broker_daily_tab_html(
    df: pd.DataFrame,
    broker_payload: dict = None,
    chart_id: str = "mchart_broker_daily",
    end_idx: int = None,
    disp_days: int = 20,
    is_mobile: bool = False,
    initial_end_idx: int = None,
    is_index: bool = None,
    is_gov_index: bool = None,
    pure_code: str = None
) -> str:
    """
    【修訂說明 2026-12-06】【修改目的與防呆防錯原因】：
    1. 修改目的：
       - 於 `rebuildCustomBrokerOptions()` 建立「指定分點查詢（近 240 日）」下拉選項後，預設自動選中買超第 1 名分點
         （`buyList[0].name`，若無買超資料則安全退回賣超第 1 名或持平第 1 名），使進入「📈 分點日況」子頁籤時無需手動點選下拉，
         立即自動顯示買超第 1 名分點的近 240 日逐日買賣超柱狀圖及累積庫存折線圖。
       - 維持區間買超／賣超分點逐日進出日況圖表前 10 名及固定鎖定最後交易日之近 240 日全分點清單。
    2. 防呆防錯原因：若使用者後續手動點選切換其他分點，仍優先保留 `lastSelectedCustomBroker` 不被重置。
    """
    n_pts = len(df)
    resolved_end = end_idx if end_idx is not None else (initial_end_idx if initial_end_idx is not None else (n_pts - 1))
    dates_list = _extract_dates_list(df)
    if is_index is None:
        is_index = len(dates_list) == 0 or (df['Turnover_Rate'].max() == 0 and df['Foreign_Net'].abs().max() == 0)
    safe_payload = broker_payload if isinstance(broker_payload, dict) else {"by_date": {}}
    is_gov_idx, unit_lbl, title_prefix = _detect_gov_index_unit(
        df, chart_id, bool(is_index), is_gov_index=is_gov_index, pure_code=pure_code
    )

    tpl = COMMON_CSS + BROKER_SHARED_CSS + """
    <div class="frame-root" id="__CID___broker_daily_root">
        <div id="__CID___d_hdr" class="pane-info-bar" style="margin-bottom:6px;"></div>
        <div class="b-card">
            <div class="b-title" id="__CID___d_card_title">區間買賣超統計各前 10 名分點 — 每日買賣超柱狀圖 ＋ 長期累積買賣超折線（庫存折線固定自資料庫首筆起算）</div>
            <div style="display:flex;align-items:center;gap:8px;margin-bottom:6px;flex-wrap:wrap;">
                <label for="__CID___b_sel" style="font-size:12.5px;font-weight:bold;color:#334155;">統計區間天數：</label>
                <select id="__CID___b_sel" style="padding:4px 8px;font-size:13px;border-radius:4px;border:1px solid #94a3b8;font-weight:bold;">
                    <option value="10">近 10 日（含關注交易日）</option>
                    <option value="20" selected>近 20 日（含關注交易日）</option>
                    <option value="60">近 60 日（含關注交易日）</option>
                    <option value="120">近 120 日（含關注交易日）</option>
                    <option value="180">近 180 日（含關注交易日）</option>
                    <option value="240">近 240 日（含關注交易日）</option>
                </select>
                <span id="__CID___custom_brk_box" style="display:none;align-items:center;gap:6px;flex-wrap:wrap;">
                    <label for="__CID___custom_brk_sel" style="font-size:12.5px;font-weight:bold;color:#1d4ed8;">指定分點查詢（近 240 日）：</label>
                    <select id="__CID___custom_brk_sel" style="padding:4px 8px;font-size:13px;border-radius:4px;border:1.5px solid #2563eb;font-weight:bold;color:#0f172a;background:#eff6ff;min-width:210px;"></select>
                </span>
                <span id="__CID___gov_stk_box" style="display:none;align-items:center;gap:6px;flex-wrap:wrap;">
                    <label for="__CID___gov_stk_sel" style="font-size:12.5px;font-weight:bold;color:#1e3a8a;">關注個股（買超前50／賣超前50）：</label>
                    <select id="__CID___gov_stk_sel" style="padding:4px 8px;font-size:13px;border-radius:4px;border:1.5px solid #2563eb;font-weight:bold;color:#0f172a;background:#eff6ff;min-width:210px;"></select>
                </span>
            </div>
            <div id="__CID___custom_brk_wrap" style="display:none;margin-bottom:8px;">
                <div style="font-size:12px;font-weight:bold;color:#1d4ed8;margin-bottom:4px;">🔍 指定分點近 240 日逐日買賣超柱狀圖 ＋ 長期累積庫存折線</div>
                <div id="__CID___custom_brk_chart" class="b-bar-custom"></div>
            </div>
            <div id="__CID___b_warn" style="font-size:12px;color:#d97706;background:#fffbeb;padding:6px 8px;border-radius:4px;border:1px solid #fde68a;margin-bottom:8px;display:none;"></div>
            <div id="__CID___b_bars"></div>
        </div>
    </div>
    <script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script>
    <script>(function(){var dates=__DATES__,isIndex=__IS_IDX__,isGovIdx=__IS_GOV_IDX__,unitLbl=__UNIT_LBL__,titlePrefix=__TITLE_PREFIX__,payload=__BROKER_JSON__,curIdx=__INIT_END__;
    var cfg={responsive:true,staticPlot:true,displayModeBar:false,scrollZoom:false,doubleClick:false};
    var rootEl=document.getElementById('__CID___broker_daily_root'),hdrEl=document.getElementById('__CID___d_hdr'),cardTitleEl=document.getElementById('__CID___d_card_title');
    var selEl=document.getElementById('__CID___b_sel'),govBoxEl=document.getElementById('__CID___gov_stk_box'),govSelEl=document.getElementById('__CID___gov_stk_sel');
    var customBoxEl=document.getElementById('__CID___custom_brk_box'),customSelEl=document.getElementById('__CID___custom_brk_sel');
    var customWrapEl=document.getElementById('__CID___custom_brk_wrap'),customChartEl=document.getElementById('__CID___custom_brk_chart');
    var warnEl=document.getElementById('__CID___b_warn'),barsEl=document.getElementById('__CID___b_bars');
    var lastRenderedW=0,hasRenderedOnce=false,resizeTimer=null,lastSelectedGovStock='',lastSelectedCustomBroker='',hasBuiltCustomOptions=false;
    if(isGovIdx){if(cardTitleEl)cardTitleEl.textContent=titlePrefix+'買賣超前50大個股 — 選定個股 8 家官股行庫每日買賣超柱狀圖 ＋ 累積折線（單位：'+unitLbl+'）';
        if(govBoxEl)govBoxEl.style.display='inline-flex';
    }else if(!isIndex){
        if(customBoxEl)customBoxEl.style.display='inline-flex';
    }
    function getVisibleW(){if(!rootEl)return 0;
        var w=Math.floor(rootEl.getBoundingClientRect().width||rootEl.offsetWidth||document.documentElement.clientWidth||0);
        return w;
    }
    function pushH(){if(!rootEl)return;var h=Math.ceil(rootEl.scrollHeight)+16;if(window.parent&&window.parent!==window)window.parent.postMessage({isStreamlitMessage:true,type:"streamlit:setFrameHeight",height:h},"*");}
    function fmtNet(v,isBuySide){var n=Number(v)||0;if(isBuySide){var a=Math.abs(n);return a>0?'+'+a.toLocaleString('en-US'):'0';}else{var b=Math.abs(n);return b>0?'-'+b.toLocaleString('en-US'):'0';}}
    function fmtSignedNet(v){var n=Number(v)||0;if(n>0)return '+'+n.toLocaleString('en-US');if(n<0)return '-'+Math.abs(n).toLocaleString('en-US');return '0';}
    function hasValidSeries(arr){if(!Array.isArray(arr)||arr.length===0)return false;
        for(var i=0;i<arr.length;i++){if(arr[i]&&Array.isArray(arr[i].dates)&&arr[i].dates.length>0)return true;
        }
        return false;
    }
    function buildAlignedSeries(item,axisDates){var netMap={},cumMap={};
        var rawD=item.dates||[],rawN=item.nets||[],rawC=Array.isArray(item.cum_nets)?item.cum_nets:[];
        var hasCum=(rawC.length===rawD.length&&rawC.length>0);
        var fallbackAcc=0;
        for(var k=0;k<rawD.length;k++){var dt=rawD[k],nv=Number(rawN[k])||0;
            netMap[dt]=nv;
            if(hasCum){cumMap[dt]=Number(rawC[k])||0;}
            else{fallbackAcc+=nv;cumMap[dt]=fallbackAcc;}
        }
        var yVals=[],cumVals=[],lastCum=0,seenAny=false;
        for(var i=0;i<axisDates.length;i++){var d=axisDates[i];
            var yv=Object.prototype.hasOwnProperty.call(netMap,d)?netMap[d]:0;
            yVals.push(yv);
            if(Object.prototype.hasOwnProperty.call(cumMap,d)){lastCum=cumMap[d];seenAny=true;}
            else if(!seenAny&&hasCum){lastCum=Number(rawC[0])||0;}
            cumVals.push(lastCum);
        }
        return{yVals:yVals,cumVals:cumVals,latestCum:lastCum};
    }
    // 【修訂說明 2026-12-05】固定讀取最後交易日之近 240 日全分點清單（不隨關注交易日變動而清空）
    function getFixedCustomBrokerList(){if(payload&&Array.isArray(payload.custom_broker_240d_list)&&payload.custom_broker_240d_list.length>0){return payload.custom_broker_240d_list;}
        var lastDt=(dates&&dates.length>0)?dates[dates.length-1]:'';
        var lastObj=(payload&&payload.by_date&&lastDt)?payload.by_date[lastDt]:null;
        if(lastObj&&Array.isArray(lastObj.custom_broker_240d_list))return lastObj.custom_broker_240d_list;
        return [];
    }
    function rebuildCustomBrokerOptions(){if(!customSelEl)return '';
        var list=getFixedCustomBrokerList();
        var seen={},buyList=[],sellList=[],flatList=[];
        for(var i=0;i<list.length;i++){var item=list[i];
            if(!item||!item.name)continue;
            var nm=String(item.name).trim();
            if(!nm||seen[nm])continue;
            seen[nm]=true;
            var tot=Number(item.total_net)||0;
            if(tot>0)buyList.push(item);
            else if(tot<0)sellList.push(item);
            else flatList.push(item);
        }
        buyList.sort(function(a,b){return (Number(b.total_net)||0)-(Number(a.total_net)||0);});
        sellList.sort(function(a,b){return (Number(a.total_net)||0)-(Number(b.total_net)||0);});
        var totalCnt=buyList.length+sellList.length+flatList.length;
        customSelEl.innerHTML='';
        var defOp=document.createElement('option');
        defOp.value='';
        defOp.textContent=totalCnt>0?'-- 請選擇分點檢視近 240 日明細 ('+totalCnt+'家：買超'+buyList.length+' / 賣超'+sellList.length+') --':'-- 尚無分點明細資料 --';
        customSelEl.appendChild(defOp);
        for(var bIdx=0;bIdx<buyList.length;bIdx++){var bItem=buyList[bIdx],bNm=String(bItem.name).trim();
            var opB=document.createElement('option');
            opB.value=bNm;
            opB.textContent='[買超#'+(bIdx+1)+'] '+bNm+' ('+fmtSignedNet(bItem.total_net)+'張)';
            customSelEl.appendChild(opB);
        }
        for(var sIdx=0;sIdx<sellList.length;sIdx++){var sItem=sellList[sIdx],sNm=String(sItem.name).trim();
            var opS=document.createElement('option');
            opS.value=sNm;
            opS.textContent='[賣超#'+(sIdx+1)+'] '+sNm+' ('+fmtSignedNet(sItem.total_net)+'張)';
            customSelEl.appendChild(opS);
        }
        for(var fIdx=0;fIdx<flatList.length;fIdx++){var fItem=flatList[fIdx],fNm=String(fItem.name).trim();
            var opF=document.createElement('option');
            opF.value=fNm;
            opF.textContent='[持平#'+(fIdx+1)+'] '+fNm+' (0張)';
            customSelEl.appendChild(opF);
        }
        hasBuiltCustomOptions=true;
        var defaultBrk=buyList.length>0?String(buyList[0].name).trim():(sellList.length>0?String(sellList[0].name).trim():(flatList.length>0?String(flatList[0].name).trim():''));
        var chosen=(lastSelectedCustomBroker&&seen[lastSelectedCustomBroker])?lastSelectedCustomBroker:defaultBrk;
        customSelEl.value=chosen;
        lastSelectedCustomBroker=chosen;
        return chosen;
    }
    function renderCustomBroker240d(curW){if(!customWrapEl||!customChartEl)return;
        var selBrk=hasBuiltCustomOptions?(customSelEl?customSelEl.value:''):rebuildCustomBrokerOptions();
        if(!selBrk){customWrapEl.style.display='none';
            return;
        }
        var list=getFixedCustomBrokerList();
        var targetItem=null;
        for(var i=0;i<list.length;i++){if(list[i]&&String(list[i].name||'').trim()===selBrk){targetItem=list[i];break;}
        }
        if(!targetItem||!Array.isArray(targetItem.dates)||targetItem.dates.length===0){customWrapEl.style.display='none';
            return;
        }
        customWrapEl.style.display='block';
        if(typeof Plotly==='undefined')return;
        var boxW=Math.floor(customChartEl.getBoundingClientRect().width||customChartEl.clientWidth||0);
        if(boxW<=0){boxW=Math.max(280,curW-18);}
        var axis240=targetItem.dates;
        var aligned=buildAlignedSeries(targetItem,axis240);
        var yVals=aligned.yVals,cumVals=aligned.cumVals;
        var cols=yVals.map(function(v){return v>=0?'#eb4d4b':'#2ecc71';});
        var step240=Math.max(1,Math.ceil(axis240.length/6)),tVals240=[],tTexts240=[];
        for(var t=0;t<axis240.length;t+=step240){tVals240.push(axis240[t]);tTexts240.push(axis240[t].slice(5));}
        var totStr=fmtSignedNet(targetItem.total_net);
        var cumStr=fmtSignedNet(aligned.latestCum);
        var trBar={x:axis240,y:yVals,type:'bar',marker:{color:cols},hoverinfo:'skip',yaxis:'y'};
        var trLine={x:axis240,y:cumVals,type:'scatter',mode:'lines+markers',line:{color:'#1d4ed8',width:1.8},marker:{size:3.2,color:'#1d4ed8'},hoverinfo:'skip',yaxis:'y2'};
        var lay={width:boxW,height:210,autosize:false,
            title:{text:'<b>'+targetItem.name+' — 近 240 日 (區間:'+totStr+'｜累積:'+cumStr+'張)</b>',font:{size:12.5,color:'#1d4ed8'},x:0.015,xanchor:'left'},
            margin:{l:48,r:48,t:30,b:24},template:'plotly_white',showlegend:false,hovermode:false,dragmode:false,
            xaxis:{type:'category',categoryorder:'array',categoryarray:axis240,range:[-0.5,axis240.length-0.5],fixedrange:true,showgrid:false,tickmode:'array',tickvals:tVals240,ticktext:tTexts240,tickfont:{size:10}},
            yaxis:{fixedrange:true,zeroline:true,zerolinecolor:'#94a3b8',zerolinewidth:1,tickfont:{size:9.5},title:{text:'單日',font:{size:9.5}}},
            yaxis2:{overlaying:'y',side:'right',fixedrange:true,showgrid:false,zeroline:false,tickfont:{size:9.5,color:'#1d4ed8'},title:{text:'累積',font:{size:9.5,color:'#1d4ed8'}}}
        };
        Plotly.newPlot(customChartEl,[trBar,trLine],lay,cfg);
    }
    function rebuildGovStockOptions(wObj){if(!govSelEl)return '';
        var buyRows=(wObj&&Array.isArray(wObj.buy))?wObj.buy.slice(0,50):[];
        var sellRows=(wObj&&Array.isArray(wObj.sell))?wObj.sell.slice(0,50):[];
        var sMap=(wObj&&wObj.stock_8bank_series)?wObj.stock_8bank_series:{};
        var seen={},opts=[];
        for(var i=0;i<buyRows.length;i++){var nm=String(buyRows[i].name||'').trim();
            if(!nm||seen[nm]||!sMap[nm])continue;
            seen[nm]=true;
            opts.push({val:nm,lbl:'[買超#'+(i+1)+'] '+nm+' ('+fmtSignedNet(buyRows[i].net)+'萬)'});
        }
        for(var j=0;j<sellRows.length;j++){var nm2=String(sellRows[j].name||'').trim();
            if(!nm2||seen[nm2]||!sMap[nm2])continue;
            seen[nm2]=true;
            opts.push({val:nm2,lbl:'[賣超#'+(j+1)+'] '+nm2+' ('+fmtSignedNet(sellRows[j].net)+'萬)'});
        }
        govSelEl.innerHTML='';
        for(var k=0;k<opts.length;k++){var op=document.createElement('option');
            op.value=opts[k].val;
            op.textContent=opts[k].lbl;
            govSelEl.appendChild(op);
        }
        if(opts.length===0)return '';
        var targetVal=opts[0].val;
        if(lastSelectedGovStock&&seen[lastSelectedGovStock]){targetVal=lastSelectedGovStock;}
        govSelEl.value=targetVal;
        lastSelectedGovStock=targetVal;
        return targetVal;
    }
    function renderGov8Banks(wObj,axisDates,tVals,tTexts,curW){var selStk=rebuildGovStockOptions(wObj);
        var sMap=(wObj&&wObj.stock_8bank_series)?wObj.stock_8bank_series:{};
        var bankList=(selStk&&sMap[selStk])?sMap[selStk]:[];
        if(!selStk||!Array.isArray(bankList)||bankList.length===0){if(warnEl){warnEl.textContent='尚無此區間八大官股前50大個股之逐日明細，請先於「⚙️ 參數設定 → 加權指數／櫃買指數八大官股維護」點擊「📥 批次增補八大官股交易前30個股」。';warnEl.style.display='block';}
            barsEl.innerHTML='';pushH();return;
        }
        if(warnEl)warnEl.style.display='none';
        var html='<div class="b-grid"><div>';
        for(var i=0;i<4&&i<bankList.length;i++)html+='<div id="__CID___gb_'+i+'" class="b-bar"></div>';
        html+='</div><div>';
        for(var j=4;j<bankList.length;j++)html+='<div id="__CID___gb_'+j+'" class="b-bar"></div>';
        html+='</div></div>';
        barsEl.innerHTML=html;
        for(var idx=0;idx<bankList.length;idx++){(function(divId,item,bIdx){var el=document.getElementById(divId);if(!el||typeof Plotly==='undefined')return;
            var boxW=Math.floor(el.getBoundingClientRect().width||el.clientWidth||0);
            if(boxW<=0){boxW=curW>720?Math.floor((curW-24)/2):Math.max(260,curW-18);}
            var aligned=buildAlignedSeries(item,axisDates);
            var yVals=aligned.yVals,cumVals=aligned.cumVals;
            var cols=yVals.map(function(v){return v>=0?'#eb4d4b':'#2ecc71';});
            var totVal=Number(item.total_net)||0;
            var totStr=fmtSignedNet(totVal);
            var cumStr=fmtSignedNet(aligned.latestCum);
            var trBar={x:axisDates,y:yVals,type:'bar',marker:{color:cols},hoverinfo:'skip',yaxis:'y'};
            var trLine={x:axisDates,y:cumVals,type:'scatter',mode:'lines+markers',line:{color:'#1d4ed8',width:1.8},marker:{size:3.5,color:'#1d4ed8'},hoverinfo:'skip',yaxis:'y2'};
            var lay={width:boxW,height:186,autosize:false,
                title:{text:'<b>'+(bIdx+1)+'. '+item.bank+' — '+selStk+' (區間:'+totStr+'｜累積:'+cumStr+unitLbl+')</b>',font:{size:13.0,color:'#1d4ed8'},x:0.02,xanchor:'left'},
                margin:{l:48,r:48,t:28,b:22},template:'plotly_white',showlegend:false,hovermode:false,dragmode:false,
                xaxis:{type:'category',categoryorder:'array',categoryarray:axisDates,range:[-0.5,axisDates.length-0.5],fixedrange:true,showgrid:false,tickmode:'array',tickvals:tVals,ticktext:tTexts,tickfont:{size:10}},
                yaxis:{fixedrange:true,zeroline:true,zerolinecolor:'#94a3b8',zerolinewidth:1,tickfont:{size:9.5},title:{text:'單日',font:{size:9.5}}},
                yaxis2:{overlaying:'y',side:'right',fixedrange:true,showgrid:false,zeroline:false,tickfont:{size:9.5,color:'#1d4ed8'},title:{text:'累積',font:{size:9.5,color:'#1d4ed8'}}}
            };
            Plotly.newPlot(el,[trBar,trLine],lay,cfg);
        })('__CID___gb_'+idx,bankList[idx],idx);
        }
        setTimeout(pushH,80);
    }
    function renderBars(forceDraw,keepGovSelection){if(!barsEl)return;
        var win=selEl?selEl.value:'20',dStr=dates[curIdx]||'',dayObj=(payload.by_date&&payload.by_date[dStr])?payload.by_date[dStr]:null;
        if(hdrEl){if(isIndex){hdrEl.innerHTML='<b>📈 券商分點逐日進出日況（'+dStr+'）</b> ｜ <span style="color:#64748b;">海外市場指數無單一券商分點明細</span>';}
            else if(isGovIdx){hdrEl.innerHTML='<b>📈 '+titlePrefix+'逐日進出日況</b> ｜ 關注交易日：<b>'+dStr+'</b> <span style="color:#64748b;font-size:11.5px;">（柱狀：單日買賣超；<span style="color:#1d4ed8;font-weight:bold;">藍線</span>：自資料庫首筆起算累積庫存水位，單位：'+unitLbl+'）</span>';}
            else{hdrEl.innerHTML='<b>📈 券商分點逐日進出日況</b> ｜ 關注交易日：<b>'+dStr+'</b> <span style="color:#64748b;font-size:11.5px;">（柱狀：單日買賣超；<span style="color:#1d4ed8;font-weight:bold;">藍線</span>：自資料庫首筆起算累積買賣超庫存）</span>';}
        }
        var curW=getVisibleW();
        if(curW<=0&&!forceDraw){return;}
        lastRenderedW=curW;
        hasRenderedOnce=true;
        if(isIndex){if(warnEl)warnEl.style.display='none';if(customWrapEl)customWrapEl.style.display='none';barsEl.innerHTML='<div style="color:#94a3b8;font-size:12px;padding:8px;">海外市場指數無單一券商分點逐日明細資料。</div>';pushH();return;}
        if(isGovIdx){if(customWrapEl)customWrapEl.style.display='none';
            if(!dayObj){if(govSelEl)govSelEl.innerHTML='';
                if(warnEl){warnEl.textContent='尚無 '+dStr+' 之'+titlePrefix+'逐日明細資料。';warnEl.style.display='block';}
                barsEl.innerHTML='';pushH();return;
            }
            var nWinG=parseInt(win,10)||20,startIdxG=Math.max(0,curIdx-nWinG+1);
            var axisDatesG=dates.slice(startIdxG,curIdx+1);
            var stepG=Math.max(1,Math.ceil(axisDatesG.length/5)),tValsG=[],tTextsG=[];
            for(var tg=0;tg<axisDatesG.length;tg+=stepG){tValsG.push(axisDatesG[tg]);tTextsG.push(axisDatesG[tg].slice(5));}
            var wObjG=dayObj['w'+win]||{};
            renderGov8Banks(wObjG,axisDatesG,tValsG,tTextsG,curW);
            return;
        }
        // 個股分點：指定分點查詢固定鎖定最後一個交易日之近 240 日，不隨關注交易日變動而清空
        renderCustomBroker240d(curW);
        if(!dayObj){if(warnEl){warnEl.textContent='尚無 '+dStr+' 之'+titlePrefix+'逐日明細資料。';warnEl.style.display='block';}
            barsEl.innerHTML='';pushH();return;
        }
        var nWin=parseInt(win,10)||20,startIdx=Math.max(0,curIdx-nWin+1);
        var axisDates=dates.slice(startIdx,curIdx+1);
        var step=Math.max(1,Math.ceil(axisDates.length/5)),tVals=[],tTexts=[];
        for(var t=0;t<axisDates.length;t+=step){tVals.push(axisDates[t]);tTexts.push(axisDates[t].slice(5));}
        var wObj=dayObj['w'+win]||{};
        var bSer=(wObj.top5_buy_series||[]).slice(0,10),sSer=(wObj.top5_sell_series||[]).slice(0,10);
        if(!hasValidSeries(bSer)&&!hasValidSeries(sSer)){if(warnEl){warnEl.textContent='尚無 '+dStr+' 近 '+nWin+' 日逐日進出明細（資料庫累積交易日尚不足，可於「⚙️ 參數設定 → 全市場個股分點統計與日況批次維護」增補後檢視）。';warnEl.style.display='block';}
            barsEl.innerHTML='';pushH();return;
        }
        if(warnEl)warnEl.style.display='none';
        var html='<div class="b-grid"><div><div style="font-size:12px;font-weight:bold;color:#eb4d4b;margin-bottom:4px;">🔴 區間買超前 10 名逐日進出（柱狀:單日｜藍線:累積庫存）</div>';
        for(var i=0;i<bSer.length;i++)html+='<div id="__CID___bb_'+i+'" class="b-bar"></div>';
        html+='</div><div><div style="font-size:12px;font-weight:bold;color:#16a085;margin-bottom:4px;">🟢 區間賣超前 10 名逐日進出（柱狀:單日｜藍線:累積庫存）</div>';
        for(var j=0;j<sSer.length;j++)html+='<div id="__CID___sb_'+j+'" class="b-bar"></div>';
        html+='</div></div>';barsEl.innerHTML=html;
        function drawMini(divId,item,rank,isBuySide){var el=document.getElementById(divId);if(!el||typeof Plotly==='undefined')return;
            var boxW=Math.floor(el.getBoundingClientRect().width||el.clientWidth||0);
            if(boxW<=0){boxW=curW>720?Math.floor((curW-24)/2):Math.max(260,curW-18);}
            var aligned=buildAlignedSeries(item,axisDates);
            var yVals=aligned.yVals,cumVals=aligned.cumVals;
            var cols=yVals.map(function(v){return v>=0?'#eb4d4b':'#2ecc71';});
            var totStr=fmtNet(item.total_net,isBuySide);
            var cumStr=fmtSignedNet(aligned.latestCum);
            var trBar={x:axisDates,y:yVals,type:'bar',marker:{color:cols},hoverinfo:'skip',yaxis:'y'};
            var trLine={x:axisDates,y:cumVals,type:'scatter',mode:'lines+markers',line:{color:'#1d4ed8',width:1.8},marker:{size:3.5,color:'#1d4ed8'},hoverinfo:'skip',yaxis:'y2'};
            var lay={width:boxW,height:186,autosize:false,
                title:{text:'<b>'+rank+'. '+item.name+' (區間:'+totStr+'｜累積:'+cumStr+'張)</b>',font:{size:12},x:0.02,xanchor:'left'},
                margin:{l:46,r:46,t:28,b:22},template:'plotly_white',showlegend:false,hovermode:false,dragmode:false,
                xaxis:{type:'category',categoryorder:'array',categoryarray:axisDates,range:[-0.5,axisDates.length-0.5],fixedrange:true,showgrid:false,tickmode:'array',tickvals:tVals,ticktext:tTexts,tickfont:{size:10}},
                yaxis:{fixedrange:true,zeroline:true,zerolinecolor:'#94a3b8',zerolinewidth:1,tickfont:{size:9.5},title:{text:'單日',font:{size:9.5}}},
                yaxis2:{overlaying:'y',side:'right',fixedrange:true,showgrid:false,zeroline:false,tickfont:{size:9.5,color:'#1d4ed8'},title:{text:'累積',font:{size:9.5,color:'#1d4ed8'}}}
            };
            Plotly.newPlot(el,[trBar,trLine],lay,cfg);
        }
        for(var i=0;i<bSer.length;i++)drawMini('__CID___bb_'+i,bSer[i],i+1,true);
        for(var j=0;j<sSer.length;j++)drawMini('__CID___sb_'+j,sSer[j],j+1,false);
        setTimeout(pushH,80);
    }
    if(selEl)selEl.addEventListener('change',function(){renderBars(true,true);});
    if(govSelEl)govSelEl.addEventListener('change',function(){lastSelectedGovStock=govSelEl.value||'';renderBars(true,true);});
    if(customSelEl)customSelEl.addEventListener('change',function(){lastSelectedCustomBroker=customSelEl.value||'';renderCustomBroker240d(getVisibleW());setTimeout(pushH,60);});
    window.addEventListener('message',function(ev){var msg=ev.data||{};if(msg.type==='MCHART_SYNC_FOCUS'&&msg.idx>=0){curIdx=msg.idx;renderBars(false,true);}});
    if(typeof IntersectionObserver!=='undefined'&&rootEl){new IntersectionObserver(function(entries){for(var i=0;i<entries.length;i++){if(entries[i].isIntersecting){var wNow=getVisibleW();if(wNow>0&&(!hasRenderedOnce||Math.abs(wNow-lastRenderedW)>20)){renderBars(true,true);}}}},{threshold:0.05}).observe(rootEl);
    }
    if(typeof ResizeObserver!=='undefined'&&rootEl){new ResizeObserver(function(){var wNow=getVisibleW();if(wNow>0&&(!hasRenderedOnce||Math.abs(wNow-lastRenderedW)>20)){clearTimeout(resizeTimer);resizeTimer=setTimeout(function(){renderBars(true,true);},60);}}).observe(rootEl);
    }
    renderBars(false,false);
    setTimeout(function(){if(!hasRenderedOnce||lastRenderedW<=0)renderBars(true,true);},200);
    })();</script>"""
    return (tpl.replace("__CID__", chart_id)
            .replace("__DATES__", json.dumps(dates_list))
            .replace("__IS_IDX__", "true" if is_index else "false")
            .replace("__IS_GOV_IDX__", "true" if is_gov_idx else "false")
            .replace("__UNIT_LBL__", json.dumps(unit_lbl, ensure_ascii=False))
            .replace("__TITLE_PREFIX__", json.dumps(title_prefix, ensure_ascii=False))
            .replace("__BROKER_JSON__", json.dumps(safe_payload, ensure_ascii=False))
            .replace("__INIT_END__", str(resolved_end))
            )


def get_broker_tab_html(
    df: pd.DataFrame,
    broker_payload: dict = None,
    chart_id: str = "mchart_broker",
    end_idx: int = None,
    disp_days: int = 20,
    is_mobile: bool = False,
    initial_end_idx: int = None,
    is_index: bool = None,
    is_gov_index: bool = None,
    pure_code: str = None
) -> str:
    """保留向後相容：若外部舊模組仍呼叫 get_broker_tab_html，回傳分點統計與分點日況垂直組合畫面"""
    stats_html = get_broker_stats_tab_html(
        df=df,
        broker_payload=broker_payload,
        chart_id=f"{chart_id}_s",
        end_idx=end_idx,
        disp_days=disp_days,
        is_mobile=is_mobile,
        initial_end_idx=initial_end_idx,
        is_index=is_index,
        is_gov_index=is_gov_index,
        pure_code=pure_code
    )
    daily_html = get_broker_daily_tab_html(
        df=df,
        broker_payload=broker_payload,
        chart_id=f"{chart_id}_d",
        end_idx=end_idx,
        disp_days=disp_days,
        is_mobile=is_mobile,
        initial_end_idx=initial_end_idx,
        is_index=is_index,
        is_gov_index=is_gov_index,
        pure_code=pure_code
    )
    return stats_html + "\n" + daily_html

## EOF frnt_broker.py
