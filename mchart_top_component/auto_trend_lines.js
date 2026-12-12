/* mchart_top_component/auto_trend_lines.js | 版本: v202612121345 */
(function() {
  "use strict";

  var AUTO_LINES_VERSION = "202612121345";

  // 【修訂說明 2026-12-12 v202612121345】【修改目的與防呆防錯原因】：
  // 1. 修改目的：自 lines_engine.js 抽離自動趨勢線演算法（extractSwingTurnPoints、近期趨勢線、中期趨勢線與各自清除邏輯）為獨立模組 window.MChartAutoLines。
  // 2. 防呆防錯原因：100% 保留 v202612121337 驗證通過之轉折萃取與連線邏輯，透過 ctx 介面與 lines_engine.js 協作，降低單檔行數並隔離未來演算法擴充風險。
  function extractSwingTurnPoints(ctx) {
    var elTop = ctx.elTop, state = ctx.state;
    var dateToIdx = (typeof ctx.getDateIndexMap === "function") ? ctx.getDateIndexMap(state) : {};

    function resolveIdxFromX(xVal) {
      if (typeof xVal === "number" && !isNaN(xVal)) {
        return Math.round(xVal);
      }
      var rawX = String(xVal == null ? "" : xVal).trim();
      if (!rawX) return -1;
      var dKey = rawX.slice(0, 10);
      if (Object.prototype.hasOwnProperty.call(dateToIdx, dKey)) {
        return dateToIdx[dKey];
      }
      var numX = Number(rawX);
      if (!isNaN(numX)) {
        return Math.round(numX);
      }
      return -1;
    }

    var headMap = {}, bottomMap = {};
    function recordTurnPoint(ix, txt) {
      if (ix < 0 || ix >= state.totalPoints) return;
      if (txt.indexOf("〔頭〕") >= 0) {
        var hi = Number(state.highs[ix]);
        if (!isNaN(hi)) headMap[ix] = { idx: ix, y: hi, date: state.dates[ix], kind: "high" };
      } else if (txt.indexOf("〔底〕") >= 0) {
        var lo = Number(state.lows[ix]);
        if (!isNaN(lo)) bottomMap[ix] = { idx: ix, y: lo, date: state.dates[ix], kind: "low" };
      }
    }

    var traces = [];
    if (elTop && Array.isArray(elTop._fullData) && elTop._fullData.length > 0) {
      traces = elTop._fullData;
    } else if (elTop && Array.isArray(elTop.data)) {
      traces = elTop.data;
    }

    for (var t = 0; t < traces.length; t++) {
      var tr = traces[t];
      if (!tr || !Array.isArray(tr.x)) continue;
      if (typeof tr.text === "string") {
        var singleTxt = tr.text;
        if (singleTxt.indexOf("〔頭〕") < 0 && singleTxt.indexOf("〔底〕") < 0) continue;
        for (var j = 0; j < tr.x.length; j++) {
          recordTurnPoint(resolveIdxFromX(tr.x[j]), singleTxt);
        }
      } else if (Array.isArray(tr.text)) {
        var nLen = Math.min(tr.text.length, tr.x.length);
        for (var k = 0; k < nLen; k++) {
          var tStr = String(tr.text[k] == null ? "" : tr.text[k]);
          if (tStr.indexOf("〔頭〕") < 0 && tStr.indexOf("〔底〕") < 0) continue;
          recordTurnPoint(resolveIdxFromX(tr.x[k]), tStr);
        }
      }
    }

    var anns = (elTop && elTop._fullLayout && Array.isArray(elTop._fullLayout.annotations))
      ? elTop._fullLayout.annotations
      : ((elTop && elTop.layout && Array.isArray(elTop.layout.annotations)) ? elTop.layout.annotations : []);
    for (var i = 0; i < anns.length; i++) {
      var a = anns[i];
      if (!a) continue;
      var aTxt = String(a.text == null ? "" : a.text);
      if (aTxt.indexOf("〔頭〕") < 0 && aTxt.indexOf("〔底〕") < 0) continue;
      recordTurnPoint(resolveIdxFromX(a.x), aTxt);
    }

    var heads = Object.keys(headMap).map(function(k) { return headMap[k]; }).sort(function(a, b) { return a.idx - b.idx; });
    var bottoms = Object.keys(bottomMap).map(function(k) { return bottomMap[k]; }).sort(function(a, b) { return a.idx - b.idx; });
    return { heads: heads, bottoms: bottoms };
  }

  function generateRecentTrendLines(ctx) {
    var state = ctx.state;
    var turns = extractSwingTurnPoints(ctx);
    var newLines = [];
    var baseTs = Date.now();
    var hLen = turns.heads.length;
    var bLen = turns.bottoms.length;

    // 1. 最近第 1、2 個〔頭〕 -> 紫色趨勢射線
    if (hLen >= 2) {
      var hPrev1 = turns.heads[hLen - 2];
      var hLast1 = turns.heads[hLen - 1];
      if (hPrev1.idx < hLast1.idx) {
        newLines.push({
          id: "recent_tl_purple_high_" + baseTs + "_1",
          lineType: "trend",
          idx1: hPrev1.idx,
          y1: hPrev1.y,
          d1: hPrev1.date,
          idx2: hLast1.idx,
          y2: hLast1.y,
          d2: hLast1.date,
          kind: "high"
        });
      }
    }

    // 2. 最近第 1、2 個〔底〕 -> 紫色趨勢射線
    if (bLen >= 2) {
      var bPrev1 = turns.bottoms[bLen - 2];
      var bLast1 = turns.bottoms[bLen - 1];
      if (bPrev1.idx < bLast1.idx) {
        newLines.push({
          id: "recent_tl_purple_low_" + baseTs + "_2",
          lineType: "trend",
          idx1: bPrev1.idx,
          y1: bPrev1.y,
          d1: bPrev1.date,
          idx2: bLast1.idx,
          y2: bLast1.y,
          d2: bLast1.date,
          kind: "low"
        });
      }
    }

    // 3. 最近第 2、3 個〔頭〕 -> 黃色趨勢射線
    if (hLen >= 3) {
      var hPrev2 = turns.heads[hLen - 3];
      var hLast2 = turns.heads[hLen - 2];
      if (hPrev2.idx < hLast2.idx) {
        newLines.push({
          id: "recent_tl_yellow_high_" + baseTs + "_3",
          lineType: "trend",
          idx1: hPrev2.idx,
          y1: hPrev2.y,
          d1: hPrev2.date,
          idx2: hLast2.idx,
          y2: hLast2.y,
          d2: hLast2.date,
          kind: "high"
        });
      }
    }

    // 4. 最近第 2、3 個〔底〕 -> 黃色趨勢射線
    if (bLen >= 3) {
      var bPrev2 = turns.bottoms[bLen - 3];
      var bLast2 = turns.bottoms[bLen - 2];
      if (bPrev2.idx < bLast2.idx) {
        newLines.push({
          id: "recent_tl_yellow_low_" + baseTs + "_4",
          lineType: "trend",
          idx1: bPrev2.idx,
          y1: bPrev2.y,
          d1: bPrev2.date,
          idx2: bLast2.idx,
          y2: bLast2.y,
          d2: bLast2.date,
          kind: "low"
        });
      }
    }

    if (newLines.length === 0) {
      state.syncStatusTxt = "⚠️ 波段轉折不足2點";
      ctx.renderToolbar(ctx);
      setTimeout(function() {
        state.syncStatusTxt = "";
        ctx.renderToolbar(ctx);
      }, 2400);
      return;
    }

    state.trendLines = state.trendLines.filter(function(tl) { return !ctx.isRecentTrendLine(tl); }).concat(newLines);
    state.pendingPt = null;
    state.drawMode = "";
    ctx.refreshTopShapes();
    ctx.saveAndSyncTrendLines(ctx);
  }

  function clearRecentTrendLines(ctx) {
    var state = ctx.state;
    var beforeLen = state.trendLines.length;
    state.trendLines = state.trendLines.filter(function(tl) { return !ctx.isRecentTrendLine(tl); });
    state.pendingPt = null;
    state.drawMode = "";
    if (state.selectedLineId && (String(state.selectedLineId).indexOf("recent_tl_") === 0 || String(state.selectedLineId).indexOf("auto_tl_") === 0)) {
      state.selectedLineId = null;
    }
    ctx.refreshTopShapes();
    if (state.trendLines.length !== beforeLen) {
      ctx.saveAndSyncTrendLines(ctx);
    } else {
      state.syncStatusTxt = "ℹ️ 目前無近期趨勢線";
      ctx.renderToolbar(ctx);
      setTimeout(function() {
        state.syncStatusTxt = "";
        ctx.renderToolbar(ctx);
      }, 2200);
    }
  }

  function generateMidTrendLines(ctx) {
    var state = ctx.state;
    var turns = extractSwingTurnPoints(ctx);
    var newLines = [];
    var baseTs = Date.now();
    var bottomsDesc = turns.bottoms.slice().reverse();
    var headsDesc = turns.heads.slice().reverse();

    // 1. 〔底〕中期趨勢射線（序號由新到舊 1, 2, 3...；idx=2 起檢視 (3, 4, 5)，符合轉折時由 4 連向 3）
    for (var i = 2; i + 2 < bottomsDesc.length; i++) {
      var b1 = bottomsDesc[i];
      var b2 = bottomsDesc[i + 1];
      var b3 = bottomsDesc[i + 2];
      if ((b1.y < b2.y && b2.y > b3.y) || (b1.y > b2.y && b2.y < b3.y)) {
        if (b2.idx < b1.idx) {
          newLines.push({
            id: "mid_tl_low_" + baseTs + "_1",
            lineType: "trend",
            idx1: b2.idx,
            y1: b2.y,
            d1: b2.date,
            idx2: b1.idx,
            y2: b1.y,
            d2: b1.date,
            kind: "low"
          });
        }
        break;
      }
    }

    // 2. 〔頭〕中期趨勢射線（序號由新到舊 1, 2, 3...；idx=2 起檢視 (3, 4, 5)，符合轉折時由 4 連向 3）
    for (var j = 2; j + 2 < headsDesc.length; j++) {
      var h1 = headsDesc[j];
      var h2 = headsDesc[j + 1];
      var h3 = headsDesc[j + 2];
      if ((h1.y < h2.y && h2.y > h3.y) || (h1.y > h2.y && h2.y < h3.y)) {
        if (h2.idx < h1.idx) {
          newLines.push({
            id: "mid_tl_high_" + baseTs + "_2",
            lineType: "trend",
            idx1: h2.idx,
            y1: h2.y,
            d1: h2.date,
            idx2: h1.idx,
            y2: h1.y,
            d2: h1.date,
            kind: "high"
          });
        }
        break;
      }
    }

    if (newLines.length === 0) {
      state.syncStatusTxt = "⚠️ 近期第3轉折起無符合之中期轉折";
      ctx.renderToolbar(ctx);
      setTimeout(function() {
        state.syncStatusTxt = "";
        ctx.renderToolbar(ctx);
      }, 2400);
      return;
    }

    state.trendLines = state.trendLines.filter(function(tl) { return !ctx.isMidTrendLine(tl); }).concat(newLines);
    state.pendingPt = null;
    state.drawMode = "";
    ctx.refreshTopShapes();
    ctx.saveAndSyncTrendLines(ctx);
  }

  function clearMidTrendLines(ctx) {
    var state = ctx.state;
    var beforeLen = state.trendLines.length;
    state.trendLines = state.trendLines.filter(function(tl) { return !ctx.isMidTrendLine(tl); });
    state.pendingPt = null;
    state.drawMode = "";
    if (state.selectedLineId && String(state.selectedLineId).indexOf("mid_tl_") === 0) {
      state.selectedLineId = null;
    }
    ctx.refreshTopShapes();
    if (state.trendLines.length !== beforeLen) {
      ctx.saveAndSyncTrendLines(ctx);
    } else {
      state.syncStatusTxt = "ℹ️ 目前無中期趨勢線";
      ctx.renderToolbar(ctx);
      setTimeout(function() {
        state.syncStatusTxt = "";
        ctx.renderToolbar(ctx);
      }, 2200);
    }
  }

  window.MChartAutoLines = {
    version: AUTO_LINES_VERSION,
    extractSwingTurnPoints: extractSwingTurnPoints,
    generateRecentTrendLines: generateRecentTrendLines,
    clearRecentTrendLines: clearRecentTrendLines,
    generateMidTrendLines: generateMidTrendLines,
    clearMidTrendLines: clearMidTrendLines
  };
})();
// EOF auto_trend_lines.js
