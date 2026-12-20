"""RAG：把聯合國 SDG 報告切段、標註 SDG 章節與頁碼、建立向量索引、檢索。

流程：PDF → 每頁文字 → 偵測「Goal N」章節 → 切成約 900 字元的段落 → 嵌入向量 → 存成 data/rag_index.json
查詢：中文問題 → 翻成英文 → 只在選定 SDG 章節（＋總覽）裡找 → 取最相近的 4 段
"""
from __future__ import annotations

import io
import json
import re
import time

import numpy as np

from . import config

_GOAL_HEAD = re.compile(r"\bGoal\s+(\d{1,2})\b")
# 2026 年版的章節頁眉：「27 Goal 9 | Industry, innovation and infrastructure」（出現在跨頁的右頁）
_SPREAD_HEAD = re.compile(r"^(?:\d+\s+)?Goal\s+(\d{1,2})\s*\|")
# 每頁的書名頁眉：「The Sustainable Development Goals Report 2026 10」
_RUNNING_HEAD = re.compile(r"^The Sustainable Development Goals Report\s+\d{4}\s*(?:\d+\s+)?")
_BACK_MATTER = re.compile(r"^(?:\d+\s+)?(SDG progress by target|Note to the reader|Credits)\b", re.I)


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _page_head(text: str) -> str:
    """去掉書名頁眉後的頁首文字。"""
    return _RUNNING_HEAD.sub("", _norm(text), count=1)[:300]


def _is_contents(head: str) -> bool:
    """目錄頁：以 Contents 開頭，或頁首就列出 3 個以上不同的 Goal。"""
    return head.lower().startswith("contents") or len(set(_GOAL_HEAD.findall(head))) >= 3


def _valid(n) -> bool:
    return n is not None and 1 <= int(n) <= 17


def detect_goal(page_text: str, current: int) -> int:
    """（傳統版面）頁面開頭出現「Goal N」就視為進入第 N 章；否則沿用目前章節。目錄頁與附錄回到 0。"""
    head = _page_head(page_text)
    if _is_contents(head):
        return current
    if _BACK_MATTER.match(head):
        return 0
    m = _GOAL_HEAD.search(head)
    if m and _valid(m.group(1)):
        return int(m.group(1))
    return current


def page_goals(pages: list[str]) -> list[int]:
    """替每一頁標註 SDG 章節（0 = 總覽／附錄）。依頁眉格式自動選擇規則。

    跨頁版面（2026 年版：每章是左右跨頁，「Goal N |」頁眉只在右頁）：
      1. 有「Goal N |」頁眉的頁 → N
      2. 緊接在頁眉頁前面、沒有頁眉的頁（跨頁的左頁）→ 同一章
      3. Goal a 與 Goal a+2 之間沒有頁眉的頁 → a+1（例如 2026 年版 Goal 8 的頁面抽不到頁眉）
      4. 第一個章節之前、最後一個章節之後 → 0（目錄、前言、附錄）
    傳統版面（頁眉在每章第一頁）：沿用 detect_goal 的逐頁延續。
    """
    heads = [_page_head(p) for p in pages]
    explicit = [None] * len(pages)
    for i, h in enumerate(heads):
        m = _SPREAD_HEAD.match(h)
        if m and _valid(m.group(1)) and not _is_contents(h):
            explicit[i] = int(m.group(1))

    if sum(e is not None for e in explicit) < 3:  # 傳統版面
        out, goal = [], 0
        for p in pages:
            goal = detect_goal(p, goal)
            out.append(goal)
        return out

    labels = [0] * len(pages)
    marks = [i for i, e in enumerate(explicit) if e is not None]
    for i in marks:
        labels[i] = explicit[i]
    # 第一個章節頁眉前一頁是它的左頁
    if marks[0] > 0 and explicit[marks[0] - 1] is None:
        labels[marks[0] - 1] = explicit[marks[0]]
    for i, j in zip(marks, marks[1:]):
        a, b = explicit[i], explicit[j]
        for k in range(i + 1, j):
            if k == j - 1:
                labels[k] = b            # 左頁
            elif b - a == 2:
                labels[k] = a + 1        # 中間缺一章
            else:
                labels[k] = a
    return labels


def chunk_pages(pages: list[str], size: int = 900, overlap: int = 150) -> list[dict]:
    """pages[i] 是第 i+1 頁的文字。回傳 [{page, goal, text}]，goal=0 代表總覽或未分章。"""
    chunks = []
    goals = page_goals(pages)
    for i, raw in enumerate(pages):
        text = _norm(raw)
        if len(text) < 80:
            continue
        start = 0
        while start < len(text):
            piece = text[start:start + size]
            if len(piece) >= 80:
                chunks.append({"page": i + 1, "goal": goals[i], "text": piece})
            start += size - overlap
    return chunks


