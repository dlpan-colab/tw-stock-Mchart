"""
frontend.py - 前端 HTML/CSS 渲染模組（主圖、指標、環境指標、籌碼與分點總入口）
(依邏輯職責拆分為 frnt_broker.py、frnt_env_chip.py 與本主圖/指標渲染總入口，維持 100% 向後相容匯出，並新增官方標準雙向元件 render_top_chart_component 實現全平台無跨域阻擋趨勢線同步，且將畫趨勢線挪至次行日期之下並新增粗藍色水平支撐壓力線功能)
版本: 202612072156
"""

import os
import json
import pandas as pd
import streamlit.components.v1 as components

MODULE_NAME = "frontend"
MODULE_VERSION = "202612072156"

from frnt_broker import (
    COMMON_CSS,
    BROKER_SHARED_CSS,
    _extract_dates_list,
    _detect_gov_index_unit,
    get_broker_stats_tab_html,
    get_broker_daily_tab_html,
    get_broker_tab_html,
)
from frnt_env_chip import (
    SHARED_JS_HELPERS,
    _series_to_json_nullable,
    get_env_vix_tab_html,
    get_chip_tab_html,
)

# 宣告官方標準雙向元件（指向同層目錄 mchart_top_component，全平台通用、免跨域阻擋）
_MCHART_TOP_COMP_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mchart_top_component")
_mchart_top_bidirectional_fn = (
    components.declare_component("mchart_top_bidirectional", path=_MCHART_TOP_COMP_DIR)
    if os.path.isdir(_MCHART_TOP_COMP_DIR)
    else None
)

# 【修訂說明 2026-12-01】【修改目的與防呆防錯原因】：
# 1. 修改目的：採方案 B 保留下拉選單打字搜尋功能，新增 `scheduleBlurParentInputs()` 於手指按住（`touchstart`）與
#    手指放開（`touchend` / `touchcancel` / `mouseup`）及短延遲（20ms/90ms）時解除父視窗殘留 `<input>` 焦點，
#    防止行動瀏覽器在手指放開瞬間將焦點交還父視窗而彈出虛擬鍵盤。
# 2. 防呆防錯原因：以 `try...catch` 包裹跨 frame DOM 存取，並使用 `{passive:true}` 確保不影響 K 線左右平移拖曳。
TOP_JS_HELPERS = SHARED_JS_HELPERS + """
function blurParentInputs(){try{if(window.parent&&window.parent.document){var ae=window.parent.document.activeElement;if(ae&&ae!==window.parent.document.body&&typeof ae.blur==='function'){var tag=(ae.tagName||'').toUpperCase();if(tag==='INPUT'||tag==='TEXTAREA'||ae.isContentEditable)ae.blur();}}}catch(e){}}
function scheduleBlurParentInputs(){blurParentInputs();setTimeout(blurParentInputs,20);setTimeout(blurParentInputs,90);}
"""


def get_legend_html(version_tag: str = "202612072156") -> str:
    """
    【修訂說明 2026-11-27】【修改目的與防呆防錯原因】：
    1. 修改目的：依需求縮減頂部圖例區塊，僅保留 `📌 圖例說明： ▲ 周轉≥10% ｜ ▼ 周轉≥20%` 單行顯示，
       其餘折線與指標顏色改由各副圖標題同色文字直接標示。
    2. 防呆防錯原因：維持原有外層樣式容器高度與字體規格，避免版面跳動。
    """
    return """
    <div style="font-size:12px; color:#334155; background:#f1f5f9; padding:5px 8px; border-radius:5px; margin-bottom:4px; line-height:1.5;">
        <b>📌 圖例說明：</b>
        <span style="color:#1e3799; font-weight:bold;">▲</span> 周轉≥10% ｜ <span style="color:#d4ac0d; font-weight:bold;">▼</span> 周轉≥20%
    </div>
    """


def render_top_chart_component(
    fig_top,
    df: pd.DataFrame,
    pure_ticker: str,
    chart_id: str,
    top_height: int = 296,
    initial_disp_days: int = 20,
    initial_end_idx: int = None,
    weather_payload: dict = None,
    initial_trend_lines: list = None,
    cloud_trend_ready: bool = False,
):
    """
    【修訂說明 2026-12-05】【修改目的與防呆防錯原因】：
    1. 修改目的：使用 Streamlit 官方標準雙向元件（`st.components.v1.declare_component`）渲染共用 K 線主圖，
       當使用者在筆電或手機畫出或刪除趨勢線／支撐壓力線時，直接回傳 `{code, lines, ts}` 字典給 Python 後端存檔至雲端，
       徹底免除跨域沙盒阻擋，且在 Streamlit Cloud、本機 Windows、Google Colab 全平台通用。
    2. 防呆防錯原因：若 `mchart_top_component` 目錄尚不存在則安全回傳 `None` 供上層退回舊版唯讀顯示。
    """
    if _mchart_top_bidirectional_fn is None:
        return None
    n_pts = len(df)
    end_idx = n_pts - 1 if initial_end_idx is None else int(initial_end_idx)
    dates_list = _extract_dates_list(df)
    vols_list = df["Volume_Sheets"].fillna(0).tolist() if "Volume_Sheets" in df.columns else (df["Volume"].fillna(0) / 1000.0).tolist()
    to_col = "Turnover_Rate" if "Turnover_Rate" in df.columns else ("TurnoverRate" if "TurnoverRate" in df.columns else None)
    turnover_list = df[to_col].fillna(0).tolist() if to_col else [0] * n_pts
    w_obj = weather_payload if isinstance(weather_payload, dict) else {"enabled": False, "items": []}
    cloud_tlines_list = initial_trend_lines if isinstance(initial_trend_lines, list) else []

    return _mchart_top_bidirectional_fn(
        fig_top_json=fig_top.to_json(),
        pure_ticker=str(pure_ticker or "").strip().upper(),
        render_key=str(chart_id),
        dates=dates_list,
        opens=df["Open"].fillna(0).tolist(),
        highs=df["High"].fillna(0).tolist(),
        lows=df["Low"].fillna(0).tolist(),
        closes=df["Close"].fillna(0).tolist(),
        vols=vols_list,
        ma5s=df["MA5"].fillna(0).tolist() if "MA5" in df.columns else [0] * n_pts,
        ma20s=df["MA20"].fillna(0).tolist() if "MA20" in df.columns else [0] * n_pts,
        ma60s=df["MA60"].fillna(0).tolist() if "MA60" in df.columns else [0] * n_pts,
        turnovers=turnover_list,
        weather_payload=w_obj,
        initial_trend_lines=cloud_tlines_list,
        cloud_trend_ready=bool(cloud_trend_ready),
        top_height=int(top_height),
        initial_disp_days=int(initial_disp_days),
        initial_end_idx=end_idx,
        key=f"mchart_top_comp_{str(pure_ticker or '').strip().upper()}",
        default=None,
    )


