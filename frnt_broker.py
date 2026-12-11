"""
frnt_broker.py - 前端分點雙頁籤（📊 分點統計 與 📈 分點日況）HTML/CSS/JS 渲染模組
(自 frontend.py 依邏輯職責拆分，維持既有買超/賣超前10名排行榜、前10大買超/賣超分點逐日柱狀圖與雙Y軸累積折線、
指定分點近240日自選查詢及大盤加權/櫃買八大官股個股8行庫日況交互；支援換股加速模式與完整交易日軸對齊補零渲染，
確保所有前10大買賣超分點之日柱狀圖橫軸起訖日期與柱寬完全一致)
版本: 202612120554
"""
import json
import pandas as pd

MODULE_NAME = "frnt_broker"
MODULE_VERSION = "202612120554"

COMMON_CSS = r"""
<style>
  * { box-sizing: border-box; -webkit-tap-highlight-color: transparent; }
  html, body { margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #ffffff; color: #1e293b; overflow-x: hidden; width: 100%; }
  .frame-root { width: 100%; padding: 0; position: relative; }
  .pane-info-bar {
    font-size: 12px; line-height: 1.48; padding: 5px 8px;
    background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 5px;
    color: #1e293b; font-weight: 500; word-break: break-word;
  }
  .pane-info-bar span.val-up { color: #e74c3c; font-weight: 700; }
  .pane-info-bar span.val-dn { color: #2ecc71; font-weight: 700; }
  .pane-info-bar span.tag-lbl { color: #475569; font-weight: 700; margin-right: 3px; }
  .touch-plot-box { position: relative; width: 100%; touch-action: pan-y; user-select: none; -webkit-user-select: none; }
  .sync-crosshair-line {
    position: absolute; top: 0; bottom: 0; width: 1px;
    background: rgba(15, 23, 42, 0.55); pointer-events: none; display: none; z-index: 25;
  }
  .sync-price-line {
    position: absolute; left: 0; right: 0; height: 1px;
    border-top: 1px dashed rgba(37, 99, 235, 0.72); pointer-events: none; display: none; z-index: 24;
  }
</style>
"""

BROKER_SHARED_CSS = COMMON_CSS + r"""
<style>
  .broker-panel { font-size: 12px; color: #1e293b; padding: 2px 0; }
  .broker-header { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 6px; padding: 6px 8px; background: #f1f5f9; border: 1px solid #cbd5e1; border-radius: 6px; margin-bottom: 6px; }
  .broker-title { font-weight: 700; font-size: 13px; color: #0f172a; }
  .broker-select { padding: 4px 8px; font-size: 12px; font-weight: 600; border: 1px solid #94a3b8; border-radius: 5px; background: #fff; color: #0f172a; cursor: pointer; }
  .broker-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
  @media (max-width: 640px) { .broker-grid { grid-template-columns: 1fr; } }
  .broker-card { border: 1px solid #e2e8f0; border-radius: 6px; overflow: hidden; background: #fff; }
  .broker-card-hdr-buy { background: #fef2f2; color: #b91c1c; font-weight: 700; padding: 5px 8px; border-bottom: 1px solid #fecaca; font-size: 12px; }
  .broker-card-hdr-sell { background: #f0fdf4; color: #15803d; font-weight: 700; padding: 5px 8px; border-bottom: 1px solid #bbf7d0; font-size: 12px; }
  .broker-tbl { width: 100%; border-collapse: collapse; font-size: 11.5px; }
  .broker-tbl th { background: #f8fafc; color: #475569; font-weight: 600; padding: 4px 5px; border-bottom: 1px solid #e2e8f0; text-align: right; white-space: nowrap; }
  .broker-tbl th:first-child, .broker-tbl td:first-child { text-align: left; }
  .broker-tbl td { padding: 4px 5px; border-bottom: 1px solid #f1f5f9; text-align: right; white-space: nowrap; }
  .broker-tbl tr:last-child td { border-bottom: none; }
  .net-buy { color: #dc2626; font-weight: 700; }
  .net-sell { color: #16a34a; font-weight: 700; }
  .sys-tag { font-size: 10px; padding: 1px 4px; border-radius: 3px; background: #e2e8f0; color: #334155; margin-left: 3px; }
  .broker-empty { padding: 16px; text-align: center; color: #64748b; background: #f8fafc; border: 1px dashed #cbd5e1; border-radius: 6px; font-size: 12px; line-height: 1.6; }
  .daily-chart-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
  @media (max-width: 640px) { .daily-chart-grid { grid-template-columns: 1fr; } }
  .daily-chart-box { border: 1px solid #e2e8f0; border-radius: 6px; padding: 4px 6px; background: #fff; }
  .daily-chart-title { font-size: 11.5px; font-weight: 700; margin-bottom: 2px; display: flex; justify-content: space-between; align-items: center; }
  .bank8-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 6px; margin-top: 4px; }
  @media (max-width: 900px) { .bank8-grid { grid-template-columns: repeat(2, 1fr); } }
  @media (max-width: 520px) { .bank8-grid { grid-template-columns: 1fr; } }
  .bank8-box { border: 1px solid #e2e8f0; border-radius: 5px; padding: 3px 5px; background: #fff; }
  .bank8-title { font-size: 11px; font-weight: 700; margin-bottom: 2px; display: flex; justify-content: space-between; align-items: center; }
  .custom-broker-box { border: 1px solid #93c5fd; border-radius: 6px; padding: 6px 8px; background: #eff6ff; margin-bottom: 8px; }
  .custom-broker-hdr { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 6px; margin-bottom: 4px; }
  .custom-broker-lbl { font-size: 12px; font-weight: 700; color: #1e3a8a; }
</style>
"""


