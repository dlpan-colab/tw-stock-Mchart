"""
frontend.py - 前端 HTML/CSS 渲染模組（主圖、指標、環境指標、籌碼與分點總入口）
(依邏輯職責拆分為 frnt_broker.py、frnt_env_chip.py 與本主圖/指標渲染總入口，維持 100% 向後相容匯出)
版本: 202612011020
"""

import json
import pandas as pd

MODULE_NAME = "frontend"
MODULE_VERSION = "202612011020"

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

# 【修訂說明 2026-12-01】【修改目的與防呆防錯原因】：
# 1. 修改目的：採方案 B 保留下拉選單打字搜尋功能，新增 `scheduleBlurParentInputs()` 於手指按住（`touchstart`）與
#    手指放開（`touchend` / `touchcancel` / `mouseup`）及短延遲（20ms/90ms）時解除父視窗殘留 `<input>` 焦點，
#    防止行動瀏覽器在手指放開瞬間將焦點交還父視窗而彈出虛擬鍵盤。
# 2. 防呆防錯原因：以 `try...catch` 包裹跨 frame DOM 存取，並使用 `{passive:true}` 確保不影響 K 線左右平移拖曳。
TOP_JS_HELPERS = SHARED_JS_HELPERS + """
function blurParentInputs(){try{if(window.parent&&window.parent.document){var ae=window.parent.document.activeElement;if(ae&&ae!==window.parent.document.body&&typeof ae.blur==='function'){var tag=(ae.tagName||'').toUpperCase();if(tag==='INPUT'||tag==='TEXTAREA'||ae.isContentEditable)ae.blur();}}}catch(e){}}
function scheduleBlurParentInputs(){blurParentInputs();setTimeout(blurParentInputs,20);setTimeout(blurParentInputs,90);}
"""


def get_legend_html(version_tag: str = "202612011020") -> str:
    """
    【修訂說明 2026-11-27】【修改目的與防呆防錯原因】：
    1. 修改目的：依需求縮減頂部圖例區塊，僅保留 `📌 圖例說明： ▲ 周轉≥10% ｜ ▼ 周轉≥20%` 單行顯示，
       其餘折線與指標顏色改由各副圖標題同色文字直接標示。
    2. 防呆防錯原因：維持原有外層樣式容器高度與字體規格，避免版面跳動。
    """
    return """
    <div style="font-size:12px; color:#334155; background:#f1f5f9; padding:5px 8px; border-radius:5px; margin-bottom:4px; line-height:1.5;">
        <b>📌 圖例說明：</b>
        <span style="color:#1e3799; font-weight:bold;">▲</span> 周轉≥10% ｜
        <span style="color:#d4ac0d; font-weight:bold;">▼</span> 周轉≥20%
    </div>
    """