def get_top_chart_html(
    fig_top,
    df: pd.DataFrame,
    chart_id: str,
    top_height: int = 270,
    initial_disp_days: int = 20,
    initial_end_idx: int = None,
    weather_payload: dict = None,
    initial_trend_lines: list = None,
    cloud_trend_ready: bool = False,
) -> str:
    """
    【修訂說明 2026-12-07】【修改目的與防呆防錯原因】：
    保留向後相容 HTML 字串輸出接口，同步將「畫趨勢線」挪至次行日期之下並新增粗藍色水平「畫支撐壓力線」功能。
    """
    n_pts = len(df)
    end_idx = n_pts - 1 if initial_end_idx is None else initial_end_idx
    dates_list = _extract_dates_list(df)
    vols_list = df['Volume_Sheets'].tolist() if 'Volume_Sheets' in df.columns else (df['Volume'] / 1000.0).tolist()
    to_col = 'Turnover_Rate' if 'Turnover_Rate' in df.columns else ('TurnoverRate' if 'TurnoverRate' in df.columns else None)
    turnover_list = df[to_col].fillna(0).tolist() if to_col else [0] * n_pts
    w_obj = weather_payload if isinstance(weather_payload, dict) else {"enabled": False, "items": []}
    cloud_tlines_list = initial_trend_lines if isinstance(initial_trend_lines, list) else []
    use_cloud_authority = bool(cloud_trend_ready) or (len(cloud_tlines_list) > 0)

    tpl = COMMON_CSS + """
    <style>
    .touch-plot-box .infolayer,.touch-plot-box .annotation-text-g,.touch-plot-box g.annotation{pointer-events:none!important}
    .tl-toolbar-row{display:flex;align-items:center;flex-wrap:wrap;gap:6px;padding:3px 6px;margin-bottom:2px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:5px}
    .tl-btn{font-size:11.5px;padding:2px 8px;border-radius:4px;border:1px solid #94a3b8;background:#fff;color:#1e293b;cursor:pointer;font-weight:600;line-height:1.35}
    .tl-btn.active{background:#0f172a;color:#fff;border-color:#0f172a}
    .tl-btn-sr{border-color:#2563eb;color:#1d4ed8}
    .tl-btn-sr.active{background:#2563eb;color:#fff;border-color:#1d4ed8}
    .tl-hint{font-size:11px;color:#0f172a;font-weight:bold}
    .tl-modal-mask{position:absolute;inset:0;background:rgba(15,23,42,0.35);display:none;align-items:center;justify-content:center;z-index:2000}
    .tl-modal-box{background:#fff;border:1px solid #cbd5e1;border-radius:8px;padding:12px 16px;box-shadow:0 8px 24px rgba(15,23,42,0.22);max-width:290px;width:86%;text-align:center}
    .tl-modal-title{font-size:13.5px;font-weight:bold;color:#0f172a;margin-bottom:6px}
    .tl-modal-desc{font-size:12px;color:#475569;margin-bottom:12px;line-height:1.45}
    .tl-modal-btns{display:flex;justify-content:center;gap:10px}
    .tl-btn-del{background:#dc2626;color:#fff;border:none;border-radius:5px;padding:5px 14px;font-size:12.5px;font-weight:bold;cursor:pointer}
    .tl-btn-cancel{background:#f1f5f9;color:#334155;border:1px solid #cbd5e1;border-radius:5px;padding:5px 14px;font-size:12.5px;font-weight:600;cursor:pointer}
    </style>
    <div class="frame-root" id="__CID___root">
        <div id="__CID___info1" class="pane-info-bar" style="margin-bottom:2px;">正在載入...</div>
        <div id="__CID___tl_bar" class="tl-toolbar-row"></div>
        <div id="__CID___top" class="touch-plot-box" style="height:__TOP_H__px;">
            <div id="__CID___line_x" class="sync-crosshair-line"></div>
            <div id="__CID___line_y" class="sync-price-line"></div>
            <div id="__CID___tl_modal" class="tl-modal-mask">
                <div class="tl-modal-box">
                    <div class="tl-modal-title" id="__CID___tl_modal_title">刪除線段確認</div>
                    <div id="__CID___tl_modal_desc" class="tl-modal-desc">確定要刪除此條線段嗎？</div>
                    <div class="tl-modal-btns">
                        <button type="button" id="__CID___tl_confirm_del" class="tl-btn-del">確定刪除</button>
                        <button type="button" id="__CID___tl_cancel_del" class="tl-btn-cancel">取消</button>
                    </div>
                </div>
            </div>
        </div>
    </div>
    <script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script>
    <script>(function(){__HELPERS__
    var pTop=__P_TOP__,dates=__DATES__,opens=__OPENS__,highs=__HIGHS__,lows=__LOWS__,closes=__CLOSES__,vols=__VOLS__;
    var ma5s=__MA5S__,ma20s=__MA20S__,ma60s=__MA60S__,turnovers=__TURNOVERS__;
    var weatherObj=__WEATHER_JSON__;
    var weatherEnabled=Boolean(weatherObj&&weatherObj.enabled);
    var weatherItems=(weatherObj&&Array.isArray(weatherObj.items))?weatherObj.items:[];
    var totalPoints=dates.length,initEnd=__INIT_END__,targetDays=Number(__DISP_DAYS__)||20;
    var currentR0=Math.max(0,initEnd-targetDays+1)-0.5,currentR1=initEnd+0.5,isUpdating=false;
    var rootEl=document.getElementById('__CID___root'),elTop=document.getElementById('__CID___top'),info1=document.getElementById('__CID___info1'),tlBarEl=document.getElementById('__CID___tl_bar');
    var lineX=document.getElementById('__CID___line_x'),lineY=document.getElementById('__CID___line_y');
    var modalEl=document.getElementById('__CID___tl_modal'),modalTitleEl=document.getElementById('__CID___tl_modal_title'),modalDescEl=document.getElementById('__CID___tl_modal_desc');
    var btnConfirmDel=document.getElementById('__CID___tl_confirm_del'),btnCancelDel=document.getElementById('__CID___tl_cancel_del');
    bindNoLongPress(elTop);
    var baseAnns=Array.isArray(pTop.layout.annotations)?pTop.layout.annotations.slice():[];
    var baseShapes=Array.isArray(pTop.layout.shapes)?pTop.layout.shapes.slice():[];
    if(weatherEnabled){baseShapes.push({type:'rect',xref:'paper',x0:0,x1:1,yref:'paper',y0:-0.235,y1:-0.088,fillcolor:'rgba(226,232,240,0.92)',line:{color:'rgba(148,163,184,0.95)',width:1}});}
    function resolvePureTicker(){var titleTxt='';
        try{if(pTop&&pTop.layout&&pTop.layout.title){titleTxt=typeof pTop.layout.title==='string'?pTop.layout.title:(pTop.layout.title.text||'');}}catch(e){}
        var cleanTitle=String(titleTxt).replace(/<[^>]*>/g,' ');
        var m=cleanTitle.match(/\(([A-Za-z0-9\^.\-]+)\)/);
        if(m&&m[1]){var cand=m[1].trim().toUpperCase();if(cand!=='上市'&&cand!=='上櫃'&&cand!=='指數'&&cand!=='海外')return cand;}
        var cidRaw=String('__CID__').replace(/^mchart_top_/,'').replace(/^mchart_/,'');
        var parts=cidRaw.split('_');
        for(var i=0;i<parts.length;i++){var p=parts[i].trim().toUpperCase();if(p&&!/^\d{8,}$/.test(p))return p;}
        return cidRaw;
    }
    var pureTicker=resolvePureTicker();
    var stockKey='mchart_tlines_v2_'+pureTicker;
    var cloudLines=__CLOUD_TLINES__;
    var useCloudAuth=__USE_CLOUD_AUTH__;
    var trendLines=[];
    var localLines=[];
    try{var rawSaved=window.localStorage.getItem(stockKey);
        if(rawSaved){var parsed=JSON.parse(rawSaved);if(Array.isArray(parsed))localLines=parsed;}
    }catch(e){}
    if(useCloudAuth){trendLines=cloudLines.slice();
        try{window.localStorage.setItem(stockKey,JSON.stringify(trendLines));}catch(e){}
    }else if(localLines.length>0){trendLines=localLines.slice();
    }else{trendLines=[];
    }
    var drawMode='',pendingPt=null,selectedLineId=null,lastFocusIdx=initEnd;
    var downClientX=0,downClientY=0,lastTouchTime=0,lastTapHandledAt=0;
    function saveTrendLines(){try{window.localStorage.setItem(stockKey,JSON.stringify(trendLines));}catch(e){}}
    function resolveWeatherRowIcons(it){if(!it)return{t:'',r:''};
        var t=(it.temp_icon!==undefined&&it.temp_icon!==null)?String(it.temp_icon):'';
        var r=(it.rain_icon!==undefined&&it.rain_icon!==null)?String(it.rain_icon):'';
        if(!t&&!r&&it.icon){var raw=String(it.icon);
            if(raw.indexOf('❄️')>=0)t='❄️';else if(raw.indexOf('☀️')>=0)t='☀️';
            if(raw.indexOf('🌧️')>=0||raw.indexOf('🌧')>=0)r='🌧️';else if(raw.indexOf('🌤️')>=0||raw.indexOf('🌤')>=0)r='🌤️';
        }
        return{t:t,r:r};
    }
    function buildTopAnnotations(r0,r1){var anns=baseAnns.slice();
        if(weatherEnabled){anns.push({x:0.0,y:-0.278,xref:'paper',yref:'paper',xanchor:'left',yanchor:'middle',
                text:'<b>台北氣候變化（上列：❄️變冷/☀️回暖 ｜ 下列：🌧️下雨/🌤️雨停）</b>',
                font:{size:10.5,color:'#0f172a'},bgcolor:'rgba(255,255,255,0.92)',borderpad:1,showarrow:false
            });
            if(weatherItems.length>0){var s=Math.max(0,Math.ceil(r0)),e=Math.min(totalPoints-1,Math.floor(r1));
                var span=Math.max(1,e-s+1);
                var step=span>90?Math.ceil(span/90):1;
                for(var i=s;i<=e;i+=step){var it=(i<weatherItems.length)?weatherItems[i]:null;
                    var pair=resolveWeatherRowIcons(it);
                    if(pair.t){anns.push({x:dates[i],y:-0.128,xref:'x',yref:'paper',xanchor:'center',yanchor:'middle',
                            text:pair.t,font:{size:12,color:'#0f172a'},showarrow:false
                        });
                    }
                    if(pair.r){anns.push({x:dates[i],y:-0.195,xref:'x',yref:'paper',xanchor:'center',yanchor:'middle',
                            text:pair.r,font:{size:12,color:'#0f172a'},showarrow:false
                        });
                    }
                }
            }
        }
        return anns;
    }
    function pushTopH(){if(!rootEl)return;
        var h=Math.ceil(rootEl.scrollHeight)+8;
        if(window.parent&&window.parent!==window){window.parent.postMessage({isStreamlitMessage:true,type:"streamlit:setFrameHeight",height:h},"*");
        }
    }
    function calcBounds(r0,r1){var s=Math.max(0,Math.floor(r0)),e=Math.min(totalPoints-1,Math.ceil(r1)),pMin=Infinity,pMax=-Infinity,vMax=0;
        for(var i=s;i<=e;i++){var h=Number(highs[i]),l=Number(lows[i]);
            if(!isNaN(h)&&h>0)pMax=Math.max(pMax,h);if(!isNaN(l)&&l>0)pMin=Math.min(pMin,l);
            [ma5s[i],ma20s[i],ma60s[i]].forEach(function(m){var v=Number(m);if(!isNaN(v)&&v>0){pMax=Math.max(pMax,v);pMin=Math.min(pMin,v);}});
            var vol=Number(vols[i]);if(!isNaN(vol)&&vol>0)vMax=Math.max(vMax,vol);
        }
        if(pMin===Infinity){pMin=0;pMax=100;}
        var pad=(pMax>pMin)?(pMax-pMin)*0.10:2.0;
        var vTop=vMax>0?vMax*1.25:1000;
        var vBot=vMax>0?-vMax*0.06:-50;
        return{p:[pMin-pad,pMax+pad],v:[vBot,vTop]};
    }
    function computeClippedLineSegment(tl,r0,r1,yMin,yMax){var x1=Number(tl.idx1),y1=Number(tl.y1);
        var x2=(tl.lineType==='sr'&&totalPoints>0)?(totalPoints-1):Number(tl.idx2);
        var y2=(tl.lineType==='sr')?y1:Number(tl.y2);
        if(isNaN(x1)||isNaN(x2))return null;
        if(tl.lineType==='sr'){if(y1<yMin-1e-9||y1>yMax+1e-9)return null;
            var sx0=Math.max(r0,Math.min(x1,x2)),sx1=Math.min(r1,Math.max(x1,x2));
            if(sx1<sx0-1e-9)return null;
            if(Math.abs(sx1-sx0)<1e-6){sx0=Math.max(r0,x1-0.35);sx1=Math.min(r1,x1+0.35);}
            return{pA:{x:sx0,y:y1},pB:{x:sx1,y:y1}};
        }
        if(x1===x2)return null;
        var m=(y2-y1)/(x2-x1);
        var pts=[];
        function addUnique(px,py){for(var k=0;k<pts.length;k++){if(Math.abs(pts[k].x-px)<1e-6&&Math.abs(pts[k].y-py)<1e-6)return;}
            pts.push({x:px,y:py});
        }
        var yr0=y1+m*(r0-x1);
        if(yr0>=yMin-1e-9&&yr0<=yMax+1e-9)addUnique(r0,Math.max(yMin,Math.min(yMax,yr0)));
        var yr1=y1+m*(r1-x1);
        if(yr1>=yMin-1e-9&&yr1<=yMax+1e-9)addUnique(r1,Math.max(yMin,Math.min(yMax,yr1)));
        if(Math.abs(m)>1e-12){var xAtYMin=x1+(yMin-y1)/m;
            if(xAtYMin>=r0-1e-9&&xAtYMin<=r1+1e-9)addUnique(Math.max(r0,Math.min(r1,xAtYMin)),yMin);
            var xAtYMax=x1+(yMax-y1)/m;
            if(xAtYMax>=r0-1e-9&&xAtYMax<=r1+1e-9)addUnique(Math.max(r0,Math.min(r1,xAtYMax)),yMax);
        }
        if(pts.length<2)return null;
        pts.sort(function(a,b){return a.x-b.x;});
        return{pA:pts[0],pB:pts[pts.length-1]};
    }
    function buildAllShapes(r0,r1,pRange){var shapes=baseShapes.slice();
        var yMin=Number(pRange[0]),yMax=Number(pRange[1]);
        for(var i=0;i<trendLines.length;i++){var tl=trendLines[i];
            var isSr=(tl.lineType==='sr');
            var seg=computeClippedLineSegment(tl,r0,r1,yMin,yMax);
            if(!seg)continue;
            var isSel=(selectedLineId&&tl.id===selectedLineId);
            var baseCol=isSr?'#2563eb':'#0f172a';
            var lineCol=isSel?'#f59e0b':baseCol;
            var lineW=isSr?(isSel?4.2:3.2):(isSel?3.2:2.0);
            shapes.push({type:'line',xref:'x',yref:'y',x0:seg.pA.x,y0:seg.pA.y,x1:seg.pB.x,y1:seg.pB.y,
                line:{color:lineCol,width:lineW,dash:'solid'}
            });
            var spanX=Math.max(0.18,(r1-r0)*0.008);
            var spanY=Math.max(0.05,(yMax-yMin)*0.015);
            var anchorPts=isSr?[ {ix:tl.idx1,iy:tl.y1} ]:[ {ix:tl.idx1,iy:tl.y1}, {ix:tl.idx2,iy:tl.y2} ];
            anchorPts.forEach(function(pt){if(pt.ix>=r0&&pt.ix<=r1){shapes.push({type:'circle',xref:'x',yref:'y',
                        x0:pt.ix-spanX,x1:pt.ix+spanX,y0:pt.iy-spanY,y1:pt.iy+spanY,
                        fillcolor:lineCol,line:{color:'#ffffff',width:1}
                    });
                }
            });
        }
        if(pendingPt&&pendingPt.idx>=r0&&pendingPt.idx<=r1){var spanX2=Math.max(0.22,(r1-r0)*0.01);
            var spanY2=Math.max(0.06,(yMax-yMin)*0.018);
            shapes.push({type:'circle',xref:'x',yref:'y',
                x0:pendingPt.idx-spanX2,x1:pendingPt.idx+spanX2,y0:pendingPt.y-spanY2,y1:pendingPt.y+spanY2,
                fillcolor:'#0f172a',line:{color:'#f59e0b',width:1.8}
            });
        }
        return shapes;
    }
    function refreshTopShapes(){if(!elTop||!elTop._fullLayout)return;
        var vb=calcBounds(currentR0,currentR1);
        Plotly.relayout(elTop,{shapes:buildAllShapes(currentR0,currentR1,vb.p)});
    }
    function pointToSegmentDistPx(px,py,ax,ay,bx,by){var dx=bx-ax,dy=by-ay;
        var lenSq=dx*dx+dy*dy;
        var t=lenSq>0?(((px-ax)*dx+(py-ay)*dy)/lenSq):0;
        t=Math.max(0,Math.min(1,t));
        var projX=ax+t*dx,projY=ay+t*dy;
        return Math.hypot(px-projX,py-projY);
    }
    function findHitTrendLine(relX,relY){if(!elTop||!elTop._fullLayout||trendLines.length===0)return null;
        var xa=elTop._fullLayout.xaxis,ya=elTop._fullLayout.yaxis;
        if(!xa||!ya||typeof xa.c2p!=='function'||typeof ya.c2p!=='function')return null;
        var pL=xa._offset??44,pT=ya._offset??28;
        var vb=calcBounds(currentR0,currentR1);
        var bestLine=null,bestDist=11;
        for(var i=0;i<trendLines.length;i++){var tl=trendLines[i];
            var seg=computeClippedLineSegment(tl,currentR0,currentR1,vb.p[0],vb.p[1]);
            if(!seg)continue;
            var ax=xa.c2p(seg.pA.x)+pL,ay=ya.c2p(seg.pA.y)+pT;
            var bx=xa.c2p(seg.pB.x)+pL,by=ya.c2p(seg.pB.y)+pT;
            var dist=pointToSegmentDistPx(relX,relY,ax,ay,bx,by);
            if(dist<=bestDist){bestDist=dist;bestLine=tl;}
        }
        return bestLine;
    }
    function openDeleteModal(tl){if(!tl||!modalEl)return;
        selectedLineId=tl.id;
        refreshTopShapes();
        var isSr=(tl.lineType==='sr');
        if(modalTitleEl)modalTitleEl.textContent=isSr?'刪除支撐壓力線確認':'刪除趨勢線確認';
        if(modalDescEl){if(isSr){var srLabel=(tl.kind==='high')?'水平壓力線（最高價）':'水平支撐線（最低價）';
                modalDescEl.innerHTML='確定要刪除自「<b>'+tl.d1+'</b> ('+fmtNum(tl.y1)+')」起算至最近交易日之'+srLabel+'嗎？';
            }else{var kindTxt=(tl.kind==='high')?'最高點':'最低點';
                modalDescEl.innerHTML='確定要刪除「<b>'+tl.d1+'</b> ('+fmtNum(tl.y1)+') 至 <b>'+tl.d2+'</b> ('+fmtNum(tl.y2)+')」之'+kindTxt+'趨勢線嗎？';
            }
        }
        modalEl.style.display='flex';
    }
    function closeDeleteModal(){selectedLineId=null;
        if(modalEl)modalEl.style.display='none';
        refreshTopShapes();
    }
    if(btnConfirmDel){btnConfirmDel.addEventListener('click',function(ev){ev.stopPropagation();
            if(selectedLineId){trendLines=trendLines.filter(function(item){return item.id!==selectedLineId;});
                saveTrendLines();
            }
            closeDeleteModal();
        });
    }
    if(btnCancelDel){btnCancelDel.addEventListener('click',function(ev){ev.stopPropagation();
            closeDeleteModal();
        });
    }
    function handleChartTap(clientX,clientY){if(!elTop||!elTop._fullLayout)return;
        var nowTs=Date.now();
        if(nowTs-lastTapHandledAt<160)return;
        lastTapHandledAt=nowTs;
        var rect=elTop.getBoundingClientRect();
        var relX=clientX-rect.left,relY=clientY-rect.top;
        var xa=elTop._fullLayout.xaxis,ya=elTop._fullLayout.yaxis;
        if(!xa||!ya||typeof xa.p2c!=='function'||typeof ya.p2c!=='function')return;
        var pL=xa._offset??44,pLen=xa._length??(rect.width-pL-4);
        var pT=ya._offset??28,pH=ya._length??(rect.height-pT-28);
        if(relX<pL||relX>pL+pLen||relY<pT||relY>pT+pH)return;
        if(drawMode==='sr'){var idxSr=Math.round(xa.p2c(relX-pL));
            if(idxSr<0||idxSr>=totalPoints)return;
            var clickPriceSr=ya.p2c(relY-pT);
            var hiSr=Number(highs[idxSr]),loSr=Number(lows[idxSr]);
            if(isNaN(hiSr)||isNaN(loSr))return;
            var isAbove=(clickPriceSr>=((hiSr+loSr)/2.0));
            var srY=isAbove?hiSr:loSr;
            var srKind=isAbove?'high':'low';
            var lastIdx=Math.max(idxSr,totalPoints-1);
            trendLines.push({id:'sr_'+Date.now()+'_'+Math.floor(Math.random()*1000),lineType:'sr',idx1:idxSr,y1:srY,d1:dates[idxSr],idx2:lastIdx,y2:srY,d2:dates[lastIdx]||dates[idxSr],kind:srKind});
            saveTrendLines();
            pendingPt=null;
            drawMode='';
            refreshTopShapes();
            renderToolbar();
            return;
        }
        if(drawMode==='trend'){var idx=Math.round(xa.p2c(relX-pL));
            if(idx<0||idx>=totalPoints)return;
            var clickPrice=ya.p2c(relY-pT);
            var hi=Number(highs[idx]),lo=Number(lows[idx]);
            if(isNaN(hi)||isNaN(lo))return;
            var chooseHigh=Math.abs(clickPrice-hi)<=Math.abs(clickPrice-lo);
            var snapY=chooseHigh?hi:lo;
            var snapKind=chooseHigh?'high':'low';
            if(!pendingPt||pendingPt.idx===idx){pendingPt={idx:idx,y:snapY,kind:snapKind,date:dates[idx]};
                refreshTopShapes();
                renderToolbar();
                return;
            }
            var newLine={id:'tl_'+Date.now()+'_'+Math.floor(Math.random()*1000),
                lineType:'trend',
                idx1:pendingPt.idx,y1:pendingPt.y,d1:pendingPt.date,
                idx2:idx,y2:snapY,d2:dates[idx],
                kind:snapKind
            };
            trendLines.push(newLine);
            saveTrendLines();
            pendingPt=null;
            drawMode='';
            refreshTopShapes();
            renderToolbar();
            return;
        }
        var hitLine=findHitTrendLine(relX,relY);
        if(hitLine){openDeleteModal(hitLine);}
    }
    function renderToolbar(){if(!tlBarEl)return;
        var isTrendActive=(drawMode==='trend'),isSrActive=(drawMode==='sr');
        var hintTxt='';
        if(isTrendActive){hintTxt=pendingPt?('<span class="tl-hint">已選第1點('+pendingPt.date+' '+(pendingPt.kind==='high'?'高':'低')+fmtNum(pendingPt.y)+')，請左右鍵點第2日高/低點</span>'):'<span class="tl-hint">請左右鍵點選第1日高/低點</span>';}
        else if(isSrActive){hintTxt='<span class="tl-hint" style="color:#1d4ed8;">請點選交易日上方(畫最高價壓力線)或下方(畫最低價支撐線)</span>';}
        tlBarEl.innerHTML='<button type="button" id="__CID___btn_tl" class="tl-btn'+(isTrendActive?' active':'')+'">'+(isTrendActive?'✖ 取消趨勢線':'📐 畫趨勢線')+'</button>'+'<button type="button" id="__CID___btn_sr" class="tl-btn tl-btn-sr'+(isSrActive?' active':'')+'">'+(isSrActive?'✖ 取消支撐壓力':'📏 畫支撐壓力線')+'</button>'+hintTxt;
        var btnTl=document.getElementById('__CID___btn_tl');
        if(btnTl){btnTl.onclick=function(ev){ev.stopPropagation();drawMode=isTrendActive?'':'trend';pendingPt=null;refreshTopShapes();renderToolbar();pushTopH();};}
        var btnSr=document.getElementById('__CID___btn_sr');
        if(btnSr){btnSr.onclick=function(ev){ev.stopPropagation();drawMode=isSrActive?'':'sr';pendingPt=null;refreshTopShapes();renderToolbar();pushTopH();};}
        pushTopH();
    }
    function renderInfo(idx){if(idx<0||idx>=totalPoints)return;
        lastFocusIdx=idx;
        var d=dates[idx],c=closes[idx],o=opens[idx],h=highs[idx],l=lows[idx],prev=idx>0?closes[idx-1]:o;
        var diff=c-prev,pct=prev?(diff/prev*100):0,cls=diff>0?'val-up':(diff<0?'val-dn':'');
        var wHtml='';
        if(weatherEnabled&&idx<weatherItems.length){var wi=weatherItems[idx];
            if(wi&&wi.t_mean!==null&&wi.t_mean!==undefined){var rainTxt=(wi.rain!==null&&wi.rain!==undefined&&Number(wi.rain)>0)?(' 雨:'+Number(wi.rain).toFixed(1)+'mm'):'';
                wHtml=' ｜ <span class="tag-lbl"><b>氣候(台北):</b></span><span style="color:#0f172a;font-weight:600;">'+Number(wi.t_mean).toFixed(1)+'°C '+wi.status_text+rainTxt+'</span>';
            }else{wHtml=' ｜ <span class="tag-lbl"><b>氣候(台北):</b></span><span style="color:#64748b;">無資料</span>';
            }
        }
        var maHtml='<span style="color:#2563eb;font-weight:bold;">MA5:'+fmtNum(ma5s[idx])+'</span> <span style="color:#ca8a04;font-weight:bold;">MA20:'+fmtNum(ma20s[idx])+'</span> <span style="color:#9b59b6;font-weight:bold;">MA60:'+fmtNum(ma60s[idx])+'</span>';
        info1.innerHTML='<span class="tag-lbl"><b>'+d+'</b></span>開:<span class="'+(o>prev?'val-up':(o<prev?'val-dn':''))+'">'+fmtNum(o)+'</span> 高:<span class="'+(h>prev?'val-up':(h<prev?'val-dn':''))+'">'+fmtNum(h)+'</span> 低:<span class="'+(l>prev?'val-up':(l<prev?'val-dn':''))+'">'+fmtNum(l)+'</span> 收:<span class="'+cls+'">'+fmtNum(c)+' ('+(diff>0?'+':'')+fmtNum(diff)+', '+(pct>0?'+':'')+fmtNum(pct)+'%)</span> 量:'+fmtNum(vols[idx],0)+'張 <span class="tag-lbl"><b>換手:'+fmtNum(turnovers[idx])+'%</b></span> '+maHtml+wHtml;
        renderToolbar();
    }
    var b0=calcBounds(currentR0,currentR1);
    var baseTopH=Number(__TOP_H__)||296;
    pTop.layout.height=weatherEnabled?(baseTopH+18):baseTopH;
    elTop.style.height=pTop.layout.height+'px';
    pTop.layout.xaxis.range=[currentR0,currentR1];if(pTop.layout.xaxis2)pTop.layout.xaxis2.range=[currentR0,currentR1];
    pTop.layout.yaxis.range=b0.p;if(pTop.layout.yaxis2){pTop.layout.yaxis2.range=b0.v;pTop.layout.yaxis2.tick0=0;}
    if(weatherEnabled){pTop.layout.margin=pTop.layout.margin||{};
        pTop.layout.margin.b=Math.max(Number(pTop.layout.margin.b)||28,76);
        pTop.layout.margin.autoexpand=false;
    }
    pTop.layout.shapes=buildAllShapes(currentR0,currentR1,b0.p);
    pTop.layout.annotations=buildTopAnnotations(currentR0,currentR1);
    Plotly.newPlot(elTop,pTop.data,pTop.layout,PLOTLY_LOCKED_CFG).then(function(){renderInfo(initEnd);pushTopH();scheduleBlurParentInputs();
        if(typeof ResizeObserver!=='undefined'&&rootEl){var rzTimer=null;
            new ResizeObserver(function(){pushTopH();
                clearTimeout(rzTimer);
                rzTimer=setTimeout(function(){if(elTop&&elTop._fullLayout)Plotly.Plots.resize(elTop);},50);
            }).observe(rootEl);
        }
        elTop.on('plotly_relayout',function(ed){if(isUpdating)return;
            var r0=ed['xaxis.range[0]']??ed['xaxis2.range[0]']??(ed['xaxis.range']?ed['xaxis.range'][0]:null);
            var r1=ed['xaxis.range[1]']??ed['xaxis2.range[1]']??(ed['xaxis.range']?ed['xaxis.range'][1]:null);
            if(r0===null||r1===null||(Math.abs(r0-currentR0)<0.001&&Math.abs(r1-currentR1)<0.001))return;
            isUpdating=true;var span=r1-r0,maxB=(totalPoints-1)+0.5;
            if(r1>maxB){r1=maxB;r0=r1-span;}currentR0=r0;currentR1=r1;
            var vb=calcBounds(r0,r1);broadcastToSiblings({type:'MCHART_SYNC_XRANGE',r0:r0,r1:r1});
            var relUpd={'xaxis.range':[r0,r1],'xaxis2.range':[r0,r1],'yaxis.range':vb.p,'yaxis2.range':vb.v,'shapes':buildAllShapes(r0,r1,vb.p)};
            if(weatherEnabled)relUpd['annotations']=buildTopAnnotations(r0,r1);
            Plotly.relayout(elTop,relUpd).finally(function(){setTimeout(function(){isUpdating=false;},8);});
        });
        window.addEventListener('message',function(ev){var msg=ev.data||{};
            if(msg.type==='MCHART_SYNC_XRANGE'&&!isUpdating){isUpdating=true;currentR0=msg.r0;currentR1=msg.r1;var vb=calcBounds(currentR0,currentR1);
                var relUpd={'xaxis.range':[currentR0,currentR1],'xaxis2.range':[currentR0,currentR1],'yaxis.range':vb.p,'yaxis2.range':vb.v,'shapes':buildAllShapes(currentR0,currentR1,vb.p)};
                if(weatherEnabled)relUpd['annotations']=buildTopAnnotations(currentR0,currentR1);
                Plotly.relayout(elTop,relUpd).finally(function(){setTimeout(function(){isUpdating=false;},8);});
            }else if(msg.type==='MCHART_SYNC_FOCUS'&&msg.idx>=0)renderInfo(msg.idx);
        });
        function onMove(e){if(e&&e.type==='touchstart'){scheduleBlurParentInputs();
                if(e.touches&&e.touches.length>0){downClientX=e.touches[0].clientX;downClientY=e.touches[0].clientY;}
            }
            var cx=(e.touches&&e.touches.length>0)?e.touches[0].clientX:e.clientX;if(cx===undefined)return;
            var rect=elTop.getBoundingClientRect(),relX=cx-rect.left,xa=elTop._fullLayout?elTop._fullLayout.xaxis:null,ya=elTop._fullLayout?elTop._fullLayout.yaxis:null;
            if(!xa||typeof xa.p2c!=='function')return;
            var pL=xa._offset??44,pLen=xa._length??(rect.width-pL-4);if(relX<pL||relX>pL+pLen)return;
            var idx=Math.round(xa.p2c(relX-pL));
            if(idx>=0&&idx<totalPoints){renderInfo(idx);lineX.style.left=(xa.c2p(idx)+pL)+'px';lineX.style.display='block';
                if(ya&&typeof ya.c2p==='function'&&closes[idx]!=null){lineY.style.top=(ya.c2p(closes[idx])+(ya._offset||0))+'px';lineY.style.display='block';}
                broadcastToSiblings({type:'MCHART_SYNC_FOCUS',idx:idx,showLine:true});
            }
        }
        function onMouseDown(e){downClientX=e.clientX;downClientY=e.clientY;}
        function onContextMenu(e){if(modalEl&&modalEl.style.display==='flex')return;
            e.preventDefault();
            handleChartTap(e.clientX,e.clientY);
        }
        function onRelease(e){scheduleBlurParentInputs();
            if(!e)return;
            if(modalEl&&modalEl.style.display==='flex')return;
            if(e.type==='touchend'){lastTouchTime=Date.now();
                var ct=(e.changedTouches&&e.changedTouches.length>0)?e.changedTouches[0]:null;
                if(ct&&Math.hypot(ct.clientX-downClientX,ct.clientY-downClientY)<=7){handleChartTap(ct.clientX,ct.clientY);
                }
            }else if(e.type==='mouseup'){if(Date.now()-lastTouchTime<450)return;
                if(Math.hypot(e.clientX-downClientX,e.clientY-downClientY)<=7){handleChartTap(e.clientX,e.clientY);
                }
            }
        }
        function onLeave(){lineX.style.display='none';lineY.style.display='none';broadcastToSiblings({type:'MCHART_SYNC_FOCUS',idx:-1,showLine:false});}
        elTop.addEventListener('mousedown',onMouseDown,true);
        elTop.addEventListener('contextmenu',onContextMenu,true);
        elTop.addEventListener('mousemove',onMove);elTop.addEventListener('touchmove',onMove,{passive:true});
        elTop.addEventListener('touchstart',onMove,{passive:true});elTop.addEventListener('touchend',onRelease,{passive:true});
        elTop.addEventListener('touchcancel',onRelease,{passive:true});elTop.addEventListener('mouseup',onRelease,true);
        elTop.addEventListener('mouseleave',onLeave);
    });})();</script>"""
    return (tpl.replace("__CID__", chart_id).replace("__HELPERS__", TOP_JS_HELPERS).replace("__TOP_H__", str(top_height))
            .replace("__P_TOP__", fig_top.to_json()).replace("__DATES__", json.dumps(dates_list))
            .replace("__OPENS__", json.dumps(df['Open'].tolist())).replace("__HIGHS__", json.dumps(df['High'].tolist()))
            .replace("__LOWS__", json.dumps(df['Low'].tolist())).replace("__CLOSES__", json.dumps(df['Close'].tolist()))
            .replace("__VOLS__", json.dumps(vols_list))
            .replace("__MA5S__", json.dumps(df['MA5'].fillna(0).tolist() if 'MA5' in df.columns else [0] * n_pts))
            .replace("__MA20S__", json.dumps(df['MA20'].fillna(0).tolist() if 'MA20' in df.columns else [0] * n_pts))
            .replace("__MA60S__", json.dumps(df['MA60'].fillna(0).tolist() if 'MA60' in df.columns else [0] * n_pts))
            .replace("__TURNOVERS__", json.dumps(turnover_list))
            .replace("__WEATHER_JSON__", json.dumps(w_obj, ensure_ascii=False))
            .replace("__CLOUD_TLINES__", json.dumps(cloud_tlines_list, ensure_ascii=False))
            .replace("__USE_CLOUD_AUTH__", "true" if use_cloud_authority else "false")
            .replace("__DISP_DAYS__", str(initial_disp_days)).replace("__INIT_END__", str(end_idx))
            )


