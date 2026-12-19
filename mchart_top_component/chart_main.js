/* mchart_top_component/chart_main.js | 版本: v202612190755 */
(function() {
  "use strict";

  var COMPONENT_VERSION = "202612190755";

  var PLOTLY_LOCKED_CFG = {
    displayModeBar: false,
    responsive: true,
    scrollZoom: false,
    doubleClick: false
  };

  function fmtNum(v, d) {
    if (v === null || v === undefined || isNaN(Number(v))) return "-";
    var dec = (d === undefined) ? 2 : d;
    return Number(v).toLocaleString("en-US", { minimumFractionDigits: dec, maximumFractionDigits: dec });
  }

  function bindNoLongPress(el) {
    if (!el) return;
    el.addEventListener("selectstart", function(e) { e.preventDefault(); });
  }

  function broadcastToSiblings(msg) {
    try {
      if (window.parent && window.parent.frames) {
        for (var i = 0; i < window.parent.frames.length; i++) {
          var f = window.parent.frames[i];
          if (f !== window) {
            try { f.postMessage(msg, "*"); } catch (e) {}
          }
        }
      }
    } catch (e) {}
  }

  function blurParentInputs() {
    try {
      if (window.parent && window.parent.document) {
        var ae = window.parent.document.activeElement;
        if (ae && ae !== window.parent.document.body && typeof ae.blur === "function") {
          var tag = (ae.tagName || "").toUpperCase();
          if (tag === "INPUT" || tag === "TEXTAREA" || ae.isContentEditable) ae.blur();
        }
      }
    } catch (e) {}
  }

  function scheduleBlurParentInputs() {
    blurParentInputs();
    setTimeout(blurParentInputs, 20);
    setTimeout(blurParentInputs, 90);
  }

  var rootEl = document.getElementById("mc_root");
  var elTop = document.getElementById("mc_top");
  var info1 = document.getElementById("mc_info1");
  var tlBarEl = document.getElementById("mc_tl_bar");
  var lineX = document.getElementById("mc_line_x");
  var lineY = document.getElementById("mc_line_y");
  var modalEl = document.getElementById("mc_tl_modal");
  var modalTitleEl = document.getElementById("mc_tl_modal_title");
  var modalDescEl = document.getElementById("mc_tl_modal_desc");
  var btnConfirmDel = document.getElementById("mc_tl_confirm_del");
  var btnCancelDel = document.getElementById("mc_tl_cancel_del");
  bindNoLongPress(elTop);

  var lastFrameH = 0;
  function sendSetFrameHeight() {
    if (!rootEl) return;
    var h = Math.ceil(rootEl.scrollHeight) + 8;
    if (h > 50 && h !== lastFrameH) {
      lastFrameH = h;
      window.parent.postMessage({
        isStreamlitMessage: true,
        type: "streamlit:setFrameHeight",
        height: h
      }, "*");
    }
  }

  function sendComponentValue(valObj) {
    window.parent.postMessage({
      isStreamlitMessage: true,
      type: "streamlit:setComponentValue",
      value: valObj
    }, "*");
  }

  var state = {
    componentVersion: COMPONENT_VERSION,
    renderKey: "",
    pureTicker: "",
    dates: [],
    opens: [],
    highs: [],
    lows: [],
    closes: [],
    vols: [],
    ma5s: [],
    ma20s: [],
    ma60s: [],
    turnovers: [],
    weatherEnabled: false,
    weatherItems: [],
    baseAnns: [],
    baseShapes: [],
    totalPoints: 0,
    currentR0: 0,
    currentR1: 20,
    isUpdating: false,
    trendLines: [],
    drawMode: "",
    pendingPt: null,
    selectedLineId: null,
    lastFocusIdx: 0,
    syncStatusTxt: "",
    eventsBound: false
  };

  function resolveWeatherRowIcons(it) {
    if (!it) return { t: "", r: "" };
    var t = (it.temp_icon !== undefined && it.temp_icon !== null) ? String(it.temp_icon) : "";
    var r = (it.rain_icon !== undefined && it.rain_icon !== null) ? String(it.rain_icon) : "";
    if (!t && !r && it.icon) {
      var raw = String(it.icon);
      if (raw.indexOf("❄️") >= 0) t = "❄️";
      else if (raw.indexOf("☀️") >= 0) t = "☀️";
      if (raw.indexOf("🌧️") >= 0 || raw.indexOf("🌧") >= 0) r = "🌧️";
      else if (raw.indexOf("🌤️") >= 0 || raw.indexOf("🌤") >= 0) r = "🌤️";
    }
    return { t: t, r: r };
  }

  function buildTopAnnotations(r0, r1) {
    var anns = state.baseAnns.slice();
    if (window.MChartLines && typeof window.MChartLines.buildFib618Annotations === "function") {
      var fibAnns = window.MChartLines.buildFib618Annotations(state, r0, r1, fmtNum);
      for (var k = 0; k < fibAnns.length; k++) {
        anns.push(fibAnns[k]);
      }
    }
    if (state.weatherEnabled) {
      anns.push({
        x: 0.0,
        y: -0.278,
        xref: "paper",
        yref: "paper",
        xanchor: "left",
        yanchor: "middle",
        text: "<b>台北氣候變化（上列：❄️變冷/☀️回暖 ｜ 下列：🌧️下雨/🌤️雨停）</b>",
        font: { size: 10.5, color: "#0f172a" },
        bgcolor: "rgba(255,255,255,0.92)",
        borderpad: 1,
        showarrow: false
      });
      if (state.weatherItems.length > 0) {
        var s = Math.max(0, Math.ceil(r0)), e = Math.min(state.totalPoints - 1, Math.floor(r1));
        var span = Math.max(1, e - s + 1);
        var step = span > 90 ? Math.ceil(span / 90) : 1;
        for (var i = s; i <= e; i += step) {
          var it = (i < state.weatherItems.length) ? state.weatherItems[i] : null;
          var pair = resolveWeatherRowIcons(it);
          if (pair.t) {
            anns.push({
              x: state.dates[i],
              y: -0.128,
              xref: "x",
              yref: "paper",
              xanchor: "center",
              yanchor: "middle",
              text: pair.t,
              font: { size: 12, color: "#0f172a" },
              showarrow: false
            });
          }
          if (pair.r) {
            anns.push({
              x: state.dates[i],
              y: -0.195,
              xref: "x",
              yref: "paper",
              xanchor: "center",
              yanchor: "middle",
              text: pair.r,
              font: { size: 12, color: "#0f172a" },
              showarrow: false
            });
          }
        }
      }
    }
    return anns;
  }

  function calcBounds(r0, r1) {
    var s = Math.max(0, Math.floor(r0)), e = Math.min(state.totalPoints - 1, Math.ceil(r1));
    var pMin = Infinity, pMax = -Infinity, vMax = 0;
    for (var i = s; i <= e; i++) {
      var h = Number(state.highs[i]), l = Number(state.lows[i]);
      if (!isNaN(h) && h > 0) pMax = Math.max(pMax, h);
      if (!isNaN(l) && l > 0) pMin = Math.min(pMin, l);
      [state.ma5s[i], state.ma20s[i], state.ma60s[i]].forEach(function(m) {
        var v = Number(m);
        if (!isNaN(v) && v > 0) { pMax = Math.max(pMax, v); pMin = Math.min(pMin, v); }
      });
      var vol = Number(state.vols[i]);
      if (!isNaN(vol) && vol > 0) vMax = Math.max(vMax, vol);
    }
    if (pMin === Infinity) { pMin = 0; pMax = 100; }
    var pad = (pMax > pMin) ? (pMax - pMin) * 0.10 : 2.0;
    var vTop = vMax > 0 ? vMax * 1.25 : 1000;
    var vBot = vMax > 0 ? -vMax * 0.06 : -50;
    return { p: [pMin - pad, pMax + pad], v: [vBot, vTop] };
  }

  function buildAllShapes(r0, r1, pRange) {
    var shapes = state.baseShapes.slice();
    if (window.MChartLines && typeof window.MChartLines.buildLineShapes === "function") {
      var lineShapes = window.MChartLines.buildLineShapes(state, r0, r1, pRange);
      for (var i = 0; i < lineShapes.length; i++) {
        shapes.push(lineShapes[i]);
      }
    }
    return shapes;
  }

  function refreshTopShapes() {
    if (!elTop || !elTop._fullLayout) return;
    var vb = calcBounds(state.currentR0, state.currentR1);
    var upd = {
      shapes: buildAllShapes(state.currentR0, state.currentR1, vb.p),
      annotations: buildTopAnnotations(state.currentR0, state.currentR1)
    };
    Plotly.relayout(elTop, upd);
  }

  var linesCtx = {
    state: state,
    elTop: elTop,
    tlBarEl: tlBarEl,
    modalEl: modalEl,
    modalTitleEl: modalTitleEl,
    modalDescEl: modalDescEl,
    fmtNum: fmtNum,
    calcBounds: calcBounds,
    refreshTopShapes: refreshTopShapes,
    sendSetFrameHeight: sendSetFrameHeight,
    sendComponentValue: sendComponentValue
  };

  if (btnConfirmDel) {
    btnConfirmDel.addEventListener("click", function(ev) {
      ev.stopPropagation();
      if (state.selectedLineId) {
        state.trendLines = state.trendLines.filter(function(item) { return item.id !== state.selectedLineId; });
        if (window.MChartLines) window.MChartLines.saveAndSyncTrendLines(linesCtx);
      }
      if (window.MChartLines) window.MChartLines.closeDeleteModal(linesCtx);
    });
  }
  if (btnCancelDel) {
    btnCancelDel.addEventListener("click", function(ev) {
      ev.stopPropagation();
      if (window.MChartLines) window.MChartLines.closeDeleteModal(linesCtx);
    });
  }

  var downClientX = 0, downClientY = 0, lastTouchTime = 0, lastTapHandledAt = 0;

  function handleChartTap(clientX, clientY) {
    if (!elTop || !elTop._fullLayout || !window.MChartLines) return;
    var nowTs = Date.now();
    if (nowTs - lastTapHandledAt < 160) return;
    lastTapHandledAt = nowTs;
    var rect = elTop.getBoundingClientRect();
    var relX = clientX - rect.left, relY = clientY - rect.top;
    var xa = elTop._fullLayout.xaxis, ya = elTop._fullLayout.yaxis;
    if (!xa || !ya || typeof xa.p2c !== "function" || typeof ya.p2c !== "function") return;
    var pL = xa._offset ?? 44, pLen = xa._length ?? (rect.width - pL - 4);
    var pT = ya._offset ?? 28, pH = ya._length ?? (rect.height - pT - 28);
    if (relX < pL || relX > pL + pLen || relY < pT || relY > pT + pH) return;
    window.MChartLines.handleChartTap(linesCtx, relX, relY);
  }

  function renderInfo(idx) {
    if (idx < 0 || idx >= state.totalPoints) return;
    state.lastFocusIdx = idx;
    var d = state.dates[idx], c = state.closes[idx], o = state.opens[idx], h = state.highs[idx], l = state.lows[idx];
    var prev = idx > 0 ? state.closes[idx - 1] : o;
    var diff = c - prev, pct = prev ? (diff / prev * 100) : 0;
    var cls = diff > 0 ? "val-up" : (diff < 0 ? "val-dn" : "");
    var wHtml = "";
    if (state.weatherEnabled && idx < state.weatherItems.length) {
      var wi = state.weatherItems[idx];
      if (wi && wi.t_mean !== null && wi.t_mean !== undefined) {
        var rainTxt = (wi.rain !== null && wi.rain !== undefined && Number(wi.rain) > 0) ? (" 雨:" + Number(wi.rain).toFixed(1) + "mm") : "";
        wHtml = ' ｜ <span class="tag-lbl"><b>氣候(台北):</b></span><span style="color:#0f172a;font-weight:600;">' + Number(wi.t_mean).toFixed(1) + "°C " + wi.status_text + rainTxt + "</span>";
      } else {
        wHtml = ' ｜ <span class="tag-lbl"><b>氣候(台北):</b></span><span style="color:#64748b;">無資料</span>';
      }
    }
    var maHtml = '<span style="color:#2563eb;font-weight:bold;">MA5:' + fmtNum(state.ma5s[idx]) + '</span> <span style="color:#ca8a04;font-weight:bold;">MA20:' + fmtNum(state.ma20s[idx]) + '</span> <span style="color:#9b59b6;font-weight:bold;">MA60:' + fmtNum(state.ma60s[idx]) + "</span>";
    info1.innerHTML = '<span class="tag-lbl"><b>' + d + '</b></span>開:<span class="' + (o > prev ? "val-up" : (o < prev ? "val-dn" : "")) + '">' + fmtNum(o) + '</span> 高:<span class="' + (h > prev ? "val-up" : (h < prev ? "val-dn" : "")) + '">' + fmtNum(h) + '</span> 低:<span class="' + (l > prev ? "val-up" : (l < prev ? "val-dn" : "")) + '">' + fmtNum(l) + '</span> 收:<span class="' + cls + '">' + fmtNum(c) + " (" + (diff > 0 ? "+" : "") + fmtNum(diff) + ", " + (pct > 0 ? "+" : "") + fmtNum(pct) + "%)</span> 量:" + fmtNum(state.vols[idx], 0) + '張 <span class="tag-lbl"><b>換手:' + fmtNum(state.turnovers[idx]) + "%</b></span> " + maHtml + wHtml;
    if (window.MChartLines) window.MChartLines.renderToolbar(linesCtx);
  }

  function bindChartInteractionEventsOnce() {
    if (state.eventsBound) return;
    state.eventsBound = true;

    elTop.on("plotly_relayout", function(ed) {
      if (state.isUpdating) return;
      var r0 = ed["xaxis.range[0]"] ?? ed["xaxis2.range[0]"] ?? (ed["xaxis.range"] ? ed["xaxis.range"][0] : null);
      var r1 = ed["xaxis.range[1]"] ?? ed["xaxis2.range[1]"] ?? (ed["xaxis.range"] ? ed["xaxis.range"][1] : null);
      if (r0 === null || r1 === null || (Math.abs(r0 - state.currentR0) < 0.001 && Math.abs(r1 - state.currentR1) < 0.001)) return;
      state.isUpdating = true;
      var span = r1 - r0, maxB = (state.totalPoints - 1) + 0.5;
      if (r1 > maxB) { r1 = maxB; r0 = r1 - span; }
      state.currentR0 = r0;
      state.currentR1 = r1;
      var vb = calcBounds(r0, r1);
      broadcastToSiblings({ type: "MCHART_SYNC_XRANGE", r0: r0, r1: r1 });
      var relUpd = {
        "xaxis.range": [r0, r1],
        "xaxis2.range": [r0, r1],
        "yaxis.range": vb.p,
        "yaxis2.range": vb.v,
        "shapes": buildAllShapes(r0, r1, vb.p),
        "annotations": buildTopAnnotations(r0, r1)
      };
      Plotly.relayout(elTop, relUpd).finally(function() { setTimeout(function() { state.isUpdating = false; }, 8); });
    });

    window.addEventListener("message", function(ev) {
      var msg = ev.data || {};
      if (msg.type === "MCHART_SYNC_XRANGE" && !state.isUpdating) {
        state.isUpdating = true;
        state.currentR0 = msg.r0;
        state.currentR1 = msg.r1;
        var vb = calcBounds(state.currentR0, state.currentR1);
        var relUpd = {
          "xaxis.range": [state.currentR0, state.currentR1],
          "xaxis2.range": [state.currentR0, state.currentR1],
          "yaxis.range": vb.p,
          "yaxis2.range": vb.v,
          "shapes": buildAllShapes(state.currentR0, state.currentR1, vb.p),
          "annotations": buildTopAnnotations(state.currentR0, state.currentR1)
        };
        Plotly.relayout(elTop, relUpd).finally(function() { setTimeout(function() { state.isUpdating = false; }, 8); });
      } else if (msg.type === "MCHART_SYNC_FOCUS" && msg.idx >= 0) {
        renderInfo(msg.idx);
      }
    });

    function onMove(e) {
      if (e && e.type === "touchstart") {
        scheduleBlurParentInputs();
        if (e.touches && e.touches.length > 0) { downClientX = e.touches[0].clientX; downClientY = e.touches[0].clientY; }
      }
      var cx = (e.touches && e.touches.length > 0) ? e.touches[0].clientX : e.clientX;
      if (cx === undefined) return;
      var rect = elTop.getBoundingClientRect(), relX = cx - rect.left;
      var xa = elTop._fullLayout ? elTop._fullLayout.xaxis : null;
      var ya = elTop._fullLayout ? elTop._fullLayout.yaxis : null;
      if (!xa || typeof xa.p2c !== "function") return;
      var pL = xa._offset ?? 44, pLen = xa._length ?? (rect.width - pL - 4);
      if (relX < pL || relX > pL + pLen) return;
      var idx = Math.round(xa.p2c(relX - pL));
      if (idx >= 0 && idx < state.totalPoints) {
        renderInfo(idx);
        lineX.style.left = (xa.c2p(idx) + pL) + "px";
        lineX.style.display = "block";
        if (ya && typeof ya.c2p === "function" && state.closes[idx] != null) {
          lineY.style.top = (ya.c2p(state.closes[idx]) + (ya._offset || 0)) + "px";
          lineY.style.display = "block";
        }
        broadcastToSiblings({ type: "MCHART_SYNC_FOCUS", idx: idx, showLine: true });
      }
    }

    function onMouseDown(e) { downClientX = e.clientX; downClientY = e.clientY; }
    function onContextMenu(e) {
      if (modalEl && modalEl.style.display === "flex") return;
      e.preventDefault();
      handleChartTap(e.clientX, e.clientY);
    }
    function onRelease(e) {
      scheduleBlurParentInputs();
      if (!e) return;
      if (modalEl && modalEl.style.display === "flex") return;
      if (e.type === "touchend") {
        lastTouchTime = Date.now();
        var ct = (e.changedTouches && e.changedTouches.length > 0) ? e.changedTouches[0] : null;
        if (ct && Math.hypot(ct.clientX - downClientX, ct.clientY - downClientY) <= 7) handleChartTap(ct.clientX, ct.clientY);
      } else if (e.type === "mouseup") {
        if (Date.now() - lastTouchTime < 450) return;
        if (Math.hypot(e.clientX - downClientX, e.clientY - downClientY) <= 7) handleChartTap(e.clientX, e.clientY);
      }
    }
    function onLeave() {
      lineX.style.display = "none";
      lineY.style.display = "none";
      broadcastToSiblings({ type: "MCHART_SYNC_FOCUS", idx: -1, showLine: false });
    }

    elTop.addEventListener("mousedown", onMouseDown, true);
    elTop.addEventListener("contextmenu", onContextMenu, true);
    elTop.addEventListener("mousemove", onMove);
    elTop.addEventListener("touchmove", onMove, { passive: true });
    elTop.addEventListener("touchstart", onMove, { passive: true });
    elTop.addEventListener("touchend", onRelease, { passive: true });
    elTop.addEventListener("touchcancel", onRelease, { passive: true });
    elTop.addEventListener("mouseup", onRelease, true);
    elTop.addEventListener("mouseleave", onLeave);

    if (typeof ResizeObserver !== "undefined" && rootEl) {
      var rzTimer = null;
      new ResizeObserver(function() {
        sendSetFrameHeight();
        clearTimeout(rzTimer);
        rzTimer = setTimeout(function() {
          if (elTop && elTop._fullLayout) Plotly.Plots.resize(elTop);
        }, 50);
      }).observe(rootEl);
    }
  }

  function handleStreamlitRender(args) {
    if (!args || !args.fig_top_json) return;
    var pTop = JSON.parse(args.fig_top_json);
    var pureTicker = String(args.pure_ticker || "").trim().toUpperCase();
    var renderKey = String(args.render_key || pureTicker);
    var isSameRender = (renderKey === state.renderKey);

    state.pureTicker = pureTicker;
    state.dates = args.dates || [];
    state.opens = args.opens || [];
    state.highs = args.highs || [];
    state.lows = args.lows || [];
    state.closes = args.closes || [];
    state.vols = args.vols || [];
    state.ma5s = args.ma5s || [];
    state.ma20s = args.ma20s || [];
    state.ma60s = args.ma60s || [];
    state.turnovers = args.turnovers || [];

    var wObj = args.weather_payload || { enabled: false, items: [] };
    state.weatherEnabled = Boolean(wObj && wObj.enabled);
    state.weatherItems = (wObj && Array.isArray(wObj.items)) ? wObj.items : [];

    state.baseAnns = Array.isArray(pTop.layout.annotations) ? pTop.layout.annotations.slice() : [];
    state.baseShapes = Array.isArray(pTop.layout.shapes) ? pTop.layout.shapes.slice() : [];
    if (state.weatherEnabled) {
      state.baseShapes.push({
        type: "rect",
        xref: "paper",
        x0: 0,
        x1: 1,
        yref: "paper",
        y0: -0.235,
        y1: -0.088,
        fillcolor: "rgba(226,232,240,0.92)",
        line: { color: "rgba(148,163,184,0.95)", width: 1 }
      });
    }

    state.totalPoints = state.dates.length;

    if (window.MChartLines && typeof window.MChartLines.mergeInitialLines === "function") {
      window.MChartLines.mergeInitialLines(
        state,
        pureTicker,
        args.initial_trend_lines,
        Boolean(args.cloud_trend_ready),
        sendComponentValue
      );
    }

    if (isSameRender && elTop && elTop._fullLayout) {
      refreshTopShapes();
      renderInfo(state.lastFocusIdx);
      sendSetFrameHeight();
      return;
    }

    state.renderKey = renderKey;
    state.drawMode = "";
    state.pendingPt = null;
    state.selectedLineId = null;

    var initEnd = (args.initial_end_idx !== null && args.initial_end_idx !== undefined) ? Number(args.initial_end_idx) : (state.totalPoints - 1);
    var targetDays = Number(args.initial_disp_days) || 20;
    state.currentR0 = Math.max(0, initEnd - targetDays + 1) - 0.5;
    state.currentR1 = initEnd + 0.5;

    var b0 = calcBounds(state.currentR0, state.currentR1);
    var baseTopH = Number(args.top_height) || 296;
    pTop.layout.height = state.weatherEnabled ? (baseTopH + 18) : baseTopH;
    elTop.style.height = pTop.layout.height + "px";
    pTop.layout.xaxis.range = [state.currentR0, state.currentR1];
    if (pTop.layout.xaxis2) pTop.layout.xaxis2.range = [state.currentR0, state.currentR1];
    pTop.layout.yaxis.range = b0.p;
    if (pTop.layout.yaxis2) { pTop.layout.yaxis2.range = b0.v; pTop.layout.yaxis2.tick0 = 0; }
    if (state.weatherEnabled) {
      pTop.layout.margin = pTop.layout.margin || {};
      pTop.layout.margin.b = Math.max(Number(pTop.layout.margin.b) || 28, 76);
      pTop.layout.margin.autoexpand = false;
    }
    pTop.layout.shapes = buildAllShapes(state.currentR0, state.currentR1, b0.p);
    pTop.layout.annotations = buildTopAnnotations(state.currentR0, state.currentR1);

    Plotly.react(elTop, pTop.data, pTop.layout, PLOTLY_LOCKED_CFG).then(function() {
      bindChartInteractionEventsOnce();
      renderInfo(initEnd);
      sendSetFrameHeight();
      scheduleBlurParentInputs();
      // 【修訂說明 2026-12-19 v202612190755】【修改目的與防呆防錯原因】：
      // 1. 修改目的：主圖初次渲染完成後，延遲 120ms / 350ms 主動執行 resize 並廣播 MCHART_SYNC_XRANGE，
      //    讓下圖籌碼／指標副圖在未經手動拖曳前即與主圖完全垂直對齊。
      // 2. 防呆防錯原因：僅在 elTop._fullLayout 存在時執行 resize，避免初始化尚未完成前報錯。
      setTimeout(function() {
        if (elTop && elTop._fullLayout) Plotly.Plots.resize(elTop);
        broadcastToSiblings({ type: "MCHART_SYNC_XRANGE", r0: state.currentR0, r1: state.currentR1 });
      }, 120);
      setTimeout(function() {
        if (elTop && elTop._fullLayout) Plotly.Plots.resize(elTop);
        broadcastToSiblings({ type: "MCHART_SYNC_XRANGE", r0: state.currentR0, r1: state.currentR1 });
      }, 350);
    });
  }

  window.addEventListener("message", function(event) {
    var data = event.data;
    if (!data || data.type !== "streamlit:render") return;
    handleStreamlitRender(data.args || {});
  });

  window.parent.postMessage({
    isStreamlitMessage: true,
    type: "streamlit:componentReady",
    apiVersion: 1
  }, "*");
})();
