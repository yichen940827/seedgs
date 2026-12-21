"""SeeDGs 永續透鏡 — 一句話看懂各國 SDGs 表現。

頁面：📊 數據透鏡｜💬 永續問答室｜🗂️ 我的永續筆記（頂部導覽列切換）
執行：streamlit run app.py
"""
from __future__ import annotations

import html
import json
import time
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from sdg import config, data, kb, notebook, report_qa
from sdg import llm as sdg_llm
from sdg.llm import LLM, check_numbers, summary_facts, validate_parsed
from ui import components as ui
from ui.theme import SDG_COLORS, SDG_SHORT, TOKENS, css, sdg_text_color

ABOUT_MD = """
### SeeDGs 永續透鏡
用一句話選國家和 SDG 目標，對照各國數據，再問聯合國報告怎麼說。

**資料來源**：世界銀行 World Development Indicators（連不上時用本機備份）、聯合國《SDG 年度報告 2026》。

**怎麼避免 AI 亂講**
- 圖表與數據色帶的數字直接來自世界銀行，不經 AI。
- AI 摘要、問答回答都會自動檢查數字（含億、萬換算），每句回答都附出處；找不到就直接說找不到。
- 「可能原因」是 AI 推論，未經查證，而且不能出現任何數字。

**目前限制**：台灣不在世界銀行資料庫；每個 SDG 只有 1 個代表指標；問答室的國家資料只有 10 國；筆記只保存在這次瀏覽。
"""
st.set_page_config(page_title="SeeDGs 永續透鏡", page_icon="🌍", layout="wide",
                   menu_items={"About": ABOUT_MD, "Get help": None, "Report a bug": None})
st.markdown(css(), unsafe_allow_html=True)

GOALS = config.load_goals()
GOAL_MAP = {g["sdg"]: g for g in GOALS}
GOAL_NAMES = {g["sdg"]: g["name"] for g in GOALS}
# 數據圖配色：第 1 色是 SDG 官方色，其餘是驗證過色盲可分辨的顏色（data/chart_palettes.json）
PALETTES = json.loads((config.DATA_DIR / "chart_palettes.json").read_text(encoding="utf-8"))["palettes"]
OTHER_GRAY = "#9aa0a6"
DEFAULT_COUNTRIES = ["USA", "DEU", "JPN", "KOR"]
# 首頁範例：條件預先設好（一定查得到資料），點了直接填入並對焦，不需要呼叫 AI
HOME_EXAMPLES = {
    "美日德韓的失業率": (["USA", "JPN", "DEU", "KOR"], 8),
    "北歐的性別平等": (["SWE", "NOR", "DNK", "FIN", "ISL"], 5),
    "印度和中國的空氣污染": (["IND", "CHN"], 11),
}
QA_SUGGESTIONS = {
    "🌏 全球趨勢": ["全球用電普及的進度如何？", "哪些地區的飢餓問題最嚴重？"],
    "🏳️ 國家現況": ["日本的再生能源表現如何？", "德國的失業率近年怎麼變化？"],
    "⚖️ 國家比較": ["日本和韓國的性別平等誰比較好？"],
}
PAGES = {"data": "📊 數據透鏡", "qa": "💬 永續問答室", "notes": "🗂️ 我的永續筆記"}


# ---------------------------------------------------------------- 快取資源（邏輯沿用，不改行為）

@st.cache_data(ttl=86400, show_spinner="載入世界銀行國家清單…")
def get_countries() -> pd.DataFrame:
    return data.fetch_countries()


@st.cache_resource
def _make_llm(llm_version: float):
    """llm_version 只當快取的 key：sdg/llm.py 一改，key 就變，會用新的程式建立新物件。"""
    try:
        return LLM()
    except Exception as e:  # noqa: BLE001
        return str(e)


def get_llm():
    return _make_llm(Path(sdg_llm.__file__).stat().st_mtime)


@st.cache_data(ttl=86400, show_spinner="向世界銀行抓取數據…")
def get_goal_data(sdg: int, iso3: tuple[str, ...], start: int, end: int):
    return data.fetch_goal_data(GOAL_MAP[sdg], list(iso3), start, end)


@st.cache_data(ttl=600, show_spinner="連不上世界銀行，改讀備份資料…")
def get_goal_snapshot(sdg: int, iso3: tuple[str, ...], start: int, end: int):
    return data.load_snapshot_goal(GOAL_MAP[sdg], list(iso3), start, end, config.SNAPSHOT_DIR)