def read_pdf(data: bytes) -> list[str]:
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(data))
    return [p.extract_text() or "" for p in reader.pages]


def build_index(pdf_bytes: bytes, llm, progress=None, pause: float | None = None, sleep=time.sleep) -> dict:
    """切段並嵌入。批次之間等待 pause 秒，避免超過免費額度每分鐘次數（見 config.EMBED_PAUSE）。"""
    pause = config.EMBED_PAUSE if pause is None else pause
    step = config.EMBED_BATCH
    chunks = chunk_pages(read_pdf(pdf_bytes))
    vectors = []
    for i in range(0, len(chunks), step):
        if i > 0 and pause > 0:
            sleep(pause)
        vectors += llm.embed([c["text"] for c in chunks[i:i + step]])
        if progress:
            progress(min(1.0, (i + step) / len(chunks)))
    return {"source": config.REPORT_TITLE, "model": llm.embed_model, "chunks": chunks, "vectors": vectors}


def save_index(index: dict, path=config.RAG_INDEX_FILE) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False)


def load_index(path=config.RAG_INDEX_FILE) -> dict | None:
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return None


def _normalize(m: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(m, axis=1, keepdims=True)
    norms[norms == 0] = 1
    return m / norms


def search(index: dict, query_vec: list[float], goal: int | None, k: int = config.RAG_K,
           max_overview: int = config.RAG_MAX_OVERVIEW) -> list[dict]:
    """餘弦相似度檢索。指定 goal 時只搜該章節與總覽（goal=0）；該章節太少時退回全書。
    總覽／附錄段落（goal=0）最多取 max_overview 段，其餘名額留給各章內容。"""
    chunks = index["chunks"]
    mat = _normalize(np.array(index["vectors"], dtype=np.float32))
    q = np.array(query_vec, dtype=np.float32)
    q = q / (np.linalg.norm(q) or 1)
    scores = mat @ q
    ids = list(range(len(chunks)))
    if goal:
        filtered = [i for i in ids if chunks[i]["goal"] in (goal, 0)]
        if sum(1 for i in filtered if chunks[i]["goal"] == goal) >= 2:
            ids = filtered
    ids.sort(key=lambda i: scores[i], reverse=True)
    picked, n_overview = [], 0
    for i in ids:
        if chunks[i]["goal"] == 0:
            if n_overview >= max_overview:
                continue
            n_overview += 1
        picked.append(i)
        if len(picked) == k:
            break
    return [{**chunks[i], "score": float(scores[i])} for i in picked]


def answer_with_fallback(index: dict, query_vec: list[float], goal: int | None, ask, k: int = config.RAG_K,
                         switch_margin: float = config.RAG_SWITCH_MARGIN) -> dict:
    """先在選定的 SDG 章節（＋總覽）檢索並回答；以下兩種情況改搜整份報告：

    1. 檢索階段（不用 LLM）：其他章節最相近段落的相似度，比本章最相近段落高出 switch_margin 以上
       → 使用者多半選錯 SDG，直接用全書結果回答（reason="better_elsewhere"）
    2. 回答階段：LLM 回答 found=false → 改用全書結果再回答一次（reason="not_found"）

    ask(hits) -> RagAnswer（需有 found 屬性）。
    回傳 {"hits", "answer", "widened": 是否改搜了全書, "reason", "chapter_hits": 章節檢索結果}。
    全書檢索結果與章節檢索相同時，不重複呼叫 LLM（結果不會不同，省額度）。
    """
    hits = search(index, query_vec, goal, k)
    if not goal:
        return {"hits": hits, "answer": ask(hits), "widened": False, "reason": None, "chapter_hits": hits}
    all_hits = search(index, query_vec, None, k)
    best_in = max((h["score"] for h in hits if h["goal"] == goal), default=-1.0)
    best_out = max((h["score"] for h in all_hits if h["goal"] not in (goal, 0)), default=-1.0)
    if best_out - best_in >= switch_margin:
        return {"hits": all_hits, "answer": ask(all_hits), "widened": True, "reason": "better_elsewhere",
                "chapter_hits": hits}
    ans = ask(hits)
    if ans.found:
        return {"hits": hits, "answer": ans, "widened": False, "reason": None, "chapter_hits": hits}
    key = lambda hs: [(h["page"], h["text"]) for h in hs]  # noqa: E731
    final_hits = hits
    if key(all_hits) != key(hits):
        final_hits, ans = all_hits, ask(all_hits)
    return {"hits": final_hits, "answer": ans, "widened": True, "reason": "not_found", "chapter_hits": hits}
