"""
pattern_predictor.py - 台股技術型態預測與趨勢線輔助判定模組
(獨立新增模組：重用主圖 df_res 之 OHLC、Volume_Sheets、MA5/20/60、Is_Head、Is_Bottom 欄位，
並以 Python 100% 對齊 auto_trend_lines.js 之近期/中期趨勢線投影演算法，
提供 13 種底部/轉折型態規則判定、狀態總覽表、雙下拉選單與單一型態專屬 K 線標記圖；
修訂水平線自發生交易日起往右畫（非交易日投影價橫跨畫面）、近期趨勢線改為實線與主圖一致、降低疊線雜亂度、
補齊「V 型反轉－成形中」分支之關鍵壓力水平線、統一所有型態壓力線文字兩列置右於線上方與底部支撐線兩列置右於線下方、
修正「島狀反轉」缺口壓力與支撐，並優化「下降趨勢線突破」：已站穩 3 日以上時，原線改列未來回落支撐參考，
防守底與關鍵壓力改取目前預測之最近支撐線與上方壓力線投影價)
版本: 202612191125
"""

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

MODULE_NAME = "pattern_predictor"
MODULE_VERSION = "202612191125"

STATUS_WATCH = "🟢 觀察中／有機會"
STATUS_FORMING = "🟡 成形中"
STATUS_EXCLUDED = "🔴 已排除／破壞"
STATUS_NONE = "⚪ 無明顯跡象"


def _extract_swing_points(df: pd.DataFrame, end_idx: int):
    """萃取截至 end_idx 之所有〔頭〕與〔底〕轉折點（對齊 indicators.py 標記）"""
    sub = df.iloc[: end_idx + 1]
    heads, bottoms = [], []
    dates = [d.strftime("%Y-%m-%d") for d in sub.index]
    has_h = "Is_Head" in sub.columns
    has_b = "Is_Bottom" in sub.columns

    for i in range(len(sub)):
        if has_h and bool(sub["Is_Head"].iloc[i]):
            hi = float(sub["High"].iloc[i])
            if not np.isnan(hi):
                heads.append({"idx": i, "y": hi, "date": dates[i], "kind": "high"})
        if has_b and bool(sub["Is_Bottom"].iloc[i]):
            lo = float(sub["Low"].iloc[i])
            if not np.isnan(lo):
                bottoms.append({"idx": i, "y": lo, "date": dates[i], "kind": "low"})
    return heads, bottoms


def _calc_trend_line_proj(p1: dict, p2: dict, target_idx: int):
    """計算由 p1 連向 p2 之直線在 target_idx 的投影價位與斜率"""
    dx = p2["idx"] - p1["idx"]
    if dx == 0:
        return None, 0.0
    slope = (p2["y"] - p1["y"]) / dx
    proj = p1["y"] + slope * (target_idx - p1["idx"])
    return float(proj), float(slope)


def _compute_auto_trend_lines(heads: list, bottoms: list, end_idx: int) -> list:
    """
    100% 對齊 mchart_top_component/auto_trend_lines.js 之近期與中期趨勢線演算法
    【修訂說明 2026-12-19 v202612190927】【修改目的與防呆防錯原因】：
    與主圖表示方式一致，將近期趨勢線（紫線／黃線）統一改為實線 solid。
    """
    lines = []
    h_len, b_len = len(heads), len(bottoms)

    # 1. 近期趨勢線（紫線：最近第 1、2 點；黃線：最近第 2、3 點）— 對齊主圖為實線 solid
    if h_len >= 2 and heads[-2]["idx"] < heads[-1]["idx"]:
        p, s = _calc_trend_line_proj(heads[-2], heads[-1], end_idx)
        lines.append({"name": "近期壓力線(紫)", "kind": "high", "p1": heads[-2], "p2": heads[-1],
                      "proj_today": p, "proj_next": p + s, "slope": s, "color": "#8e44ad", "dash": "solid"})
    if b_len >= 2 and bottoms[-2]["idx"] < bottoms[-1]["idx"]:
        p, s = _calc_trend_line_proj(bottoms[-2], bottoms[-1], end_idx)
        lines.append({"name": "近期支撐線(紫)", "kind": "low", "p1": bottoms[-2], "p2": bottoms[-1],
                      "proj_today": p, "proj_next": p + s, "slope": s, "color": "#8e44ad", "dash": "solid"})
    if h_len >= 3 and heads[-3]["idx"] < heads[-2]["idx"]:
        p, s = _calc_trend_line_proj(heads[-3], heads[-2], end_idx)
        lines.append({"name": "近期壓力線(黃)", "kind": "high", "p1": heads[-3], "p2": heads[-2],
                      "proj_today": p, "proj_next": p + s, "slope": s, "color": "#d4ac0d", "dash": "solid"})
    if b_len >= 3 and bottoms[-3]["idx"] < bottoms[-2]["idx"]:
        p, s = _calc_trend_line_proj(bottoms[-3], bottoms[-2], end_idx)
        lines.append({"name": "近期支撐線(黃)", "kind": "low", "p1": bottoms[-3], "p2": bottoms[-2],
                      "proj_today": p, "proj_next": p + s, "slope": s, "color": "#d4ac0d", "dash": "solid"})

    # 2. 中期趨勢線（由新到舊 idx=2 起檢視連續 3 點反轉）
    b_desc = list(reversed(bottoms))
    for i in range(2, len(b_desc) - 2):
        b1, b2, b3 = b_desc[i], b_desc[i + 1], b_desc[i + 2]
        if (b1["y"] < b2["y"] > b3["y"]) or (b1["y"] > b2["y"] < b3["y"]):
            if b2["idx"] < b1["idx"]:
                p, s = _calc_trend_line_proj(b2, b1, end_idx)
                lines.append({"name": "中期支撐線", "kind": "low", "p1": b2, "p2": b1,
                              "proj_today": p, "proj_next": p + s, "slope": s, "color": "#1e293b", "dash": "solid"})
            break

    h_desc = list(reversed(heads))
    for j in range(2, len(h_desc) - 2):
        h1, h2, h3 = h_desc[j], h_desc[j + 1], h_desc[j + 2]
        if (h1["y"] < h2["y"] > h3["y"]) or (h1["y"] > h2["y"] < h3["y"]):
            if h2["idx"] < h1["idx"]:
                p, s = _calc_trend_line_proj(h2, h1, end_idx)
                lines.append({"name": "中期壓力線", "kind": "high", "p1": h2, "p2": h1,
                              "proj_today": p, "proj_next": p + s, "slope": s, "color": "#1e293b", "dash": "solid"})
            break

    return lines