def _extract_dates_list(df: pd.DataFrame) -> list:
    if 'Date' in df.columns:
        return pd.to_datetime(df['Date']).dt.strftime('%Y-%m-%d').tolist()
    return pd.to_datetime(df.index).strftime('%Y-%m-%d').tolist()


def _detect_gov_index_unit(pure_code: str, is_gov_index: bool) -> tuple:
    code_up = str(pure_code or "").strip().upper()
    is_gov = bool(is_gov_index or code_up in ("^TWII", "^TWOII"))
    unit_lbl = "萬元" if is_gov else "張"
    entity_lbl = "八大官股買賣超個股" if is_gov else "券商分點"
    name_col_lbl = "股票名稱" if is_gov else "分點名稱"
    return is_gov, unit_lbl, entity_lbl, name_col_lbl


def get_broker_stats_tab_html(
    df: pd.DataFrame,
    chart_id: str,
    broker_payload: dict,
    initial_end_idx: int = None,
    is_index: bool = False,
    is_gov_index: bool = False,
    pure_code: str = ""
) -> str:
    """
    【修訂說明 2026-12-12 v202612120554】【修改目的與防呆防錯原因】：
    1. 修改目的：維持既有「📊 券商分點統計」與大盤／櫃買「📅 單日八大官股買賣超個股統計」完整排行榜渲染邏輯。
    2. 防呆防錯原因：持續避免 `¤` 連寫字元以防瀏覽器貼入 GitHub 時轉碼成 `¤`。
    """
    n_pts = len(df)
    end_idx = n_pts - 1 if initial_end_idx is None else initial_end_idx
    dates_list = _extract_dates_list(df)
    b_data = broker_payload if isinstance(broker_payload, dict) else {"by_date": {}}
    is_gov, unit_lbl, entity_lbl, name_col_lbl = _detect_gov_index_unit(pure_code, is_gov_index)
    tpl = BROKER_SHARED_CSS + r"""
<div class="frame-root" id="__CID___bstats_root">
  <div id="__CID___bstats_wrap" class="broker-panel">正在載入分點統計...</div>
</div>
<script>(function(){
  var dates=__DATES__,bPayload=__BROKER_JSON__,isIdx=__IS_IDX__,isGov=__IS_GOV__,unitLbl=__UNIT_LBL__,entityLbl=__ENTITY_LBL__,nameColLbl=__NAME_COL_LBL__;
  var totalPoints=dates.length,initEnd=__INIT_END__,currentFocusIdx=initEnd,currentWin='1';
  var wrapEl=document.getElementById('__CID___bstats_wrap');
  function escHtml(s){return String(s==null?'':s).replace(/&/g,'&').replace(/</g,'<').replace(/>/g,'>').replace(/\x22/g,'"');}
  function fmtInt(v){var n=Number(v);if(isNaN(n))return '0';return Math.round(n).toLocaleString('en-US');}
  function getFocusDateStr(idx){
    if(idx<0)return '';
    if(idx>=totalPoints)return '';
    return dates[idx]||'';
  }
  function pushHeight(){
    if(window.parent && window.parent!==window){
      var h=Math.max(360,document.body.scrollHeight+12);
      window.parent.postMessage({isStreamlitMessage:true,type:"streamlit:setFrameHeight",height:h},"*");
    }
  }
  function resolveDayData(idx){
    var byDate=(bPayload && bPayload.by_date)?bPayload.by_date:{};
    var dStr=getFocusDateStr(idx);
    if(dStr && byDate[dStr])return{date:dStr,data:byDate[dStr],exact:true};
    var avail=Object.keys(byDate).sort();if(avail.length===0)return{date:dStr,data:null,exact:false};
    var best=avail[0];for(var i=0;i<avail.length;i++){if(avail[i]<=dStr)best=avail[i];else break;}
    return{date:best,data:byDate[best],exact:(best===dStr)};
  }
  function buildTableHtml(rows,isBuy){
    if(!rows || rows.length===0)return '<div style="padding:10px;color:#64748b;text-align:center;">無資料</div>';
    var h='<table class="broker-tbl"><thead><tr><th>#</th><th>'+escHtml(nameColLbl)+'</th><th>買進</th><th>賣出</th><th>買賣超('+escHtml(unitLbl)+')</th><th>佔比</th></tr></thead><tbody>';
    for(var i=0;i<rows.length;i++){
      var r=rows[i],netV=Number(r.net)||0,cls=isBuy?'net-buy':'net-sell';
      var sysBadge=r.sys?'<span class="sys-tag">'+escHtml(r.sys)+'</span>':'';
      h+='<tr><td>'+(i+1)+'</td><td><b>'+escHtml(r.name)+'</b>'+sysBadge+'</td><td>'+fmtInt(r.buy)+'</td><td>'+fmtInt(r.sell)+'</td><td class="'+cls+'">'+(netV>0?'+':'')+fmtInt(netV)+'</td><td>'+escHtml(r.ratio||'-')+'</td></tr>';
    }
    return h+'</tbody></table>';
  }
  function render(){
    if(!wrapEl)return;
    if(isIdx && !isGov){wrapEl.innerHTML='<div class="broker-empty">ℹ️ 國際／無官股明細指數無券商分點統計資料。</div>';pushHeight();return;}
    var focusDate=getFocusDateStr(currentFocusIdx);
    var res=resolveDayData(currentFocusIdx);
    if(!res.data){
      wrapEl.innerHTML='<div class="broker-empty">尚無 <b>'+escHtml(focusDate)+'</b> 之'+escHtml(entityLbl)+'統計資料。<br>（請於「⚙️ 參數設定」執行批次增補或重新整理後檢視）</div>';
      pushHeight();return;
    }
    var dayObj=res.data,wKey='w'+currentWin,wObj=dayObj[wKey]||dayObj['w1']||{};
    var rngTxt=wObj.range_label||res.date;
    var noteHtml=(!res.exact && focusDate)?' <span style="color:#b45309;font-size:11px;">(關注日 '+escHtml(focusDate)+' 尚無資料，顯示最近交易日 '+escHtml(res.date)+')</span>':'';
    var html='<div class="broker-header"><div class="broker-title">📊 '+escHtml(entityLbl)+'統計（'+escHtml(rngTxt)+'）'+noteHtml+'</div>';
    html+='<div><label style="font-size:11.5px;color:#475569;margin-right:4px;">統計區間：</label><select id="__CID___bstats_win" class="broker-select">';
    html+='<option value="1"'+(currentWin==='1'?' selected':'')+'>1日 (當日)</option>';
    html+='<option value="10"'+(currentWin==='10'?' selected':'')+'>近 10 日</option>';
    html+='<option value="20"'+(currentWin==='20'?' selected':'')+'>近 20 日</option>';
    html+='<option value="60"'+(currentWin==='60'?' selected':'')+'>近 60 日 (含大戶趨勢參考)</option></select></div></div>';
    html+='<div class="broker-grid">';
    html+='<div class="broker-card"><div class="broker-card-hdr-buy">🔴 買超前 '+(isGov?'30':'10')+' 名（'+escHtml(unitLbl)+'）</div>'+buildTableHtml(wObj.buy,true)+'</div>';
    html+='<div class="broker-card"><div class="broker-card-hdr-sell">🟢 賣超前 '+(isGov?'30':'10')+' 名（'+escHtml(unitLbl)+'）</div>'+buildTableHtml(wObj.sell,false)+'</div>';
    html+='</div>';

    if(isGov){
      var d1Obj=dayObj['w1']||{};
      var d1Lbl=d1Obj.range_label||res.date;
      html+='<div style="margin-top:12px;border-top:2px solid #cbd5e1;padding-top:10px;">';
      html+='<div class="broker-header" style="background:#eff6ff;border-color:#93c5fd;">';
      html+='<div class="broker-title" style="color:#1e3a8a;">📅 單日八大官股買賣超個股統計（僅顯示關注交易日：'+escHtml(d1Lbl)+'）'+noteHtml+'</div>';
      html+='<div style="font-size:11px;color:#1d4ed8;font-weight:600;">固定單日明細（不受上方區間選單影響）</div></div>';
      html+='<div class="broker-grid">';
      html+='<div class="broker-card"><div class="broker-card-hdr-buy">🔴 單日買超前 30 名（萬元）</div>'+buildTableHtml(d1Obj.buy,true)+'</div>';
      html+='<div class="broker-card"><div class="broker-card-hdr-sell">🟢 單日賣超前 30 名（萬元）</div>'+buildTableHtml(d1Obj.sell,false)+'</div>';
      html+='</div></div>';
    }

    wrapEl.innerHTML=html;
    var selEl=document.getElementById('__CID___bstats_win');
    if(selEl){
      selEl.addEventListener('change',function(){currentWin=this.value;render();});
    }
    pushHeight();
  }
  render();
  window.addEventListener('message',function(ev){
    var msg=ev.data||{};
    if(msg.type==='MCHART_SYNC_FOCUS' && typeof msg.idx==='number' && msg.idx>=0 && msg.idx<totalPoints){
      if(currentFocusIdx!==msg.idx){currentFocusIdx=msg.idx;render();}
    }
  });
})();</script>"""
    return (
        tpl.replace("__CID__", chart_id)
        .replace("__DATES__", json.dumps(dates_list))
        .replace("__BROKER_JSON__", json.dumps(b_data, ensure_ascii=False))
        .replace("__IS_IDX__", "true" if is_index else "false")
        .replace("__IS_GOV__", "true" if is_gov else "false")
        .replace("__UNIT_LBL__", json.dumps(unit_lbl, ensure_ascii=False))
        .replace("__ENTITY_LBL__", json.dumps(entity_lbl, ensure_ascii=False))
        .replace("__NAME_COL_LBL__", json.dumps(name_col_lbl, ensure_ascii=False))
        .replace("__INIT_END__", str(end_idx))
    )


