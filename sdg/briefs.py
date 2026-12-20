"""本章重點卡：每個 SDG 章節用 LLM 整理 3–4 點重點（附頁碼），數字必須出現在該章原文中。

由 scripts/build_briefs.py 產生 data/goal_briefs.json，網站直接讀檔、不呼叫 LLM。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import config
from .llm import source_problems, strip_page_refs

_ENGLISH_WORD = re.compile(r"[A-Za-z]*[a-z]{3,}[A-Za-z]*")  # 英文單字（全大寫縮寫如 NEET、LDCs 不算）


def chapter_chunks(index: dict, goal: int) -> list[dict]:
    return [c for c in index["chunks"] if c["goal"] == goal]


def chapter_allowed(index: dict, goal: int) -> dict:
    """該章原文（數字、分數、單位換算都拿它比對）與允許的頁碼。"""
    chunks = chapter_chunks(index, goal)
    return {"text": " ".join(c["text"] for c in chunks), "pages": {c["page"] for c in chunks}}


def check_point(point: dict, allowed: dict) -> tuple[list[str], list[int]]:
    """檢查一點重點。回傳 (問題清單, 有效頁碼)；問題清單是空的才算通過。"""
    pages = sorted({int(p) for p in point.get("pages", []) if int(p) in allowed["pages"]})
    problems = [] if pages else ["沒有該章的有效頁碼"]
    problems += source_problems(point["text"], allowed["text"])
    eng = _ENGLISH_WORD.findall(point["text"])
    if eng:
        problems.append(f"夾雜英文單字 {eng}")
    return problems, pages


def build_goal_brief(llm, index: dict, goal: int, goal_label: str, max_rounds: int = 3) -> dict:
    """產生一章的重點：沒通過檢查的點要求重寫（最多 max_rounds 輪），仍不通過就刪掉。

    回傳 {"points": [{"text", "pages"}], "log": [每輪通過與退回的情形]}。
    """
    chunks = chapter_chunks(index, goal)
    allowed = chapter_allowed(index, goal)
    best, log, feedback = [], [], None
    for r in range(1, max_rounds + 1):
        brief = llm.goal_brief(goal_label, chunks, feedback)
        good, bad = [], []
        for p in brief.points[:4]:
            point = {"text": p.text.strip().replace("万", "萬"), "pages": list(p.pages)}
            problems, pages = check_point(point, allowed)
            if problems:
                bad.append({"text": point["text"], "problems": problems})
            else:
                good.append({"text": strip_page_refs(point["text"]), "pages": pages})
        log.append({"round": r, "passed": len(good), "rejected": bad})
        if len(good) > len(best):
            best = good
        if not bad and len(good) >= 3:
            break
        feedback = "上一版有問題，請重新整理 3–4 點，並修正以下問題：\n" + "\n".join(
            f"- 「{b['text']}」：{'；'.join(b['problems'])}" for b in bad)
        if len(good) < 3:
            feedback += "\n- 通過檢查的重點少於 3 點"
    return {"points": best, "log": log}


def load_briefs(path: Path = config.BRIEFS_FILE) -> dict | None:
    path = Path(path)
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))