@st.cache_data(ttl=86400, show_spinner="AI 正在寫重點並檢查數字…")
def cached_summary(facts: str, goal_name: str, allowed: tuple[float, ...]) -> tuple[str, list[float], int]:
    """產生白話重點並檢查數字；發現來源以外的數字就重新生成一次。回傳（文字、可疑數字、生成次數）。"""
    llm_ = get_llm()
    text = llm_.summarize(facts, goal_name)
    bad = check_numbers(text, list(allowed))
    tries = 1
    if bad:
        text = llm_.summarize(facts + "\n\n【提醒】上一版出現了資料以外的數字，請只照抄上面列出的數字。", goal_name)
        bad = check_numbers(text, list(allowed))
        tries = 2
    return text, bad, tries


@st.cache_data(ttl=86400, show_spinner="AI 正在推論可能原因…")
def cached_reasons(question: str, places: tuple[str, ...], indicator: str, directions: tuple) -> dict:
    """可能原因（AI 推論）：只有使用者點開「可能原因」才呼叫；含數字的點會被刪掉（report_qa.get_reasons）。"""
    return report_qa.get_reasons(get_llm(), question, list(places), indicator, dict(directions))


@st.cache_resource(show_spinner=False)
def get_kb(docs_sha: str):
    try:
        return kb.load_kb_index()
    except kb.KBIndexMismatch as e:
        return str(e)


@st.cache_data(show_spinner=False)
def get_kb_countries():
    return kb.load_countries()


def load_goal_df(sdg: int, iso3s, years):
    return data.load_goal_data(
        GOAL_MAP[sdg], list(iso3s), *years, config.SNAPSHOT_DIR,
        fetch=lambda g, i, s, e: get_goal_data(g["sdg"], tuple(i), s, e),
        snapshot=lambda g, i, s, e: get_goal_snapshot(g["sdg"], tuple(i), s, e))


# ---------------------------------------------------------------- 狀態

ss = st.session_state
DEFAULTS = {"page": "data", "last_page": "data", "countries": DEFAULT_COUNTRIES, "sdg": 7,
            "years": config.DEFAULT_YEARS, "query_text": "", "parse_result": None,
            "applied": {"countries": DEFAULT_COUNTRIES, "sdg": 7, "years": config.DEFAULT_YEARS},
            "summary_on": False, "ai_view": "重點摘要", "kb_chat": [], "notes": [],
            "note_sdg": None, "note_type": "全部", "open_notes": [], "qa_prefill": None, "last_import": None}
for k, v in DEFAULTS.items():
    ss.setdefault(k, v)
# 換頁時沒畫出來的元件，Streamlit 會清掉它的值；每次先寫回去，切換頁面後輸入和條件都還在
for k in ("countries", "sdg", "years", "query_text", "ai_view", "note_type"):
    ss[k] = ss[k]

llm = get_llm()
llm_ok = not isinstance(llm, str)

try:
    countries_df = get_countries()
except Exception:  # noqa: BLE001
    countries_df = data.load_snapshot_countries(config.SNAPSHOT_DIR)
    if countries_df is None:
        st.error("連不上世界銀行，也沒有備份資料，請稍後再試。")
        st.stop()
VALID = set(countries_df["iso3"])
NAME = dict(zip(countries_df["iso3"], countries_df["name"]))
ZH = {k: v["zh"] for k, v in get_kb_countries().items()}


def display_name(iso3: str) -> str:
    """畫面上的國名：知識庫有中文名的用中文，其他用世界銀行的英文名。"""
    return ZH.get(iso3) or NAME.get(iso3, iso3)


def label(code: str) -> str:
    return f"{display_name(code)}（{code}）"


def goal_label(n: int) -> str:
    return f"SDG {n}｜{GOAL_MAP[n]['name']}"


# ---------------------------------------------------------------- 動作（callback）

def current_conditions() -> dict:
    return {"countries": list(ss.countries), "sdg": ss.sdg, "years": tuple(ss.years)}


def apply_conditions():
    if ss.countries:
        ss.applied = current_conditions()
        ss.summary_on = True


def on_parse():
    text = ss.get("query_text", "").strip()
    if not text:
        return
    try:
        parsed = llm.parse_query(text)
    except Exception as e:  # noqa: BLE001
        ss.parse_result = {"error": str(e)}
        return
    result = validate_parsed(parsed, VALID)
    ss.parse_result = result
    if result["accepted"]:
        ss.countries = result["accepted"]
    if result["sdg"]:
        ss.sdg = result["sdg"]
    if result["years"]:
        lo, hi = result["years"]
        ss.years = (max(1990, min(lo, 2025)), max(1990, min(hi, 2025)))
    apply_conditions()


def on_example():
    pick = ss.get("home_example")
    if not pick:
        return
    countries, sdg = HOME_EXAMPLES[pick]
    ss.query_text, ss.countries, ss.sdg, ss.parse_result = pick, [c for c in countries if c in VALID], sdg, None
    ss.home_example = None
    apply_conditions()


