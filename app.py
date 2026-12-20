"""SeeDGs 永續透鏡 — 一句話看懂各國 SDGs 表現。

執行：streamlit run app.py
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from sdg import config, data, kb
from sdg import llm as sdg_llm
from sdg.llm import LLM, check_numbers, summary_facts, validate_parsed

st.set_page_config(page_title="SeeDGs 永續透鏡", page_icon="🔍", layout="wide")

GOALS = config.load_goals()
GOAL_MAP = {g["sdg"]: g for g in GOALS}
# 數據圖配色：第 1 色是 SDG 官方色，其餘是驗證過色盲可分辨的顏色（data/chart_palettes.json）
PALETTES = json.loads((config.DATA_DIR / "chart_palettes.json").read_text(encoding="utf-8"))["palettes"]
OTHER_GRAY = "#9aa0a6"
HOME_EXAMPLES = ["美日德韓的再生能源比較", "日本和南韓的失業率", "印度和中國的極端貧窮人口比例"]
PRESET = ["TWN", "USA", "DEU", "JPN", "KOR"]


# ---------------------------------------------------------------- 快取資源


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
    # 用 sdg/llm.py 的修改時間當快取 key，避免 cache_resource 留著改程式前建立的舊 LLM 物件
    #（例如出現「'LLM' object has no attribute 'checked_answer'」）
    return _make_llm(Path(sdg_llm.__file__).stat().st_mtime)


@st.cache_data(ttl=86400, show_spinner="向世界銀行抓取數據…")
def get_goal_data(sdg: int, iso3: tuple[str, ...], start: int, end: int):
    return data.fetch_goal_data(GOAL_MAP[sdg], list(iso3), start, end)


@st.cache_data(ttl=600, show_spinner="世界銀行 API 無法連線，改讀本機快照…")
def get_goal_snapshot(sdg: int, iso3: tuple[str, ...], start: int, end: int):
    return data.load_snapshot_goal(GOAL_MAP[sdg], list(iso3), start, end, config.SNAPSHOT_DIR)


@st.cache_data(ttl=86400, show_spinner="AI 正在寫重點並檢查數字…")
def cached_summary(facts: str, goal_name: str, allowed: tuple[float, ...]) -> tuple[str, list[float], int]:
    """產生白話重點並檢查數字；發現來源以外的數字就重新生成一次。回傳（文字、可疑數字、生成次數）。"""
    llm = get_llm()
    text = llm.summarize(facts, goal_name)
    bad = check_numbers(text, list(allowed))
    tries = 1
    if bad:
        text = llm.summarize(facts + "\n\n【提醒】上一版出現了資料以外的數字，請只照抄上面列出的數字。", goal_name)
        bad = check_numbers(text, list(allowed))
        tries = 2
    return text, bad, tries


@st.cache_resource(show_spinner=False)
def get_kb(docs_sha: str):
    """知識庫索引（docs_sha 是快取 key：documents.json 一改就重新載入並重新檢查）。不一致時回傳錯誤訊息字串。"""
    try:
        return kb.load_kb_index()
    except kb.KBIndexMismatch as e:
        return str(e)


@st.cache_data(show_spinner=False)
def get_kb_countries():
    return kb.load_countries()


def load_goal_df(sdg: int, iso3s, years):
    """數據頁與「報告怎麼說」頁用同一套資料：先抓世界銀行 API（快取 1 天），連不上改用本機快照。
    回傳 (df, 指標代碼或 None, 快照日期或 None, API 錯誤訊息或 None)。"""
    return data.load_goal_data(
        GOAL_MAP[sdg], list(iso3s), *years, config.SNAPSHOT_DIR,
        fetch=lambda g, i, s, e: get_goal_data(g["sdg"], tuple(i), s, e),
        snapshot=lambda g, i, s, e: get_goal_snapshot(g["sdg"], tuple(i), s, e))


# ---------------------------------------------------------------- 狀態初始化

ss = st.session_state
ss.setdefault("countries", [c for c in PRESET if c != "TWN"])
ss.setdefault("sdg", 7)
ss.setdefault("years", config.DEFAULT_YEARS)
ss.setdefault("parse_result", None)
ss.setdefault("chat", [])
ss.setdefault("kb_chat", [])

llm = get_llm()
llm_ok = not isinstance(llm, str)

try:
    countries_df = get_countries()
except Exception as e:  # noqa: BLE001
    countries_df = data.load_snapshot_countries(config.SNAPSHOT_DIR)
    if countries_df is None:
        st.error("連不上世界銀行，也沒有備份資料，請稍後再試。")
        st.stop()
    _meta = data.snapshot_meta(config.SNAPSHOT_DIR) or {}
    st.caption(f"ℹ️ 連不上世界銀行，國家清單先用 {_meta.get('date', '')} 的備份資料。")
VALID = set(countries_df["iso3"])
NAME = dict(zip(countries_df["iso3"], countries_df["name"]))


def label(code: str) -> str:
    return f"{NAME.get(code, code)}（{code}）"


def goal_label(n: int) -> str:
    return f"SDG {n}｜{GOAL_MAP[n]['name']}"


# ---------------------------------------------------------------- 一句話解析（callback）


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
    result["raw"] = parsed.model_dump()
    ss.parse_result = result
    if result["accepted"]:
        ss.countries = result["accepted"]
    if result["sdg"]:
        ss.sdg = result["sdg"]
    if result["years"]:
        lo, hi = result["years"]
        ss.years = (max(1990, min(lo, 2025)), max(1990, min(hi, 2025)))


def on_resolve(idx: int):
    choice = ss.get(f"amb_{idx}")
    if choice and choice != "都不要" and choice not in ss.countries:
        ss.countries = ss.countries + [choice]
    ss.parse_result["ambiguous"][idx]["resolved"] = True


def on_preset():
    ss.countries = [c for c in PRESET if c in VALID]


def on_example(text: str):
    ss.query_text = text
    on_parse()


def fmt_num(v: float) -> str:
    return f"{v:,.2f}".rstrip("0").rstrip(".")


# ---------------------------------------------------------------- 版面

# 手機版：標題縮小不換行斷字；三步驟改成會自動換行的小卡，窄螢幕隱藏說明文字
st.markdown("""<style>
.steps{display:flex;flex-wrap:wrap;gap:8px;margin:4px 0 12px}
.step{flex:1 1 180px;border:1px solid #e3e6ea;border-radius:8px;padding:8px 12px;background:#f8f9fb}
.step b{color:#1b2733}.step span{display:block;color:#5f6368;font-size:0.88em;margin-top:2px}
@media (max-width:640px){
  h1{font-size:1.9rem !important}
  .step{flex:1 1 100%;padding:6px 10px}.step span{display:none}
  div[data-testid="stHorizontalBlock"]:has(div[data-testid="stMetric"]){flex-wrap:wrap !important;gap:0.5rem 0.75rem}
  div[data-testid="stHorizontalBlock"]:has(div[data-testid="stMetric"]) > div[data-testid="stColumn"]{
    min-width:calc(50% - 0.75rem) !important;flex:1 1 calc(50% - 0.75rem) !important;width:auto !important}
  div[data-testid="stMetricValue"]{font-size:1.6rem !important}
}
</style>""", unsafe_allow_html=True)
st.title("🔍 SeeDGs 永續透鏡")
st.markdown("**一句話選好國家和永續目標，馬上看各國數據對照，再看聯合國報告怎麼說。**")
st.markdown("<div class='steps'>" + "".join(
    f"<div class='step'><b>{n}. {t}</b><span>{d}</span></div>" for n, t, d in [
        ("1", "輸入一句話", "例如「美日德韓的再生能源比較」"),
        ("2", "看數據對照", "圖表、重點數字、AI 白話摘要"),
        ("3", "問報告怎麼說", "聯合國報告的全球現況，附出處")]) + "</div>", unsafe_allow_html=True)

if not llm_ok:
    st.warning("AI 功能沒有開啟（缺少金鑰）。還是可以用下方選單看數據。")

with st.container(border=True):
    st.markdown("**① 輸入一句話**")
    c1, c2 = st.columns([5, 1])
    c1.text_input("想比較哪些國家的什麼？", key="query_text", label_visibility="collapsed",
                  placeholder="例：日本和南韓的失業率")
    c2.button("開始分析", on_click=on_parse, disabled=not llm_ok, width="stretch", type="primary")
    st.caption("或試試看：")
    for col, ex in zip(st.columns(len(HOME_EXAMPLES)), HOME_EXAMPLES):
        col.button(ex, key=f"home_ex_{ex}", on_click=on_example, args=(ex,), disabled=not llm_ok, width="stretch")

    pr = ss.parse_result
    if pr:
        if "error" in pr:
            st.error("看不懂這句話，請換個說法，或直接用下方選單。")
            with st.expander("錯誤細節"):
                st.code(pr["error"])
        else:
            if pr["accepted"]:
                st.success("找到的國家：" + "、".join(label(c) for c in pr["accepted"]))
            for r in pr["rejected"]:
                if r["code"] == "TWN":
                    st.info("世界銀行沒有台灣的資料，暫時無法顯示台灣。")
                else:
                    st.warning(f"「{r['input']}」不在世界銀行的國家清單裡，已略過。")
            for i, amb in enumerate(pr["ambiguous"]):
                if amb.get("resolved"):
                    continue
                st.warning(f"「{amb['input']}」可能指不只一個國家，請選一個：")
                a1, a2 = st.columns([4, 1])
                a1.radio("選擇", amb["options"] + ["都不要"], key=f"amb_{i}", horizontal=True,
                         format_func=lambda c: c if c == "都不要" else label(c), label_visibility="collapsed")
                a2.button("加入", key=f"amb_btn_{i}", on_click=on_resolve, args=(i,))
            if pr["sdg"]:
                st.caption(f"判斷的目標：{goal_label(pr['sdg'])}")

    st.markdown("**② 確認條件**（可以直接改）")
    k1, k2, k3 = st.columns([3, 2, 2])
    k1.multiselect("國家", options=sorted(VALID, key=lambda c: NAME[c]), key="countries", format_func=label)
    k2.selectbox("永續目標（SDG）", options=list(GOAL_MAP), key="sdg", format_func=goal_label)
    k3.slider("年份", 1990, 2025, key="years")
    st.button("預設：美德日韓", on_click=on_preset)

goal = GOAL_MAP[ss.sdg]
ind = goal["indicator"]
tab1, tab2, tab3 = st.tabs(["📈 數據對照", "🌐 報告怎麼說", "ℹ️ 關於與限制"])

# ---------------------------------------------------------------- 分頁一：數據

def goal_header(n: int):
    """SDG 標題：左側色條用官方顏色（文字維持深色，黃色等淺色系也看得清楚）。"""
    g = GOAL_MAP[n]
    st.markdown(
        f"<div style='border-left:8px solid {g['color']};padding:2px 0 2px 12px;margin:6px 0 10px'>"
        f"<div style='font-size:1.4rem;font-weight:700;line-height:1.3'>SDG {n}｜{g['name']}</div>"
        f"<div style='color:#5f6368'>{g['indicator']['label']}</div></div>", unsafe_allow_html=True)


def metric_cards(df: pd.DataFrame, order: list[str]):
    """每個國家最新值＋近 5 年變化（和知識庫國家篇用同一個計算）。越低越好的指標，下降顯示綠色。"""
    unit = ind["unit"]
    better = "↑ 越高越好" if ind["higher_is_better"] else "↓ 越低越好"
    st.markdown(f"**重點數字**　<span style='color:#5f6368;font-size:0.9em'>此指標{better}</span>",
                unsafe_allow_html=True)
    rows = []
    for name in order:
        series = df[df["country"] == name]
        valid = series.dropna(subset=["value"]).sort_values("year")
        if valid.empty:
            rows.append((name, None, None, None))
            continue
        last = valid.iloc[-1]
        rows.append((name, int(last["year"]), float(last["value"]), kb.five_year_change(series)))
    per_row = 4
    for i in range(0, len(rows), per_row):
        cols = st.columns(per_row)
        for col, (name, year, value, ch) in zip(cols, rows[i:i + per_row]):
            if year is None:
                col.metric(name, "沒有資料")
                continue
            delta, help_text = None, f"最新資料：{year} 年"
            if ch:
                diff_unit = " 百分點" if unit == "%" else (f" {unit}" if unit else "")
                delta = f"{'+' if ch['diff'] >= 0 else '-'}{fmt_num(abs(ch['diff']))}{diff_unit}"  # 短一點，手機才不會被截斷
                help_text += f"；和 {ch['base_year']} 年（{fmt_num(ch['base_value'])}{unit}）比較"
            else:
                help_text += "；前 5 年內沒有其他資料可比較"
            col.metric(f"{name}・{year}", f"{fmt_num(value)}{unit}", delta,
                       delta_color="normal" if ind["higher_is_better"] else "inverse", help=help_text)
    spans = {(ch["base_year"], ch["last_year"]) for _, y, _, ch in rows if y is not None and ch}
    if spans:
        st.caption("箭頭是和約 5 年前相比的變化" + (f"（{min(spans)[0]}→{min(spans)[1]} 年）" if len(spans) == 1
                                               else "，各國比較的年份不同，按 ⓘ 查看") + "；綠色＝改善、紅色＝退步。")


def country_chart(df: pd.DataFrame, order: list[str]):
    """折線圖：第 1 個國家用 SDG 官方色；超過調色盤的國家用灰色（不循環配色）。≤4 國時在線尾標國名。"""
    pal = PALETTES[str(ss.sdg)]
    colors = pal[:len(order)] + [OTHER_GRAY] * max(0, len(order) - len(pal))
    valid = df.dropna(subset=["value"])
    y_title = ind["unit"] or None  # 指標名稱已在上方標題；手機上長標題會被切掉
    base = alt.Chart(valid).encode(
        x=alt.X("year:O", title="年份", axis=alt.Axis(labelAngle=0, labelOverlap=True, grid=False)),
        y=alt.Y("value:Q", title=y_title, axis=alt.Axis(gridColor="#ececec")),
        color=alt.Color("country:N", title="國家", sort=order, scale=alt.Scale(domain=order, range=colors),
                        legend=alt.Legend(orient="bottom", columns=2, title=None)),
    )
    lines = base.mark_line(strokeWidth=2.5, point=alt.OverlayMarkDef(size=64, filled=True)).encode(
        tooltip=[alt.Tooltip("country:N", title="國家"), alt.Tooltip("year:O", title="年份"),
                 alt.Tooltip("value:Q", title=ind["label"], format=",.2f")])
    chart = lines
    if len(order) <= 4:
        ends = base.transform_joinaggregate(last_year="max(year)", groupby=["country"]).transform_filter(
            "datum.year == datum.last_year").mark_text(align="left", dx=8, fontSize=12).encode(
            text="country:N", color=alt.value("#3c4043"))  # 文字用中性色，顏色只由線條承擔
        chart = lines + ends
    st.altair_chart(chart.properties(height=360, padding={"right": 70 if len(order) <= 4 else 10}), width="stretch")
    if len(order) > len(pal):
        st.caption(f"國家超過 {len(pal)} 個時，其餘用灰色顯示（滑鼠移到線上可看國名）。")


with tab1:
    goal_header(ss.sdg)
    if not ss.countries:
        st.info("請先選至少一個國家。")
    else:
        fetch_failed = False
        try:
            df, code, snapshot_date, api_err = load_goal_df(ss.sdg, ss.countries, ss.years)
        except Exception as e:  # noqa: BLE001
            df, code, snapshot_date, api_err, fetch_failed = pd.DataFrame(), None, None, None, True
            st.error("數據載入失敗，請稍後再試。")
            with st.expander("錯誤細節"):
                st.code(str(e))
        if api_err:
            if code is not None:
                st.caption(f"ℹ️ 連不上世界銀行，先用 {snapshot_date} 的備份資料。")
            else:
                fetch_failed = True
                st.error("連不上世界銀行，備份資料裡也沒有這組國家和年份，請稍後再試。")
            with st.expander("連線錯誤細節"):
                st.code(api_err)
        if fetch_failed:
            pass
        elif code is None or df.empty:
            st.info("這些國家在這段期間沒有資料，試試放寬年份或換國家。")
        else:
            present = set(df["country"])
            order = [NAME.get(c, c) for c in ss.countries]
            order = [n for n in order if n in present] + sorted(present - set(order))
            metric_cards(df, order)
            country_chart(df, order)
            snap = f"｜{snapshot_date} 備份資料" if snapshot_date else ""
            st.caption(f"來源：世界銀行（指標 {code}）{snap}｜缺值留空、不補值")
            with st.expander("各國有資料的年份"):
                for n in data.coverage_note(df):
                    st.write("- " + n)

            st.markdown("#### 🤖 AI 白話重點")
            facts, allowed = summary_facts(df, ind["label"], ind["unit"])
            if llm_ok:
                try:
                    t0 = time.time()
                    text, bad, tries = cached_summary(facts, goal["name"], tuple(allowed))
                    st.write(text)
                    if bad:
                        st.warning(f"⚠️ 摘要裡有資料中沒有的數字（{bad}），請以圖表為準。")
                    with st.expander("查證細節"):
                        st.caption(("✅ 數字檢查通過：摘要裡的數字都來自上方資料" if not bad else "⚠️ 數字檢查未通過")
                                   + f"（生成 {tries} 次，{time.time() - t0:.1f} 秒）")
                        st.markdown("AI 只拿到下面這份事實清單，只能用這些數字：")
                        st.text(facts)
                except Exception as e:  # noqa: BLE001
                    st.error("AI 摘要暫時無法產生，請稍後再試。")
                    with st.expander("錯誤細節"):
                        st.code(str(e))
            else:
                st.info("設定 AI 金鑰後才會產生白話摘要。")

            with st.expander("資料表與下載"):
                wide = df.pivot_table(index="year", columns="country", values="value")
                st.dataframe(wide, width="stretch")
                csv = df.assign(sdg=ss.sdg, indicator_label=ind["label"]).to_csv(index=False).encode("utf-8-sig")
                st.download_button("⬇️ 下載 CSV", csv, file_name=f"SDG{ss.sdg}_{code}.csv", mime="text/csv")

# ---------------------------------------------------------------- 分頁二：報告怎麼說（知識庫 RAG）

EXAMPLES = [("🗾 國家現況", "日本失業率現況", "日本的失業率現況如何？"),
            ("⚖️ 國家比較", "日韓再生能源比較", "日本和南韓的再生能源比例誰比較高？"),
            ("🌍 全球展望", "極端貧窮離 2030 還差多少", "全球離 2030 年消除極端貧窮的目標還差多少？")]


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


def render_details(res: dict, elapsed: float | None):
    """查證細節：模型、耗時、引用檢查、取回文件、送給 AI 的完整內容（收在一個 expander）。"""
    ans, cite = res["answer"], res["check"]["citation"]
    with st.expander("查證細節（模型・耗時・引用檢查・取回文件）"):
        t1, t2, t3 = st.tabs(["檢查結果", f"取回文件（{len(res['hits'])} 篇）", "送給 AI 的內容"])
        with t1:
            lines = []
            if res.get("model"):
                lines.append(f"- 🧠 回答模型：{res['model']}" + (f"（已跳過：{res['model_note']}）" if res.get("model_note") else ""))
            if elapsed is not None:
                lines.append(f"- ⏱️ 耗時：{elapsed:.1f} 秒（生成 {res['tries']} 次）")
            issues = check_issues(res)
            if cite["cited"]:
                lines.append(f"- 🔗 引用：{'、'.join(cite['cited'])}，都在這次取回的文件中" if not cite["unknown"] else
                             f"- 🔗 引用：{'、'.join(cite['cited'])}")
            lines.append("- ✅ 引用與數字檢查通過" if not issues else "- ⚠️ " + "；".join(issues))
            if not ans.sufficient and ans.missing:
                lines.append(f"- 📭 缺少的資料：{ans.missing}")
            st.markdown("\n".join(lines))
        with t2:
            rows = [{"排名": h["rank"], "doc_id": h["doc"]["doc_id"], "標題": h["doc"]["metadata"]["title"],
                     "相似度": round(h["score"], 3), "優先": "✓" if h["priority"] else "",
                     "來源": h["doc"]["metadata"]["document_type"]} for h in res["hits"]]
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
            m, names = res["mentions"], get_kb_countries()
            found = ([("國家 " + "、".join(names[c]["zh"] for c in m["countries"]))] if m["countries"] else []) + \
                    ([f"SDG {'、'.join(map(str, m['goals']))}"] if m["goals"] else [])
            st.caption("相似度是問題和文件的相近程度，**不是正確率**。"
                       + (f"問題提到{'、'.join(found)}，先取對應的文件（✓）。" if found else ""))
        with t3:
            st.caption("問題直接用中文搜尋" if res["mode"] == "zh" else f"問題翻成英文搜尋：{res['query_text']}")
            st.code(res["prompt"], language=None, wrap_lines=True)


def render_kb_result(res: dict, elapsed: float | None = None):
    ans = res["answer"]
    if "plain" in res:
        c1, c2 = st.columns(2)
        with c1:
            st.markdown("**🤖 純 AI（沒給任何文件）**")
            st.markdown(res["plain"])
            st.caption("⚠️ 沒有查證，可能記錯數字或來源。")
        box = c2
    else:
        box = st.container()
    with box:
        if "plain" in res:
            st.markdown("**📚 知識庫回答（只根據取回的文件）**")
        st.markdown(ans.answer)
        cited = {h["doc"]["doc_id"]: h["doc"] for h in res["hits"]}
        legend = [f"[{c}] {cited[c]['metadata']['title']}" for c in res["check"]["citation"]["cited"] if c in cited]
        if legend:
            st.caption("出處：" + "；".join(legend))
        if not ans.sufficient and ans.missing:
            st.caption(f"📭 缺少：{ans.missing}")
    issues = check_issues(res)
    if issues:
        st.warning("⚠️ 部分內容沒通過檢查，請看下方「查證細節」並以文件原文為準。")
    render_details(res, elapsed)


with tab2:
    st.subheader("🌐 報告怎麼說")
    kb_index = get_kb(kb.file_sha256(config.KB_DOCS_FILE) if config.KB_DOCS_FILE.exists() else "")
    if isinstance(kb_index, str):
        st.error("知識庫暫時無法使用。")
        with st.expander("錯誤細節"):
            st.code(kb_index)
    else:
        n_global = sum(d["metadata"]["document_type"] == kb.GLOBAL_DOC_TYPE for d in kb_index["docs"])
        st.caption(f"根據 {len(kb_index['docs'])} 篇短文回答：聯合國 2026 年報告的全球重點 {n_global} 篇，"
                   f"加上 10 個國家的世界銀行數據 {len(kb_index['docs']) - n_global} 篇。每句都標出處；資料不夠時會直接說。")
        o1, o2 = st.columns([1, 2])
        top_k = o1.selectbox("參考幾篇文件（top-k）", [1, 2, 3, 4, 5], index=config.KB_TOP_K - 1)
        compare = o2.toggle("比較：純 AI vs 知識庫", value=False,
                            help="同時讓 AI 在沒有任何文件的情況下回答，看看兩者差在哪（多用一次 AI）")

        st.markdown("**試試這些問題**")
        clicked = None
        for col, (lab, short, q_ex) in zip(st.columns(len(EXAMPLES)), EXAMPLES):
            if col.button(f"{lab.split()[0]} {short}", key=f"ex_{lab}", width="stretch", disabled=not llm_ok, help=q_ex):
                clicked = q_ex

        for item in ss.kb_chat:
            with st.chat_message("user"):
                st.markdown(item["question"] + f"　<span style='color:gray;font-size:0.8em'>top-{item['k']}</span>",
                            unsafe_allow_html=True)
            with st.chat_message("assistant"):
                if "error" in item:
                    st.error("這題暫時無法回答，請稍後再試。")
                    with st.expander("錯誤細節"):
                        st.code(item["error"])
                else:
                    render_kb_result(item["result"], item.get("elapsed"))

        q = st.chat_input("問全球趨勢，或美日韓德法英中印瑞典澳洲的現況", disabled=not llm_ok)
        question = clicked or q
        if question:
            item = {"question": question, "k": top_k}
            try:
                with st.spinner("找資料、寫答案、檢查出處…"):
                    t0 = time.time()
                    item["result"] = kb.ask(llm, kb_index, question, top_k, GOALS, get_kb_countries(),
                                            mode=config.KB_QUERY_MODE, with_plain=compare)
                    item["elapsed"] = time.time() - t0
            except Exception as e:  # noqa: BLE001
                item["error"] = str(e)
            ss.kb_chat.append(item)
            st.rerun()
        if ss.kb_chat and st.button("清除對話"):
            ss.kb_chat = []
            st.rerun()

# ---------------------------------------------------------------- 分頁三：說明

with tab3:
    st.markdown(
        """
### 這個工具在做什麼
寫 SDGs 報告時，數據散在世界銀行、聯合國等不同網站，聯合國報告又是上百頁英文。
SeeDGs 讓你用一句話選好國家與目標，馬上看到各國對照圖、白話重點，再看聯合國報告對這個目標怎麼說（附頁碼）。

### 怎麼避免 AI 亂講
- **國家**：AI 解析後，用世界銀行官方國家清單驗證，清單上沒有的一律剔除；有歧義（如「韓國」）讓你自己選。
- **數字**：圖表與表格的數字全部直接來自世界銀行 API；AI 寫重點時只拿到整理好的事實清單，寫完後程式會自動檢查有沒有出現清單以外的數字，有的話重新生成。
- **知識庫**：一篇一主題的短文。全球篇由 AI 整理聯合國報告，每一句的數字都自動對照報告原文（含億、萬換算與分數），對不上的句子直接刪掉；
  國家篇用世界銀行資料以文字範本產生，完全不經 AI。索引記錄文件的 SHA-256，文件改過卻沒重建索引時會拒絕使用。
- **回答**：文件與問題放在獨立的資料區塊（文件中的指令不會被執行）；每句重點標 [doc_id]，只能引用這次取回的文件；
  程式會檢查引用與數字，有問題就重寫一次，仍有問題就顯示警告。證據不足時回答「目前資料沒有足夠資訊」並說明缺什麼。

### 目前限制
- 台灣不在世界銀行資料庫中，這一版無法顯示台灣數據。
- 每項 SDG 目前只有 1 個代表指標；SDG 12 使用能源使用強度作為代理指標。
- 部分國家、年份沒有資料，圖表會直接留空。
- 知識庫的全球篇只來自一份聯合國年度報告；國家篇目前只有 10 個國家。

### 資料來源
- 世界銀行 World Development Indicators API
- 聯合國《The Sustainable Development Goals Report》
- AI 模型：Google Gemini
"""
    )
