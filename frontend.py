"""
frontend.py - 前端 HTML/CSS 渲染模組（主圖、指標、環境指標、籌碼與分點總入口）
(依邏輯職責拆分為 frnt_broker.py 與本主圖/指標/環境指標/籌碼渲染總入口，維持 100% 向後相容匯出)
版本: 202611302245
"""

import json
import pandas as pd

MODULE_NAME = "frontend"
MODULE_VERSION = "202611302245"

from frnt_broker import (
    COMMON_CSS,
    BROKER_SHARED_CSS,
    _extract_dates_list,
    _detect_gov_index_unit,
    get_broker_stats_tab_html,
    get_broker_daily_tab_html,
    get_broker_tab_html,
)


def get_legend_html(version_tag: str = "202611302245") -> str:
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


def _series_to_json_nullable(df: pd.DataFrame, col: str, n_pts: int) -> str:
    if col not in df.columns:
        return json.dumps([None] * n_pts)
    return json.dumps([None if pd.isna(v) else float(v) for v in df[col].tolist()])


# 【修訂說明 2026-11-27】【修改目的與防呆防錯原因】：
# 1. 修改目的：新增共用 `PLOTLY_LOCKED_CFG`（`editable:false` 與全套 `edits:{...:false}`）及 `bindNoLongPress(el)` 攔截長按 `contextmenu`，
#    徹底關閉手機長按主圖/指標/籌碼 SVG 元素時觸發震動選取與進入可編輯文字框（如出現灰底數字與可鍵入 123456）之行為。
# 2. 防呆防錯原因：維持 `responsive:true`、`displayModeBar:false` 與 `scrollZoom:false`，不影響左右拖曳平移 K 線與觸控滑動準線。
SHARED_JS_HELPERS = """
var PLOTLY_LOCKED_CFG={responsive:true,displayModeBar:false,scrollZoom:false,editable:false,edits:{annotationPosition:false,annotationTail:false,annotationText:false,axisTitleText:false,colorbarPosition:false,colorbarTitleText:false,legendPosition:false,legendText:false,shapePosition:false,titleText:false}};
function bindNoLongPress(el){if(!el)return;el.addEventListener('contextmenu',function(e){e.preventDefault();return false;});}
function broadcastToSiblings(p){try{if(window.parent&&window.parent.frames){for(var i=0;i<window.parent.frames.length;i++){if(window.parent.frames[i]!==window)window.parent.frames[i].postMessage(p,'*');}}}catch(e){}}
function fmtNum(v,d){if(v===null||v===undefined||isNaN(v))return'-';return Number(v).toFixed(d!==undefined?d:2);}
function fmtBias(v){if(v===null||v===undefined||isNaN(v))return'-';var n=Number(v),s=(n>0?'+':'')+n.toFixed(2)+'%';return n>0?'<span class="val-up">'+s+'</span>':(n<0?'<span class="val-dn">'+s+'</span>':s);}
function fmtDiff(v,d){if(v===null||v===undefined||isNaN(v))return'-';var n=Number(v),s=n.toFixed(d!==undefined?d:0);return n>0?'<span class="val-up">+'+s+'</span>':(n<0?'<span class="val-dn">'+s+'</span>':s);}
"""