def on_amb_pick(i: int):
    choice = ss.get(f"amb_pick_{i}")
    if choice and choice not in ss.countries:
        ss.countries = ss.countries + [choice]
    ss.parse_result["ambiguous"][i]["resolved"] = True


def save_note(note: notebook.Note):
    ss.notes, added = notebook.add(ss.notes, note)
    st.toast("已收進筆記 📌" if added else "這則已經收藏過了")


def note_button(note: notebook.Note, key: str):
    saved = notebook.has(ss.notes, note.id)
    st.button("✓ 已收藏" if saved else "📌 收進筆記", key=key, disabled=saved, on_click=save_note, args=(note,))


def go(page: str, question: str | None = None):
    ss.page = page
    if question:
        ss.qa_prefill = question


def on_suggestion(key: str):
    q = ss.get(key)
    if q:
        ss.qa_pending = q
        ss[key] = None


# ---------------------------------------------------------------- 頂部導覽列＋跑馬燈

# 按鈕文字：*斜體* 的部分在手機寬度隱藏（只留 emoji＋短名稱：數據／問答／筆記），桌機版用 CSS 改回正體
NAV_LABELS = {"data": "📊 數據*透鏡*", "qa": "💬 *永續*問答*室*", "notes": "🗂️ *我的永續*筆記"}


def nav_label(p: str) -> str:
    n = len(ss.notes) if p == "notes" else 0
    return NAV_LABELS[p] + (f" {ui.count_badge(n)}" if n else "")   # 沒有筆記就不顯示數量


with st.container(key="topnav"):
    st.markdown(ui.logo_html(), unsafe_allow_html=True)              # Logo 獨立一行
    st.segmented_control("頁面", list(PAGES), key="page", format_func=nav_label, label_visibility="collapsed",
                         width="stretch")                              # 導覽列撐滿整個寬度
page = ss.page or ss.last_page          # 再點一次已選的分頁會取消選取，維持在原頁
ss.last_page = page
st.markdown(ui.marquee_html(), unsafe_allow_html=True)
if not llm_ok:
    st.caption("ℹ️ AI 功能沒有開啟（缺少金鑰），還是可以用選單看數據。")


# ---------------------------------------------------------------- 圖表（沿用配色規則）

def country_chart(df: pd.DataFrame, order: list[str], sdg: int, unit: str, indicator: str, height: int = 340):
    """折線圖：第 1 個國家用 SDG 官方色；超過調色盤的國家用灰色（不循環配色）。≤4 國時在線尾標國名。"""
    pal = PALETTES[str(sdg)]
    colors = pal[:len(order)] + [OTHER_GRAY] * max(0, len(order) - len(pal))
    valid = df.dropna(subset=["value"])
    base = alt.Chart(valid).encode(
        x=alt.X("year:O", title=None, axis=alt.Axis(labelAngle=0, labelOverlap=True, grid=False)),
        y=alt.Y("value:Q", title=unit or None, axis=alt.Axis(gridColor="#ececec")),
        color=alt.Color("country:N", sort=order, scale=alt.Scale(domain=order, range=colors),
                        legend=alt.Legend(orient="bottom", columns=2, title=None)),
    )
    lines = base.mark_line(strokeWidth=2.5, point=alt.OverlayMarkDef(size=64, filled=True)).encode(
        tooltip=[alt.Tooltip("country:N", title="國家"), alt.Tooltip("year:O", title="年份"),
                 alt.Tooltip("value:Q", title=indicator, format=",.2f")])
    chart = lines
    if len(order) <= 4:
        ends = base.transform_joinaggregate(last_year="max(year)", groupby=["country"]).transform_filter(
            "datum.year == datum.last_year").mark_text(align="left", dx=8, fontSize=12).encode(
            text="country:N", color=alt.value(TOKENS["forest_ink"]))
        chart = lines + ends
    st.altair_chart(chart.properties(height=height, padding={"right": 70 if len(order) <= 4 else 10},
                                     background="transparent").configure_view(strokeWidth=0), width="stretch")
    if len(order) > len(pal):
        st.caption(f"國家超過 {len(pal)} 個時，其餘用灰色顯示（滑鼠移到線上可看國名）。")


def band_cells(df: pd.DataFrame, order: list[str]) -> list[dict]:
    cells = []
    for name in order:
        s = df[df["country"] == name]
        valid = s.dropna(subset=["value"]).sort_values("year")
        if valid.empty:
            cells.append({"name": name, "value": None})
            continue
        last = valid.iloc[-1]
        cells.append({"name": name, "year": int(last["year"]), "value": float(last["value"]),
                      "change": kb.five_year_change(s)})
    return cells


# ---------------------------------------------------------------- 頁面一：📊 數據透鏡

