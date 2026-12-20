"""我的永續筆記：筆記資料結構、去重、SDG 分類、Markdown／JSON 匯出與匯入（純函式，可離線測試）。

筆記只存在網頁的 session_state，關掉或重新整理就會消失；使用者用 Markdown／JSON 下載保存，JSON 可以再匯入。
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
from collections import Counter
from typing import Literal

import pandas as pd
from pydantic import BaseModel, Field, ValidationError

NOTE_TYPES = {"data": "📈 數據", "summary": "🤖 AI 重點", "reasons": "💡 AI 推論", "qa": "💬 問答"}
GENERAL = 0  # 「綜合」：沒有對應 SDG 的筆記


class Source(BaseModel):
    title: str
    kind: str = ""      # 全球篇／國家篇
    page: str = ""
    url: str = ""


class Note(BaseModel):
    id: str
    type: Literal["data", "summary", "reasons", "qa"]
    sdg: int = Field(ge=0, le=17)
    title: str
    text: str
    created: str
    sources: list[Source] = []
    data: dict = {}     # 數據類：indicator、unit、code、higher_is_better、years、records[{country, year, value}]
    checked: str = ""   # 檢查結果（例如「數字檢查通過」「AI 推論，未經查證」）


class NotesFile(BaseModel):
    app: str = "SeeDGs"
    version: int = 1
    notes: list[Note]


def note_id(type_: str, sdg: int, title: str, text: str, data: dict | None = None) -> str:
    """同一內容產生同一個 id（用來去重）。不含建立時間。"""
    raw = json.dumps([type_, sdg, title, text, data or {}], ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def make_note(type_: str, sdg: int, title: str, text: str, sources=(), data: dict | None = None,
              checked: str = "", now: dt.datetime | None = None) -> Note:
    return Note(id=note_id(type_, sdg, title, text, data), type=type_, sdg=sdg, title=title, text=text,
                created=(now or dt.datetime.now()).strftime("%Y-%m-%d %H:%M"),
                sources=[s if isinstance(s, Source) else Source(**s) for s in sources],
                data=data or {}, checked=checked)


def add(notes: list[Note], note: Note) -> tuple[list[Note], bool]:
    """加入筆記；同一內容（id 相同）不重複加入。回傳 (新清單, 是否有加入)。"""
    if any(n.id == note.id for n in notes):
        return notes, False
    return notes + [note], True


def has(notes: list[Note], nid: str) -> bool:
    return any(n.id == nid for n in notes)


def remove(notes: list[Note], nid: str) -> list[Note]:
    return [n for n in notes if n.id != nid]


def qa_sdg(mentioned_goals: list[int], hit_goals: list[int]) -> int:
    """問答筆記的 SDG：問題提到的第一個 SDG；沒有就用取回文件中最多的 SDG（同票取排名較前者）；都沒有就是綜合。"""
    for g in mentioned_goals:
        if 1 <= g <= 17:
            return g
    valid = [g for g in hit_goals if 1 <= g <= 17]
    if not valid:
        return GENERAL
    counts = Counter(valid)
    best = max(counts.values())
    return next(g for g in valid if counts[g] == best)


def counts_by_sdg(notes: list[Note]) -> dict[int, int]:
    c = Counter(n.sdg for n in notes)
    return {g: c.get(g, 0) for g in list(range(1, 18)) + [GENERAL]}


def filter_notes(notes: list[Note], sdg: int | None = None, type_: str | None = None) -> list[Note]:
    return [n for n in notes if (sdg is None or n.sdg == sdg) and (type_ is None or n.type == type_)]


def data_summary_rows(note: Note) -> list[dict]:
    """數據筆記：每國最新值與近 5 年變化（從存下的 records 計算，不補值）。"""
    from . import kb
    recs = note.data.get("records", [])
    if not recs:
        return []
    df = pd.DataFrame(recs)
    rows = []
    for country in dict.fromkeys(df["country"]):
        s = df[df["country"] == country]
        valid = s.dropna(subset=["value"]).sort_values("year")
        if valid.empty:
            continue
        last = valid.iloc[-1]
        ch = kb.five_year_change(s)
        rows.append({"country": country, "year": int(last["year"]), "value": float(last["value"]), "change": ch})
    return rows


def _fmt(v: float) -> str:
    return f"{v:,.2f}".rstrip("0").rstrip(".")


def to_markdown(notes: list[Note], goal_names: dict[int, str], now: dt.datetime | None = None) -> str:
    """依 SDG 分章節的 Markdown（給人看，可以直接貼進報告）。"""
    stamp = (now or dt.datetime.now()).strftime("%Y-%m-%d %H:%M")
    lines = ["# 我的永續筆記", "",
             f"> 匯出時間：{stamp}；共 {len(notes)} 則。數字來源：世界銀行 World Development Indicators、"
             "聯合國《The Sustainable Development Goals Report 2026》。標示「AI 推論」的內容未經資料查證。", ""]
    for g in list(range(1, 18)) + [GENERAL]:
        group = [n for n in notes if n.sdg == g]
        if not group:
            continue
        lines += [f"## {'綜合' if g == GENERAL else f'SDG {g} {goal_names.get(g, '')}'}", ""]
        for n in group:
            lines += [f"### {NOTE_TYPES[n.type]}｜{n.title}", "", f"*{n.created}*" + (f"｜{n.checked}" if n.checked else ""), ""]
            if n.text:
                lines += [n.text, ""]
            if n.type == "data":
                unit = n.data.get("unit", "")
                rows = data_summary_rows(n)
                if rows:
                    lines += ["| 國家 | 最新年份 | 最新值 | 近 5 年變化 |", "|---|---|---|---|"]
                    for r in rows:
                        ch = r["change"]
                        chg = (f"{'+' if ch['diff'] >= 0 else '-'}{_fmt(abs(ch['diff']))}（{ch['base_year']}→{ch['last_year']}）"
                               if ch else "—")
                        lines.append(f"| {r['country']} | {r['year']} | {_fmt(r['value'])}{unit} | {chg} |")
                    lines.append("")
                meta = [x for x in [n.data.get("indicator"), f"世界銀行指標 {n.data['code']}" if n.data.get("code") else ""] if x]
                if meta:
                    lines += ["來源：" + "｜".join(meta), ""]
            if n.sources:
                lines.append("參考來源：")
                for i, s in enumerate(n.sources, 1):
                    extra = "｜".join(x for x in [s.kind, f"p.{s.page}" if s.page else "", s.url] if x)
                    lines.append(f"{i}. {s.title}" + (f"（{extra}）" if extra else ""))
                lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def to_json(notes: list[Note]) -> str:
    return NotesFile(notes=notes).model_dump_json(indent=1)


def from_json(text: str | bytes) -> list[Note]:
    """匯入之前下載的 JSON。格式不對時丟出 ValueError（訊息給使用者看），不會讓網站壞掉。"""
    try:
        if isinstance(text, bytes):
            text = text.decode("utf-8")
        return NotesFile.model_validate_json(text).notes
    except (ValidationError, ValueError, UnicodeDecodeError) as e:
        raise ValueError("檔案格式不對：請上傳從「我的永續筆記」下載的 JSON 檔。") from e


def merge(notes: list[Note], incoming: list[Note]) -> tuple[list[Note], int]:
    """匯入時合併：已存在的（id 相同）略過。回傳 (新清單, 新增則數)。"""
    added = 0
    for n in incoming:
        notes, ok = add(notes, n)
        added += ok
    return notes, added
