"""知識庫 v3：一篇一主題的短文（data/kb/documents.json）＋向量索引（data/kb/index.json）。

文件格式：{"doc_id", "text", "metadata": {title, goal, type, country, source, page, source_url, date, document_type}}
- 全球篇（G07-status 等）：由 LLM 從 2026 SDG 報告整理，每句數字都對照原文，對不上的句子刪掉
- 國家篇（JPN-08 等）：由世界銀行快照資料以文字範本產生，不用 LLM
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path

import numpy as np
import pandas as pd

from . import config
from .llm import fix_conversions, source_problems, strict_numbers, strip_page_refs

REQUIRED_META = ["title", "goal", "type", "country", "source", "page", "source_url", "date", "document_type"]

GLOBAL_TYPES = {  # type 代碼 → (doc_id 後綴, 中文類型)
    "status": ("status", "全球現況"),
    "gaps": ("gaps", "落後地區或族群"),
    "2030": ("2030", "離 2030 還差多少"),
    "actions": ("actions", "報告建議"),
}
GLOBAL_DOC_TYPE = "AI 整理摘要（數字已對照原文）"
COUNTRY_DOC_TYPE = "資料範本生成（世界銀行數據，未經 AI）"
_ENGLISH_WORD = re.compile(r"[A-Za-z]*[a-z]{3,}[A-Za-z]*")


# ---------------------------------------------------------------- 文件讀寫

def load_documents(path: Path = config.KB_DOCS_FILE) -> list[dict]:
    path = Path(path)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


def save_documents(docs: list[dict], path: Path = config.KB_DOCS_FILE) -> None:
    docs = sorted(docs, key=lambda d: (d["metadata"]["type"] == "國家概況", d["doc_id"]))
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(docs, ensure_ascii=False, indent=1), encoding="utf-8")


def merge_documents(existing: list[dict], new: list[dict], replace) -> list[dict]:
    """用 new 取代 existing 中 replace(doc) 為 True 的文件（例如重建全球篇時保留國家篇）。"""
    return [d for d in existing if not replace(d)] + new


def validate_documents(docs: list[dict]) -> list[str]:
    """文件格式檢查：doc_id 唯一、text 不空、metadata 欄位齊全。回傳問題清單。"""
    problems, seen = [], set()
    for d in docs:
        if d.get("doc_id") in seen:
            problems.append(f"doc_id 重複：{d.get('doc_id')}")
        seen.add(d.get("doc_id"))
        if not str(d.get("text", "")).strip():
            problems.append(f"{d.get('doc_id')}：text 是空的")
        missing = [k for k in REQUIRED_META if k not in d.get("metadata", {})]
        if missing:
            problems.append(f"{d.get('doc_id')}：metadata 缺少 {missing}")
    return problems


def file_sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# ---------------------------------------------------------------- A. 全球篇（LLM 整理＋逐句數字對照）

def report_pages(pdf_bytes: bytes) -> list[dict]:
    """報告每頁原文與所屬 SDG 章節（0 = 總覽／附錄）。"""
    from . import rag
    pages = rag.read_pdf(pdf_bytes)
    goals = rag.page_goals(pages)
    return [{"page": i + 1, "goal": g, "text": re.sub(r"\s+", " ", t or "").strip()} for i, (t, g) in enumerate(zip(pages, goals))]


TERMS = {  # 用語統一（只換字，不動數字），讓同一地區的寫法一致、方便檢索
    "子撒哈拉非洲": "撒哈拉以南非洲", "次撒哈拉非洲": "撒哈拉以南非洲", "撒哈拉沙漠以南非洲": "撒哈拉以南非洲",
    "低度開發國家": "最不發達國家", "最低度開發國家": "最不發達國家",
}


def normalize_terms(text: str) -> str:
    for a in sorted(TERMS, key=len, reverse=True):  # 長的先換：「最低度開發國家」不能變成「最最不發達國家」
        text = text.replace(a, TERMS[a])
    return text


def check_sentence(text: str, pages: list[int], chapter_text: str, chapter_pages: set[int]) -> tuple[str, list[int], list[str], list[str]]:
    """檢查全球篇的一句：頁碼要在本章；單位換算錯誤先依原文自動更正；仍有數字對不上就整句刪掉。
    回傳 (更正後文字, 有效頁碼, 問題清單, 自動更正紀錄)；問題清單不空 = 刪掉這句。"""
    valid_pages = sorted({int(p) for p in pages if int(p) in chapter_pages})
    text, fixes = fix_conversions(normalize_terms(strip_page_refs(text).replace("万", "萬")), chapter_text)
    problems = [] if valid_pages else ["沒有本章的有效頁碼"]
    problems += source_problems(text, chapter_text)
    eng = _ENGLISH_WORD.findall(text)
    if eng:
        problems.append(f"夾雜英文單字 {eng}")
    return text, valid_pages, problems, fixes


def make_global_docs(llm, goal: dict, pages: list[dict]) -> tuple[list[dict], dict]:
    """一個 SDG 章節 → 最多 4 篇全球篇。回傳 (文件, 紀錄{kept, dropped, fixes})。"""
    chapter = [p for p in pages if p["goal"] == goal["sdg"]]
    chapter_text = " ".join(p["text"] for p in chapter)
    chapter_pages = {p["page"] for p in chapter}
    label = f"SDG {goal['sdg']} {goal['name']}（{goal['en']}）"
    out = llm.global_docs(label, chapter)
    docs, log = [], {"kept": 0, "dropped": [], "fixes": []}
    seen_types = set()
    for gd in out.docs:
        t = gd.type.strip().lower()
        if t not in GLOBAL_TYPES or t in seen_types:
            continue
        seen_types.add(t)
        kept, doc_pages = [], set()
        for s in gd.sentences:
            text, pgs, problems, fixes = check_sentence(s.text, s.pages, chapter_text, chapter_pages)
            log["fixes"] += fixes
            if problems:
                log["dropped"].append({"type": t, "text": s.text, "problems": problems})
                continue
            kept.append(f"{text.rstrip('。')}（p.{'、'.join(map(str, pgs))}）。")
            doc_pages.update(pgs)
        if not kept:
            continue
        log["kept"] += len(kept)
        suffix, type_zh = GLOBAL_TYPES[t]
        docs.append({
            "doc_id": f"G{goal['sdg']:02d}-{suffix}",
            "text": "".join(kept),
            "metadata": {
                "title": f"SDG {goal['sdg']} {goal['name']}｜{type_zh}（全球）",
                "goal": goal["sdg"], "type": type_zh, "country": "全球",
                "source": config.REPORT_TITLE, "page": sorted(doc_pages), "source_url": config.REPORT_URL,
                "date": config.REPORT_DATE, "document_type": GLOBAL_DOC_TYPE,
            },
        })
    return docs, log


# ---------------------------------------------------------------- B. 國家篇（文字範本，不用 LLM）

def _fmt(v: float) -> str:
    """數值格式：最多 2 位小數，去掉多餘的 0。"""
    s = f"{v:,.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def five_year_change(series: pd.DataFrame) -> dict | None:
    """近 5 年變化：最新一筆有值的年份 Y，對照 Y-5 年起最早一筆有值的資料（不補值）。沒有可比較的年份回傳 None。"""
    s = series.dropna(subset=["value"]).sort_values("year")
    if s.empty:
        return None
    last = s.iloc[-1]
    base = s[(s["year"] >= last["year"] - 5) & (s["year"] < last["year"])]
    if base.empty:
        return None
    b = base.iloc[0]
    return {"base_year": int(b["year"]), "base_value": float(b["value"]),
            "last_year": int(last["year"]), "last_value": float(last["value"]),
            "diff": float(last["value"]) - float(b["value"])}


def country_doc_text(name_zh: str, iso3: str, goal: dict, code: str | None, series: pd.DataFrame,
                     years: tuple[int, int]) -> str:
    """「某國 × 某 SDG」概況（文字範本）。數字全部來自世界銀行資料，差值由程式計算。"""
    ind = goal["indicator"]
    unit = ind["unit"]
    u = unit if unit in ("%", "") else f" {unit}"          # % 緊接數字，其他單位前空一格
    better = "越高越好" if ind["higher_is_better"] else "越低越好"
    head = (f"{name_zh}（{iso3}）在 SDG {goal['sdg']}「{goal['name']}」的代表指標是「{ind['label']}」"
            f"（世界銀行指標 {code or '、'.join(ind['candidates'])}，此指標{better}）。")
    valid = series.dropna(subset=["value"]).sort_values("year") if code else series.iloc[0:0]
    if valid.empty:
        return head + f"世界銀行資料在 {years[0]}–{years[1]} 年沒有{name_zh}這項指標的數值，無法說明現況。"
    last = valid.iloc[-1]
    text = head + f"最新資料是 {int(last['year'])} 年的 {_fmt(last['value'])}{u}。"
    ch = five_year_change(series)
    if ch is None:
        text += "最新年份之前 5 年內沒有其他年份的資料，無法比較近 5 年變化。"
    else:
        span = (f"近 5 年（{ch['base_year']}–{ch['last_year']} 年）" if ch["last_year"] - ch["base_year"] == 5 else
                f"近 5 年內有資料的最早年份是 {ch['base_year']} 年，以 {ch['base_year']} 年對照 {ch['last_year']} 年")
        if abs(ch["diff"]) < 1e-9:
            text += f"{span}持平，都是 {_fmt(ch['base_value'])}{u}。"
        else:
            up = ch["diff"] > 0
            good = up == ind["higher_is_better"]
            small = abs(ch["diff"]) < 0.01 * abs(ch["base_value"])
            diff_unit = " 個百分點" if unit == "%" else u
            text += (f"{span}，從 {_fmt(ch['base_value'])}{u}{'上升' if up else '下降'}到 {_fmt(ch['last_value'])}{u}，"
                     f"變化 {'+' if up else '-'}{_fmt(abs(ch['diff']))}{diff_unit}；依此指標{better}，屬於{'改善' if good else '退步'}"
                     + ("（變化幅度很小）" if small else "") + "。")
    if int(last["year"]) < years[1] - 3:
        text += f"注意：最新資料只到 {int(last['year'])} 年，較為落後。"
    return text


def make_country_doc(iso3: str, name_zh: str, goal: dict, code: str | None, series: pd.DataFrame,
                     snapshot_date: str, years: tuple[int, int]) -> dict:
    ind = goal["indicator"]
    url = f"https://data.worldbank.org/indicator/{code}" if code else "https://data.worldbank.org/"
    return {
        "doc_id": f"{iso3}-{goal['sdg']:02d}",
        "text": country_doc_text(name_zh, iso3, goal, code, series, years),
        "metadata": {
            "title": f"{name_zh} × SDG {goal['sdg']} {goal['name']}：{ind['label']}",
            "goal": goal["sdg"], "type": "國家概況", "country": iso3,
            "source": f"World Bank World Development Indicators（本機快照 {snapshot_date}）",
            "page": None, "source_url": url, "date": snapshot_date, "document_type": COUNTRY_DOC_TYPE,
        },
    }


# ---------------------------------------------------------------- 索引（含設定與 SHA-256 檢查）

class KBIndexMismatch(Exception):
    """索引和目前的文件或模型設定不一致，需要重建（scripts/build_kb_index.py）。"""


def embed_text(doc: dict) -> str:
    return f"{doc['metadata']['title']}\n{doc['text']}"


def build_kb_index(docs: list[dict], llm, docs_path: Path = config.KB_DOCS_FILE, pause: float | None = None,
                   sleep=time.sleep, progress=None) -> dict:
    """嵌入所有文件。批次之間暫停 pause 秒，避免超過免費額度每分鐘次數（429）。"""
    pause = config.EMBED_PAUSE if pause is None else pause
    step, vectors = config.EMBED_BATCH, []
    for i in range(0, len(docs), step):
        if i > 0 and pause > 0:
            sleep(pause)
        vectors += llm.embed([embed_text(d) for d in docs[i:i + step]], task_type="RETRIEVAL_DOCUMENT")
        if progress:
            progress(min(1.0, (i + step) / len(docs)))
    return {
        "config": {"embed_model": llm.embed_model, "dim": config.EMBED_DIM, "n_docs": len(docs),
                   "documents_sha256": file_sha256(docs_path), "doc_task_type": "RETRIEVAL_DOCUMENT",
                   "query_task_type": "RETRIEVAL_QUERY", "built": time.strftime("%Y-%m-%d %H:%M")},
        "doc_ids": [d["doc_id"] for d in docs],
        "vectors": vectors,
    }


def load_kb_index(index_path: Path = config.KB_INDEX_FILE, docs_path: Path = config.KB_DOCS_FILE,
                  embed_model: str = config.DEFAULT_EMBED_MODEL, dim: int = config.EMBED_DIM) -> dict:
    """載入索引並檢查：模型、維度、文件數、documents.json 的 SHA-256 都要一致，否則丟出 KBIndexMismatch。"""
    index_path, docs_path = Path(index_path), Path(docs_path)
    if not index_path.exists():
        raise KBIndexMismatch("還沒有索引檔 data/kb/index.json")
    index = json.loads(index_path.read_text(encoding="utf-8"))
    cfg, docs = index["config"], load_documents(docs_path)
    checks = [
        (cfg["embed_model"] == embed_model, f"嵌入模型不同（索引 {cfg['embed_model']}，目前 {embed_model}）"),
        (cfg["dim"] == dim and all(len(v) == dim for v in index["vectors"]), f"向量維度不同（索引 {cfg['dim']}，目前 {dim}）"),
        (cfg["n_docs"] == len(docs) == len(index["vectors"]) == len(index["doc_ids"]),
         f"文件數不同（索引 {cfg['n_docs']}，documents.json {len(docs)}）"),
        (cfg["documents_sha256"] == file_sha256(docs_path), "documents.json 在建索引之後被修改過（SHA-256 不同）"),
        (index["doc_ids"] == [d["doc_id"] for d in docs], "文件順序或 doc_id 和索引不同"),
    ]
    bad = [msg for ok, msg in checks if not ok]
    if bad:
        raise KBIndexMismatch("；".join(bad) + "。請執行 python scripts/build_kb_index.py 重建索引。")
    index["docs"] = docs
    return index


# ---------------------------------------------------------------- 檢索

def detect_mentions(question: str, goals: list[dict], countries: dict) -> dict:
    """找出問題提到的國家（知識庫有的國家）與 SDG（「SDG 7」或關鍵字）。不用 LLM。"""
    q = question
    found_c = []
    for iso3, info in countries.items():
        for alias in info["aliases"]:
            hit = (re.search(rf"(?<![A-Za-z]){re.escape(alias)}(?![A-Za-z])", q, re.I) if alias.isascii() else alias in q)
            if hit:
                found_c.append(iso3)
                break
    found_g = [int(n) for n in re.findall(r"SDG\s*(\d{1,2})", q, re.I) if 1 <= int(n) <= 17]
    for g in goals:
        if g["sdg"] not in found_g and any(
                (re.search(rf"(?<![A-Za-z]){re.escape(k)}(?![A-Za-z])", q, re.I) if k.isascii() else k in q)
                for k in g.get("keywords", [])):
            found_g.append(g["sdg"])
    return {"countries": found_c, "goals": found_g}


def _matches(doc: dict, countries: list[str], goals: list[int]) -> bool:
    m = doc["metadata"]
    is_country = m["type"] == "國家概況"
    if countries and goals:
        return (is_country and m["country"] in countries and m["goal"] in goals) or (not is_country and m["goal"] in goals)
    if countries:
        return is_country and m["country"] in countries
    if goals:
        return m["goal"] in goals
    return True


def retrieve(index: dict, query_vec: list[float], k: int, countries: list[str] | None = None,
             goals: list[int] | None = None) -> list[dict]:
    """餘弦相似度檢索。問題提到國家或 SDG 時，先從對應 metadata 的文件取，不足 k 篇再用其他文件補。
    回傳 [{rank, doc, score, priority}]；score 是向量相似度，不是正確率。"""
    docs = index["docs"]
    mat = np.array(index["vectors"], dtype=np.float32)
    mat = mat / np.clip(np.linalg.norm(mat, axis=1, keepdims=True), 1e-12, None)
    q = np.array(query_vec, dtype=np.float32)
    q = q / (np.linalg.norm(q) or 1)
    scores = mat @ q
    order = sorted(range(len(docs)), key=lambda i: scores[i], reverse=True)
    countries, goals = countries or [], goals or []
    prio = [i for i in order if _matches(docs[i], countries, goals)] if (countries or goals) else order
    picked = prio[:k]
    picked += [i for i in order if i not in picked][:k - len(picked)]
    prio_set = set(prio) if (countries or goals) else set()  # 沒偵測到國家或 SDG 時，沒有「優先」可言
    return [{"rank": r + 1, "doc": docs[i], "score": float(scores[i]), "priority": i in prio_set}
            for r, i in enumerate(picked)]


def query_vector(llm, question: str, mode: str) -> tuple[str, list[float]]:
    """mode="zh"：中文問題直接嵌入；mode="en"：先翻成英文再嵌入。回傳 (實際嵌入的文字, 向量)。"""
    text = llm.translate_query(question) if mode == "en" else question
    return text, llm.embed([text], task_type="RETRIEVAL_QUERY")[0]


# ---------------------------------------------------------------- 回答檢查

_CITE = re.compile(r"\[([A-Z]{1,3}\d{0,2}-[0-9a-z]+)\]")  # [G07-status]、[G07-2030]、[JPN-08]


def citation_check(answer: str, retrieved_ids: list[str]) -> dict:
    """引用檢查：[doc_id] 必須是這次取回的文件；每句重點都要有引用（「目前資料沒有足夠資訊」開頭的說明句除外）。"""
    cited = _CITE.findall(answer)
    unknown = sorted({c for c in cited if c not in retrieved_ids})
    sentences = [s.strip() for s in re.split(r"(?<=[。！？!?])\s*|\n+", answer) if s.strip()]
    uncited = [s for s in sentences if not _CITE.search(s) and not s.startswith("目前資料沒有足夠資訊")
               and len(re.sub(r"\W", "", s)) > 6]
    return {"cited": sorted(set(cited)), "unknown": unknown, "uncited": uncited,
            "ok": bool(cited) and not unknown and not uncited}


def strip_citations(text: str) -> str:
    return _CITE.sub("", text)


_CITE_AFTER_STOP = re.compile(r"([。！？])\s*((?:\[[A-Z]{1,3}\d{0,2}-[0-9a-z]+\]\s*)+)")


def normalize_citations(text: str) -> str:
    """把寫在句號「後面」的引用移回所屬的句子：「…進步。[G07-status] 全球…」→「…進步 [G07-status]。全球…」。只搬位置，不改內容。"""
    return _CITE_AFTER_STOP.sub(lambda m: " " + m.group(2).strip() + m.group(1), text).strip()


def answer_problems(ans, docs: list[dict]) -> dict:
    """回答的檢查：引用（只能引用取回的文件、每句有出處）＋數字（必須出現在引用文件的原文中）。"""
    ids = [d["doc_id"] for d in docs]
    cite = citation_check(ans.answer, ids) if ans.sufficient or _CITE.search(ans.answer) else \
        {"cited": [], "unknown": [], "uncited": [], "ok": True}
    used = [d for d in docs if d["doc_id"] in cite["cited"]] or docs
    source = " ".join(d["text"] for d in used)
    clean = strip_citations(ans.answer)
    numbers = source_problems(clean, source)
    extra = strict_numbers(clean, source, extra_allowed=[d["metadata"]["goal"] for d in docs])
    if extra:
        numbers.append(f"文件中沒有的數字 {extra}（可能是自行計算的差值或加總）")
    return {"citation": cite, "numbers": numbers}


def kb_answer_checked(llm, question: str, hits: list[dict]) -> dict:
    """RAG 回答＋檢查；引用或數字有問題時附具體問題要求重寫一次。回傳 {answer, check, tries}。"""
    docs = [h["doc"] for h in hits]
    ans = llm.kb_answer(question, docs)
    ans.answer = normalize_citations(ans.answer)
    model = getattr(llm, "last_model", None)
    check, tries = answer_problems(ans, docs), 1
    feedback = []
    if check["citation"]["unknown"]:
        feedback.append(f"引用了沒有取回的文件 {check['citation']['unknown']}，只能引用 {[d['doc_id'] for d in docs]}")
    if check["citation"]["uncited"]:
        feedback.append(f"這些句子沒有標註 [doc_id]：{check['citation']['uncited'][:3]}")
    if check["numbers"]:
        feedback.append("數字和文件原文對不上：" + "；".join(check["numbers"]))
    if feedback:
        ans = llm.kb_answer(question, docs, feedback="；".join(feedback))
        ans.answer = normalize_citations(ans.answer)
        model = getattr(llm, "last_model", None)
        check, tries = answer_problems(ans, docs), 2
    note = getattr(llm, "gemini_block_reason", "") if model and model.startswith("Groq") else ""
    return {"answer": ans, "check": check, "tries": tries, "model": model, "model_note": note}


def ask(llm, index: dict, question: str, k: int, goals_cfg: list[dict], countries_cfg: dict,
        mode: str = "zh", with_plain: bool = False) -> dict:
    """完整問答流程（網站與 scripts/eval_rag.py 共用）。"""
    mentions = detect_mentions(question, goals_cfg, countries_cfg)
    query_text, qvec = query_vector(llm, question, mode)
    hits = retrieve(index, qvec, k, mentions["countries"], mentions["goals"])
    res = {"question": question, "mode": mode, "query_text": query_text, "mentions": mentions, "hits": hits,
           "prompt": build_prompt_preview(question, hits), **kb_answer_checked(llm, question, hits)}
    if with_plain:
        res["plain"] = llm.plain_answer(question)
        res["plain_model"] = getattr(llm, "last_model", None)
    return res


def build_prompt_preview(question: str, hits: list[dict]) -> str:
    from .llm import KB_SYSTEM, build_kb_prompt
    return f"[system]\n{KB_SYSTEM}\n\n[user]\n{build_kb_prompt(question, [h['doc'] for h in hits])}"


def load_countries(path: Path = config.KB_COUNTRIES_FILE) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))["countries"]