def _fmt(v) -> str:
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "-"
    return f"{float(v):,.2f}"


def _is_resistance_label(lbl: str) -> bool:
    """
    判斷水平線標籤是否屬壓力／頸線類（True→置於線上方；False→置於線下方）
    【修訂說明 2026-12-19 v202612190948】【修改目的與防呆防錯原因】：
    移除 "缺口" 關鍵字，避免島狀反轉已站穩之「向上缺口」支撐線被誤判為壓力線並置於線上方。
    """
    res_keys = ("壓力", "頸線", "箱頂", "碗口", "上緣", "待收復", "目標")
    return any(k in str(lbl) for k in res_keys)


def evaluate_patterns(df: pd.DataFrame, end_idx: int) -> dict:
    """
    評估 13 種底部／轉折型態（排除菱形底與杯柄型態）
    hlines 格式：(標籤, 價位, 顏色, 線型, 起點交易日索引或None)
      - 有明確交易日起點時傳入 int index，圖表自該日起往右畫至最新交易日
      - 屬趨勢線投影預判（無單一交易日起點）時傳入 None，圖表橫跨整個畫面
    """
    sub = df.iloc[: end_idx + 1]
    n = len(sub)
    if n < 10:
        return {"patterns": [], "trend_lines": [], "heads": [], "bottoms": []}

    close_now = float(sub["Close"].iloc[-1])
    low_now = float(sub["Low"].iloc[-1])
    heads, bottoms = _extract_swing_points(df, end_idx)
    tlines = _compute_auto_trend_lines(heads, bottoms, end_idx)

    results = []

    def add_pat(name, status, defense, neckline, vol_req, confirm, invalid, reason, hlines=None, use_tlines=False, tline_names=None):
        results.append({
            "name": name,
            "status": status,
            "defense": defense,
            "neckline": neckline,
            "vol_req": vol_req,
            "confirm": confirm,
            "invalid": invalid,
            "reason": reason,
            "hlines": hlines or [],
            "use_tlines": use_tlines,
            "tline_names": tline_names or [],
        })

    # 1. 頭肩底
    if len(bottoms) >= 3 and len(heads) >= 2:
        b1, b2, b3 = bottoms[-3], bottoms[-2], bottoms[-1]
        h_neck_pt = heads[-1] if heads[-1]["y"] >= heads[-2]["y"] else heads[-2]
        neck = h_neck_pt["y"]
        if b3["y"] < b1["y"]:
            add_pat("頭肩底", STATUS_EXCLUDED, b1["y"], neck,
                    "突破頸線須帶量", f"收盤站上頸線 {_fmt(neck)}", f"右肩低點跌破左肩 {_fmt(b1['y'])}",
                    f"最新底 {_fmt(b3['y'])} 已跌破前底（左肩）{_fmt(b1['y'])}，三底無法構成頭肩底。",
                    [("左肩(已破)", b1["y"], "#e74c3c", "dot", b1["idx"]), ("頸線", neck, "#2980b9", "dash", h_neck_pt["idx"])])
        elif b2["y"] < b1["y"] and b2["y"] < b3["y"]:
            st_lbl = STATUS_WATCH if close_now >= neck else STATUS_FORMING
            add_pat("頭肩底", st_lbl, b3["y"], neck,
                    "右肩量縮、突破頸線放量", f"帶量突破頸線 {_fmt(neck)}", f"跌破右肩 {_fmt(b3['y'])}",
                    f"左肩 {_fmt(b1['y'])}、頭部 {_fmt(b2['y'])}、右肩 {_fmt(b3['y'])} 符合中間最低結構。",
                    [("右肩防守", b3["y"], "#16a085", "dot", b3["idx"]), ("頸線", neck, "#2980b9", "solid", h_neck_pt["idx"])])
        else:
            add_pat("頭肩底", STATUS_EXCLUDED, b2["y"], neck,
                    "突破頸線須帶量", f"站上 {_fmt(neck)}", "頭部未能低於左右兩肩",
                    f"近三底（{_fmt(b1['y'])} / {_fmt(b2['y'])} / {_fmt(b3['y'])}）非中間最低，不符頭肩底。",
                    [("中間底", b2["y"], "#94a3b8", "dot", b2["idx"])])
    else:
        add_pat("頭肩底", STATUS_NONE, None, None, "突破帶量", "完成三底且中間最低", "破左肩低點", "轉折點不足 3 底，暫無頭肩底結構。")

    # 2. W 底（雙重底）
    if len(bottoms) >= 2 and len(heads) >= 1:
        b_prev, b_last = bottoms[-2], bottoms[-1]
        h_neck_pt = heads[-1]
        neck = h_neck_pt["y"]
        diff_pct = abs(b_last["y"] - b_prev["y"]) / max(b_prev["y"], 1e-6) * 100
        if b_last["y"] < b_prev["y"] * 0.985:
            add_pat("W 底（雙重底）", STATUS_EXCLUDED, b_prev["y"], neck,
                    "次底量縮、突破放量", f"站上頸線 {_fmt(neck)}", f"有效跌破前低 {_fmt(b_prev['y'])}",
                    f"最新底 {_fmt(b_last['y'])} 有效跌破前底 {_fmt(b_prev['y'])}，雙底破壞。",
                    [("前底(已破)", b_prev["y"], "#e74c3c", "dot", b_prev["idx"]), ("頸線", neck, "#2980b9", "dash", h_neck_pt["idx"])])
        elif diff_pct <= 5.0 and b_last["y"] >= b_prev["y"] * 0.985:
            def_pt = b_prev if b_prev["y"] <= b_last["y"] else b_last
            st_lbl = STATUS_WATCH if close_now >= neck else STATUS_FORMING
            add_pat("W 底（雙重底）", st_lbl, def_pt["y"], neck,
                    "回測不破量縮、過頸線放量", f"帶量收過頸線 {_fmt(neck)}", f"跌破 {_fmt(def_pt['y'])}",
                    f"兩底 {_fmt(b_prev['y'])} 與 {_fmt(b_last['y'])} 價差僅 {diff_pct:.1f}%，頸線 {_fmt(neck)}。",
                    [("雙底防守", def_pt["y"], "#16a085", "dot", def_pt["idx"]), ("頸線", neck, "#2980b9", "solid", h_neck_pt["idx"])])
        else:
            add_pat("W 底（雙重底）", STATUS_NONE, b_prev["y"], neck,
                    "突破放量", "兩底相近且不破前低", f"破 {_fmt(b_prev['y'])}",
                    f"近兩底價差達 {diff_pct:.1f}%，雙底對稱性不足。")
    else:
        add_pat("W 底（雙重底）", STATUS_NONE, None, None, "突破放量", "兩底相近", "破前底", "轉折點不足 2 底。")

    # 3. 假跌破（Spring / 破底翻）
    if len(bottoms) >= 2:
        b_prev, b_last = bottoms[-2], bottoms[-1]
        if heads:
            neck, neck_idx = heads[-1]["y"], heads[-1]["idx"]
        else:
            w10h = sub["High"].iloc[-10:]
            neck = float(w10h.max())
            neck_idx = int(sub.index.get_loc(w10h.idxmax()))
        w5l = sub["Low"].iloc[-5:]
        recent_low = float(w5l.min())
        recent_low_idx = int(sub.index.get_loc(w5l.idxmin()))
        if recent_low < b_prev["y"] and close_now > b_prev["y"]:
            add_pat("假跌破（破底翻）", STATUS_WATCH, recent_low, neck,
                    "翻回支撐須放量、回測不破量縮", f"站穩 {_fmt(b_prev['y'])} 並上攻 {_fmt(neck)}",
                    f"再度收破 {_fmt(recent_low)}",
                    f"近期最低 {_fmt(recent_low)} 破前低 {_fmt(b_prev['y'])} 後，收盤已收回至 {_fmt(close_now)}。",
                    [("防守底", recent_low, "#16a085", "solid", recent_low_idx),
                     ("原支撐", b_prev["y"], "#e67e22", "dash", b_prev["idx"]),
                     ("目標壓力", neck, "#2980b9", "dot", neck_idx)])
        elif close_now <= b_prev["y"]:
            add_pat("假跌破（破底翻）", STATUS_FORMING, low_now, b_prev["y"],
                    "收復前低需出量長紅", f"3 日內站回前低 {_fmt(b_prev['y'])}", f"續創低點跌破 {_fmt(low_now)}",
                    f"目前已跌破前低 {_fmt(b_prev['y'])}，觀察能否出現長紅收復成破底翻。",
                    [("待收復前低", b_prev["y"], "#e67e22", "dash", b_prev["idx"])])
        else:
            add_pat("假跌破（破底翻）", STATUS_NONE, b_prev["y"], neck,
                    "收復帶量", "先破前低再迅速站回", "跌破後無法站回", "近 5 日未出現破前低後收復訊號。")
    else:
        add_pat("假跌破（破底翻）", STATUS_NONE, None, None, "收復帶量", "破底後收回", "再破低點", "轉折點不足。")

    # 4. V 型反轉
    w10_l_s = sub["Low"].iloc[-10:]
    w10_h_s = sub["High"].iloc[-10:]
    win10_low = float(w10_l_s.min())
    win10_low_idx = int(sub.index.get_loc(w10_l_s.idxmin()))
    win10_high = float(w10_h_s.max())
    win10_high_idx = int(sub.index.get_loc(w10_h_s.idxmax()))
    rebound_pct = (close_now - win10_low) / max(win10_low, 1e-6) * 100
    is_bull_bar = close_now > float(sub["Open"].iloc[-1])
    if rebound_pct >= 2.5 and is_bull_bar:
        add_pat("V 型反轉", STATUS_WATCH, win10_low, win10_high,
                "反攻須連續帶量（大於均量）", f"帶量突破急跌前高 {_fmt(win10_high)}", f"跌破反轉低點 {_fmt(win10_low)}",
                f"自近 10 日低點 {_fmt(win10_low)} 快速反彈 {rebound_pct:.1f}%，留意動能與量能續航。",
                [("反轉底", win10_low, "#16a085", "solid", win10_low_idx),
                 ("前波壓力", win10_high, "#2980b9", "dash", win10_high_idx)])
    elif rebound_pct >= 1.0:
        # 【修訂說明 2026-12-19 v202612190933】【修改目的與防呆防錯原因】：
        # 補齊「V 型反轉－成形中」分支遺漏之關鍵壓力水平線（win10_high），確保圖表與說明卡標註價位一致。
        add_pat("V 型反轉", STATUS_FORMING, win10_low, win10_high,
                "反彈需補量", f"站上 5MA 並挑戰 {_fmt(win10_high)}", f"破 {_fmt(win10_low)}",
                f"自低點 {_fmt(win10_low)} 小幅反彈 {rebound_pct:.1f}%，尚待長紅與放量確認。",
                [("觀察低點", win10_low, "#e67e22", "dot", win10_low_idx),
                 ("關鍵壓力", win10_high, "#2980b9", "dash", win10_high_idx)])
    else:
        add_pat("V 型反轉", STATUS_NONE, win10_low, win10_high,
                "急彈需放量", "急跌後長紅急拉", f"破 {_fmt(win10_low)}", "目前尚未見明顯急彈V轉動能。")

    # 5. N 字反轉
    if len(bottoms) >= 2 and len(heads) >= 1:
        b1, b2 = bottoms[-2], bottoms[-1]
        h1 = heads[-1]
        if b2["y"] > b1["y"]:
            st_lbl = STATUS_WATCH if close_now > h1["y"] else STATUS_FORMING
            add_pat("N 字反轉", st_lbl, b2["y"], h1["y"],
                    "過高帶量、回檔量縮", f"收盤突破前高 {_fmt(h1['y'])}", f"回檔跌破前低 {_fmt(b2['y'])}",
                    f"底底高（{_fmt(b1['y'])} → {_fmt(b2['y'])}），{'已突破' if close_now > h1['y'] else '挑戰'}前高 {_fmt(h1['y'])}。",
                    [("防守底", b2["y"], "#16a085", "dot", b2["idx"]),
                     ("突破頸線", h1["y"], "#2980b9", "solid", h1["idx"])])
        else:
            add_pat("N 字反轉", STATUS_EXCLUDED, b1["y"], h1["y"],
                    "過高帶量", "回檔不破前低並再創高", f"破前低 {_fmt(b1['y'])}",
                    f"最新底 {_fmt(b2['y'])} 低於前底 {_fmt(b1['y'])}，底底高 N 字結構暫未成立。",
                    [("前底(已破)", b1["y"], "#e74c3c", "dot", b1["idx"])])
    else:
        add_pat("N 字反轉", STATUS_NONE, None, None, "過高帶量", "低點墊高再過高", "破前低", "轉折點不足。")

    # 6. 下降趨勢線突破
    # 【修訂說明 2026-12-19 v202612191125】【修改目的與防呆防錯原因】：
    # 若已連續 3 日收盤皆站上舊下降壓力線，原線已轉為未來回落之支撐參考；
    # 此時改預測目前上方最近的壓力線與下方最近的支撐線投影價，避免將舊壓力誤顯示為當前壓力。
    down_tl = [t for t in tlines if t["kind"] == "high" and t["slope"] < 0 and t["proj_today"] is not None]
    if down_tl:
        tl = down_tl[0]
        if close_now > tl["proj_today"]:
            # 檢查近 3 日收盤是否皆站上該條下降趨勢線
            above_3d = False
            if n >= 3:
                checks = []
                for k in range(1, 4):
                    idx_k = end_idx - (k - 1)
                    proj_k, _ = _calc_trend_line_proj(tl["p1"], tl["p2"], idx_k)
                    c_k = float(sub["Close"].iloc[-k])
                    checks.append(proj_k is not None and c_k > proj_k)
                above_3d = all(checks)

            if above_3d:
                sup_cands = [t for t in tlines if t["kind"] == "low" and t["proj_today"] is not None and t["proj_today"] <= close_now]
                sup_cands.sort(key=lambda t: t["proj_today"], reverse=True)
                res_cands = [t for t in tlines if t["kind"] == "high" and t["proj_today"] is not None and t["proj_today"] > close_now]
                res_cands.sort(key=lambda t: t["proj_today"])

                cur_sup = sup_cands[0] if sup_cands else None
                cur_res = res_cands[0] if res_cands else None
                def_val = cur_sup["proj_today"] if cur_sup else tl["proj_today"]
                neck_val = cur_res["proj_today"] if cur_res else None
                show_tlines = [tl["name"]]
                hl_list = [("原下降線支撐", tl["proj_today"], "#64748b", "dot", None)]
                if cur_sup:
                    show_tlines.append(cur_sup["name"])
                    hl_list.append((f"{cur_sup['name']}支撐", cur_sup["proj_today"], "#16a085", "dash", None))
                if cur_res:
                    show_tlines.append(cur_res["name"])
                    hl_list.append((f"{cur_res['name']}壓力", cur_res["proj_today"], "#8e44ad", "dash", None))

                add_pat(
                    "下降趨勢線突破", STATUS_WATCH, def_val, neck_val,
                    "上攻放量、回測支撐量縮",
                    f"挑戰上方壓力 {_fmt(neck_val)}" if neck_val else "續沿上升支撐走揚",
                    f"跌破支撐 {_fmt(def_val)}（回測原下降線 {_fmt(tl['proj_today'])}）",
                    f"已站穩「{tl['name']}」{_fmt(tl['proj_today'])} 逾 3 日（轉回落支撐），目前改觀察"
                    + (f"支撐 {_fmt(def_val)}" if cur_sup else "")
                    + (f" 與壓力 {_fmt(neck_val)}" if cur_res else "") + "。",
                    hl_list, use_tlines=True, tline_names=show_tlines
                )
            else:
                add_pat("下降趨勢線突破", STATUS_WATCH, tl["proj_today"], tl["proj_next"],
                        "突破帶量、回測趨勢線量縮", f"站穩當日線位 {_fmt(tl['proj_today'])}（明日預估 {_fmt(tl['proj_next'])}）",
                        f"有效跌回線下 {_fmt(tl['proj_today'])}",
                        f"收盤 {_fmt(close_now)} 已站上「{tl['name']}」當日價位 {_fmt(tl['proj_today'])}（未滿 3 日）。",
                        [("原下降線支撐", tl["proj_today"], "#8e44ad", "dash", None)],
                        use_tlines=True, tline_names=[tl["name"]])
        else:
            gap_pct = (tl["proj_today"] - close_now) / max(close_now, 1e-6) * 100
            add_pat("下降趨勢線突破", STATUS_FORMING, None, tl["proj_today"],
                    "挑戰壓力線需放量", f"帶量突破 {_fmt(tl['proj_today'])}（明日預估 {_fmt(tl['proj_next'])}）",
                    "反壓不過再破近期低點",
                    f"收盤 {_fmt(close_now)} 仍位於「{tl['name']}」{_fmt(tl['proj_today'])} 下方（距離 {gap_pct:.1f}%）。",
                    [("待突破壓力", tl["proj_today"], "#8e44ad", "dash", None)],
                    use_tlines=True, tline_names=[tl["name"]])
    else:
        add_pat("下降趨勢線突破", STATUS_NONE, None, None, "突破帶量", "站上下降壓力線", "跌回線下",
                "目前無有效下降趨勢壓力線。", use_tlines=True)

    # 7. 三重底
    if len(bottoms) >= 3:
        b1, b2, b3 = bottoms[-3], bottoms[-2], bottoms[-1]
        avg_b = (b1["y"] + b2["y"] + b3["y"]) / 3.0
        spread = (max(b1["y"], b2["y"], b3["y"]) - min(b1["y"], b2["y"], b3["y"])) / max(avg_b, 1e-6) * 100
        if len(heads) >= 2:
            h_neck_pt = heads[-1] if heads[-1]["y"] >= heads[-2]["y"] else heads[-2]
            neck, neck_idx = h_neck_pt["y"], h_neck_pt["idx"]
        else:
            w30h = sub["High"].iloc[-30:]
            neck = float(w30h.max())
            neck_idx = int(sub.index.get_loc(w30h.idxmax()))
        min_b_pt = min([b1, b2, b3], key=lambda x: x["y"])
        if spread <= 4.5:
            add_pat("三重底", STATUS_FORMING, min_b_pt["y"], neck,
                    "突破頸線須顯著放量", f"收過頸線 {_fmt(neck)}", f"跌破 {_fmt(min_b_pt['y'])}",
                    f"近三底區間集中（價差 {spread:.1f}%），測試底部支撐 {_fmt(avg_b)}。",
                    [("箱底支撐", min_b_pt["y"], "#16a085", "dot", min_b_pt["idx"]),
                     ("頸線", neck, "#2980b9", "solid", neck_idx)])
        else:
            add_pat("三重底", STATUS_EXCLUDED if b3["y"] < min(b1["y"], b2["y"]) else STATUS_NONE, avg_b, neck,
                    "突破放量", "三底相近水平", f"跌破 {_fmt(min(b1['y'], b2['y']))}",
                    f"近三底高低差 {spread:.1f}% 過大，未構成水平三重底。")
    else:
        add_pat("三重底", STATUS_NONE, None, None, "突破放量", "三底相近", "破前底", "轉折點不足 3 底。")

    # 8. 箱型築底（近 20 日高低區間）
    box_sub = sub.iloc[-20:] if n >= 20 else sub
    b_top = float(box_sub["High"].max())
    b_top_idx = int(sub.index.get_loc(box_sub["High"].idxmax()))
    b_bot = float(box_sub["Low"].min())
    b_bot_idx = int(sub.index.get_loc(box_sub["Low"].idxmin()))
    box_rng = (b_top - b_bot) / max(b_bot, 1e-6) * 100
    if box_rng <= 12.0:
        st_lbl = STATUS_WATCH if close_now >= b_top else (STATUS_EXCLUDED if close_now <= b_bot else STATUS_FORMING)
        add_pat("箱型築底", st_lbl, b_bot, b_top,
                "箱內量縮、突破箱頂帶量", f"帶量站穩箱頂 {_fmt(b_top)}", f"跌破箱底 {_fmt(b_bot)}",
                f"近 20 日震幅 {box_rng:.1f}%，位於箱底 {_fmt(b_bot)}～箱頂 {_fmt(b_top)} 區間。",
                [("箱底", b_bot, "#16a085", "solid", b_bot_idx),
                 ("箱頂", b_top, "#2980b9", "solid", b_top_idx)])
    else:
        add_pat("箱型築底", STATUS_NONE, b_bot, b_top,
                "突破放量", "橫向收斂震盪", f"破 {_fmt(b_bot)}",
                f"近 20 日震幅達 {box_rng:.1f}%，波動較大非典型箱型。")

    # 9. 收斂三角形（頭頭低＋底底高） & 10. 下降楔形（頭頭低＋底底低，下緣斜率比上緣緩和）
    if len(heads) >= 2 and len(bottoms) >= 2:
        h1, h2 = heads[-2], heads[-1]
        b1, b2 = bottoms[-2], bottoms[-1]
        hp, hs = _calc_trend_line_proj(h1, h2, end_idx)
        bp, bs = _calc_trend_line_proj(b1, b2, end_idx)

        # 收斂三角形（上緣/下緣屬投影價位，橫跨畫面）
        if hs < 0 and bs > 0:
            add_pat("收斂三角形", STATUS_WATCH if close_now > hp else STATUS_FORMING, bp, hp,
                    "末端量縮、突破上緣放量", f"帶量突破上緣 {_fmt(hp)}", f"跌破下緣 {_fmt(bp)}",
                    f"符合頭頭低（{_fmt(h1['y'])}→{_fmt(h2['y'])}）且底底高（{_fmt(b1['y'])}→{_fmt(b2['y'])}）收斂。",
                    [("上緣", hp, "#2980b9", "dash", None), ("下緣", bp, "#16a085", "dash", None)],
                    use_tlines=True, tline_names=["近期壓力線(紫)", "近期支撐線(紫)"])
        else:
            add_pat("收斂三角形", STATUS_NONE, bp, hp,
                    "突破放量", "頭頭低且底底高", "跌破上升下緣", "目前高低點斜率非「頭頭低＋底底高」。",
                    use_tlines=True, tline_names=["近期壓力線(紫)", "近期支撐線(紫)"])

        # 下降楔形底部突破（頭頭低且底底低，但下緣斜率比上緣緩和即 bs > hs）
        if hs < 0 and bs < 0 and bs > hs:
            add_pat("下降楔形底部突破", STATUS_WATCH if close_now > hp else STATUS_FORMING, bp, hp,
                    "整理量縮、突破上緣帶量", f"向上突破下降上緣 {_fmt(hp)}", f"跌破下緣 {_fmt(bp)}",
                    "頭頭低且底底低，但下緣斜率較上緣緩和，呈現收斂楔形結構。",
                    [("楔形上緣", hp, "#8e44ad", "dash", None), ("楔形下緣", bp, "#16a085", "dash", None)],
                    use_tlines=True, tline_names=["近期壓力線(紫)", "近期支撐線(紫)"])
        else:
            add_pat("下降楔形底部突破", STATUS_NONE, None, None,
                    "突破帶量", "頭低底低且跌幅收斂", "加速破底", "未符合「頭頭低＋底底低且下緣斜率較上緣緩和」。",
                    use_tlines=True, tline_names=["近期壓力線(紫)", "近期支撐線(紫)"])

        # 11. 上升三角形（高點水平＋底底高）
        h_max_pt = h1 if h1["y"] >= h2["y"] else h2
        h_diff_pct = abs(h2["y"] - h1["y"]) / max(h1["y"], 1e-6) * 100
        if h_diff_pct <= 3.0 and bs > 0:
            add_pat("上升三角形", STATUS_WATCH if close_now > h_max_pt["y"] else STATUS_FORMING, bp, h_max_pt["y"],
                    "突破水平壓力需放量", f"突破 {_fmt(h_max_pt['y'])}", f"跌破上升支撐 {_fmt(bp)}",
                    f"高點水平（價差 {h_diff_pct:.1f}%）且底底高（{_fmt(b1['y'])}→{_fmt(b2['y'])}）。",
                    [("水平壓力", h_max_pt["y"], "#2980b9", "solid", h_max_pt["idx"]),
                     ("上升支撐", bp, "#16a085", "dash", None)],
                    use_tlines=True, tline_names=["近期支撐線(紫)"])
        else:
            add_pat("上升三角形", STATUS_NONE, None, None,
                    "突破帶量", "高點水平且低點墊高", "跌破上升支撐", "未符合水平壓力＋底底高結構。")
    else:
        add_pat("收斂三角形", STATUS_NONE, None, None, "突破放量", "頭低底高", "破下緣", "轉折點不足。")
        add_pat("下降楔形底部突破", STATUS_NONE, None, None, "突破放量", "頭低底低且收斂", "加速破底", "轉折點不足。")
        add_pat("上升三角形", STATUS_NONE, None, None, "突破放量", "高點水平且底底高", "破支撐", "轉折點不足。")

    # 12. 圓弧底（近 N=30 日低點二次多項式擬合開口向上）
    arc_n = min(30, n)
    if arc_n >= 15:
        arc_sub = sub.iloc[-arc_n:]
        y_arc = arc_sub["Low"].astype(float).values
        x_arc = np.arange(arc_n, dtype=float)
        coef = np.polyfit(x_arc, y_arc, 2)
        a_quad = float(coef[0])
        vertex_x = -float(coef[1]) / (2 * a_quad) if a_quad != 0 else -1
        if a_quad > 0 and 0.15 * arc_n <= vertex_x <= 0.85 * arc_n:
            arc_neck = float(arc_sub["High"].max())
            arc_neck_idx = int(sub.index.get_loc(arc_sub["High"].idxmax()))
            arc_min = float(arc_sub["Low"].min())
            arc_min_idx = int(sub.index.get_loc(arc_sub["Low"].idxmin()))
            add_pat("圓弧底", STATUS_FORMING if close_now < arc_neck else STATUS_WATCH, arc_min, arc_neck,
                    "弧底量縮、右緣溫和放量", f"突破碗口 {_fmt(arc_neck)}", f"跌破弧底 {_fmt(arc_min)}",
                    f"近 {arc_n} 日低點二次擬合開口向上（頂點位於區間第 {int(vertex_x)} 日），呈現碗形緩升。",
                    [("弧底", arc_min, "#16a085", "dot", arc_min_idx),
                     ("碗口壓力", arc_neck, "#2980b9", "dash", arc_neck_idx)])
        else:
            add_pat("圓弧底", STATUS_NONE, None, None, "右緣放量", "低點二次擬合開口向上", "破弧底", "近 30 日低點曲線未呈開口向上之碗形結構。")
    else:
        add_pat("圓弧底", STATUS_NONE, None, None, "右緣放量", "低點二次擬合開口向上", "破弧底", "K 線數不足 15 日。")

    # 13. 島狀反轉（近 20 日內出現下跌跳空缺口＋後續向上跳空缺口）
    look_gap = min(20, n - 1)
    dn_gap_idx, up_gap_idx = -1, -1
    for i in range(n - look_gap, n):
        if float(sub["High"].iloc[i]) < float(sub["Low"].iloc[i - 1]):
            dn_gap_idx = i
        if dn_gap_idx != -1 and i > dn_gap_idx and float(sub["Low"].iloc[i]) > float(sub["High"].iloc[i - 1]):
            up_gap_idx = i
    if dn_gap_idx != -1 and up_gap_idx != -1:
        isl_sub = sub.iloc[dn_gap_idx: up_gap_idx]
        island_low = float(isl_sub["Low"].min())
        island_low_idx = int(sub.index.get_loc(isl_sub["Low"].idxmin()))
        # 【修訂說明 2026-12-19 v202612191008】【修改目的與防呆防錯原因】：
        # 1. 向上缺口支撐對齊「缺口下緣（前一日最高價）」up_gap_idx - 1，與失效條件（完全回補向上缺口）一致。
        # 2. 移除已被越過之「下跌缺口壓力」（dn_gap_res <= up_gap_top），改疊加近期壓力趨勢線（黃/紫）供評估後續反壓。
        up_gap_support = float(sub["High"].iloc[up_gap_idx - 1])
        up_gap_top = float(sub["Low"].iloc[up_gap_idx])
        dn_gap_res = float(sub["Low"].iloc[dn_gap_idx - 1])
        res_tl_candidates = [
            t for t in tlines
            if t["kind"] == "high" and t["proj_today"] is not None and t["proj_today"] > close_now
        ]
        res_tl_candidates.sort(key=lambda t: t["proj_today"])
        isl_neck = res_tl_candidates[0]["proj_today"] if res_tl_candidates else (dn_gap_res if dn_gap_res > up_gap_top else None)

        isl_hlines = [
            ("孤島低點", island_low, "#16a085", "dot", island_low_idx),
            ("向上缺口支撐", up_gap_support, "#e67e22", "solid", max(0, up_gap_idx - 1)),
        ]
        if dn_gap_res > up_gap_top:
            isl_hlines.append(("下跌缺口壓力", dn_gap_res, "#2980b9", "dash", max(0, dn_gap_idx - 1)))

        add_pat("島狀反轉", STATUS_WATCH, island_low, isl_neck,
                "向上跳空缺口帶量", f"守穩缺口下緣 {_fmt(up_gap_support)}",
                "完全回補向上缺口",
                f"偵測到下跌缺口（idx {dn_gap_idx}）後出現向上反向跳空缺口（idx {up_gap_idx}）。",
                isl_hlines,
                use_tlines=True,
                tline_names=["近期壓力線(黃)", "近期壓力線(紫)"])
    else:
        add_pat("島狀反轉", STATUS_NONE, None, None, "跳空帶量", "下跌缺口後反向向上跳空", "回補缺口", "近 20 日未偵測到成對跳空缺口。")

    return {"patterns": results, "trend_lines": tlines, "heads": heads, "bottoms": bottoms}


