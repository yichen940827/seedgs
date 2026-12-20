"""SeeDGs 永續透鏡 — 一句話看懂各國 SDGs 表現。

執行：streamlit run app.py
"""
from __future__ import annotations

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
        st.error(f"世界銀行 API 暫時無法連線，也沒有本機快照可用：{e}")
        st.stop()
    _meta = data.snapshot_meta(config.SNAPSHOT_DIR) or {}
    st.warning(f"世界銀行 API 暫時無法連線，國家清單使用 {_meta.get('date', '未知日期')} 的快照資料。")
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


# ---------------------------------------------------------------- 版面

st.title("🔍 SeeDGs 永續透鏡")
st.caption("一句話輸入，看懂各國在聯合國 17 項永續發展目標（SDGs）的表現。數字來自世界銀行，解釋來自聯合國報告，AI 只負責白話與檢索。")

if not llm_ok:
    st.warning(f"AI 功能未啟用：{llm}　（仍可用下方選單手動選擇國家與 SDG 查看數據）")

with st.container(border=True):
    st.markdown("**① 一句話輸入**")
    c1, c2 = st.columns([5, 1])
    c1.text_input("例如：台灣跟北歐國家比再生能源、日本和南韓的失業率", key="query_text",
                  label_visibility="collapsed", placeholder="例：台灣跟北歐國家比再生能源")
    c2.button("解析", on_click=on_parse, disabled=not llm_ok, width="stretch", type="primary")

    pr = ss.parse_result
    if pr:
        if "error" in pr:
            st.error(f"解析失敗：{pr['error']}")
        else:
            if pr["accepted"]:
                st.success("已辨識國家：" + "、".join(label(c) for c in pr["accepted"]))
            for r in pr["rejected"]:
                if r["code"] == "TWN":
                    st.info("「台灣」不在世界銀行資料庫中，這一版暫時無法顯示台灣數據（已列入未來改進）。")
                else:
                    st.warning(f"「{r['input']}」對應的代碼 {r['code']} 不在世界銀行官方清單中，已剔除。")
            for i, amb in enumerate(pr["ambiguous"]):
                if amb.get("resolved"):
                    continue
                st.warning(f"「{amb['input']}」有多種可能，請選擇：")
                a1, a2 = st.columns([4, 1])
                a1.radio("選擇", amb["options"] + ["都不要"], key=f"amb_{i}", horizontal=True,
                         format_func=lambda c: c if c == "都不要" else label(c), label_visibility="collapsed")
                a2.button("加入", key=f"amb_btn_{i}", on_click=on_resolve, args=(i,))
            if pr["sdg"]:
                st.caption(f"辨識的目標：{goal_label(pr['sdg'])}")

    st.markdown("**② 確認條件**（可直接修改）")
    k1, k2, k3 = st.columns([3, 2, 2])
    k1.multiselect("國家", options=sorted(VALID, key=lambda c: NAME[c]), key="countries", format_func=label)
    k2.selectbox("SDG 目標", options=list(GOAL_MAP), key="sdg", format_func=goal_label)
    k3.slider("年份", 1990, 2025, key="years")
    st.button("套用預設組合（美、德、日、韓）", on_click=on_preset)

goal = GOAL_MAP[ss.sdg]
ind = goal["indicator"]
tab1, tab2, tab3 = st.tabs(["📈 數據對照", "🌐 報告怎麼說", "ℹ️ 關於與限制"])

# ---------------------------------------------------------------- 分頁一：數據