def page_data():
    st.markdown(ui.hero_html("用數據", "看見", "永續的真實進度", "一句話說出你想研究的議題，馬上對照各國的 SDG 表現"),
                unsafe_allow_html=True)
    c1, c2 = st.columns([5, 1.4], vertical_alignment="bottom")
    c1.text_input("🔍 你想研究什麼？", key="query_text", placeholder="例如：日本和韓國的再生能源誰進步比較快？")
    c2.button("開始對焦 →", type="primary", on_click=on_parse, disabled=not llm_ok, width="stretch")
    st.pills("試試看：", list(HOME_EXAMPLES), key="home_example", on_change=on_example)

    # 🎯 對焦條件
    with st.container(key="focus_card"):
        st.markdown(ui.section_html("🎯", "對焦條件", "AI 解析的結果會直接填進來，也可以自己選"), unsafe_allow_html=True)
        pr = ss.parse_result
        if pr:
            if "error" in pr:
                st.caption("看不懂這句話，請換個說法，或直接在下面選條件。")
            else:
                for i, amb in enumerate(pr["ambiguous"]):
                    if amb.get("resolved"):
                        continue
                    st.pills(f"「{amb['input']}」可能是哪一個？點一下加入國家：", amb["options"], key=f"amb_pick_{i}",
                             format_func=label, on_change=on_amb_pick, args=(i,))
                missing = [("台灣（世界銀行沒有台灣的資料）" if r["code"] == "TWN" else f"{r['input']}（不在世界銀行國家清單中）")
                           for r in pr["rejected"]]
                if missing:
                    st.caption("找不到：" + "、".join(missing))
        k1, k2, k3 = st.columns([3, 2.2, 2])
        k1.multiselect("國家", options=sorted(VALID, key=lambda c: display_name(c)), key="countries", format_func=label)
        with k2:
            st.selectbox("SDG 目標", options=list(GOAL_MAP), key="sdg", format_func=goal_label)
            st.markdown(f"{ui.sdg_dot(ss.sdg)} <span class='sd-muted'>{SDG_SHORT[ss.sdg]}</span>", unsafe_allow_html=True)
        k3.slider("年份", 1990, 2025, key="years")
        b1, b2 = st.columns([1, 3], vertical_alignment="center")
        b1.button("看結果 →", type="primary", on_click=apply_conditions, disabled=not ss.countries, width="stretch")
        if current_conditions() != {**ss.applied, "years": tuple(ss.applied["years"])}:
            b2.caption("條件改了，按「看結果」更新下方內容。")

    render_results(ss.applied)