def get_top_chart_html(fig_top, df: pd.DataFrame, chart_id: str, top_height: int = 270, initial_disp_days: int = 20, initial_end_idx: int = None, weather_payload: dict = None) -> str:
    """
    【修訂說明 2026-12-01】【修改目的與防呆防錯原因】：
    1. 修改目的：依方案 B 於主圖渲染完成、`touchstart` 及手指放開（`touchend` / `touchcancel` / `mouseup`）時呼叫
       `scheduleBlurParentInputs()`，徹底避免手指放開主圖瞬間父視窗 `st.selectbox` 焦點回彈彈出手機鍵盤。
    2. 防呆防錯原因：完整保留藍/黃/紫均線對應色、灰色氣候帶上下二列垂直對齊與既有跨圖同步邏輯。
    """
    n_pts = len(df)
    end_idx = n_pts - 1 if initial_end_idx is None else initial_end_idx
    dates_list = _extract_dates_list(df)
    vols_list = df['Volume_Sheets'].tolist() if 'Volume_Sheets' in df.columns else (df['Volume'] / 1000.0).tolist()
    to_col = 'Turnover_Rate' if 'Turnover_Rate' in df.columns else ('TurnoverRate' if 'TurnoverRate' in df.columns else None)
    turnover_list = df[to_col].fillna(0).tolist() if to_col else [0] * n_pts
    w_obj = weather_payload if isinstance(weather_payload, dict) else {"enabled": False, "items": []}

    tpl = COMMON_CSS + """
    <div class="frame-root" id="__CID___root">
        <div id="__CID___info1" class="pane-info-bar" style="margin-bottom:2px;">正在載入...</div>
        <div id="__CID___top" class="touch-plot-box" style="height:__TOP_H__px;">
            <div id="__CID___line_x" class="sync-crosshair-line"></div>
            <div id="__CID___line_y" class="sync-price-line"></div>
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
        var rootEl=document.getElementById('__CID___root'),elTop=document.getElementById('__CID___top'),info1=document.getElementById('__CID___info1');
        var lineX=document.getElementById('__CID___line_x'),lineY=document.getElementById('__CID___line_y');
        bindNoLongPress(elTop);
        var baseAnns=Array.isArray(pTop.layout.annotations)?pTop.layout.annotations.slice():[];
        function resolveWeatherRowIcons(it){
            if(!it)return{t:'',r:''};
            var t=(it.temp_icon!==undefined&&it.temp_icon!==null)?String(it.temp_icon):'';
            var r=(it.rain_icon!==undefined&&it.rain_icon!==null)?String(it.rain_icon):'';
            if(!t&&!r&&it.icon){
                var raw=String(it.icon);
                if(raw.indexOf('❄️')>=0)t='❄️';
                else if(raw.indexOf('☀️')>=0)t='☀️';
                if(raw.indexOf('🌧️')>=0||raw.indexOf('🌧')>=0)r='🌧️';
                else if(raw.indexOf('🌤️')>=0||raw.indexOf('🌤')>=0)r='🌤️';
            }
            return{t:t,r:r};
        }
        function buildTopAnnotations(r0,r1){
            var anns=baseAnns.slice();
            if(weatherEnabled){
                anns.push({
                    x:0.0,y:-0.278,xref:'paper',yref:'paper',xanchor:'left',yanchor:'middle',
                    text:'<b>台北氣候變化（上列：❄️變冷/☀️回暖 ｜ 下列：🌧️下雨/🌤️雨停）</b>',
                    font:{size:10.5,color:'#0f172a'},bgcolor:'rgba(255,255,255,0.92)',borderpad:1,showarrow:false
                });
                if(weatherItems.length>0){
                    var s=Math.max(0,Math.ceil(r0)),e=Math.min(totalPoints-1,Math.floor(r1));
                    var span=Math.max(1,e-s+1);
                    var step=span>90?Math.ceil(span/90):1;
                    for(var i=s;i<=e;i+=step){
                        var it=(i<weatherItems.length)?weatherItems[i]:null;
                        var pair=resolveWeatherRowIcons(it);
                        if(pair.t){
                            anns.push({
                                x:dates[i],y:-0.128,xref:'x',yref:'paper',xanchor:'center',yanchor:'middle',
                                text:pair.t,
                                font:{size:12,color:'#0f172a'},
                                showarrow:false
                            });
                        }
                        if(pair.r){
                            anns.push({
                                x:dates[i],y:-0.195,xref:'x',yref:'paper',xanchor:'center',yanchor:'middle',
                                text:pair.r,
                                font:{size:12,color:'#0f172a'},
                                showarrow:false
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
        function renderInfo(idx){if(idx<0||idx>=totalPoints)return;
            var d=dates[idx],c=closes[idx],o=opens[idx],h=highs[idx],l=lows[idx],prev=idx>0?closes[idx-1]:o;
            var diff=c-prev,pct=prev?(diff/prev*100):0,cls=diff>0?'val-up':(diff<0?'val-dn':'');
            var wHtml='';
            if(weatherEnabled&&idx<weatherItems.length){
                var wi=weatherItems[idx];
                if(wi&&wi.t_mean!==null&&wi.t_mean!==undefined){
                    var rainTxt=(wi.rain!==null&&wi.rain!==undefined&&Number(wi.rain)>0)?(' 雨:'+Number(wi.rain).toFixed(1)+'mm'):'';
                    wHtml=' ｜ <span class="tag-lbl"><b>氣候(台北):</b></span><span style="color:#0f172a;font-weight:600;">'+Number(wi.t_mean).toFixed(1)+'°C '+wi.status_text+rainTxt+'</span>';
                }else{
                    wHtml=' ｜ <span class="tag-lbl"><b>氣候(台北):</b></span><span style="color:#64748b;">無資料</span>';
                }
            }
            var maHtml='<span style="color:#2563eb;font-weight:bold;">MA5:'+fmtNum(ma5s[idx])+'</span> <span style="color:#ca8a04;font-weight:bold;">MA20:'+fmtNum(ma20s[idx])+'</span> <span style="color:#9b59b6;font-weight:bold;">MA60:'+fmtNum(ma60s[idx])+'</span>';
            info1.innerHTML='<span class="tag-lbl"><b>'+d+'</b></span>開:<span class="'+(o>prev?'val-up':(o<prev?'val-dn':''))+'">'+fmtNum(o)+'</span> 高:<span class="'+(h>prev?'val-up':(h<prev?'val-dn':''))+'">'+fmtNum(h)+'</span> 低:<span class="'+(l>prev?'val-up':(l<prev?'val-dn':''))+'">'+fmtNum(l)+'</span> 收:<span class="'+cls+'">'+fmtNum(c)+' ('+(diff>0?'+':'')+fmtNum(diff)+', '+(pct>0?'+':'')+fmtNum(pct)+'%)</span> 量:'+fmtNum(vols[idx],0)+'張 <span class="tag-lbl"><b>換手:'+fmtNum(turnovers[idx])+'%</b></span> '+maHtml+wHtml;
            pushTopH();
        }
        var b0=calcBounds(currentR0,currentR1);
        var baseTopH=Number(__TOP_H__)||296;
        pTop.layout.height=weatherEnabled?(baseTopH+18):baseTopH;
        elTop.style.height=pTop.layout.height+'px';
        pTop.layout.xaxis.range=[currentR0,currentR1];if(pTop.layout.xaxis2)pTop.layout.xaxis2.range=[currentR0,currentR1];
        pTop.layout.yaxis.range=b0.p;if(pTop.layout.yaxis2){pTop.layout.yaxis2.range=b0.v;pTop.layout.yaxis2.tick0=0;}
        if(weatherEnabled){
            pTop.layout.margin=pTop.layout.margin||{};
            pTop.layout.margin.b=Math.max(Number(pTop.layout.margin.b)||28,76);
            pTop.layout.margin.autoexpand=false;
            pTop.layout.shapes=Array.isArray(pTop.layout.shapes)?pTop.layout.shapes.slice():[];
            pTop.layout.shapes.push({
                type:'rect',xref:'paper',x0:0,x1:1,yref:'paper',y0:-0.235,y1:-0.088,
                fillcolor:'rgba(226,232,240,0.92)',line:{color:'rgba(148,163,184,0.95)',width:1}
            });
        }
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
                var relUpd={'xaxis.range':[r0,r1],'xaxis2.range':[r0,r1],'yaxis.range':vb.p,'yaxis2.range':vb.v};
                if(weatherEnabled)relUpd['annotations']=buildTopAnnotations(r0,r1);
                Plotly.relayout(elTop,relUpd).finally(function(){setTimeout(function(){isUpdating=false;},8);});
            });
            window.addEventListener('message',function(ev){var msg=ev.data||{};
                if(msg.type==='MCHART_SYNC_XRANGE'&&!isUpdating){isUpdating=true;currentR0=msg.r0;currentR1=msg.r1;var vb=calcBounds(currentR0,currentR1);
                    var relUpd={'xaxis.range':[currentR0,currentR1],'xaxis2.range':[currentR0,currentR1],'yaxis.range':vb.p,'yaxis2.range':vb.v};
                    if(weatherEnabled)relUpd['annotations']=buildTopAnnotations(currentR0,currentR1);
                    Plotly.relayout(elTop,relUpd).finally(function(){setTimeout(function(){isUpdating=false;},8);});
                }else if(msg.type==='MCHART_SYNC_FOCUS'&&msg.idx>=0)renderInfo(msg.idx);
            });
            function onMove(e){if(e&&e.type==='touchstart')scheduleBlurParentInputs();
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
            function onRelease(){scheduleBlurParentInputs();}
            function onLeave(){lineX.style.display='none';lineY.style.display='none';broadcastToSiblings({type:'MCHART_SYNC_FOCUS',idx:-1,showLine:false});}
            elTop.addEventListener('mousemove',onMove);elTop.addEventListener('touchmove',onMove,{passive:true});
            elTop.addEventListener('touchstart',onMove,{passive:true});elTop.addEventListener('touchend',onRelease,{passive:true});
            elTop.addEventListener('touchcancel',onRelease,{passive:true});elTop.addEventListener('mouseup',onRelease);
            elTop.addEventListener('mouseleave',onLeave);
        });
    })();</script>"""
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
            .replace("__DISP_DAYS__", str(initial_disp_days)).replace("__INIT_END__", str(end_idx))
            )


def get_tech_tab_html(fig_btm, df: pd.DataFrame, chart_id: str, tech_height: int = 540, initial_disp_days: int = 20, initial_end_idx: int = None) -> str:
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
                }else if(msg.type==='MCHART_SYNC_FOCUS'){if(msg.showLine&&msg.idx>=0){renderInfo(msg.idx);var xa=elTech._fullLayout?elTech._fullLayout.xaxis:null;if(xa&&typeof xa.c2p==='function'){lineTech.style.left=(xa.c2p(msg.idx)+(xa._offset||44))+'px';lineTech.style.display='block';}} else lineTech.style.display='none';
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
        });
    })();</script>"""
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
