"""「🌐 報告怎麼說」分頁的問答流程（網站與 scripts/eval_rag.py 共用）。

- 四個問題按鈕：ask_chapter —— 只在選定的 SDG 章節（＋最多 2 段總覽）檢索回答
- 自由提問：ask_free —— 提到特定國家時用三段式（📊 數據／🌐 報告／💡 AI 推論），其他問題用一般 RAG

LLM 物件需要：parse_query、translate_query、embed、answer、possible_reasons。
"""
from __future__ import annotations

from . import data, rag
from .llm import validate_reasons

BUTTON_QUESTIONS = ["全球進展如何？", "哪些地區或族群落後？", "離 2030 年目標還差多少？", "報告建議怎麼做？"]
# 按鈕問題給 AI 的整理方向（畫面上只顯示短問題）。報告常把這些資訊分散在章節各處，沒有引導時容易被判斷成「沒有提到」。
BUTTON_GUIDES = {
    "全球進展如何？": "請整理本章提到的全球進展與最新數據。",
    "哪些地區或族群落後？": "請整理本章提到進展落後或受影響最大的地區、國家組別或族群。",
    "離 2030 年目標還差多少？": "請整理本章提到的 2030 年（或其他期限）目標、目前趨勢與差距；"
                          "如果報告沒有明確寫出差距，就說明目前趨勢，並註明報告未直接說明差距。",
    "報告建議怎麼做？": "請整理本章提到的建議行動、政策方向或需要的投資；如果報告沒有明確建議，就說明報告指出的關鍵障礙。",
}
MAX_COUNTRIES = 3


def button_query(goal: dict, question: str) -> str:
    """按鈕問題要帶上 SDG 主題，例如「SDG 7 可負擔的潔淨能源：哪些地區或族群落後？」。"""
    return f"SDG {goal['sdg']} {goal['name']}：{question}"


def page_source(index: dict, hits: list[dict]) -> str:
    """數字檢查用的原文：檢索到的頁面的完整文字（片段在 900 字處切開，單位字可能被切斷，如「$5.8 billi」）。"""
    pages = {h["page"] for h in hits}
    return " ".join(c["text"] for c in index["chunks"] if c["page"] in pages)


def _embed_query(llm, question: str) -> tuple[str, list[float]]:
    q_en = llm.translate_query(question)
    return q_en, llm.embed([q_en])[0]


def ask_chapter(llm, index: dict, goal_n: int, question: str, guide: str | None = None) -> dict:
    """按鈕問題：只用該 SDG 章節回答（不改搜全書，因為問題本身就是在問這一章）。guide 是給 AI 的整理方向。"""
    q_en, qvec = _embed_query(llm, question)
    hits = rag.search(index, qvec, goal_n)
    prompt_q = f"{question}\n（{guide}）" if guide else question
    return {"kind": "rag", "question": question, "goal": goal_n, "query_en": q_en,
            "hits": hits, "answer": llm.checked_answer(prompt_q, hits, source=page_source(index, hits)), "widened": False}


def detect_countries(parsed, valid_iso3: set[str]) -> dict:
    """從 parse_query 結果找出「特定國家」。

    - 只對應到 1 個代碼的才算特定國家；區域（如「北歐」展開成多國）視為區域問題，走一般 RAG
    - 代碼不在世界銀行官方清單（如台灣 TWN）→ unavailable；有歧義（如「韓國」）→ ambiguous
    """
    countries, unavailable = [], []
    for pick in parsed.countries:
        codes = [c.strip().upper() for c in pick.iso3 if c.strip()]
        if len(codes) != 1:
            continue
        target = countries if codes[0] in valid_iso3 else unavailable
        if codes[0] not in [c["iso3"] for c in target]:
            target.append({"input": pick.input, "iso3": codes[0]})
    ambiguous = [{"input": a.input, "options": a.options} for a in parsed.ambiguous]
    return {"countries": countries[:MAX_COUNTRIES], "unavailable": unavailable, "ambiguous": ambiguous}