with tab1:
    st.subheader(f"{goal_label(ss.sdg)}：{ind['label']}")
    if not ss.countries:
        st.info("請先輸入或選擇至少一個國家。")
    else:
        fetch_failed = False
        try:
            df, code, snapshot_date, api_err = load_goal_df(ss.sdg, ss.countries, ss.years)
        except Exception as e:  # noqa: BLE001
            df, code, snapshot_date, api_err, fetch_failed = pd.DataFrame(), None, None, None, True
            st.error(f"抓取數據失敗：{e}")
        if api_err:
            if code is not None:
                st.warning(f"世界銀行 API 暫時無法連線，以下使用 {snapshot_date} 的快照資料。")
            else:
                fetch_failed = True
                if snapshot_date:
                    st.error("世界銀行 API 暫時無法連線，本機快照中也沒有這組國家與年份的數據，請稍後再試。")
                else:
                    st.error("世界銀行 API 暫時無法連線，請稍後再試。")
            with st.expander("API 錯誤細節"):
                st.code(api_err)
        if fetch_failed:
            pass
        elif code is None or df.empty:
            st.info("這組國家與年份沒有可用的數據，試試放寬年份或換其他國家。")
        else:
            chart = (
                alt.Chart(df.dropna(subset=["value"]))
                .mark_line(point=True)
                .encode(
                    x=alt.X("year:O", title="年份"),
                    y=alt.Y("value:Q", title=f"{ind['label']}（{ind['unit']}）" if ind["unit"] else ind["label"]),
                    color=alt.Color("country:N", title="國家"),
                    tooltip=["country", "year", alt.Tooltip("value:Q", format=".2f")],
                )
                .properties(height=380)
            )
            st.altair_chart(chart, width="stretch")
            arrow = "越高越好" if ind["higher_is_better"] else "越低越好"
            snap = f"｜使用 {snapshot_date} 的快照資料" if snapshot_date else ""
            st.caption(f"資料來源：世界銀行 World Development Indicators（指標代碼 {code}）{snap}｜此指標{arrow}｜缺值直接留空，不補值")
            with st.expander("各國資料涵蓋年份"):
                for n in data.coverage_note(df):
                    st.write("- " + n)

            st.markdown("#### 🤖 AI 白話重點")
            facts, allowed = summary_facts(df, ind["label"], ind["unit"])
            if llm_ok:
                try:
                    text, bad, tries = cached_summary(facts, goal["name"], tuple(allowed))
                    st.write(text)
                    if bad:
                        st.warning(f"⚠️ 自動檢查發現資料中沒有的數字：{bad}，請以圖表為準。")
                    else:
                        st.caption(f"✅ 數字檢查通過：重點中的數字都來自上方資料（生成 {tries} 次）")
                except Exception as e:  # noqa: BLE001
                    st.error(f"AI 重點產生失敗：{e}")
                with st.expander("AI 拿到的事實清單（它只能用這些數字）"):
                    st.text(facts)
            else:
                st.info("設定 GEMINI_API_KEY 後即可產生 AI 白話重點。")

            with st.expander("資料表與下載"):
                wide = df.pivot_table(index="year", columns="country", values="value")
                st.dataframe(wide, width="stretch")
                csv = df.assign(sdg=ss.sdg, indicator_label=ind["label"]).to_csv(index=False).encode("utf-8-sig")
                st.download_button("⬇️ 下載 CSV", csv, file_name=f"SDG{ss.sdg}_{code}.csv", mime="text/csv")

# ---------------------------------------------------------------- 分頁二：報告怎麼說（知識庫 RAG）

EXAMPLES = [("🗾 國家現況", "日本的失業率現況如何？"),
            ("⚖️ 國家比較", "日本和南韓的再生能源比例誰比較高？"),
            ("🌍 全球展望", "全球離 2030 年消除極端貧窮的目標還差多少？")]


def render_model(res: dict):
    if res.get("model"):
        st.caption(f"🧠 回答模型：{res['model']}" + (f"｜已跳過：{res['model_note']}" if res.get("model_note") else ""))


def render_status(res: dict):
    """引用檢查狀態列（含這次使用的回答模型）。"""
    ans, chk = res["answer"], res["check"]
    cite = chk["citation"]
    render_model(res)
    if not ans.sufficient and not cite["cited"]:
        st.info(f"📭 資料不足：{ans.missing or '取回的文件無法回答這個問題'}")
        return
    issues = []
    if cite["unknown"]:
        issues.append(f"引用了沒有取回的文件 {cite['unknown']}")
    if cite["uncited"]:
        issues.append(f"{len(cite['uncited'])} 句沒有標註來源")
    if chk["numbers"]:
        issues.append("數字和文件原文對不上：" + "；".join(chk["numbers"]))
    retry = f"（第 {res['tries']} 次生成才通過）" if res["tries"] > 1 else ""
    if issues:
        st.warning("⚠️ 引用檢查未通過：" + "；".join(issues) + "。請以下方文件原文為準。")
    else:
        st.success(f"✅ 引用檢查通過{retry}：引用 {len(cite['cited'])} 篇（{'、'.join(cite['cited'])}），"
                   "都在這次取回的文件中；每句重點都有出處；數字都對得上文件原文。")
    if not ans.sufficient:
        st.info(f"📭 資料不足的部分：{ans.missing}")