def _build_single_pattern_chart(df: pd.DataFrame, end_idx: int, pattern: dict, tlines: list, disp_days: int = 45):
    """
    繪製單一型態專屬簡明 K 線圖：
    【修訂說明 2026-12-19 v202612190940】【修改目的與防呆防錯原因】：
    1. 統一所有型態水平線文字標註改為兩列置右（f"{lbl}<br>{_fmt(val_f)}"，xanchor="right"，align="right"）。
    2. 壓力線／頸線文字置於線上方（yanchor="bottom"）；底部／支撐線文字置於線下方（yanchor="top"），避免壓擋 K 線。
    """
    start_idx = max(0, end_idx - max(disp_days, 30) + 1)
    sub = df.iloc[start_idx: end_idx + 1]
    dates_str = [d.strftime("%Y-%m-%d") for d in sub.index]
    all_dates = [d.strftime("%Y-%m-%d") for d in df.index[: end_idx + 1]]

    fig = go.Figure()
    fig.add_trace(go.Candlestick(
        x=dates_str, open=sub["Open"], high=sub["High"], low=sub["Low"], close=sub["Close"],
        increasing_line_color="#eb4d4b", decreasing_line_color="#16a085",
        increasing_fillcolor="#eb4d4b", decreasing_fillcolor="#16a085",
        name="K線"
    ))

    # 水平防守底／關鍵頸線／壓力
    for item in pattern.get("hlines", []):
        if len(item) >= 5:
            lbl, val, color, dash, hl_start_idx = item[:5]
        else:
            lbl, val, color, dash = item[:4]
            hl_start_idx = None

        if val is None or np.isnan(val):
            continue

        val_f = float(val)
        is_res = _is_resistance_label(lbl)
        y_anchor = "bottom" if is_res else "top"
        y_shift = 3 if is_res else -3
        label_html = f"{lbl}<br>{_fmt(val_f)}"

        if hl_start_idx is None:
            # 非交易日投影預判價：橫跨畫面，文字兩列置右並依壓力/支撐置於線上或線下
            fig.add_hline(y=val_f, line_color=color, line_dash=dash, line_width=1.6)
            fig.add_annotation(
                x=all_dates[end_idx],
                y=val_f,
                text=label_html,
                showarrow=False,
                xanchor="right",
                yanchor=y_anchor,
                yshift=y_shift,
                align="right",
                font=dict(size=11, color=color),
                bgcolor="rgba(255,255,255,0.78)",
            )
        else:
            # 有明確交易日起點：自該交易日（裁齊視窗左緣）往右畫至最新交易日
            x_start_idx = max(int(hl_start_idx), start_idx)
            x_start_idx = min(x_start_idx, end_idx)
            fig.add_trace(go.Scatter(
                x=[all_dates[x_start_idx], all_dates[end_idx]],
                y=[val_f, val_f],
                mode="lines",
                name=f"{lbl}: {_fmt(val_f)}",
                line=dict(color=color, width=1.6, dash=dash),
                hovertemplate=f"{lbl}: {_fmt(val_f)}<extra></extra>",
                showlegend=False,
            ))
            fig.add_annotation(
                x=all_dates[end_idx],
                y=val_f,
                text=label_html,
                showarrow=False,
                xanchor="right",
                yanchor=y_anchor,
                yshift=y_shift,
                align="right",
                font=dict(size=11, color=color),
                bgcolor="rgba(255,255,255,0.78)",
            )

    # 趨勢線（降噪：僅繪製指定之關鍵趨勢線，實線 solid 與主圖一致）
    if pattern.get("use_tlines", False):
        allow_names = set(pattern.get("tline_names") or [])
        for tl in tlines:
            if allow_names and tl["name"] not in allow_names:
                continue
            i1, i2 = tl["p1"]["idx"], tl["p2"]["idx"]
            if i1 >= start_idx or i2 >= start_idx:
                dx1 = max(i1, start_idx)
                p1_y = tl["p1"]["y"] + tl["slope"] * (dx1 - i1)
                fig.add_trace(go.Scatter(
                    x=[all_dates[dx1], all_dates[end_idx]],
                    y=[p1_y, tl["proj_today"]],
                    mode="lines",
                    name=tl["name"],
                    line=dict(color=tl["color"], width=1.8, dash=tl["dash"]),
                ))

    fig.update_layout(
        height=340,
        margin=dict(l=52, r=18, t=30, b=36),
        xaxis=dict(type="category", rangeslider=dict(visible=False), nticks=8),
        yaxis=dict(fixedrange=False),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0, font=dict(size=10)),
        template="plotly_white",
        showlegend=bool(pattern.get("use_tlines", False)),
    )
    return fig