def get_top_chart_html(fig_top, df: pd.DataFrame, chart_id: str, top_height: int = 270, initial_disp_days: int = 20, initial_end_idx: int = None, weather_payload: dict = None) -> str:
    """
    【修訂說明 2026-11-30】【修改目的與防呆防錯原因】：
    1. 修改目的：配合手機版左右留白收窄為 `l=44, r=4`，當 `pTop.layout.margin.l < 60`（手機緊湊模式）時，
       不再強制撐開左邊距為 `84px`，並將「台北氣候變化」短標改置於灰色氣候帶最左端內側（`x=0.006, xanchor='left'`），
       使主圖 K 線 X 軸水平起訖範圍與「個股指標」、「籌碼」完全垂直對齊。
    2. 防呆防錯原因：桌機版（`l >= 60`）仍維持外側靠右標籤（`x=-0.008`），且 `baseAnns` 完整保留波段 `〔頭〕`／`〔底〕` 轉折標記。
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
        var isCompactMargin=Boolean(pTop.layout&&pTop.layout.margin&&Number(pTop.layout.margin.l)<60);
        function buildTopAnnotations(r0,r1){
            var anns=baseAnns.slice();
            if(weatherEnabled){
                if(isCompactMargin){
                    anns.push({
                        x:0.006,y:-0.142,xref:'paper',yref:'paper',xanchor:'left',yanchor:'middle',
                        text:'<b>台北氣候</b>',
                        font:{size:10.5,color:'#0f172a'},bgcolor:'rgba(255,255,255,0.86)',borderpad:1,showarrow:false
                    });
                }else{
                    anns.push({
                        x:-0.008,y:-0.142,xref:'paper',yref:'paper',xanchor:'right',yanchor:'middle',
                        text:'<b>台北氣候變化</b>',
                        font:{size:12,color:'#0f172a'},bgcolor:'rgba(255,255,255,0.92)',borderpad:1,showarrow:false
                    });
                }
                if(weatherItems.length>0){
                    var s=Math.max(0,Math.ceil(r0)),e=Math.min(totalPoints-1,Math.floor(r1));
                    var span=Math.max(1,e-s+1);
                    var step=span>90?Math.ceil(span/90):1;
                    for(var i=s;i<=e;i+=step){
                        if(isCompactMargin&&i<=s+1)continue;
                        var it=(i<weatherItems.length)?weatherItems[i]:null;
                        var ic=(it&&it.icon)?String(it.icon):'';
                        if(ic){
                            anns.push({
                                x:dates[i],y:-0.142,xref:'x',yref:'paper',xanchor:'center',yanchor:'middle',
                                text:ic,
                                font:{size:13,color:'#0f172a'},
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
            info1.innerHTML='<span class="tag-lbl"><b>'+d+'</b></span>開:<span class="'+(o>prev?'val-up':(o<prev?'val-dn':''))+'">'+fmtNum(o)+'</span> 高:<span class="'+(h>prev?'val-up':(h<prev?'val-dn':''))+'">'+fmtNum(h)+'</span> 低:<span class="'+(l>prev?'val-up':(l<prev?'val-dn':''))+'">'+fmtNum(l)+'</span> 收:<span class="'+cls+'">'+fmtNum(c)+' ('+(diff>0?'+':'')+fmtNum(diff)+', '+(pct>0?'+':'')+fmtNum(pct)+'%)</span> 量:'+fmtNum(vols[idx],0)+'張 <span class="tag-lbl"><b>換手:'+fmtNum(turnovers[idx])+'%</b></span> MA5:'+fmtNum(ma5s[idx])+' MA20:'+fmtNum(ma20s[idx])+' MA60:'+fmtNum(ma60s[idx])+wHtml;
            pushTopH();
        }
        var b0=calcBounds(currentR0,currentR1);
        pTop.layout.height=Number(__TOP_H__)||296;
        pTop.layout.xaxis.range=[currentR0,currentR1];if(pTop.layout.xaxis2)pTop.layout.xaxis2.range=[currentR0,currentR1];
        pTop.layout.yaxis.range=b0.p;if(pTop.layout.yaxis2){pTop.layout.yaxis2.range=b0.v;pTop.layout.yaxis2.tick0=0;}
        if(weatherEnabled){
            pTop.layout.margin=pTop.layout.margin||{};
            if(!isCompactMargin){
                pTop.layout.margin.l=Math.max(Number(pTop.layout.margin.l)||60,84);
            }
            pTop.layout.margin.b=Math.max(Number(pTop.layout.margin.b)||28,58);
            pTop.layout.margin.autoexpand=false;
            pTop.layout.shapes=Array.isArray(pTop.layout.shapes)?pTop.layout.shapes.slice():[];
            pTop.layout.shapes.push({
                type:'rect',xref:'paper',x0:0,x1:1,yref:'paper',y0:-0.205,y1:-0.080,
                fillcolor:'rgba(226,232,240,0.92)',line:{color:'rgba(148,163,184,0.95)',width:1}
            });
        }
        pTop.layout.annotations=buildTopAnnotations(currentR0,currentR1);
        Plotly.newPlot(elTop,pTop.data,pTop.layout,PLOTLY_LOCKED_CFG).then(function(){renderInfo(initEnd);pushTopH();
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
            function onMove(e){var cx=(e.touches&&e.touches.length>0)?e.touches[0].clientX:e.clientX;if(cx===undefined)return;
                var rect=elTop.getBoundingClientRect(),relX=cx-rect.left,xa=elTop._fullLayout?elTop._fullLayout.xaxis:null,ya=elTop._fullLayout?elTop._fullLayout.yaxis:null;
                if(!xa||typeof xa.p2c!=='function')return;
                var pL=xa._offset??44,pLen=xa._length??(rect.width-pL-4);if(relX<pL||relX>pL+pLen)return;
                var idx=Math.round(xa.p2c(relX-pL));
                if(idx>=0&&idx<totalPoints){renderInfo(idx);lineX.style.left=(xa.c2p(idx)+pL)+'px';lineX.style.display='block';
                    if(ya&&typeof ya.c2p==='function'&&closes[idx]!=null){lineY.style.top=(ya.c2p(closes[idx])+(ya._offset||0))+'px';lineY.style.display='block';}
                    broadcastToSiblings({type:'MCHART_SYNC_FOCUS',idx:idx,showLine:true});
                }
            }
            function onLeave(){lineX.style.display='none';lineY.style.display='none';broadcastToSiblings({type:'MCHART_SYNC_FOCUS',idx:-1,showLine:false});}
            elTop.addEventListener('mousemove',onMove);elTop.addEventListener('touchmove',onMove,{passive:true});
            elTop.addEventListener('touchstart',onMove,{passive:true});elTop.addEventListener('mouseleave',onLeave);
        });
    })();</script>"""
    return (tpl.replace("__CID__", chart_id).replace("__HELPERS__", SHARED_JS_HELPERS).replace("__TOP_H__", str(top_height))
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


def get_env_vix_tab_html(df: pd.DataFrame, chart_id: str, vix_payload: dict, env_height: int = 340, initial_disp_days: int = 20, initial_end_idx: int = None, weather_payload: dict = None) -> str:
    """
    【修訂說明 2026-11-30】【修改目的與防呆防錯原因】：
    1. 修改目的：手機版（`window.innerWidth <= 768`）環境指標副圖同步收窄左右留白為 `l=44, r=4`（桌機版維持 `l:60, r:15`），
       確保「🌍 環境指標」折線圖與主圖 K 線 X 軸水平範圍上下垂直對齊。
    2. 防呆防錯原因：保留 `weather_payload` 簽名參數維持向後相容，VIX 雙軸（`y` 與 `y2`）動態縮放與跨圖同步邏輯完整保留。
    """
    n_pts = len(df)
    end_idx = n_pts - 1 if initial_end_idx is None else initial_end_idx
    dates_list = _extract_dates_list(df)
    month_ticks_vals, month_ticks_text = [], []
    cur_m = None
    for i, d in enumerate(df.index):
        m_str = d.strftime('%Y-%m')
        if m_str != cur_m:
            cur_m = m_str
            month_ticks_vals.append(dates_list[i])
            month_ticks_text.append(d.strftime('%m月'))

    series_list = (vix_payload or {}).get("series") or []

    tpl = COMMON_CSS + """
    <div class="frame-root" id="__CID___env_root">
        <div id="__CID___info_env" class="pane-info-bar" style="margin-bottom:3px;">正在載入環境風險指標...</div>
        <div id="__CID___env" class="touch-plot-box" style="height:__ENV_H__px;"><div id="__CID___line_env" class="sync-crosshair-line"></div></div>
        <div id="__CID___info_env_btm" class="pane-info-bar" style="margin-top:3px;">正在載入環境風險指標...</div>
    </div>
    <script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script>
    <script>(function(){__HELPERS__
        var dates=__DATES__,seriesList=__SERIES_JSON__,tickVals=__TICK_VALS__,tickTexts=__TICK_TEXTS__;
        var totalPoints=dates.length,initEnd=__INIT_END__,targetDays=Number(__DISP_DAYS__)||20;
        var currentR0=Math.max(0,initEnd-targetDays+1)-0.5,currentR1=initEnd+0.5,isUpdating=false;
        var rootEl=document.getElementById('__CID___env_root'),elEnv=document.getElementById('__CID___env');
        var infoEnv=document.getElementById('__CID___info_env'),infoEnvBtm=document.getElementById('__CID___info_env_btm');
        var lineEnv=document.getElementById('__CID___line_env');
        var isNarrow=(window.innerWidth||400)<=768;
        var envMarginL=isNarrow?44:60,envMarginR=isNarrow?4:15,envTickSz=isNarrow?10:11;
        bindNoLongPress(elEnv);
        function isSecAxisSeries(s){
            if(!s)return false;
            return (s.key==='sox_vix'||s.key==='oil_vix'||s.code==='VXSMH'||s.code==='^OVX');
        }
        function calcYBounds(r0,r1){
            var s=Math.max(0,Math.floor(r0)),e=Math.min(totalPoints-1,Math.ceil(r1));
            var y1Min=Infinity,y1Max=-Infinity,y2Min=Infinity,y2Max=-Infinity;
            for(var k=0;k<seriesList.length;k++){
                var ser=seriesList[k],vals=ser.values||[],sec=isSecAxisSeries(ser);
                for(var i=s;i<=e;i++){
                    var v=vals[i];
                    if(v!==null&&v!==undefined&&!isNaN(Number(v))){
                        var nv=Number(v);
                        if(sec){if(nv<y2Min)y2Min=nv;if(nv>y2Max)y2Max=nv;}
                        else{if(nv<y1Min)y1Min=nv;if(nv>y1Max)y1Max=nv;}
                    }
                }
            }
            var r1Out=(y1Min===Infinity)?[0,50]:[Math.max(0,y1Min-((y1Max>y1Min)?(y1Max-y1Min)*0.12:2.5)),y1Max+((y1Max>y1Min)?(y1Max-y1Min)*0.12:2.5)];
            var r2Out=(y2Min===Infinity)?[0,85]:[Math.max(0,y2Min-((y2Max>y2Min)?(y2Max-y2Min)*0.12:3.5)),y2Max+((y2Max>y2Min)?(y2Max-y2Min)*0.12:3.5)];
            return{y1:r1Out,y2:r2Out};
        }
        function renderInfo(idx){if(idx<0||idx>=totalPoints)return;
            var d=dates[idx];
            var parts=['<span class="tag-lbl"><b>'+d+'</b></span> <span class="tag-lbl"><b>全球VIX風險指數</b></span>'];
            if(!seriesList||seriesList.length===0){
                parts.push('<span style="color:#64748b;">請於下方勾選欲顯示之風險指數</span>');
            }else{
                for(var k=0;k<seriesList.length;k++){
                    var s=seriesList[k];
                    var v=(s.values&&idx<s.values.length)?s.values[idx]:null;
                    var valTxt=(v!==null&&v!==undefined&&!isNaN(Number(v)))?Number(v).toFixed(2):'無資料';
                    parts.push('<span style="color:'+s.color+';font-weight:bold;">■ '+s.label+'('+s.code+'):'+valTxt+'</span>');
                }
            }
            var htmlStr=parts.join(' ｜ ');
            if(infoEnv)infoEnv.innerHTML=htmlStr;
            if(infoEnvBtm)infoEnvBtm.innerHTML=htmlStr;
        }
        var traces=[];
        for(var i=0;i<seriesList.length;i++){
            var s=seriesList[i],sec=isSecAxisSeries(s);
            traces.push({
                type:'scatter',
                mode:'lines',
                x:dates,
                y:s.values,
                yaxis:sec?'y2':'y',
                name:s.label+'('+s.code+')',
                line:{color:s.color,width:1.8},
                connectgaps:true,
                hoverinfo:'none'
            });
        }
        var yb0=calcYBounds(currentR0,currentR1);
        var shapesList=[
            {type:'line',xref:'paper',x0:0,x1:1,yref:'y',y0:20,y1:20,line:{color:'rgba(148,163,184,0.55)',width:1,dash:'dot'}},
            {type:'line',xref:'paper',x0:0,x1:1,yref:'y',y0:30,y1:30,line:{color:'rgba(239,68,68,0.50)',width:1,dash:'dot'}}
        ];
        var annList=[
            {x:0.008,y:0.98,xref:'paper',yref:'y domain',xanchor:'left',yanchor:'top',
             text:'<b>全球 VIX 風險（波動率）指數</b>',
             font:{size:12,color:'#1e293b'},bgcolor:'rgba(255,255,255,0.88)',borderpad:2,showarrow:false}
        ];
        var layout={
            font:{size:12},
            template:'plotly_white',
            hovermode:false,
            dragmode:'pan',
            showlegend:false,
            height:Number(__ENV_H__)||340,
            margin:{l:envMarginL,r:envMarginR,t:12,b:28,autoexpand:false},
            xaxis:{
                type:'category',
                range:[currentR0,currentR1],
                domain:[0,1],
                showticklabels:true,
                tickvals:tickVals,
                ticktext:tickTexts,
                showspikes:false,
                tickfont:{size:11}
            },
            yaxis:{
                title:{text:''},
                domain:[0.0,1.0],
                range:yb0.y1,
                fixedrange:true,
                showspikes:false,
                tickfont:{size:envTickSz}
            },
            yaxis2:{
                title:{text:''},
                overlaying:'y',
                side:'right',
                range:yb0.y2,
                fixedrange:true,
                showticklabels:false,
                showgrid:false,
                zeroline:false,
                showspikes:false
            },
            shapes:shapesList,
            annotations:annList
        };
        Plotly.newPlot(elEnv,traces,layout,PLOTLY_LOCKED_CFG).then(function(){
            renderInfo(initEnd);
            if(typeof ResizeObserver!=='undefined'&&rootEl){
                var rzTimer=null;
                new ResizeObserver(function(){
                    clearTimeout(rzTimer);
                    rzTimer=setTimeout(function(){if(elEnv&&elEnv._fullLayout)Plotly.Plots.resize(elEnv);},50);
                }).observe(rootEl);
            }
            elEnv.on('plotly_relayout',function(ed){
                if(isUpdating)return;
                var r0=ed['xaxis.range[0]']??(ed['xaxis.range']?ed['xaxis.range'][0]:null);
                var r1=ed['xaxis.range[1]']??(ed['xaxis.range']?ed['xaxis.range'][1]:null);
                if(r0===null||r1===null||(Math.abs(r0-currentR0)<0.001&&Math.abs(r1-currentR1)<0.001))return;
                isUpdating=true;
                var span=r1-r0,maxB=(totalPoints-1)+0.5;
                if(r1>maxB){r1=maxB;r0=r1-span;}
                currentR0=r0;currentR1=r1;
                var yb=calcYBounds(r0,r1);
                broadcastToSiblings({type:'MCHART_SYNC_XRANGE',r0:r0,r1:r1});
                Plotly.relayout(elEnv,{'xaxis.range':[r0,r1],'yaxis.range':yb.y1,'yaxis2.range':yb.y2}).finally(function(){setTimeout(function(){isUpdating=false;},8);});
            });
            window.addEventListener('message',function(ev){
                var msg=ev.data||{};
                if(msg.type==='MCHART_SYNC_XRANGE'&&!isUpdating){
                    isUpdating=true;currentR0=msg.r0;currentR1=msg.r1;
                    var yb=calcYBounds(currentR0,currentR1);
                    Plotly.relayout(elEnv,{'xaxis.range':[currentR0,currentR1],'yaxis.range':yb.y1,'yaxis2.range':yb.y2}).finally(function(){setTimeout(function(){isUpdating=false;},8);});
                }else if(msg.type==='MCHART_SYNC_FOCUS'){
                    if(msg.showLine&&msg.idx>=0){
                        renderInfo(msg.idx);
                        var xa=elEnv._fullLayout?elEnv._fullLayout.xaxis:null;
                        if(xa&&typeof xa.c2p==='function'){
                            lineEnv.style.left=(xa.c2p(msg.idx)+(xa._offset||envMarginL))+'px';
                            lineEnv.style.display='block';
                        }
                    }else{
                        lineEnv.style.display='none';
                    }
                }
            });
            function onMove(e){
                var cx=(e.touches&&e.touches.length>0)?e.touches[0].clientX:e.clientX;
                if(cx===undefined)return;
                var rect=elEnv.getBoundingClientRect(),relX=cx-rect.left,xa=elEnv._fullLayout?elEnv._fullLayout.xaxis:null;
                if(!xa||typeof xa.p2c!=='function')return;
                var pL=xa._offset??envMarginL,pLen=xa._length??(rect.width-pL-envMarginR);
                if(relX<pL||relX>pL+pLen)return;
                var idx=Math.round(xa.p2c(relX-pL));
                if(idx>=0&&idx<totalPoints){
                    renderInfo(idx);
                    lineEnv.style.left=(xa.c2p(idx)+pL)+'px';
                    lineEnv.style.display='block';
                    broadcastToSiblings({type:'MCHART_SYNC_FOCUS',idx:idx,showLine:true});
                }
            }
            function onLeave(){
                lineEnv.style.display='none';
                broadcastToSiblings({type:'MCHART_SYNC_FOCUS',idx:-1,showLine:false});
            }
            elEnv.addEventListener('mousemove',onMove);
            elEnv.addEventListener('touchmove',onMove,{passive:true});
            elEnv.addEventListener('touchstart',onMove,{passive:true});
            elEnv.addEventListener('mouseleave',onLeave);
        });
    })();</script>"""
    return (tpl.replace("__CID__", chart_id)
            .replace("__HELPERS__", SHARED_JS_HELPERS)
            .replace("__ENV_H__", str(env_height))
            .replace("__DATES__", json.dumps(dates_list))
            .replace("__SERIES_JSON__", json.dumps(series_list, ensure_ascii=False))
            .replace("__TICK_VALS__", json.dumps(month_ticks_vals))
            .replace("__TICK_TEXTS__", json.dumps(month_ticks_text))
            .replace("__DISP_DAYS__", str(initial_disp_days))
            .replace("__INIT_END__", str(end_idx))
            )


def get_chip_tab_html(fig_btm, df: pd.DataFrame, chart_id: str, chip_height: int = 780, initial_disp_days: int = 20, initial_end_idx: int = None, m1_thresh: int = 1000, m2_thresh: int = 400) -> str:
    """
    【修訂說明 2026-11-30】【修改目的與防呆防錯原因】：
    1. 修改目的：同步將籌碼十字準線預設 `_offset` fallback 調整為 `44`／`4`，配合收窄左右留白後的手機與桌機雙端對齊。
    2. 防呆防錯原因：維持大盤（`^TWII`）、櫃買（`^TWOII`）與個股／ETF 完整長期與季別之融資／融券維持率顯示與動態 `xaxis\d*` 同步。
    """
    n_pts = len(df)
    end_idx = n_pts - 1 if initial_end_idx is None else initial_end_idx
    dates_list = _extract_dates_list(df)
    fig_chip = fig_btm["chip"] if isinstance(fig_btm, dict) and "chip" in fig_btm else getattr(fig_btm, "_fig_chip", fig_btm)
    fig_h = getattr(getattr(fig_chip, "layout", None), "height", None)
    resolved_chip_h = int(fig_h) if fig_h else int(chip_height)

    cid_upper = str(chart_id).upper()
    has_money_bal = ('Margin_Money_Bal' in df.columns and (df['Margin_Money_Bal'].fillna(0) != 0).any())
    zero_margin_bal = ('Margin_Bal' not in df.columns or (df['Margin_Bal'].fillna(0) == 0).all())
    is_twoii = ("^TWOII" in cid_upper) or ("TWOII" in cid_upper) or (has_money_bal and zero_margin_bal)
    is_tw_index = ("^TWII" in cid_upper) or ("TWII" in cid_upper) or is_twoii or has_money_bal

    tpl = COMMON_CSS + """
    <div class="frame-root" id="__CID___chip_root">
        <div id="__CID___info_ms" class="pane-info-bar" style="margin-bottom:3px;">正在載入資券...</div>
        <div id="__CID___info_chip" class="pane-info-bar" style="margin-bottom:3px;">正在載入法人集保...</div>
        <div id="__CID___chip" class="touch-plot-box" style="height:__CHIP_H__px;"><div id="__CID___line_chip" class="sync-crosshair-line"></div></div>
        <div id="__CID___info_ms_btm" class="pane-info-bar" style="margin-top:3px; margin-bottom:3px;">正在載入資券...</div>
        <div id="__CID___info_chip_btm" class="pane-info-bar" style="margin-bottom:2px;">正在載入法人集保...</div>
    </div>
    <script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script>
    <script>(function(){__HELPERS__
        var pChip=__P_CHIP__,dates=__DATES__,foreigns=__FOREIGNS__,trusts=__TRUSTS__,dealers=__DEALERS__,gov8s=__GOV8S__,mDiffs=__MDIFFS__,sDiffs=__SDIFFS__,rat=__RATIOS__;
        var mMaints=__MMAINTS__,mMaints60d=__MMAINTS60D__,sMaints=__SMAINTS__,sMaints60d=__SMAINTS60D__,mMoneyDiffs=__MMONEY__,isTwIndex=__IS_TW_INDEX__,isTwoii=__IS_TWOII__;
        var m1_pcts=__M1PCTS__,m2_pcts=__M2PCTS__,m1_thresh=__M1TH__,m2_thresh=__M2TH__;
        var totalPoints=dates.length,initEnd=__INIT_END__,targetDays=Number(__DISP_DAYS__)||20;
        var currentR0=Math.max(0,initEnd-targetDays+1)-0.5,currentR1=initEnd+0.5,isUpdating=false;
        var elChip=document.getElementById('__CID___chip'),infoMs=document.getElementById('__CID___info_ms'),infoChip=document.getElementById('__CID___info_chip');
        var infoMsBtm=document.getElementById('__CID___info_ms_btm'),infoChipBtm=document.getElementById('__CID___info_chip_btm'),lineChip=document.getElementById('__CID___line_chip');
        bindNoLongPress(elChip);
        function renderInfo(idx){if(idx<0||idx>=totalPoints)return;
            var d=dates[idx],mT=mDiffs[idx]!=null?Number(mDiffs[idx])/1000.0:null,sT=sDiffs[idx]!=null?Number(sDiffs[idx])/1000.0:null;
            var msHtml='',chipHtml='';
            if(isTwoii){msHtml='<span class="tag-lbl"><b>上櫃資券('+d+')</b></span>融券:'+fmtDiff(sT,2)+'千張 ｜ <b>融資金額:</b>'+fmtDiff(mMoneyDiffs[idx],2)+'億 ｜ <span style="color:#e67e22;font-weight:bold;">長期融資維持率:'+fmtNum(mMaints[idx])+'%</span> <span style="color:#16a085;font-weight:bold;">季融資維持率:'+fmtNum(mMaints60d[idx])+'%</span> <span style="color:#8e44ad;font-weight:bold;">長期融券維持率:'+fmtNum(sMaints[idx])+'%</span> <span style="color:#c0392b;font-weight:bold;">季融券維持率:'+fmtNum(sMaints60d[idx])+'%</span>';
                chipHtml='<span class="tag-lbl"><b>上櫃法人/官股[億]('+d+')</b></span>外資:'+fmtDiff(foreigns[idx],2)+' 投信:'+fmtDiff(trusts[idx],2)+' 自營:'+fmtDiff(dealers[idx],2)+' ｜ <b>八大官股:</b>'+fmtDiff(gov8s[idx],2);
            }else if(isTwIndex){msHtml='<span class="tag-lbl"><b>上市資券[千張]('+d+')</b></span>融資:'+fmtDiff(mT,2)+' 融券:'+fmtDiff(sT,2)+' ｜ <b>融資金額:</b>'+fmtDiff(mMoneyDiffs[idx],2)+'億 ｜ <span style="color:#e67e22;font-weight:bold;">長期融資維持率:'+fmtNum(mMaints[idx])+'%</span> <span style="color:#16a085;font-weight:bold;">季融資維持率:'+fmtNum(mMaints60d[idx])+'%</span> <span style="color:#8e44ad;font-weight:bold;">長期融券維持率:'+fmtNum(sMaints[idx])+'%</span> <span style="color:#c0392b;font-weight:bold;">季融券維持率:'+fmtNum(sMaints60d[idx])+'%</span>';
                chipHtml='<span class="tag-lbl"><b>上市法人/官股[億]('+d+')</b></span>外資:'+fmtDiff(foreigns[idx],2)+' 投信:'+fmtDiff(trusts[idx],2)+' 自營:'+fmtDiff(dealers[idx],2)+' ｜ <b>八大官股:</b>'+fmtDiff(gov8s[idx],2);
            }else{msHtml='<span class="tag-lbl"><b>資券[千張]('+d+')</b></span>融資:'+fmtDiff(mT,3)+' 融券:'+fmtDiff(sT,3)+' <span style="color:#e67e22;font-weight:bold;">券資比:'+fmtNum(rat[idx])+'%</span> <span style="color:#2980b9;font-weight:bold;">長期融資維持率:'+fmtNum(mMaints[idx])+'%</span> <span style="color:#16a085;font-weight:bold;">季融資維持率:'+fmtNum(mMaints60d[idx])+'%</span> <span style="color:#8e44ad;font-weight:bold;">長期融券維持率:'+fmtNum(sMaints[idx])+'%</span> <span style="color:#c0392b;font-weight:bold;">季融券維持率:'+fmtNum(sMaints60d[idx])+'%</span>';
                chipHtml='<span class="tag-lbl"><b>法人集保('+d+')</b></span>外資:'+fmtDiff(foreigns[idx],0)+' 投信:'+fmtDiff(trusts[idx],0)+' 自營:'+fmtDiff(dealers[idx],0)+' | ≥'+m1_thresh+'張: '+fmtNum(m1_pcts[idx])+'% ≥'+m2_thresh+'張: '+fmtNum(m2_pcts[idx])+'%';
            }
            if(infoMs)infoMs.innerHTML=msHtml;
            if(infoChip)infoChip.innerHTML=chipHtml;
            if(infoMsBtm)infoMsBtm.innerHTML=msHtml;
            if(infoChipBtm)infoChipBtm.innerHTML=chipHtml;
        }
        function getAllXAxisKeys(){var keys=[];
            if(elChip&&elChip._fullLayout){Object.keys(elChip._fullLayout).forEach(function(k){if(/^xaxis\d*$/.test(k))keys.push(k);});}
            if(keys.length===0&&pChip&&pChip.layout){Object.keys(pChip.layout).forEach(function(k){if(/^xaxis\d*$/.test(k))keys.push(k);});}
            return keys.length>0?keys:['xaxis','xaxis2','xaxis3','xaxis4','xaxis5','xaxis6','xaxis7','xaxis8'];
        }
        function buildRangeUpdate(r0,r1){var upd={},keys=getAllXAxisKeys();
            for(var i=0;i<keys.length;i++){upd[keys[i]+'.range']=[r0,r1];}
            return upd;
        }
        var initKeys=getAllXAxisKeys();
        for(var c=0;c<initKeys.length;c++){if(pChip.layout&&pChip.layout[initKeys[c]])pChip.layout[initKeys[c]].range=[currentR0,currentR1];}
        Plotly.newPlot(elChip,pChip.data,pChip.layout,PLOTLY_LOCKED_CFG).then(function(){renderInfo(initEnd);
            elChip.on('plotly_relayout',function(ed){if(isUpdating)return;var r0=null,r1=null,keys=getAllXAxisKeys();
                for(var k=0;k<keys.length;k++){var p=keys[k];
                    if(ed[p+'.range[0]']!==undefined)r0=ed[p+'.range[0]'];
                    if(ed[p+'.range[1]']!==undefined)r1=ed[p+'.range[1]'];
                    if(Array.isArray(ed[p+'.range'])&&ed[p+'.range'].length===2){r0=ed[p+'.range'][0];r1=ed[p+'.range'][1];}
                }
                if(r0===null||r1===null||(Math.abs(r0-currentR0)<0.0005&&Math.abs(r1-currentR1)<0.0005))return;
                isUpdating=true;var span=r1-r0,maxB=(totalPoints-1)+0.5;
                if(r1>maxB){r1=maxB;r0=r1-span;}currentR0=r0;currentR1=r1;
                broadcastToSiblings({type:'MCHART_SYNC_XRANGE',r0:r0,r1:r1});
                Plotly.relayout(elChip,buildRangeUpdate(r0,r1)).finally(function(){setTimeout(function(){isUpdating=false;},5);});
            });
            window.addEventListener('message',function(ev){var msg=ev.data||{};
                if(msg.type==='MCHART_SYNC_XRANGE'&&!isUpdating){if(Math.abs(msg.r0-currentR0)<0.0005&&Math.abs(msg.r1-currentR1)<0.0005)return;
                    isUpdating=true;currentR0=msg.r0;currentR1=msg.r1;
                    Plotly.relayout(elChip,buildRangeUpdate(currentR0,currentR1)).finally(function(){setTimeout(function(){isUpdating=false;},5);});
                }else if(msg.type==='MCHART_SYNC_FOCUS'){if(msg.showLine&&msg.idx>=0){renderInfo(msg.idx);var xa=elChip._fullLayout?elChip._fullLayout.xaxis:null;if(xa&&typeof xa.c2p==='function'){lineChip.style.left=(xa.c2p(msg.idx)+(xa._offset||44))+'px';lineChip.style.display='block';}} else lineChip.style.display='none';
                }
            });
            function onMove(e){var cx=(e.touches&&e.touches.length>0)?e.touches[0].clientX:e.clientX;if(cx===undefined)return;
                var rect=elChip.getBoundingClientRect(),relX=cx-rect.left,xa=elChip._fullLayout?elChip._fullLayout.xaxis:null;
                if(!xa||typeof xa.p2c!=='function')return;var pL=xa._offset??44,pLen=xa._length??(rect.width-pL-4);if(relX<pL||relX>pL+pLen)return;
                var idx=Math.round(xa.p2c(relX-pL));
                if(idx>=0&&idx<totalPoints){renderInfo(idx);lineChip.style.left=(xa.c2p(idx)+pL)+'px';lineChip.style.display='block';broadcastToSiblings({type:'MCHART_SYNC_FOCUS',idx:idx,showLine:true});}
            }
            function onLeave(){lineChip.style.display='none';broadcastToSiblings({type:'MCHART_SYNC_FOCUS',idx:-1,showLine:false});}
            elChip.addEventListener('mousemove',onMove);elChip.addEventListener('touchmove',onMove,{passive:true});
            elChip.addEventListener('touchstart',onMove,{passive:true});elChip.addEventListener('mouseleave',onLeave);
        });
    })();</script>"""
    return (tpl.replace("__CID__", chart_id).replace("__HELPERS__", SHARED_JS_HELPERS).replace("__CHIP_H__", str(resolved_chip_h))
            .replace("__P_CHIP__", fig_chip.to_json()).replace("__DATES__", json.dumps(dates_list))
            .replace("__FOREIGNS__", json.dumps(df['Foreign_Net'].fillna(0).tolist() if 'Foreign_Net' in df.columns else [0] * n_pts))
            .replace("__TRUSTS__", json.dumps(df['Trust_Net'].fillna(0).tolist() if 'Trust_Net' in df.columns else [0] * n_pts))
            .replace("__DEALERS__", json.dumps(df['Dealer_Net'].fillna(0).tolist() if 'Dealer_Net' in df.columns else [0] * n_pts))
            .replace("__GOV8S__", json.dumps(df['Gov8_Net'].fillna(0).tolist() if 'Gov8_Net' in df.columns else [0] * n_pts))
            .replace("__MDIFFS__", json.dumps(df['Margin_Diff'].fillna(0).tolist() if 'Margin_Diff' in df.columns else [0] * n_pts))
            .replace("__SDIFFS__", json.dumps(df['Short_Diff'].fillna(0).tolist() if 'Short_Diff' in df.columns else [0] * n_pts))
            .replace("__RATIOS__", json.dumps(df['Short_Margin_Ratio'].fillna(0).tolist() if 'Short_Margin_Ratio' in df.columns else [0] * n_pts))
            .replace("__MMAINTS__", _series_to_json_nullable(df, 'Margin_Maint_Pct', n_pts))
            .replace("__MMAINTS60D__", _series_to_json_nullable(df, 'Margin_Maint_60D_Pct', n_pts))
            .replace("__SMAINTS__", _series_to_json_nullable(df, 'Short_Maint_Pct', n_pts))
            .replace("__SMAINTS60D__", _series_to_json_nullable(df, 'Short_Maint_60D_Pct', n_pts))
            .replace("__MMONEY__", _series_to_json_nullable(df, 'Margin_Money_Diff', n_pts))
            .replace("__IS_TW_INDEX__", "true" if is_tw_index else "false")
            .replace("__IS_TWOII__", "true" if is_twoii else "false")
            .replace("__M1PCTS__", json.dumps(df['Major1_Pct'].fillna(0).tolist() if 'Major1_Pct' in df.columns else [0] * n_pts))
            .replace("__M2PCTS__", json.dumps(df['Major2_Pct'].fillna(0).tolist() if 'Major2_Pct' in df.columns else [0] * n_pts))
            .replace("__M1TH__", str(m1_thresh)).replace("__M2TH__", str(m2_thresh))
            .replace("__DISP_DAYS__", str(initial_disp_days)).replace("__INIT_END__", str(end_idx))
            )

## EOF frontend.py