def render_hits(res: dict):
    rows = [{"排名": h["rank"], "doc_id": h["doc"]["doc_id"], "標題": h["doc"]["metadata"]["title"],
             "相似度": round(h["score"], 3), "metadata 優先": "✓" if h["priority"] else "",
             "來源": f"{h['doc']['metadata']['document_type']}｜{h['doc']['metadata']['source']}"} for h in res["hits"]]
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    m = res["mentions"]
    names = get_kb_countries()
    found = []
    if m["countries"]:
        found.append("國家 " + "、".join(names[c]["zh"] for c in m["countries"]))
    if m["goals"]:
        found.append("SDG " + "、".join(map(str, m["goals"])))
    st.caption("相似度是問題和文件的向量相近程度（餘弦相似度），**不是正確率**。"
               + (f"問題提到{'；'.join(found)}，優先取對應 metadata 的文件（✓），不足再用其他文件補。" if found else ""))


def render_kb_result(res: dict):
    ans = res["answer"]
    if "plain" in res:
        c1, c2 = st.columns(2)
        with c1:
            st.markdown("**🤖 純 LLM（沒有給任何文件）**")
            st.markdown(res["plain"])
            st.caption("⚠️ 沒有查證：純 LLM 可能記錯數字、年份或來源，也無法標註出處。"
                       + (f"（模型：{res['plain_model']}）" if res.get("plain_model") else ""))
        box = c2
    else:
        box = st.container()
    with box:
        st.markdown("**📚 RAG（只根據取回的文件）**" if "plain" in res else "")
        st.markdown(ans.answer)
        cited = {h["doc"]["doc_id"]: h["doc"] for h in res["hits"]}
        legend = [f"[{c}] {cited[c]['metadata']['title']}" for c in res["check"]["citation"]["cited"] if c in cited]
        if legend:
            st.caption("引用文件：" + "；".join(legend))
    render_status(res)
    with st.expander(f"🔎 檢索結果（top-{len(res['hits'])}）"):
        render_hits(res)
    with st.expander("📄 送給 LLM 的完整內容（system prompt＋取回的文件＋問題）"):
        st.caption(f"問題嵌入方式：{'中文直接嵌入' if res['mode'] == 'zh' else '翻成英文：' + res['query_text']}")
        st.code(res["prompt"], language=None, wrap_lines=True)


with tab2:
    st.subheader("🌐 報告怎麼說")
    kb_index = get_kb(kb.file_sha256(config.KB_DOCS_FILE) if config.KB_DOCS_FILE.exists() else "")
    if isinstance(kb_index, str):
        st.error(f"知識庫無法使用：{kb_index}")
    else:
        n_global = sum(d["metadata"]["document_type"] == kb.GLOBAL_DOC_TYPE for d in kb_index["docs"])
        st.caption(f"知識庫：{len(kb_index['docs'])} 篇一主題短文 —— 全球篇 {n_global} 篇（AI 整理《{config.REPORT_TITLE}》，"
                   f"數字已對照原文）＋國家篇 {len(kb_index['docs']) - n_global} 篇（世界銀行資料以文字範本產生，未經 AI）。"
                   "回答只能引用取回的文件，每句標 [doc_id]；證據不足會說「目前資料沒有足夠資訊」。")
        o1, o2 = st.columns([1, 2])
        top_k = o1.selectbox("top-k（取回幾篇文件）", [1, 2, 3, 4, 5], index=config.KB_TOP_K - 1)
        compare = o2.toggle("比較：純 LLM vs RAG", value=False,
                            help="同時讓 LLM 在沒有任何文件的情況下回答，對照兩者差異（多一次 LLM 呼叫）")

        st.markdown("**範例問題**")
        clicked = None
        for col, (lab, q_ex) in zip(st.columns(len(EXAMPLES)), EXAMPLES):
            if col.button(f"{lab}：{q_ex}", key=f"ex_{lab}", width="stretch", disabled=not llm_ok):
                clicked = q_ex

        for item in ss.kb_chat:
            with st.chat_message("user"):
                st.markdown(item["question"] + f"　<span style='color:gray;font-size:0.8em'>top-{item['k']}</span>",
                            unsafe_allow_html=True)
            with st.chat_message("assistant"):
                if "error" in item:
                    st.error(item["error"])
                else:
                    render_kb_result(item["result"])

        q = st.chat_input("問全球趨勢或知識庫裡的國家（美、日、韓、德、法、英、中、印、瑞典、澳洲）", disabled=not llm_ok)
        question = clicked or q
        if question:
            item = {"question": question, "k": top_k}
            try:
                with st.spinner("檢索知識庫、整理答案並檢查引用與數字…"):
                    item["result"] = kb.ask(llm, kb_index, question, top_k, GOALS, get_kb_countries(),
                                            mode=config.KB_QUERY_MODE, with_plain=compare)
            except Exception as e:  # noqa: BLE001
                item["error"] = f"發生錯誤：{e}"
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