def get_tech_tab_html(
    fig_btm,
    df: pd.DataFrame,
    chart_id: str,
    tech_height: int = 540,
    initial_disp_days: int = 20,
    initial_end_idx: int = None
) -> str:
    """
    【修訂說明 2026-11-30】【修改目的與防呆防錯原因】：
    1. 修改目的：同步將個股指標十字準線預設 `_offset` fallback 調整為 `44`／`4`，配合收窄左右留白後的手機與桌機雙端對齊。
    2. 防呆防錯原因：於 `renderInfo(idx)` 同步寫入頂部與底部資訊條，確保滑動十字準線與跨圖同步時上下完全一致。
    """
    n_pts = len(df)
    end_idx = n_pts - 1 if initial_end_idx is None else initial_end_idx
    dates_list = _extract_dates_list(df)
    fig_tech = fig_btm["tech"] if isinstance(fig_btm, dict) and "tech" in fig_btm else getattr(fig_btm, "_fig_tech", fig_btm)

    tpl = COMMON_CSS + """
    <div class="frame-root" id="__CID___tech_root">
        <div id="__CID___info_tech" class="pane-info-bar" style="margin-bottom:3px;">正在載入指標...</div>
        <div id="__CID___tech" class="touch-plot-box" style="height:__TECH_H__px;"><div id="__CID___line_tech" class="sync-crosshair-line"></div></div>
        <div id="__CID___info_tech_btm" class="pane-info-bar" style="margin-top:3px;">正在載入指標...</div>
    </div>
    <script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script>
    <script>(function(){__HELPERS__
    var pTech=__P_TECH__,dates=__DATES__,ks=__KS__,ds=__DS__,difs=__DIFS__,macds=__MACDS__,oscs=__OSCS__,obvs=__OBVS__,obvMas=__OBVMAS__;
    var bias20s=__BIAS20__,bias120s=__BIAS120__,bias240s=__BIAS240__,bias1200s=__BIAS1200__;
    var totalPoints=dates.length,initEnd=__INIT_END__,targetDays=Number(__DISP_DAYS__)||20;
    var currentR0=Math.max(0,initEnd-targetDays+1)-0.5,currentR1=initEnd+0.5,isUpdating=false;
    var elTech=document.getElementById('__CID___tech'),infoTech=document.getElementById('__CID___info_tech'),infoTechBtm=document.getElementById('__CID___info_tech_btm'),lineTech=document.getElementById('__CID___line_tech');
    bindNoLongPress(elTech);
    function renderInfo(idx){if(idx<0||idx>=totalPoints)return;
        var d=dates[idx],oscClass=oscs[idx]>0?'val-up':(oscs[idx]<0?'val-dn':'');
        var htmlStr='<div><span class="tag-lbl"><b>'+d+'</b></span> <span class="tag-lbl"><b>KD(9)</b></span><span style="color:#e74c3c;">K:'+fmtNum(ks[idx],1)+'</span> <span style="color:#3498db;">D:'+fmtNum(ds[idx],1)+'</span> | <span class="tag-lbl"><b>OBV</b></span><span style="color:#16a085;">OBV:'+fmtNum(obvs[idx],0)+'</span> <span style="color:#8e44ad;">MA20:'+fmtNum(obvMas[idx],0)+'</span></div><div><span class="tag-lbl"><b>MACD('+d+')</b></span><span style="color:#f39c12;">DIF:'+fmtNum(difs[idx])+'</span> <span style="color:#2980b9;">MACD:'+fmtNum(macds[idx])+'</span> OSC:<span class="'+oscClass+'">'+fmtNum(oscs[idx])+'</span> | <span class="tag-lbl"><b>乖離率</b></span><span style="color:#e67e22;">20日:</span>'+fmtBias(bias20s[idx])+' <span style="color:#2980b9;">120日:</span>'+fmtBias(bias120s[idx])+' <span style="color:#8e44ad;">240日:</span>'+fmtBias(bias240s[idx])+' <span style="color:#e74c3c;">1200日:</span>'+fmtBias(bias1200s[idx])+'</div>';
        if(infoTech)infoTech.innerHTML=htmlStr;
        if(infoTechBtm)infoTechBtm.innerHTML=htmlStr;
    }
    for(var r=1;r<=4;r++){var kt=r===1?'xaxis':'xaxis'+r;if(pTech.layout&&pTech.layout[kt])pTech.layout[kt].range=[currentR0,currentR1];}
    Plotly.newPlot(elTech,pTech.data,pTech.layout,PLOTLY_LOCKED_CFG).then(function(){renderInfo(initEnd);
        elTech.on('plotly_relayout',function(ed){if(isUpdating)return;var r0=null,r1=null;
            for(var k=1;k<=4;k++){var p=k===1?'xaxis':'xaxis'+k;if(ed[p+'.range[0]']!==undefined)r0=ed[p+'.range[0]'];if(ed[p+'.range[1]']!==undefined)r1=ed[p+'.range[1]'];}
            if(r0===null||r1===null||(Math.abs(r0-currentR0)<0.001&&Math.abs(r1-currentR1)<0.001))return;
            isUpdating=true;var span=r1-r0,maxB=(totalPoints-1)+0.5;
            if(r1>maxB){r1=maxB;r0=r1-span;}currentR0=r0;currentR1=r1;
            var upd={};for(var i=1;i<=4;i++)upd[(i===1?'xaxis':'xaxis'+i)+'.range']=[r0,r1];
            broadcastToSiblings({type:'MCHART_SYNC_XRANGE',r0:r0,r1:r1});
            Plotly.relayout(elTech,upd).finally(function(){setTimeout(function(){isUpdating=false;},8);});
        });
        window.addEventListener('message',function(ev){var msg=ev.data||{};
            if(msg.type==='MCHART_SYNC_XRANGE'&&!isUpdating){isUpdating=true;currentR0=msg.r0;currentR1=msg.r1;
                var upd={};for(var i=1;i<=4;i++)upd[(i===1?'xaxis':'xaxis'+i)+'.range']=[currentR0,currentR1];
                Plotly.relayout(elTech,upd).finally(function(){setTimeout(function(){isUpdating=false;},8);});
            }else if(msg.type==='MCHART_SYNC_FOCUS'){if(msg.showLine&&msg.idx>=0){renderInfo(msg.idx);var xa=elTech._fullLayout?elTech._fullLayout.xaxis:null;if(xa&&typeof xa.c2p==='function'){lineTech.style.left=(xa.c2p(msg.idx)+(xa._offset||44))+'px';lineTech.style.display='block';}}
                else lineTech.style.display='none';
            }
        });
        function onMove(e){var cx=(e.touches&&e.touches.length>0)?e.touches[0].clientX:e.clientX;if(cx===undefined)return;
            var rect=elTech.getBoundingClientRect(),relX=cx-rect.left,xa=elTech._fullLayout?elTech._fullLayout.xaxis:null;
            if(!xa||typeof xa.p2c!=='function')return;var pL=xa._offset??44,pLen=xa._length??(rect.width-pL-4);if(relX<pL||relX>pL+pLen)return;
            var idx=Math.round(xa.p2c(relX-pL));
            if(idx>=0&&idx<totalPoints){renderInfo(idx);lineTech.style.left=(xa.c2p(idx)+pL)+'px';lineTech.style.display='block';broadcastToSiblings({type:'MCHART_SYNC_FOCUS',idx:idx,showLine:true});}
        }
        function onLeave(){lineTech.style.display='none';broadcastToSiblings({type:'MCHART_SYNC_FOCUS',idx:-1,showLine:false});}
        elTech.addEventListener('mousemove',onMove);elTech.addEventListener('touchmove',onMove,{passive:true});
        elTech.addEventListener('touchstart',onMove,{passive:true});elTech.addEventListener('mouseleave',onLeave);
    });})();</script>"""
    return (tpl.replace("__CID__", chart_id).replace("__HELPERS__", SHARED_JS_HELPERS).replace("__TECH_H__", str(tech_height))
            .replace("__P_TECH__", fig_tech.to_json()).replace("__DATES__", json.dumps(dates_list))
            .replace("__KS__", json.dumps(df['K'].fillna(0).tolist() if 'K' in df.columns else [0] * n_pts))
            .replace("__DS__", json.dumps(df['D'].fillna(0).tolist() if 'D' in df.columns else [0] * n_pts))
            .replace("__DIFS__", json.dumps(df['DIF'].fillna(0).tolist() if 'DIF' in df.columns else [0] * n_pts))
            .replace("__MACDS__", json.dumps(df['MACD'].fillna(0).tolist() if 'MACD' in df.columns else [0] * n_pts))
            .replace("__OSCS__", json.dumps(df['OSC'].fillna(0).tolist() if 'OSC' in df.columns else [0] * n_pts))
            .replace("__OBVS__", json.dumps(df['OBV'].fillna(0).tolist() if 'OBV' in df.columns else [0] * n_pts))
            .replace("__OBVMAS__", json.dumps(df['OBV_MA20'].fillna(0).tolist() if 'OBV_MA20' in df.columns else [0] * n_pts))
            .replace("__BIAS20__", _series_to_json_nullable(df, 'BIAS_20', n_pts))
            .replace("__BIAS120__", _series_to_json_nullable(df, 'BIAS_120', n_pts))
            .replace("__BIAS240__", _series_to_json_nullable(df, 'BIAS_240', n_pts))
            .replace("__BIAS1200__", _series_to_json_nullable(df, 'BIAS_1200', n_pts))
            .replace("__DISP_DAYS__", str(initial_disp_days)).replace("__INIT_END__", str(end_idx))
            )


## EOF frontend.py