def render_results(applied: dict):
    sdg, iso3s, years = applied["sdg"], applied["countries"], tuple(applied["years"])
    goal, ind = GOAL_MAP[sdg], GOAL_MAP[sdg]["indicator"]
    st.markdown(ui.goal_title_html(sdg, goal["name"], ind["label"], ind["unit"], ind["higher_is_better"]),
                unsafe_allow_html=True)
    if not iso3s:
        st.info("請先選至少一個國家。")
        return
    try:
        df, code, snapshot_date, api_err = load_goal_df(sdg, iso3s, years)
    except Exception as e:  # noqa: BLE001
        st.error("數據載入失敗，請稍後再試。")
        with st.expander("錯誤細節"):
            st.code(str(e))
        return
    if api_err and code is None:
        st.error("連不上世界銀行，備份資料裡也沒有這組國家和年份，請稍後再試。")
        return
    if code is None or df.empty:
        st.info("這些國家在這段期間沒有資料，試試放寬年份或換國家。")
        return
    df = df.assign(country=df["iso3"].map(display_name))
    present = set(df["country"])
    order = [display_name(c) for c in iso3s if display_name(c) in present]
    cells = band_cells(df, order)

    # ② 深綠數據色帶
    st.markdown(ui.data_band_html(cells, ind["unit"], ind["higher_is_better"]), unsafe_allow_html=True)

    records = [{"country": r.country, "year": int(r.year), "value": None if pd.isna(r.value) else float(r.value)}
               for r in df[["country", "year", "value"]].itertuples()]
    latest = "、".join(f"{c['name']} {ui.fmt_num(c['value'])}{ind['unit']}（{c['year']}）" for c in cells if c.get("value") is not None)
    places = "、".join(order)

    # ③ 圖表卡
    with st.container(key="chart_card"):
        h1, h2 = st.columns([4, 1.3], vertical_alignment="center")
        h1.markdown(ui.section_html("📈", "歷年變化", f"{years[0]}–{years[1]}｜缺值留空、不補值"), unsafe_allow_html=True)
        with h2:
            note_button(notebook.make_note(
                "data", sdg, f"{places}｜{ind['label']} {years[0]}–{years[1]}", latest,
                data={"indicator": ind["label"], "unit": ind["unit"], "code": code, "years": list(years),
                      "higher_is_better": ind["higher_is_better"], "records": records},
                checked="數字來自世界銀行" + (f"（{snapshot_date} 備份資料）" if snapshot_date else "")), key="note_data")
        country_chart(df, order, sdg, ind["unit"], ind["label"])
        snap = f"｜{snapshot_date} 備份資料（連不上世界銀行）" if snapshot_date else ""
        st.caption(f"來源：世界銀行（指標 {code}）{snap}")

    # ④ AI 白話解讀卡
    with st.container(key="ai_card"):
        st.markdown(ui.section_html("🤖", "AI 白話解讀"), unsafe_allow_html=True)
        view = st.segmented_control("解讀", ["重點摘要", "可能原因"], key="ai_view", label_visibility="collapsed") or "重點摘要"
        if not llm_ok:
            st.caption("設定 AI 金鑰後才會產生。")
        elif view == "重點摘要":
            facts, allowed = summary_facts(df, ind["label"], ind["unit"])
            if not ss.summary_on:
                st.button("✨ 產生 AI 重點", on_click=lambda: ss.update(summary_on=True))
            else:
                try:
                    t0 = time.time()
                    text, bad, tries = cached_summary(facts, goal["name"], tuple(allowed))
                    st.write(text)
                    if bad:
                        st.warning(f"⚠️ 摘要裡有資料中沒有的數字（{bad}），請以圖表為準。")
                    a1, a2 = st.columns([1.3, 4], vertical_alignment="center")
                    with a1:
                        note_button(notebook.make_note(
                            "summary", sdg, f"{goal['name']}｜AI 重點（{places}）", text,
                            checked="數字檢查通過" if not bad else "數字檢查未通過，請以資料為準"), key="note_summary")
                    a2.markdown(f"<span class='sd-status'>{'✅ 數字都來自上方資料' if not bad else '⚠️ 數字檢查未通過'}"
                                f" · {time.time() - t0:.1f} 秒</span>", unsafe_allow_html=True)
                    with st.expander("AI 拿到的事實清單（它只能用這些數字）"):
                        st.text(facts)
                except Exception as e:  # noqa: BLE001
                    st.error("AI 摘要暫時無法產生，請稍後再試。")
                    with st.expander("錯誤細節"):
                        st.code(str(e))
        else:
            st.markdown(ui.tip_html("💡 以下是 <b>AI 根據一般知識的推論，未經資料查證</b>，不含任何數字。"
                                    "引用前請用查證關鍵字找可靠來源。"), unsafe_allow_html=True)
            rows = data.first_last(df)
            directions = tuple(sorted((r["country"], data.trend_direction(r)) for r in rows))
            question = f"為什麼{places}的{ind['label']}會有這樣的變化？"
            try:
                r = cached_reasons(question, tuple(order), ind["label"], directions)
                if not r["relevant"] or not r["reasons"]:
                    st.caption("這次沒有產生通過檢查的推論，請稍後再試。")
                else:
                    st.markdown("\n".join(f"- {html.escape(x)}" for x in r["reasons"]))
                    if r["keywords"]:
                        st.markdown("🔎 查證關鍵字：" + "、".join(f"`{k}`" for k in r["keywords"]))
                    text = "\n".join(f"- {x}" for x in r["reasons"]) + (
                        "\n\n查證關鍵字：" + "、".join(r["keywords"]) if r["keywords"] else "")
                    note_button(notebook.make_note("reasons", sdg, f"{goal['name']}｜可能原因（{places}）", text,
                                                   checked="AI 推論，未經查證"), key="note_reasons")
            except Exception as e:  # noqa: BLE001
                st.error("AI 推論暫時無法產生，請稍後再試。")
                with st.expander("錯誤細節"):
                    st.code(str(e))

    # ⑤ 資料表
    with st.expander("查看完整資料表"):
        wide = df.pivot_table(index="year", columns="country", values="value")
        st.dataframe(wide, width="stretch")
        st.download_button("⬇️ 下載 CSV", df.assign(sdg=sdg, indicator_label=ind["label"]).to_csv(index=False).encode("utf-8-sig"),
                           file_name=f"SDG{sdg}_{code}.csv", mime="text/csv")

    # ⑥ 延伸到問答室
    st.button("💬 想知道全球的狀況？到永續問答室問問 →", on_click=go,
              args=("qa", f"全球在 SDG {sdg}「{goal['name']}」的進展如何？"))


# ---------------------------------------------------------------- 頁面二：💬 永續問答室

def check_issues(res: dict) -> list[str]:
    cite, nums = res["check"]["citation"], res["check"]["numbers"]
    issues = []
    if cite["unknown"]:
        issues.append(f"引用了沒取回的文件 {cite['unknown']}")
    if cite["uncited"]:
        issues.append(f"{len(cite['uncited'])} 句沒有標出處")
    if nums:
        issues.append("數字和文件對不上：" + "；".join(nums))
    return issues