def render_pattern_prediction_tab(df_res: pd.DataFrame, end_idx: int, pure_ticker: str, chart_id: str, disp_days: int = 40):
    """於 app_stock_view.py 的「🔮 型態預測」頁籤中直接呼叫"""
    res = evaluate_patterns(df_res, end_idx)
    patterns = res["patterns"]
    tlines = res["trend_lines"]

    if not patterns:
        st.info("目前資料筆數不足，無法進行型態預測。")
        return

    # 1. 上方：13 種型態狀態總覽表
    st.markdown("<div style='font-size:13.5px; font-weight:700; color:#1e293b; margin-bottom:4px;'>📋 13 種底部／轉折型態狀態總覽</div>", unsafe_allow_html=True)
    tbl_rows = []
    for p in patterns:
        tbl_rows.append({
            "型態名稱": p["name"],
            "目前狀態": p["status"],
            "防守底(不可破)": _fmt(p["defense"]),
            "關鍵頸線/壓力": _fmt(p["neckline"]),
            "判定摘要": p["reason"],
        })
    st.dataframe(pd.DataFrame(tbl_rows), use_container_width=True, hide_index=True)

    # 2. 中間：雙下拉式選單（專屬錨點避免 app.py 全域 CSS 誤傷左欄寬度）
    pos_list = [p for p in patterns if p["status"] in (STATUS_WATCH, STATUS_FORMING)]
    neg_list = [p for p in patterns if p["status"] == STATUS_EXCLUDED]
    all_names = [p["name"] for p in patterns]

    st.markdown(
        """
        <style>
        div[data-testid="stVerticalBlock"]:has(.pat-sel-wrap) [data-testid="stSelectbox"],
        div[data-testid="stVerticalBlock"]:has(.pat-sel-wrap) div[data-baseweb="select"] {
            width: 100% !important;
            max-width: 100% !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    with st.container():
        st.markdown("<div class='pat-sel-wrap'></div>", unsafe_allow_html=True)
        pos_opts = ["(請選擇)"] + [p["name"] for p in pos_list]
        sel_pos = st.selectbox("🟢/🟡 可能／觀察中型態", options=pos_opts, key=f"pat_sel_pos_{chart_id}")

        neg_opts = ["(請選擇)"] + [p["name"] for p in neg_list]
        sel_neg = st.selectbox("🔴 已排除／破壞型態", options=neg_opts, key=f"pat_sel_neg_{chart_id}")

    chosen_name = None
    if sel_pos != "(請選擇)":
        chosen_name = sel_pos
    elif sel_neg != "(請選擇)":
        chosen_name = sel_neg
    else:
        chosen_name = pos_list[0]["name"] if pos_list else (neg_list[0]["name"] if neg_list else all_names[0])

    chosen_pat = next((p for p in patterns if p["name"] == chosen_name), patterns[0])

    # 3. 下方：單一型態專屬說明卡 ＋ 簡明 K 線標記圖
    st.markdown(
        f"""
        <div style='background:#f8fafc; border:1px solid #cbd5e1; border-radius:8px; padding:10px 12px; margin:6px 0 8px 0; font-size:13px;'>
          <div style='font-size:15px; font-weight:700; color:#0f172a; margin-bottom:4px;'>
            {chosen_pat['name']} <span style='font-size:13px;'>{chosen_pat['status']}</span>
          </div>
          <div><b>判定依據：</b>{chosen_pat['reason']}</div>
          <div><b>防守底（不可破）：</b>{_fmt(chosen_pat['defense'])} ｜ <b>關鍵頸線／壓力：</b>{_fmt(chosen_pat['neckline'])}</div>
          <div><b>量能需求：</b>{chosen_pat['vol_req']}</div>
          <div><b>確認條件：</b>{chosen_pat['confirm']} ｜ <b>失效條件：</b>{chosen_pat['invalid']}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    fig_pat = _build_single_pattern_chart(df_res, end_idx, chosen_pat, tlines, disp_days=max(disp_days, 45))
    st.plotly_chart(fig_pat, use_container_width=True, key=f"pat_chart_{chart_id}_{chosen_pat['name']}")

    if tlines:
        tl_txt = " ｜ ".join([f"{t['name']}：今日 {_fmt(t['proj_today'])}（明日預估 {_fmt(t['proj_next'])}）" for t in tlines[:4]])
        st.caption(f"📐 趨勢線投影：{tl_txt}")

# EOF pattern_predictor.py