def get_broker_daily_tab_html(
    df: pd.DataFrame,
    chart_id: str,
    broker_payload: dict,
    initial_end_idx: int = None,
    is_index: bool = False,
    is_gov_index: bool = False,
    pure_code: str = ""
) -> str:
    """
    【修訂說明 2026-12-12 v202612120554】【修改目的與防呆防錯原因】：
    1. 修改目的：新增 `getWindowTradeDates(endDateStr, winDays)` 與 `alignSeriesToWindowDates(itemObj, winDates)`，
       將「前 10 大買超／賣超分點逐日買賣超與累積走勢」之橫軸統一對齊為完整統計區間交易日（如近 20 日固定 20 個交易日），
       無進出之交易日自動補 `0`（累積折線則沿用前一交易日水位保持水平連續），徹底解決僅 1～2 天有交易的分點柱狀圖被 Plotly 拉成超寬突兀方塊的問題。
    2. 防呆防錯原因：若某日僅有部分交易日資料（如未經全歷史動態重建之預存序列），仍精準保留每一筆實際進出張數並於無成交日補 `0`，不改動原始數據總和。
    """
    n_pts = len(df)
    end_idx = n_pts - 1 if initial_end_idx is None else initial_end_idx
    dates_list = _extract_dates_list(df)
    b_data = broker_payload if isinstance(broker_payload, dict) else {"by_date": {}, "custom_broker_240d_list": []}
    is_gov, unit_lbl, entity_lbl, _ = _detect_gov_index_unit(pure_code, is_gov_index)
    tpl = BROKER_SHARED_CSS + r"""
<div class="frame-root" id="__CID___bdaily_root">
  <div id="__CID___bdaily_wrap" class="broker-panel">正在載入分點日況...</div>
</div>
<script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script>
<script>(function(){
  var dates=__DATES__,bPayload=__BROKER_JSON__,isIdx=__IS_IDX__,isGov=__IS_GOV__,unitLbl=__UNIT_LBL__,entityLbl=__ENTITY_LBL__;
  var totalPoints=dates.length,initEnd=__INIT_END__,currentFocusIdx=initEnd,currentWin='20';
  var selectedGovStock='',selectedCustomBroker='';
  var wrapEl=document.getElementById('__CID___bdaily_wrap');
  var allDailyLoaded=Boolean(bPayload && bPayload.all_daily_loaded);
  var latestDailyDate=String((bPayload && bPayload.latest_daily_date)||'');
  var fixedCustom240List=(bPayload && Array.isArray(bPayload.custom_broker_240d_list))?bPayload.custom_broker_240d_list:[];
  function escHtml(s){return String(s==null?'':s).replace(/&/g,'&').replace(/</g,'<').replace(/>/g,'>').replace(/\x22/g,'"');}
  function fmtInt(v){var n=Number(v);if(isNaN(n))return '0';return Math.round(n).toLocaleString('en-US');}
  function fmtFloat(v){var n=Number(v);if(isNaN(n))return '0';return (Math.round(n*10)/10).toLocaleString('en-US');}
  function getFocusDateStr(idx){
    if(idx<0)return '';
    if(idx>=totalPoints)return '';
    return dates[idx]||'';
  }
  function pushHeight(){
    if(window.parent && window.parent!==window){
      var h=Math.max(420,document.body.scrollHeight+16);
      window.parent.postMessage({isStreamlitMessage:true,type:"streamlit:setFrameHeight",height:h},"*");
    }
  }
  function resolveDayData(idx){
    var byDate=(bPayload && bPayload.by_date)?bPayload.by_date:{};
    var dStr=getFocusDateStr(idx);
    if(dStr && byDate[dStr])return{date:dStr,data:byDate[dStr],exact:true};
    var avail=Object.keys(byDate).sort();if(avail.length===0)return{date:dStr,data:null,exact:false};
    var best=avail[0];for(var i=0;i<avail.length;i++){if(avail[i]<=dStr)best=avail[i];else break;}
    return{date:best,data:byDate[best],exact:(best===dStr)};
  }
  function getWindowTradeDates(endDateStr,winDays){
    var wNum=Math.max(1,parseInt(winDays,10)||20);
    if(!Array.isArray(dates) || dates.length===0)return [];
    var endPos=dates.length-1;
    if(endDateStr){
      for(var i=dates.length-1;i>=0;i--){
        if(dates[i]<=endDateStr){endPos=i;break;}
      }
    }
    var startPos=Math.max(0,endPos-wNum+1);
    return dates.slice(startPos,endPos+1);
  }
  function alignSeriesToWindowDates(itemObj,winDates){
    var rawDates=(itemObj && Array.isArray(itemObj.dates))?itemObj.dates:[];
    var rawNets=(itemObj && Array.isArray(itemObj.nets))?itemObj.nets:[];
    var rawCum=(itemObj && Array.isArray(itemObj.cum_nets))?itemObj.cum_nets:[];
    if(!Array.isArray(winDates) || winDates.length===0){
      return {dates:rawDates,nets:rawNets,cum_nets:rawCum};
    }
    if(rawDates.length===winDates.length && rawDates[0]===winDates[0] && rawDates[rawDates.length-1]===winDates[winDates.length-1]){
      return {dates:rawDates,nets:rawNets,cum_nets:rawCum};
    }
    var netMap={},cumMap={};
    var hasCum=(rawCum.length===rawDates.length && rawCum.length>0);
    for(var i=0;i<rawDates.length;i++){
      var dt=String(rawDates[i]||'').slice(0,10);
      if(!dt)continue;
      netMap[dt]=Number(rawNets[i])||0;
      if(hasCum)cumMap[dt]=Number(rawCum[i])||0;
    }
    var runningCum=0;
    if(hasCum){
      var firstRawDt=String(rawDates[0]||'').slice(0,10);
      var firstRawCum=Number(rawCum[0])||0;
      var firstRawNet=Number(rawNets[0])||0;
      runningCum=firstRawCum-firstRawNet;
      for(var j=0;j<rawDates.length;j++){
        var rdt=String(rawDates[j]||'').slice(0,10);
        if(rdt && rdt<winDates[0]){
          runningCum=Number(rawCum[j])||0;
        }
      }
      if(firstRawDt && firstRawDt>=winDates[0]){
        runningCum=firstRawCum-firstRawNet;
      }
    }
    var alignedNets=[],alignedCum=[];
    for(var k=0;k<winDates.length;k++){
      var wdt=winDates[k];
      var nv=Object.prototype.hasOwnProperty.call(netMap,wdt)?netMap[wdt]:0;
      alignedNets.push(nv);
      if(hasCum){
        if(Object.prototype.hasOwnProperty.call(cumMap,wdt)){
          runningCum=cumMap[wdt];
        }else{
          runningCum+=nv;
        }
        alignedCum.push(runningCum);
      }
    }
    return {dates:winDates,nets:alignedNets,cum_nets:(hasCum?alignedCum:[])};
  }
  function plotDualBarAndCumLine(divId,dArr,nArr,cumArr,yUnit){
    var el=document.getElementById(divId);
    if(!el || typeof Plotly==='undefined')return;
    var barColors=(nArr||[]).map(function(v){return Number(v)>=0?'#dc2626':'#16a34a';});
    var traces=[{
      type:'bar',x:dArr,y:nArr,name:'單日('+yUnit+')',
      marker:{color:barColors},yaxis:'y',
      hovertemplate:'%{x}<br>單日: %{y:,} '+yUnit+'<extra></extra>'
    }];
    var hasCum=(Array.isArray(cumArr) && cumArr.length===dArr.length && cumArr.length>0);
    if(hasCum){
      traces.push({
        type:'scatter',mode:'lines+markers',x:dArr,y:cumArr,name:'累積('+yUnit+')',
        line:{color:'#2563eb',width:1.8},marker:{size:3.5,color:'#1d4ed8'},yaxis:'y2',
        hovertemplate:'%{x}<br>累積水位: %{y:,} '+yUnit+'<extra></extra>'
      });
    }
    var layout={
      margin:{l:42,r:(hasCum?46:8),t:8,b:26},
      paper_bgcolor:'#ffffff',plot_bgcolor:'#ffffff',
      showlegend:hasCum,
      legend:{orientation:'h',x:0,y:1.15,font:{size:9.5,color:'#334155'},bgcolor:'rgba(255,255,255,0.7)'},
      xaxis:{type:'category',tickfont:{size:9,color:'#64748b'},nticks:5,fixedrange:true},
      yaxis:{title:{text:yUnit,font:{size:9,color:'#64748b'}},tickfont:{size:9,color:'#64748b'},zeroline:true,zerolinecolor:'#94a3b8',gridcolor:'#f1f5f9',fixedrange:true},
      dragmode:false
    };
    if(hasCum){
      layout.yaxis2={
        title:{text:'累積',font:{size:9,color:'#2563eb'}},
        tickfont:{size:9,color:'#2563eb'},
        overlaying:'y',side:'right',showgrid:false,zeroline:false,fixedrange:true
      };
    }
    Plotly.newPlot(el,traces,layout,{displayModeBar:false,staticPlot:false,responsive:true});
  }
  function render(){
    if(!wrapEl)return;
    if(isIdx && !isGov){wrapEl.innerHTML='<div class="broker-empty">ℹ️ 國際／無官股明細指數無券商分點日況資料。</div>';pushHeight();return;}
    var focusDate=getFocusDateStr(currentFocusIdx);
    var res=resolveDayData(currentFocusIdx);
    if(!res.data){
      wrapEl.innerHTML='<div class="broker-empty">尚無 <b>'+escHtml(focusDate)+'</b> 之'+escHtml(entityLbl)+'日況資料。</div>';
      pushHeight();return;
    }
    var dayObj=res.data,wKey='w'+currentWin,wObj=dayObj[wKey]||dayObj['w20']||dayObj['w10']||{};
    var rngTxt=wObj.range_label||res.date;
    var noteHtml=(!res.exact && focusDate)?' <span style="color:#b45309;font-size:11px;">(關注日 '+escHtml(focusDate)+' 尚無資料，顯示最近交易日 '+escHtml(res.date)+')</span>':'';

    if(isGov){
      var sMap=wObj.stock_8bank_series||{};
      var buyList=wObj.buy||[],sellList=wObj.sell||[];
      var optItems=[],seen={};
      buyList.forEach(function(r){if(r && r.name && sMap[r.name] && !seen[r.name]){seen[r.name]=true;optItems.push({name:r.name,net:r.net,side:'買超'});}});
      sellList.forEach(function(r){if(r && r.name && sMap[r.name] && !seen[r.name]){seen[r.name]=true;optItems.push({name:r.name,net:r.net,side:'賣超'});}});
      Object.keys(sMap).forEach(function(k){if(!seen[k]){seen[k]=true;optItems.push({name:k,net:0,side:'明細'});}});

      var html='<div class="broker-header"><div class="broker-title">📈 八大官股個股日況（'+escHtml(rngTxt)+'）'+noteHtml+'</div>';
      html+='<div style="display:flex;flex-wrap:wrap;gap:6px;align-items:center;">';
      html+='<label style="font-size:11.5px;color:#475569;">統計區間：</label><select id="__CID___bdaily_win" class="broker-select">';
      html+='<option value="10"'+(currentWin==='10'?' selected':'')+'>近 10 日</option>';
      html+='<option value="20"'+(currentWin==='20'?' selected':'')+'>近 20 日</option>';
      html+='<option value="60"'+(currentWin==='60'?' selected':'')+'>近 60 日</option></select>';
      if(optItems.length>0){
        if(!selectedGovStock || !seen[selectedGovStock])selectedGovStock=optItems[0].name;
        html+='<label style="font-size:11.5px;color:#475569;margin-left:4px;">選擇個股：</label><select id="__CID___gov_stk_sel" class="broker-select">';
        optItems.forEach(function(it){
          var nSign=Number(it.net)>0?'+':'';
          var tag=it.net!==0?(' ['+it.side+' '+nSign+fmtInt(it.net)+'萬]'):'';
          html+='<option value="'+escHtml(it.name)+'"'+(it.name===selectedGovStock?' selected':'')+'>'+escHtml(it.name)+tag+'</option>';
        });
        html+='</select>';
      }
      html+='</div></div>';

      if(optItems.length===0){
        if(!allDailyLoaded && latestDailyDate && focusDate && focusDate!==latestDailyDate){
          html+='<div class="broker-empty">⚡ 目前為<b>換股加速模式</b>（預設僅載入最近有效交易日 <b>'+escHtml(latestDailyDate)+'</b> 之八大官股日況）。<br>若需檢視關注交易日 <b>'+escHtml(focusDate)+'</b> 之八大官股 8 行庫走勢，請點擊上方「<b>📥 載入歷史關注日（'+escHtml(focusDate)+'）與近期八大官股日況</b>」按鈕。</div>';
        }else{
          html+='<div class="broker-empty">尚無此區間八大官股個股逐日明細（請切換「近 10 日 / 近 20 日 / 近 60 日」或於參數設定執行批次增補）。</div>';
        }
        wrapEl.innerHTML=html;
        var selW0=document.getElementById('__CID___bdaily_win');
        if(selW0)selW0.addEventListener('change',function(){currentWin=this.value;render();});
        pushHeight();return;
      }

      var bankSeries=sMap[selectedGovStock]||[];
      html+='<div style="font-size:12px;font-weight:700;color:#0f172a;margin:4px 0 6px 2px;">🏦 「'+escHtml(selectedGovStock)+'」八大官股行庫逐日買賣超與累積折線（單位：萬元）</div>';
      html+='<div class="bank8-grid">';
      for(var b=0;b<bankSeries.length;b++){
        var bObj=bankSeries[b],bTot=Number(bObj.total_net)||0,bCls=bTot>=0?'net-buy':'net-sell';
        html+='<div class="bank8-box"><div class="bank8-title"><span>'+(b+1)+'. '+escHtml(bObj.bank)+'</span><span class="'+bCls+'">'+(bTot>0?'+':'')+fmtFloat(bTot)+'萬</span></div><div id="__CID___bank8_'+b+'" style="width:100%;height:142px;"></div></div>';
      }
      html+='</div>';
      wrapEl.innerHTML=html;

      var selW=document.getElementById('__CID___bdaily_win');
      if(selW)selW.addEventListener('change',function(){currentWin=this.value;render();});
      var selS=document.getElementById('__CID___gov_stk_sel');
      if(selS)selS.addEventListener('change',function(){selectedGovStock=this.value;render();});

      for(var b2=0;b2<bankSeries.length;b2++){
        var bo=bankSeries[b2];
        plotDualBarAndCumLine('__CID___bank8_'+b2,bo.dates||[],bo.nets||[],bo.cum_nets||[],'萬');
      }
      pushHeight();return;
    }

    var buySeries=wObj.top5_buy_series||[],sellSeries=wObj.top5_sell_series||[];
    var customList=fixedCustom240List;
    var winTradeDates=getWindowTradeDates(res.date||focusDate,currentWin);

    var html='<div class="broker-header"><div class="broker-title">📈 前 10 大買超／賣超分點逐日買賣超與累積走勢（'+escHtml(rngTxt)+'）'+noteHtml+'</div>';
    html+='<div><label style="font-size:11.5px;color:#475569;margin-right:4px;">統計區間：</label><select id="__CID___bdaily_win" class="broker-select">';
    html+='<option value="10"'+(currentWin==='10'?' selected':'')+'>近 10 日</option>';
    html+='<option value="20"'+(currentWin==='20'?' selected':'')+'>近 20 日</option>';
    html+='<option value="60"'+(currentWin==='60'?' selected':'')+'>近 60 日</option>';
    html+='<option value="120"'+(currentWin==='120'?' selected':'')+'>近 120 日</option>';
    html+='<option value="180"'+(currentWin==='180'?' selected':'')+'>近 180 日</option>';
    html+='<option value="240"'+(currentWin==='240'?' selected':'')+'>近 240 日</option></select></div></div>';

    html+='<div class="custom-broker-box">';
    html+='<div class="custom-broker-hdr">';
    html+='<span class="custom-broker-lbl">🔍 指定分點查詢（近 240 日每日柱狀圖 ＋ 自資料庫首筆起算累積折線｜鎖定最新交易日）：</span>';
    if(customList.length>0){
      var hasSelCustom=false;
      for(var c=0;c<customList.length;c++){if(customList[c].name===selectedCustomBroker){hasSelCustom=true;break;}}
      if(!hasSelCustom){
        var bestBuyIdx=-1,bestBuyNet=-Infinity;
        for(var c1=0;c1<customList.length;c1++){
          var cn1=Number(customList[c1].total_net)||0;
          if(cn1>0 && cn1>bestBuyNet){bestBuyNet=cn1;bestBuyIdx=c1;}
        }
        selectedCustomBroker=customList[bestBuyIdx>=0?bestBuyIdx:0].name;
      }
      html+='<select id="__CID___custom_broker_sel" class="broker-select" style="min-width:210px;">';
      for(var c2=0;c2<customList.length;c2++){
        var cb=customList[c2],cNet=Number(cb.total_net)||0,cSign=cNet>0?'+':'';
        html+='<option value="'+escHtml(cb.name)+'"'+(cb.name===selectedCustomBroker?' selected':'')+'>'+escHtml(cb.name)+' (近240日 '+cSign+fmtInt(cNet)+'張)</option>';
      }
      html+='</select>';
    }else if(!allDailyLoaded){
      html+='<span style="font-size:11px;color:#1d4ed8;font-weight:600;">⚡ 換股加速模式中（點擊上方「📥 載入歷史關注日與近 240 日全分點日況」按鈕即可啟用指定分點下拉查詢）</span>';
    }else{
      html+='<span style="font-size:11px;color:#64748b;">尚無近 240 日分點資料庫明細</span>';
    }
    html+='</div>';
    if(customList.length>0){
      var selObj=null;
      for(var c3=0;c3<customList.length;c3++){if(customList[c3].name===selectedCustomBroker){selObj=customList[c3];break;}}
      if(selObj){
        var sTot=Number(selObj.total_net)||0,sCls=sTot>=0?'net-buy':'net-sell';
        var sRng=(selObj.dates && selObj.dates.length>0)?(selObj.dates[0]+' ~ '+selObj.dates[selObj.dates.length-1]):'';
        html+='<div class="daily-chart-box" style="margin-top:4px;"><div class="daily-chart-title"><span>📌 '+escHtml(selObj.name)+'（區間：'+escHtml(sRng)+'）</span><span class="'+sCls+'">區間合計: '+(sTot>0?'+':'')+fmtInt(sTot)+' 張</span></div><div id="__CID___custom_broker_plot" style="width:100%;height:195px;"></div></div>';
      }
    }
    html+='</div>';

    if(buySeries.length===0 && sellSeries.length===0){
      if(!allDailyLoaded){
        var hintTarget=(latestDailyDate && focusDate && focusDate!==latestDailyDate)
          ?('目前為<b>換股加速模式</b>（預設僅載入最近有效交易日 <b>'+escHtml(latestDailyDate)+'</b> 之近 10／20 日分點日況）。<br>若需檢視歷史關注日 <b>'+escHtml(focusDate)+'</b> 或近 60～240 日明細，請點擊上方「<b>📥 載入歷史關注日（'+escHtml(focusDate)+'）、近 60 日與近 240 日指定分點日況</b>」按鈕。')
          :('目前為<b>換股加速模式</b>（預設僅載入最近交易日之近 10／20 日分點日況）。<br>若需檢視 <b>近 '+escHtml(currentWin)+' 日</b> 明細，請點擊上方「<b>📥 載入歷史關注日、近 60 日與近 240 日指定分點日況</b>」按鈕。');
        html+='<div class="broker-empty">⚡ '+hintTarget+'</div>';
      }else{
        html+='<div class="broker-empty">尚無 <b>'+escHtml(focusDate)+'</b>（近 '+escHtml(currentWin)+' 日）之前 10 大買超／賣超分點逐日明細。<br>（請於「⚙️ 參數設定」執行「全市場分點批次增補」以累積歷史逐日明細）</div>';
      }
      wrapEl.innerHTML=html;
      var selW0=document.getElementById('__CID___bdaily_win');
      if(selW0)selW0.addEventListener('change',function(){currentWin=this.value;render();});
      var selC0=document.getElementById('__CID___custom_broker_sel');
      if(selC0)selC0.addEventListener('change',function(){selectedCustomBroker=this.value;render();});
      if(customList.length>0){
        var selObj0=null;
        for(var c4=0;c4<customList.length;c4++){if(customList[c4].name===selectedCustomBroker){selObj0=customList[c4];break;}}
        if(selObj0)plotDualBarAndCumLine('__CID___custom_broker_plot',selObj0.dates||[],selObj0.nets||[],selObj0.cum_nets||[],'張');
      }
      pushHeight();return;
    }

    html+='<div class="daily-chart-grid"><div>';
    for(var i=0;i<buySeries.length;i++){
      var b=buySeries[i],tot=Number(b.total_net)||0;
      html+='<div class="daily-chart-box" style="margin-bottom:6px;"><div class="daily-chart-title"><span style="color:#b91c1c;">🔴 買超 #'+(i+1)+' '+escHtml(b.name)+'</span><span class="net-buy">+'+fmtInt(tot)+' 張</span></div><div id="__CID___bchart_buy_'+i+'" style="width:100%;height:150px;"></div></div>';
    }
    html+='</div><div>';
    for(var j=0;j<sellSeries.length;j++){
      var s=sellSeries[j],totS=Number(s.total_net)||0;
      html+='<div class="daily-chart-box" style="margin-bottom:6px;"><div class="daily-chart-title"><span style="color:#15803d;">🟢 賣超 #'+(j+1)+' '+escHtml(s.name)+'</span><span class="net-sell">'+fmtInt(totS)+' 張</span></div><div id="__CID___bchart_sell_'+j+'" style="width:100%;height:150px;"></div></div>';
    }
    html+='</div></div>';
    wrapEl.innerHTML=html;

    var selEl=document.getElementById('__CID___bdaily_win');
    if(selEl){selEl.addEventListener('change',function(){currentWin=this.value;render();});}
    var selCustomEl=document.getElementById('__CID___custom_broker_sel');
    if(selCustomEl){selCustomEl.addEventListener('change',function(){selectedCustomBroker=this.value;render();});}

    if(customList.length>0){
      var selObjPlot=null;
      for(var c5=0;c5<customList.length;c5++){if(customList[c5].name===selectedCustomBroker){selObjPlot=customList[c5];break;}}
      if(selObjPlot){
        plotDualBarAndCumLine('__CID___custom_broker_plot',selObjPlot.dates||[],selObjPlot.nets||[],selObjPlot.cum_nets||[],'張');
      }
    }

    for(var i2=0;i2<buySeries.length;i2++){
      var biAligned=alignSeriesToWindowDates(buySeries[i2],winTradeDates);
      plotDualBarAndCumLine('__CID___bchart_buy_'+i2,biAligned.dates,biAligned.nets,biAligned.cum_nets,'張');
    }
    for(var j2=0;j2<sellSeries.length;j2++){
      var sjAligned=alignSeriesToWindowDates(sellSeries[j2],winTradeDates);
      plotDualBarAndCumLine('__CID___bchart_sell_'+j2,sjAligned.dates,sjAligned.nets,sjAligned.cum_nets,'張');
    }
    pushHeight();
  }
  render();
  window.addEventListener('message',function(ev){
    var msg=ev.data||{};
    if(msg.type==='MCHART_SYNC_FOCUS' && typeof msg.idx==='number' && msg.idx>=0 && msg.idx<totalPoints){
      if(currentFocusIdx!==msg.idx){currentFocusIdx=msg.idx;render();}
    }
  });
})();</script>"""
    return (
        tpl.replace("__CID__", chart_id)
        .replace("__DATES__", json.dumps(dates_list))
        .replace("__BROKER_JSON__", json.dumps(b_data, ensure_ascii=False))
        .replace("__IS_IDX__", "true" if is_index else "false")
        .replace("__IS_GOV__", "true" if is_gov else "false")
        .replace("__UNIT_LBL__", json.dumps(unit_lbl, ensure_ascii=False))
        .replace("__ENTITY_LBL__", json.dumps(entity_lbl, ensure_ascii=False))
        .replace("__INIT_END__", str(end_idx))
    )


def get_broker_tab_html(
    df: pd.DataFrame,
    chart_id: str,
    broker_payload: dict,
    initial_end_idx: int = None,
    is_index: bool = False
) -> str:
    return get_broker_stats_tab_html(
        df=df,
        chart_id=chart_id,
        broker_payload=broker_payload,
        initial_end_idx=initial_end_idx,
        is_index=is_index,
        is_gov_index=False,
        pure_code=""
    )

# EOF frnt_broker.py