def qa_note(item: dict) -> notebook.Note:
    res = item["result"]
    docs_by_id = {h["doc"]["doc_id"]: h["doc"] for h in res["hits"]}
    _, cited = ui.answer_with_pills(res["answer"].answer, docs_by_id)
    sources = [{"title": d["metadata"]["title"], "kind": "國家篇" if d["metadata"]["type"] == "國家概況" else "全球篇",
                "page": "、".join(map(str, d["metadata"]["page"])) if isinstance(d["metadata"].get("page"), list) else "",
                "url": d["metadata"]["source_url"]} for d in cited]
    sdg = notebook.qa_sdg(res["mentions"]["goals"], [h["doc"]["metadata"]["goal"] for h in res["hits"]])
    return notebook.make_note("qa", sdg, item["question"], ui.plain_answer_text(res["answer"].answer, docs_by_id),
                              sources=sources, checked="引用檢查通過" if not check_issues(res) else "部分內容未通過檢查")


def render_qa_item(i: int, item: dict):
    with st.chat_message("user"):
        st.markdown(html.escape(item["question"]))
    with st.chat_message("assistant"):
        if "error" in item:
            st.error("這題暫時無法回答，請稍後再試。")
            with st.expander("錯誤細節"):
                st.code(item["error"])
            return
        res = item["result"]
        ans = res["answer"]
        docs_by_id = {h["doc"]["doc_id"]: h["doc"] for h in res["hits"]}
        body, cited = ui.answer_with_pills(ans.answer, docs_by_id)
        if not ans.sufficient and not cited:
            st.markdown(ui.tip_html(
                "📭 <b>報告裡沒有這題的資料</b>"
                + (f"<br><span class='sd-muted'>{html.escape(ans.missing)}</span>" if ans.missing else "")
                + "<br>可以試試：<br>・改問全球趨勢，例如「全球用電普及的進度如何？」"
                  "<br>・國家資料目前只有美、日、韓、德、法、英、中、印、瑞典、澳洲"), unsafe_allow_html=True)
        else:
            st.markdown(body, unsafe_allow_html=True)
            if not ans.sufficient and ans.missing:
                st.caption(f"📭 資料不足的部分：{ans.missing}")
        issues = check_issues(res)
        if issues:
            st.warning("⚠️ 部分內容沒通過自動檢查，請對照下方參考來源。")
        shown = cited or [h["doc"] for h in res["hits"]]
        with st.expander(f"📚 參考來源（{len(shown)}）"):
            for j, d in enumerate(shown):
                m = d["metadata"]
                kind = "國家篇（世界銀行資料）" if m["type"] == "國家概況" else "全球篇（聯合國報告）"
                page_ = f"｜p.{'、'.join(map(str, m['page']))}" if isinstance(m.get("page"), list) else ""
                st.markdown(f"{ui.CIRCLED[j] if cited else '・'} **{html.escape(m['title'])}**｜{kind}{page_}｜[原文連結]({m['source_url']})")
                st.caption(d["text"])
            if not cited:
                st.caption("這些是取回的文件，但回答沒有引用。")
        c1, c2 = st.columns([1.2, 4], vertical_alignment="center")
        with c1:
            if cited:
                note_button(qa_note(item), key=f"note_qa_{i}")
        model = (res.get("model") or "").replace("openai/", "")
        c2.markdown(f"<span class='sd-status'>{html.escape(model)} · {item.get('elapsed', 0):.1f} 秒 · "
                    f"引用檢查{'通過' if not issues else '未通過'}</span>", unsafe_allow_html=True)
        with st.expander("檢查細節"):
            cite = res["check"]["citation"]
            lines = [f"- 回答模型：{res.get('model')}" + (f"（已跳過：{res['model_note']}）" if res.get("model_note") else ""),
                     f"- 生成 {res['tries']} 次，耗時 {item.get('elapsed', 0):.1f} 秒",
                     f"- 引用文件：{'、'.join(cite['cited']) or '無'}（只能引用這次取回的 {len(res['hits'])} 篇）",
                     "- ✅ 引用與數字檢查通過" if not issues else "- ⚠️ " + "；".join(issues)]
            st.markdown("\n".join(lines))
            st.caption("取回文件的相似度：" + "、".join(f"{h['doc']['doc_id']} {h['score']:.2f}" for h in res["hits"])
                       + "（相似度是相近程度，不是正確率）")


