/* mchart_top_component/lines_engine.js | 版本: v202612122037 */
(function() {
  "use strict";

  var LINES_ENGINE_VERSION = "202612122037";

  // 同時檢查 lineType === "sr" 或 id 以 "sr_" 開頭，確保後端序列化白名單濾除自訂欄位後仍 100% 識別為水平支撐壓力線
  function isSrLine(tl) {
    if (!tl) return false;
    return (tl.lineType === "sr") || (String(tl.id || "").indexOf("sr_") === 0);
  }

  // 同時檢查 lineType === "fib618" 或 id 以 "fib618_" 開頭，確保雲端 JSON 濾除自訂欄位後仍 100% 識別為 0.618 支撐射線
  function isFib618Line(tl) {
    if (!tl) return false;
    return (tl.lineType === "fib618") || (String(tl.id || "").indexOf("fib618_") === 0);
  }

  // 【修訂說明 2026-12-12 v202612121124】【修改目的與防呆防錯原因】：
  // 1. 修改目的：識別〔近期趨勢線〕（紫色與黃色共 4 條趨勢射線，id 以 "recent_tl_purple_" 或 "recent_tl_yellow_" 開頭），並相容清理舊版 "auto_tl_"。
  // 2. 防呆防錯原因：透過 id 前綴直接編碼顏色與類型，確保雲端 trend_lines.json 白名單過濾自訂欄位後仍可跨裝置精準還原紫色與黃色，且與手動趨勢線、0.618 支撐線完全隔離。
  function isRecentPurpleLine(tl) {
    if (!tl) return false;
    return String(tl.id || "").indexOf("recent_tl_purple_") === 0;
  }

  function isRecentYellowLine(tl) {
    if (!tl) return false;
    return String(tl.id || "").indexOf("recent_tl_yellow_") === 0;
  }

  // 【修訂說明 2026-12-12 v202612122037】【修改目的與防呆防錯原因】：
  // 1. 修改目的：讓〔中期趨勢線〕以 "recent_tl_mid_" 前綴通過後端 Python trend_lines.json 雲端白名單（同時相容舊版 "mid_tl_"），確保重新開機與跨裝置可永久還原。
  // 2. 防呆防錯原因：isRecentTrendLine 明確排除 "recent_tl_mid_"，確保〔近期趨勢線〕與〔中期趨勢線〕完全獨立，重新產生或取消其中一類時絕不互相影響。
  function isMidTrendLine(tl) {
    if (!tl) return false;
    var idStr = String(tl.id || "");
    return (idStr.indexOf("recent_tl_mid_") === 0) || (idStr.indexOf("mid_tl_") === 0);
  }

  function isRecentTrendLine(tl) {
    if (!tl) return false;
    if (isMidTrendLine(tl)) return false;
    var idStr = String(tl.id || "");
    return (idStr.indexOf("recent_tl_") === 0) || (idStr.indexOf("auto_tl_") === 0);
  }

  // 【修訂說明 2026-12-12 v202612121150】【修改目的與防呆防錯原因】：
  // 1. 修改目的：依據線段儲存之 d1、d2 交易日期，在每次渲染時動態對齊當前 state.dates 陣列的最新索引，
  //    徹底解決每日新增交易日（視窗資料向左滾動）後，所有歷史手繪線、水平支撐壓力線與 0.618 支撐線向左偏移的問題。
  // 2. 防呆防錯原因：若歷史日期 d1/d2 已超出目前視窗範圍（state.dates 查無該日），則保留原儲存之 idx1/idx2 作為安全備援，不影響裁切邏輯。
  function getDateIndexMap(state) {
    if (!state || !Array.isArray(state.dates)) return {};
    if (state._cachedDateMap && state._cachedDatesRef === state.dates && state._cachedDatesLen === state.dates.length) {
      return state._cachedDateMap;
    }
    var map = {};
    for (var i = 0; i < state.dates.length; i++) {
      var ds = String(state.dates[i] || "").slice(0, 10);
      if (ds) map[ds] = i;
    }
    state._cachedDateMap = map;
    state._cachedDatesRef = state.dates;
    state._cachedDatesLen = state.dates.length;
    return map;
  }

  function resolveLineIndices(state, tl) {
    var x1 = Number(tl.idx1);
    var x2 = Number(tl.idx2);
    var map = getDateIndexMap(state);
    var d1Key = String(tl.d1 || "").slice(0, 10);
    var d2Key = String(tl.d2 || "").slice(0, 10);
    if (d1Key && Object.prototype.hasOwnProperty.call(map, d1Key)) {
      x1 = map[d1Key];
    }
    if (d2Key && Object.prototype.hasOwnProperty.call(map, d2Key)) {
      x2 = map[d2Key];
    }
    return { x1: x1, x2: x2 };
  }

  function computeFib618Params(state, tl) {
    var resolved = resolveLineIndices(state, tl);
    var x1 = resolved.x1, y1 = Number(tl.y1);
    var x2 = resolved.x2, y2 = Number(tl.y2);
    if (isNaN(x1) || isNaN(y1) || isNaN(x2) || isNaN(y2)) return null;
    if (Math.abs(y2 - y1) < 1e-9) return null;
    var highP = Math.max(y1, y2);
    var lowP = Math.min(y1, y2);
    var fibY = highP - (highP - lowP) * 0.618;
    // 射線起點：兩端點連線段與水平線 Y = fibY 之交點
    var t = (fibY - y1) / (y2 - y1);
    var startX = x1 + (x2 - x1) * t;
    return { highP: highP, lowP: lowP, fibY: fibY, startX: startX };
  }

  function normalizeTrendLines(list) {
    if (!Array.isArray(list)) return [];
    return list.map(function(item) {
      var copy = Object.assign({}, item);
      var idStr = String(copy.id || "");
      if (idStr.indexOf("mid_tl_") === 0) {
        copy.id = "recent_tl_mid_" + idStr.slice("mid_tl_".length);
      }
      if (isSrLine(copy)) copy.lineType = "sr";
      else if (isFib618Line(copy)) copy.lineType = "fib618";
      return copy;
    });
  }

  function getLocalState(ticker) {
    var key = "mchart_tlines_v3_" + ticker;
    var legacyKey = "mchart_tlines_v2_" + ticker;
    try {
      var raw = window.localStorage.getItem(key);
      if (raw) {
        var obj = JSON.parse(raw);
        if (obj && Array.isArray(obj.lines)) {
          return { lines: normalizeTrendLines(obj.lines), dirty: Boolean(obj.dirty), updatedAt: Number(obj.updatedAt || 0) };
        }
      }
      var legRaw = window.localStorage.getItem(legacyKey);
      if (legRaw) {
        var legArr = JSON.parse(legRaw);
        if (Array.isArray(legArr) && legArr.length > 0) {
          return { lines: normalizeTrendLines(legArr), dirty: true, updatedAt: Date.now() };
        }
      }
    } catch (e) {}
    return { lines: [], dirty: false, updatedAt: 0 };
  }

  function setLocalState(ticker, lines, dirty, updatedAt) {
    var key = "mchart_tlines_v3_" + ticker;
    try {
      window.localStorage.setItem(key, JSON.stringify({
        lines: normalizeTrendLines(lines),
        dirty: Boolean(dirty),
        updatedAt: Number(updatedAt || Date.now())
      }));
    } catch (e) {}
  }

  function areLineListsEqual(listA, listB) {
    if (!Array.isArray(listA) || !Array.isArray(listB)) return false;
    if (listA.length !== listB.length) return false;
    for (var i = 0; i < listA.length; i++) {
      var a = listA[i] || {}, b = listB[i] || {};
      if (String(a.id || "") !== String(b.id || "")) return false;
    }
    return true;
  }

  function mergeInitialLines(state, pureTicker, cloudLinesRaw, cloudReady, sendComponentValueFn) {
    var cloudLines = normalizeTrendLines(Array.isArray(cloudLinesRaw) ? cloudLinesRaw : []);
    var loc = getLocalState(pureTicker);
    if (loc.dirty) {
      if (areLineListsEqual(cloudLines, loc.lines)) {
        state.trendLines = cloudLines.slice();
        setLocalState(pureTicker, state.trendLines, false, Date.now());
      } else {
        state.trendLines = loc.lines.slice();
      }
    } else if (cloudLines.length > 0) {
      state.trendLines = cloudLines.slice();
      setLocalState(pureTicker, state.trendLines, false, Date.now());
    } else if (cloudReady) {
      state.trendLines = [];
      setLocalState(pureTicker, [], false, Date.now());
    } else if (loc.lines.length > 0) {
      state.trendLines = loc.lines.slice();
      setTimeout(function() {
        sendComponentValueFn({ code: pureTicker, lines: state.trendLines, ts: loc.updatedAt || Date.now() });
      }, 200);
    } else {
      state.trendLines = [];
    }
  }

  function saveAndSyncTrendLines(ctx) {
    var state = ctx.state;
    var nowTs = Date.now();
    state.trendLines = normalizeTrendLines(state.trendLines);
    setLocalState(state.pureTicker, state.trendLines, true, nowTs);
    ctx.sendComponentValue({ code: state.pureTicker, lines: state.trendLines, ts: nowTs });
    state.syncStatusTxt = "☁️ 已同步雲端";
    renderToolbar(ctx);
    setTimeout(function() {
      state.syncStatusTxt = "";
      renderToolbar(ctx);
    }, 2600);
  }

  // 【修訂說明 2026-12-10 v202612102247】【修改目的與防呆防錯原因】：
  // 1. 修改目的：將 0.618 支撐線文字與試算價位標籤改為置中於可視射線正中央（xanchor: "center"），避免靠右遮擋最近交易日 K 線與資訊。
  // 2. 防呆防錯原因：以可視區間 [visStart, visEnd] 取中點 (visStart + visEnd) / 2.0，左右縮放平移時標籤始終落在可見線段中央。
  function buildFib618Annotations(state, r0, r1, fmtNum) {
    var anns = [];
    var lastIdx = (state.totalPoints > 0) ? (state.totalPoints - 1) : 0;
    for (var f = 0; f < state.trendLines.length; f++) {
      var tl = state.trendLines[f];
      if (!isFib618Line(tl)) continue;
      var fp = computeFib618Params(state, tl);
      if (!fp) continue;
      var endX = Math.max(fp.startX, lastIdx);
      var visStart = Math.max(r0, fp.startX);
      var visEnd = Math.min(r1, endX);
      if (visEnd >= visStart) {
        var labelX = (visStart + visEnd) / 2.0;
        anns.push({
          x: labelX,
          y: fp.fibY,
          xref: "x",
          yref: "y",
          xanchor: "center",
          yanchor: "bottom",
          text: "<b>0.618: " + fmtNum(fp.fibY) + "</b>",
          font: { size: 10.5, color: "#6d28d9" },
          bgcolor: "rgba(255,255,255,0.88)",
          bordercolor: "#c4b5fd",
          borderwidth: 1,
          borderpad: 1.5,
          showarrow: false
        });
      }
    }
    return anns;
  }

  // 三種線段裁切：支撐壓力線(sr)、0.618支撐線(fib618)、一般趨勢線(trend)
  function computeClippedLineSegment(state, tl, r0, r1, yMin, yMax) {
    var srFlag = isSrLine(tl);
    var fibFlag = isFib618Line(tl);
    var resolved = resolveLineIndices(state, tl);
    var x1 = resolved.x1, y1 = Number(tl.y1);
    var x2 = (srFlag && state.totalPoints > 0) ? (state.totalPoints - 1) : resolved.x2;
    var y2 = srFlag ? y1 : Number(tl.y2);
    if (isNaN(x1) || isNaN(x2)) return null;

    if (srFlag) {
      if (y1 < yMin - 1e-9 || y1 > yMax + 1e-9) return null;
      var sx0 = Math.max(r0, x1);
      var sx1 = Math.min(r1, Math.max(x1, x2));
      if (sx1 < sx0 - 1e-9) return null;
      return { pA: { x: sx0, y: y1 }, pB: { x: sx1, y: y1 } };
    }

    if (fibFlag) {
      var fp = computeFib618Params(state, tl);
      if (!fp) return null;
      if (fp.fibY < yMin - 1e-9 || fp.fibY > yMax + 1e-9) return null;
      var fibEndX = (state.totalPoints > 0) ? Math.max(fp.startX, state.totalPoints - 1) : Math.max(x1, x2);
      var fx0 = Math.max(r0, fp.startX);
      var fx1 = Math.min(r1, fibEndX);
      if (fx1 < fx0 - 1e-9) return null;
      return { pA: { x: fx0, y: fp.fibY }, pB: { x: fx1, y: fp.fibY }, fibStartX: fp.startX, fibY: fp.fibY };
    }

    if (x1 === x2) return null;
    var m = (y2 - y1) / (x2 - x1);
    var xStart = (x1 <= x2) ? x1 : x2;
    var yStart = (x1 <= x2) ? y1 : y2;
    var xEnd = (state.totalPoints > 0) ? Math.max(xStart, state.totalPoints - 1) : Math.max(x1, x2);

    var visX0 = Math.max(r0, xStart);
    var visX1 = Math.min(r1, xEnd);
    if (visX1 < visX0 - 1e-9) return null;

    var pts = [];
    function addUnique(px, py) {
      for (var k = 0; k < pts.length; k++) {
        if (Math.abs(pts[k].x - px) < 1e-6 && Math.abs(pts[k].y - py) < 1e-6) return;
      }
      pts.push({ x: px, y: py });
    }

    var yAtVis0 = yStart + m * (visX0 - xStart);
    if (yAtVis0 >= yMin - 1e-9 && yAtVis0 <= yMax + 1e-9) addUnique(visX0, Math.max(yMin, Math.min(yMax, yAtVis0)));
    var yAtVis1 = yStart + m * (visX1 - xStart);
    if (yAtVis1 >= yMin - 1e-9 && yAtVis1 <= yMax + 1e-9) addUnique(visX1, Math.max(yMin, Math.min(yMax, yAtVis1)));

    if (Math.abs(m) > 1e-12) {
      var xAtYMin = xStart + (yMin - yStart) / m;
      if (xAtYMin >= visX0 - 1e-9 && xAtYMin <= visX1 + 1e-9) addUnique(Math.max(visX0, Math.min(visX1, xAtYMin)), yMin);
      var xAtYMax = xStart + (yMax - yStart) / m;
      if (xAtYMax >= visX0 - 1e-9 && xAtYMax <= visX1 + 1e-9) addUnique(Math.max(visX0, Math.min(visX1, xAtYMax)), yMax);
    }

    if (pts.length < 2) return null;
    pts.sort(function(a, b) { return a.x - b.x; });
    return { pA: pts[0], pB: pts[pts.length - 1] };
  }

  // 【修訂說明 2026-12-12 v202612121337】【修改目的與防呆防錯原因】：
  // 1. 修改目的：依選項 B 將〔中期趨勢線〕設為深靛藍色（#3730a3）虛線（dash: "dash"，線寬 2.5），徹底避免與綠色 K 棒及 MA20 均線混色。
  // 2. 防呆防錯原因：深靛藍色虛線與黑色實線（人工趨勢線）、紫/黃實線（近期趨勢線）、藍色實線（水平支撐壓力線）、紫色虛線（0.618 水平支撐線）皆易於一眼分辨。
  function buildLineShapes(state, r0, r1, pRange) {
    var shapes = [];
    var yMin = Number(pRange[0]), yMax = Number(pRange[1]);

    for (var i = 0; i < state.trendLines.length; i++) {
      var tl = state.trendLines[i];
      var srFlag = isSrLine(tl);
      var fibFlag = isFib618Line(tl);
      var recPurpleFlag = isRecentPurpleLine(tl);
      var recYellowFlag = isRecentYellowLine(tl);
      var midFlag = isMidTrendLine(tl);
      var seg = computeClippedLineSegment(state, tl, r0, r1, yMin, yMax);
      if (!seg) continue;

      var resolved = resolveLineIndices(state, tl);
      var isSel = (state.selectedLineId && tl.id === state.selectedLineId);
      var baseCol = srFlag ? "#2563eb" : (fibFlag ? "#7c3aed" : (recPurpleFlag ? "#9333ea" : (recYellowFlag ? "#eab308" : (midFlag ? "#3730a3" : "#0f172a"))));
      var lineCol = isSel ? "#06b6d4" : baseCol;
      var lineW = srFlag ? (isSel ? 4.0 : 3.0) : ((fibFlag || midFlag) ? (isSel ? 3.5 : 2.5) : (isSel ? 3.0 : 2.0));
      var lineDash = (fibFlag || midFlag) ? "dash" : "solid";

      shapes.push({
        type: "line",
        xref: "x",
        yref: "y",
        x0: seg.pA.x,
        y0: seg.pA.y,
        x1: seg.pB.x,
        y1: seg.pB.y,
        line: { color: lineCol, width: lineW, dash: lineDash }
      });

      var spanX = Math.max(0.18, (r1 - r0) * 0.008);
      var spanY = Math.max(0.05, (yMax - yMin) * 0.015);
      var anchorPts = srFlag ? [{ ix: resolved.x1, iy: tl.y1 }] : [{ ix: resolved.x1, iy: tl.y1 }, { ix: resolved.x2, iy: tl.y2 }];
      anchorPts.forEach(function(pt) {
        if (pt.ix >= r0 && pt.ix <= r1) {
          shapes.push({
            type: "circle",
            xref: "x",
            yref: "y",
            x0: pt.ix - spanX,
            x1: pt.ix + spanX,
            y0: pt.iy - spanY,
            y1: pt.iy + spanY,
            fillcolor: lineCol,
            line: { color: "#ffffff", width: 1 }
          });
        }
      });
    }

    if (state.pendingPt && state.pendingPt.idx >= r0 && state.pendingPt.idx <= r1) {
      var spanX2 = Math.max(0.22, (r1 - r0) * 0.01);
      var spanY2 = Math.max(0.06, (yMax - yMin) * 0.018);
      var pendCol = (state.drawMode === "fib618") ? "#7c3aed" : "#0f172a";
      shapes.push({
        type: "circle",
        xref: "x",
        yref: "y",
        x0: state.pendingPt.idx - spanX2,
        x1: state.pendingPt.idx + spanX2,
        y0: state.pendingPt.y - spanY2,
        y1: state.pendingPt.y + spanY2,
        fillcolor: pendCol,
        line: { color: "#f59e0b", width: 1.8 }
      });
    }
    return shapes;
  }

  function pointToSegmentDistPx(px, py, ax, ay, bx, by) {
    var dx = bx - ax, dy = by - ay;
    var lenSq = dx * dx + dy * dy;
    var t = lenSq > 0 ? (((px - ax) * dx + (py - ay) * dy) / lenSq) : 0;
    t = Math.max(0, Math.min(1, t));
    var projX = ax + t * dx, projY = ay + t * dy;
    return Math.hypot(px - projX, py - projY);
  }

  function findHitTrendLine(ctx, relX, relY) {
    var elTop = ctx.elTop, state = ctx.state;
    if (!elTop || !elTop._fullLayout || state.trendLines.length === 0) return null;
    var xa = elTop._fullLayout.xaxis, ya = elTop._fullLayout.yaxis;
    if (!xa || !ya || typeof xa.c2p !== "function" || typeof ya.c2p !== "function") return null;
    var pL = xa._offset ?? 44, pT = ya._offset ?? 28;
    var vb = ctx.calcBounds(state.currentR0, state.currentR1);

    var bestLine = null, bestDist = 11;
    for (var i = 0; i < state.trendLines.length; i++) {
      var tl = state.trendLines[i];
      var seg = computeClippedLineSegment(state, tl, state.currentR0, state.currentR1, vb.p[0], vb.p[1]);
      if (!seg) continue;
      var ax = xa.c2p(seg.pA.x) + pL, ay = ya.c2p(seg.pA.y) + pT;
      var bx = xa.c2p(seg.pB.x) + pL, by = ya.c2p(seg.pB.y) + pT;
      var dist = pointToSegmentDistPx(relX, relY, ax, ay, bx, by);
      if (dist <= bestDist) { bestDist = dist; bestLine = tl; }
    }
    return bestLine;
  }

  function openDeleteModal(ctx, tl) {
    var state = ctx.state, modalEl = ctx.modalEl, fmtNum = ctx.fmtNum;
    if (!tl || !modalEl) return;
    state.selectedLineId = tl.id;
    ctx.refreshTopShapes();

    var srFlag = isSrLine(tl);
    var fibFlag = isFib618Line(tl);
    var recFlag = isRecentTrendLine(tl);
    var midFlag = isMidTrendLine(tl);
    var autoLabelTxt = isRecentPurpleLine(tl) ? "紫色近期" : (isRecentYellowLine(tl) ? "黃色近期" : (recFlag ? "近期" : (midFlag ? "中期" : "")));

    if (ctx.modalTitleEl) {
      ctx.modalTitleEl.textContent = srFlag ? "刪除支撐壓力線確認" : (fibFlag ? "刪除 0.618 支撐線確認" : (recFlag ? "刪除近期趨勢線確認" : (midFlag ? "刪除中期趨勢線確認" : "刪除趨勢線確認")));
    }
    if (ctx.modalDescEl) {
      if (srFlag) {
        var srLabel = (tl.kind === "high") ? "水平壓力線（最高價）" : "水平支撐線（最低價）";
        ctx.modalDescEl.innerHTML = "確定要刪除自「<b>" + tl.d1 + "</b> (" + fmtNum(tl.y1) + ")」起算至最近交易日之" + srLabel + "嗎？";
      } else if (fibFlag) {
        var fp = computeFib618Params(state, tl);
        var fibValTxt = fp ? fmtNum(fp.fibY) : "-";
        var hValTxt = fp ? fmtNum(fp.highP) : fmtNum(tl.y1);
        var lValTxt = fp ? fmtNum(fp.lowP) : fmtNum(tl.y2);
        ctx.modalDescEl.innerHTML = "確定要刪除區間高 <b>" + hValTxt + "</b> 與低 <b>" + lValTxt + "</b> 試算之 0.618 支撐線（<b>" + fibValTxt + "</b>）嗎？";
      } else {
        var kindTxt = (tl.kind === "high") ? "最高點" : "最低點";
        ctx.modalDescEl.innerHTML = "確定要刪除「<b>" + tl.d1 + "</b> (" + fmtNum(tl.y1) + ") 至 <b>" + tl.d2 + "</b> (" + fmtNum(tl.y2) + ")」之" + autoLabelTxt + kindTxt + "趨勢線嗎？";
      }
    }
    modalEl.style.display = "flex";
  }

  function closeDeleteModal(ctx) {
    ctx.state.selectedLineId = null;
    if (ctx.modalEl) ctx.modalEl.style.display = "none";
    ctx.refreshTopShapes();
  }

  function handleChartTap(ctx, relX, relY) {
    var elTop = ctx.elTop, state = ctx.state;
    var xa = elTop._fullLayout.xaxis, ya = elTop._fullLayout.yaxis;
    var pL = xa._offset ?? 44, pT = ya._offset ?? 28;

    if (state.drawMode === "sr") {
      var idxSr = Math.round(xa.p2c(relX - pL));
      if (idxSr < 0 || idxSr >= state.totalPoints) return;
      var clickPriceSr = ya.p2c(relY - pT);
      var hiSr = Number(state.highs[idxSr]), loSr = Number(state.lows[idxSr]);
      if (isNaN(hiSr) || isNaN(loSr)) return;
      var midSr = (hiSr + loSr) / 2.0;
      var isAbove = (clickPriceSr >= midSr);
      var srY = isAbove ? hiSr : loSr;
      var srKind = isAbove ? "high" : "low";
      var lastIdx = Math.max(idxSr, state.totalPoints - 1);

      state.trendLines.push({
        id: "sr_" + Date.now() + "_" + Math.floor(Math.random() * 1000),
        lineType: "sr",
        idx1: idxSr,
        y1: srY,
        d1: state.dates[idxSr],
        idx2: lastIdx,
        y2: srY,
        d2: state.dates[lastIdx] || state.dates[idxSr],
        kind: srKind
      });
      state.pendingPt = null;
      state.drawMode = "";
      ctx.refreshTopShapes();
      saveAndSyncTrendLines(ctx);
      return;
    }

    if (state.drawMode === "trend" || state.drawMode === "fib618") {
      var isFibMode = (state.drawMode === "fib618");
      var idx = Math.round(xa.p2c(relX - pL));
      if (idx < 0 || idx >= state.totalPoints) return;
      var clickPrice = ya.p2c(relY - pT);
      var hi = Number(state.highs[idx]), lo = Number(state.lows[idx]);
      if (isNaN(hi) || isNaN(lo)) return;
      var chooseHigh = Math.abs(clickPrice - hi) <= Math.abs(clickPrice - lo);
      var snapY = chooseHigh ? hi : lo;
      var snapKind = chooseHigh ? "high" : "low";

      if (!state.pendingPt || state.pendingPt.idx === idx) {
        state.pendingPt = { idx: idx, y: snapY, kind: snapKind, date: state.dates[idx] };
        ctx.refreshTopShapes();
        renderToolbar(ctx);
        return;
      }

      if (isFibMode && Math.abs(snapY - state.pendingPt.y) < 1e-9) {
        return;
      }

      state.trendLines.push({
        id: (isFibMode ? "fib618_" : "tl_") + Date.now() + "_" + Math.floor(Math.random() * 1000),
        lineType: isFibMode ? "fib618" : "trend",
        idx1: state.pendingPt.idx,
        y1: state.pendingPt.y,
        d1: state.pendingPt.date,
        idx2: idx,
        y2: snapY,
        d2: state.dates[idx],
        kind: snapKind
      });
      state.pendingPt = null;
      state.drawMode = "";
      ctx.refreshTopShapes();
      saveAndSyncTrendLines(ctx);
      return;
    }

    var hitLine = findHitTrendLine(ctx, relX, relY);
    if (hitLine) openDeleteModal(ctx, hitLine);
  }

  // 【修訂說明 2026-12-12 v202612121345】【修改目的與防呆防錯原因】：
  // 1. 修改目的：在 ctx 注入 getDateIndexMap、isRecentTrendLine、isMidTrendLine、renderToolbar、saveAndSyncTrendLines，並委派獨立模組 window.MChartAutoLines 執行近期/中期趨勢線建立與清除。
  // 2. 防呆防錯原因：透過 window.MChartAutoLines 安全檢查防呆，確保即使快取尚未載入 auto_trend_lines.js 亦不拋錯。
  function attachAutoLineHelpers(ctx) {
    ctx.getDateIndexMap = getDateIndexMap;
    ctx.isRecentTrendLine = isRecentTrendLine;
    ctx.isMidTrendLine = isMidTrendLine;
    ctx.renderToolbar = renderToolbar;
    ctx.saveAndSyncTrendLines = saveAndSyncTrendLines;
    return ctx;
  }

  function renderToolbar(ctx) {
    var tlBarEl = ctx.tlBarEl, state = ctx.state, fmtNum = ctx.fmtNum;
    if (!tlBarEl) return;
    attachAutoLineHelpers(ctx);
    var isTrendActive = (state.drawMode === "trend");
    var isSrActive = (state.drawMode === "sr");
    var isFibActive = (state.drawMode === "fib618");
    var hasRecentLines = state.trendLines.some(function(tl) { return isRecentTrendLine(tl); });
    var hasMidLines = state.trendLines.some(function(tl) { return isMidTrendLine(tl); });
    var verTag = LINES_ENGINE_VERSION;

    var hintTxt = "";
    if (isTrendActive) {
      hintTxt = state.pendingPt
        ? ('<span class="tl-hint">已選第1點(' + state.pendingPt.date + " " + (state.pendingPt.kind === "high" ? "高" : "低") + fmtNum(state.pendingPt.y) + ")，請點第2日高/低點</span>")
        : '<span class="tl-hint">請點選第1日高/低點</span>';
    } else if (isSrActive) {
      hintTxt = '<span class="tl-hint" style="color:#1d4ed8;">請點選交易日上方(畫最高價壓力線)或下方(畫最低價支撐線)</span>';
    } else if (isFibActive) {
      hintTxt = state.pendingPt
        ? ('<span class="tl-hint" style="color:#6d28d9;">已選第1點(' + state.pendingPt.date + " " + (state.pendingPt.kind === "high" ? "高" : "低") + fmtNum(state.pendingPt.y) + ")，請點另一端高/低點試算0.618</span>")
        : '<span class="tl-hint" style="color:#6d28d9;">請依序點選頭(最高價)與底(最低價)兩點</span>';
    } else if (state.syncStatusTxt) {
      hintTxt = '<span class="tl-sync-badge">' + state.syncStatusTxt + "</span>";
    }

    tlBarEl.innerHTML =
      '<button type="button" id="mc_btn_tl" class="tl-btn' + (isTrendActive ? " active" : "") + '">' + (isTrendActive ? "✖ 取消趨勢線" : "📐 畫趨勢線") + "</button>" +
      '<button type="button" id="mc_btn_recent_tl" class="tl-btn' + (hasRecentLines ? " active" : "") + '">〔近期趨勢線〕</button>' +
      '<button type="button" id="mc_btn_clear_recent_tl" class="tl-btn">〔取消近期趨勢線〕</button>' +
      '<button type="button" id="mc_btn_mid_tl" class="tl-btn' + (hasMidLines ? " active" : "") + '">〔中期趨勢線〕</button>' +
      '<button type="button" id="mc_btn_clear_mid_tl" class="tl-btn">〔取消中期趨勢線〕</button>' +
      '<button type="button" id="mc_btn_sr" class="tl-btn tl-btn-sr' + (isSrActive ? " active" : "") + '">' + (isSrActive ? "✖ 取消支撐壓力" : "📏 畫支撐壓力線") + "</button>" +
      '<button type="button" id="mc_btn_fib" class="tl-btn tl-btn-fib' + (isFibActive ? " active" : "") + '">' + (isFibActive ? "✖ 取消0.618" : "🔢 0.618支撐線") + "</button>" +
      hintTxt +
      '<span class="tl-ver-badge">v' + verTag + "</span>";

    var btnTl = document.getElementById("mc_btn_tl");
    if (btnTl) {
      btnTl.onclick = function(ev) {
        ev.stopPropagation();
        state.drawMode = isTrendActive ? "" : "trend";
        state.pendingPt = null;
        ctx.refreshTopShapes();
        renderToolbar(ctx);
        ctx.sendSetFrameHeight();
      };
    }

    var btnRecentTl = document.getElementById("mc_btn_recent_tl");
    if (btnRecentTl) {
      btnRecentTl.onclick = function(ev) {
        ev.stopPropagation();
        if (window.MChartAutoLines && typeof window.MChartAutoLines.generateRecentTrendLines === "function") {
          window.MChartAutoLines.generateRecentTrendLines(attachAutoLineHelpers(ctx));
        }
        ctx.sendSetFrameHeight();
      };
    }

    var btnClearRecentTl = document.getElementById("mc_btn_clear_recent_tl");
    if (btnClearRecentTl) {
      btnClearRecentTl.onclick = function(ev) {
        ev.stopPropagation();
        if (window.MChartAutoLines && typeof window.MChartAutoLines.clearRecentTrendLines === "function") {
          window.MChartAutoLines.clearRecentTrendLines(attachAutoLineHelpers(ctx));
        }
        ctx.sendSetFrameHeight();
      };
    }

    var btnMidTl = document.getElementById("mc_btn_mid_tl");
    if (btnMidTl) {
      btnMidTl.onclick = function(ev) {
        ev.stopPropagation();
        if (window.MChartAutoLines && typeof window.MChartAutoLines.generateMidTrendLines === "function") {
          window.MChartAutoLines.generateMidTrendLines(attachAutoLineHelpers(ctx));
        }
        ctx.sendSetFrameHeight();
      };
    }

    var btnClearMidTl = document.getElementById("mc_btn_clear_mid_tl");
    if (btnClearMidTl) {
      btnClearMidTl.onclick = function(ev) {
        ev.stopPropagation();
        if (window.MChartAutoLines && typeof window.MChartAutoLines.clearMidTrendLines === "function") {
          window.MChartAutoLines.clearMidTrendLines(attachAutoLineHelpers(ctx));
        }
        ctx.sendSetFrameHeight();
      };
    }

    var btnSr = document.getElementById("mc_btn_sr");
    if (btnSr) {
      btnSr.onclick = function(ev) {
        ev.stopPropagation();
        state.drawMode = isSrActive ? "" : "sr";
        state.pendingPt = null;
        ctx.refreshTopShapes();
        renderToolbar(ctx);
        ctx.sendSetFrameHeight();
      };
    }

    var btnFib = document.getElementById("mc_btn_fib");
    if (btnFib) {
      btnFib.onclick = function(ev) {
        ev.stopPropagation();
        state.drawMode = isFibActive ? "" : "fib618";
        state.pendingPt = null;
        ctx.refreshTopShapes();
        renderToolbar(ctx);
        ctx.sendSetFrameHeight();
      };
    }

    ctx.sendSetFrameHeight();
  }

  window.MChartLines = {
    version: LINES_ENGINE_VERSION,
    mergeInitialLines: mergeInitialLines,
    saveAndSyncTrendLines: saveAndSyncTrendLines,
    buildFib618Annotations: buildFib618Annotations,
    buildLineShapes: buildLineShapes,
    handleChartTap: handleChartTap,
    renderToolbar: renderToolbar,
    closeDeleteModal: closeDeleteModal
  };
})();
// EOF lines_engine.js