def global_question(goal: dict, question: str) -> str:
    """國家題的「🌐 報告怎麼說」改問全球版本：報告沒有個別國家分析，直接問國家只會得到「沒有提到」。"""
    return (f"SDG {goal['sdg']} {goal['name']}：{goal['indicator']['label']}的全球與區域現況與趨勢如何？"
            f"（使用者原本問的是：{question}）")


def country_note(places: list[str]) -> str:
    return f"報告沒有分析{'、'.join(places)}（聯合國 SDG 報告以全球與區域為單位，沒有個別國家的分析）。"


def get_reasons(llm, question: str, places: list[str], indicator: str, directions: dict[str, str],
                tries: int = 3) -> dict:
    """💡 AI 推論：含數字或年份的點會被刪掉並要求重寫；試 tries 次後保留通過檢查的部分。"""
    best = None
    for _ in range(tries):
        raw = llm.possible_reasons(question, places, indicator, directions)
        if not raw.relevant:
            return {"relevant": False, "reasons": [], "keywords": [], "tries": _ + 1}
        clean = validate_reasons(raw)
        cand = {"relevant": True, "reasons": clean.reasons[:4], "keywords": clean.keywords[:3], "tries": _ + 1,
                "dropped": len(raw.reasons) - len(clean.reasons) + len(raw.keywords) - len(clean.keywords)}
        if best is None or len(cand["reasons"]) > len(best["reasons"]):
            best = cand
        if cand["dropped"] == 0 and len(cand["reasons"]) >= 2 and len(cand["keywords"]) >= 2:
            return cand
    return best


def ask_free(llm, index: dict, question: str, selected_goal: int, valid_iso3: set[str], goals: dict,
             get_data, years: tuple[int, int]) -> dict:
    """自由提問。get_data(goal_n, iso3_list, years) -> (df, code, snapshot_date, api_error)，用數據頁同一套資料。"""
    parsed = llm.parse_query(question)
    found = detect_countries(parsed, valid_iso3)
    goal_n = parsed.sdg if 1 <= parsed.sdg <= 17 else selected_goal

    if not (found["countries"] or found["unavailable"] or found["ambiguous"]):
        q_en, qvec = _embed_query(llm, question)
        res = rag.answer_with_fallback(index, qvec, goal_n,
                                       lambda hs: llm.checked_answer(question, hs, source=page_source(index, hs)))
        return {"kind": "rag", "question": question, "goal": goal_n, "query_en": q_en, **res}

    places = [c["input"] for c in found["countries"] + found["unavailable"]] + [a["input"] for a in found["ambiguous"]]
    ind = goals[goal_n]["indicator"]

    # 📊 數據怎麼說：不用 LLM
    stats = {"label": ind["label"], "unit": ind["unit"], "rows": [], "code": None, "snapshot_date": None,
             "api_error": None, "no_data": [], **found}
    iso3s = [c["iso3"] for c in found["countries"]]
    if iso3s:
        df, code, snap, err = get_data(goal_n, iso3s, years)
        stats.update(code=code, snapshot_date=snap, api_error=err)
        if code is not None:
            stats["rows"] = data.first_last(df)
        have = {r["iso3"] for r in stats["rows"]}
        stats["no_data"] = [c["input"] for c in found["countries"] if c["iso3"] not in have]

    # 🌐 報告怎麼說：改問全球版本的問題，用全球或區域內容回答＋程式加上的註明
    gq = global_question(goals[goal_n], question)
    q_en, qvec = _embed_query(llm, gq)
    res = rag.answer_with_fallback(index, qvec, goal_n, lambda hs: llm.checked_answer(
        gq, hs, countries=places, source=page_source(index, hs)))

    # 💡 可能的原因（AI 推論，未經查證）：只給變化方向，不給數字
    directions = {r["country"]: data.trend_direction(r) for r in stats["rows"]}
    reasons = get_reasons(llm, question, places, ind["label"], directions)

    return {"kind": "country", "question": question, "goal": goal_n, "query_en": q_en, "places": places,
            "stats": stats, "note": country_note(places), "reasons": reasons, **res}