def page_qa():
    with st.container(key="qa_head"):
        st.markdown(ui.section_html("💬", "永續問答室",
                                    "問問聯合國《SDG 年度報告》怎麼說。每個回答都附上出處，找不到就會直接說找不到。"),
                    unsafe_allow_html=True)
        kb_index = get_kb(kb.file_sha256(config.KB_DOCS_FILE) if config.KB_DOCS_FILE.exists() else "")
        if isinstance(kb_index, str):
            st.error("知識庫暫時無法使用。")
            with st.expander("錯誤細節"):
                st.code(kb_index)
            return
        n_global = sum(d["metadata"]["document_type"] == kb.GLOBAL_DOC_TYPE for d in kb_index["docs"])
        st.caption(f"知識庫：全球篇 {n_global} 篇（整理自聯合國報告）＋國家篇 {len(kb_index['docs']) - n_global} 篇（世界銀行資料）")

    if ss.qa_prefill:
        q = ss.qa_prefill
        st.markdown(ui.tip_html(f"👉 從數據透鏡帶來的問題：<b>{html.escape(q)}</b>"), unsafe_allow_html=True)
        b1, b2, _ = st.columns([1, 1, 3])
        if b1.button("送出這題", type="primary", key="send_prefill", disabled=not llm_ok):
            ss.qa_pending, ss.qa_prefill = q, None
            st.rerun()
        if b2.button("不用了", key="drop_prefill"):
            ss.qa_prefill = None
            st.rerun()

    def suggestions():
        for cat, qs in QA_SUGGESTIONS.items():
            st.pills(cat, qs, key=f"sugg_{cat}", on_change=on_suggestion, args=(f"sugg_{cat}",), disabled=not llm_ok)

    if ss.kb_chat:
        with st.expander("💡 推薦問題"):
            suggestions()
    else:
        st.markdown("**推薦問題**（點一下直接送出）")
        suggestions()

    for i, item in enumerate(ss.kb_chat):
        render_qa_item(i, item)

    q = st.chat_input("問問聯合國報告，例如：全球用電普及的進度如何？", disabled=not llm_ok)
    question = ss.pop("qa_pending", None) or q
    if question:
        item = {"question": question}
        try:
            with st.spinner("找資料、寫答案、檢查出處…"):
                t0 = time.time()
                item["result"] = kb.ask(llm, kb_index, question, config.KB_TOP_K, GOALS, get_kb_countries(),
                                        mode=config.KB_QUERY_MODE)
                item["elapsed"] = time.time() - t0
        except Exception as e:  # noqa: BLE001
            item["error"] = str(e)
        ss.kb_chat.append(item)
        st.rerun()
    if ss.kb_chat:
        st.button("清除對話", key="clear_chat", on_click=lambda: ss.update(kb_chat=[]))


# ---------------------------------------------------------------- 頁面三：🗂️ 我的永續筆記

def toggle_sdg_filter(n: int):
    ss.note_sdg = None if ss.note_sdg == n else n


def toggle_open(nid: str):
    ss.open_notes = [x for x in ss.open_notes if x != nid] if nid in ss.open_notes else ss.open_notes + [nid]


def delete_note(nid: str):
    ss.notes = notebook.remove(ss.notes, nid)
    st.toast("已刪除")


def page_notes():
    notes: list[notebook.Note] = ss.notes
    h1, h2 = st.columns([3, 2], vertical_alignment="bottom")
    h1.markdown(ui.section_html("🗂️", "我的永續筆記", "筆記只保存在這次瀏覽，離開前記得下載"), unsafe_allow_html=True)
    with h2:
        d1, d2, d3 = st.columns(3)
        d1.download_button("⬇ Markdown", notebook.to_markdown(notes, GOAL_NAMES), file_name="SeeDGs_永續筆記.md",
                           mime="text/markdown", disabled=not notes, width="stretch")
        d2.download_button("⬇ JSON", notebook.to_json(notes), file_name="SeeDGs_永續筆記.json",
                           mime="application/json", disabled=not notes, width="stretch", help="可以之後再匯入")
        with d3.popover("⬆ 匯入", width="stretch"):
            up = st.file_uploader("上傳之前下載的 JSON", type=["json"], key="notes_upload")
            if up is not None and ss.last_import != (up.name, up.size):
                ss.last_import = (up.name, up.size)
                try:
                    ss.notes, added = notebook.merge(ss.notes, notebook.from_json(up.getvalue()))
                    st.success(f"已匯入 {added} 則（重複的略過）")
                    notes = ss.notes
                except ValueError as e:
                    st.error(str(e))

    if not notes:
        st.markdown(ui.tip_html("還沒有筆記。到 <b>📊 數據透鏡</b> 或 <b>💬 永續問答室</b>，看到有用的內容就按 <b>📌 收進筆記</b>。"),
                    unsafe_allow_html=True)
        e1, e2, _ = st.columns([1, 1, 2])
        e1.button("前往 📊 數據透鏡", on_click=go, args=("data",), width="stretch")
        e2.button("前往 💬 永續問答室", on_click=go, args=("qa",), width="stretch")
        return

    counts = notebook.counts_by_sdg(notes)
    st.caption(f"已收藏 {len(notes)} 則 · 涵蓋 {sum(1 for g, c in counts.items() if c and g)} 個 SDG")

    # 17 格 SDG 色塊（＋綜合）：0 則的格子變淡；點擊篩選，再點一次取消
    dyn = [f".st-key-sdg_tile_{g} {{opacity:.35}}" for g, c in counts.items() if not c]
    if ss.note_sdg is not None:
        dyn.append(f".st-key-sdg_tile_{ss.note_sdg} button {{outline:3px solid {TOKENS['forest_ink']};outline-offset:2px}}")
    st.markdown(f"<style>{''.join(dyn)}</style>", unsafe_allow_html=True)
    tiles = list(range(1, 18)) + [notebook.GENERAL]
    with st.container(key="sdg_tiles"):
        for row in range(0, len(tiles), 6):
            for col, g in zip(st.columns(6), tiles[row:row + 6]):
                with col, st.container(key=f"sdg_tile_{g}"):
                    name = "綜合" if g == notebook.GENERAL else f"{g} {SDG_SHORT[g]}"
                    st.button(f"{name} · {counts[g]}", key=f"tile_btn_{g}", on_click=toggle_sdg_filter, args=(g,),
                              width="stretch")

    types = {"全部": None, **{v: k for k, v in notebook.NOTE_TYPES.items()}}
    pick = st.pills("類型", list(types), key="note_type", label_visibility="collapsed") or "全部"
    shown = notebook.filter_notes(notes, ss.note_sdg, types[pick])
    if ss.note_sdg is not None:
        st.caption(f"只顯示：{'綜合' if ss.note_sdg == 0 else goal_label(ss.note_sdg)}（再點一次色塊取消）")
    if not shown:
        st.caption("這個分類還沒有筆記。")
        return

    st.markdown("<style>" + "".join(
        f".st-key-note_{n.id}{{border-left:6px solid {SDG_COLORS.get(n.sdg, TOKENS['forest'])} !important}}" for n in shown)
        + f"[class*='st-key-note_']{{background:{TOKENS['card']};border:1px solid {TOKENS['line']};border-radius:20px;"
          "padding:16px 18px;box-shadow:0 2px 12px rgba(20,48,29,.05)}</style>", unsafe_allow_html=True)
    cols = st.columns(2)
    for i, n in enumerate(reversed(shown)):
        with cols[i % 2], st.container(key=f"note_{n.id}"):
            head = "綜合" if n.sdg == 0 else f"SDG {n.sdg} {GOAL_NAMES[n.sdg]}"
            color = TOKENS["forest"] if n.sdg == 0 else sdg_text_color(n.sdg)
            st.markdown(f"<div style='display:flex;justify-content:space-between;gap:8px'>"
                        f"<b style='color:{color}'>{html.escape(head)}</b><span>{notebook.NOTE_TYPES[n.type].split()[0]}</span></div>"
                        f"<div style='font-weight:600;margin:4px 0'>{html.escape(n.title)}</div>", unsafe_allow_html=True)
            is_open = n.id in ss.open_notes
            if is_open:
                if n.type == "data" and n.data.get("records"):
                    ddf = pd.DataFrame(n.data["records"])
                    order = list(dict.fromkeys(ddf["country"]))
                    country_chart(ddf, order, n.sdg, n.data.get("unit", ""), n.data.get("indicator", ""), height=260)
                st.markdown(html.escape(n.text).replace("\n", "<br>"), unsafe_allow_html=True)
                for j, s in enumerate(n.sources, 1):
                    st.caption(f"{j}. {s.title}" + (f"｜{s.kind}" if s.kind else "") + (f"｜p.{s.page}" if s.page else "")
                               + (f"｜{s.url}" if s.url else ""))
            else:
                preview = n.text if len(n.text) <= 90 else n.text[:90] + "…"
                st.markdown(f"<div class='sd-muted'>{html.escape(preview)}</div>", unsafe_allow_html=True)
            f1, f2, f3 = st.columns([2, 1, 1], vertical_alignment="center")
            f1.markdown(f"<span class='sd-note-meta'>{n.created}" + (f" · {html.escape(n.checked)}" if n.checked else "")
                        + "</span>", unsafe_allow_html=True)
            f2.button("收合" if is_open else "展開", key=f"open_{n.id}", on_click=toggle_open, args=(n.id,), width="stretch")
            f3.button("刪除", key=f"del_{n.id}", on_click=delete_note, args=(n.id,), width="stretch")


# ---------------------------------------------------------------- 路由

if page == "qa":
    page_qa()
elif page == "notes":
    page_notes()
else:
    page_data()
