"""共用介面元件（回傳 HTML 字串或直接畫出）。所有插入 HTML 的文字都先 escape，AI 回答也不例外。"""
from __future__ import annotations

import html
import re

from .theme import SDG_COLORS, SDG_SHORT, TOKENS, sdg_text_color, text_on

esc = html.escape


def logo_html() -> str:
    return "<div class='sd-logo'><span class='wheel'></span>SeeDGs 永續透鏡</div>"


def sdg_chip(n: int, name: str | None = None) -> str:
    """SDG 色塊標籤（文字顏色依對比規則）。"""
    label = f"{n} {esc(name)}" if name else f"SDG {n}"
    return f"<span class='sd-chip' style='background:{SDG_COLORS[n]};color:{text_on(n)}'>{label}</span>"


def sdg_dot(n: int) -> str:
    return f"<span class='sd-dot' style='background:{SDG_COLORS[n]}'></span>"


def marquee_html() -> str:
    """低調版 SDG 跑馬燈：白底細框標籤，左側 22px 官方色圓點內放編號（文字顏色照 text_on 對比規則）。"""
    chips = "".join(f"<span class='sd-mchip'><span class='num' style='background:{SDG_COLORS[n]};color:{text_on(n)}'>{n}</span>"
                    f"{esc(SDG_SHORT[n])}</span>" for n in range(1, 18))
    return (f"<div class='sd-marquee' aria-label='聯合國 17 項永續發展目標'>"
            f"<div class='track'>{chips}<span aria-hidden='true' style='display:contents'>{chips}</span></div></div>")


def count_badge(n: int) -> str:
    """導覽列的數量徽章：①–⑳，超過用括號。"""
    circled = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"
    return circled[n - 1] if 1 <= n <= 20 else f"({n})"


def hero_html(before: str, highlight: str, after: str, subtitle: str) -> str:
    return (f"<div class='sd-hero'><h1>{esc(before)}<span class='pill'>{esc(highlight)}</span>{esc(after)}</h1>"
            f"<p>{esc(subtitle)}</p></div>")


def section_html(icon: str, title: str, sub: str = "") -> str:
    return (f"<div class='sd-section'><span class='sd-icon'>{icon}</span><span>{esc(title)}"
            + (f"<br><span class='sd-muted' style='font-weight:400'>{esc(sub)}</span>" if sub else "") + "</span></div>")


def goal_title_html(n: int, name: str, indicator: str, unit: str, higher_is_better: bool) -> str:
    better = "越高越好 ↑" if higher_is_better else "越低越好 ↓"
    return (f"<div style='margin:8px 0 4px'>{sdg_chip(n, None)} "
            f"<span style='font-size:1.45rem;font-weight:600;color:{sdg_text_color(n)};letter-spacing:-0.02em'>{esc(name)}</span></div>"
            f"<div class='sd-muted'>{esc(indicator)}{'（' + esc(unit) + '）' if unit else ''}｜{better}</div>")


def fmt_num(v: float) -> str:
    return f"{v:,.2f}".rstrip("0").rstrip(".")


def data_band_html(cells: list[dict], unit: str, higher_is_better: bool) -> str:
    """深綠數據色帶。cells：[{name, year, value, change(None 或 five_year_change 結果)}]。
    漲跌顏色依「越高越好／越低越好」判斷變好或變差，不是單看正負。"""
    out = []
    for c in cells:
        if c.get("value") is None:
            out.append(f"<div class='cell'><div class='name'>{esc(c['name'])}</div><div class='val'>—</div>"
                       f"<div class='flat'>沒有資料</div><div class='yr'>&nbsp;</div></div>")
            continue
        ch = c.get("change")
        if ch and abs(ch["diff"]) > 1e-9:
            good = (ch["diff"] > 0) == higher_is_better
            arrow = "▲" if ch["diff"] > 0 else "▼"
            diff_unit = " 百分點" if unit == "%" else (f" {esc(unit)}" if unit else "")
            delta = (f"<div class='{'up' if good else 'down'}'>{arrow} {'+' if ch['diff'] > 0 else '-'}{fmt_num(abs(ch['diff']))}"
                     f"{diff_unit}　近 5 年{'改善' if good else '退步'}</div>")
        elif ch:
            delta = "<div class='flat'>近 5 年持平</div>"
        else:
            delta = "<div class='flat'>前 5 年沒有可比較的資料</div>"
        unit_html = esc(unit) if unit == "%" else (f"<span style='font-size:.9rem'> {esc(unit)}</span>" if unit else "")
        out.append(f"<div class='cell'><div class='name'>{esc(c['name'])}</div><div class='val'>{fmt_num(c['value'])}{unit_html}</div>"
                   f"{delta}<div class='yr'>{c['year']} 年資料</div></div>")
    return f"<div class='sd-band'><div class='row'>{''.join(out)}</div></div>"


CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩"
_CITE = re.compile(r"\s*\[([A-Z]{1,3}\d{0,2}-[0-9a-z]+)\]")


def cite_label(doc: dict) -> str:
    m = doc["metadata"]
    if m["type"] == "國家概況":
        return f"世界銀行・{m['title'].split(' × ')[0]}"
    page = m.get("page")
    first = page[0] if isinstance(page, list) and page else page
    return f"聯合國報告 p.{first}" if first else "聯合國報告"


def answer_with_pills(answer: str, docs_by_id: dict) -> tuple[str, list[dict]]:
    """把 [doc_id] 換成小膠囊「① 聯合國報告 p.28」。回傳 (HTML, 依出現順序的引用文件)。原始 doc_id 不顯示。"""
    order: list[str] = []
    for d in _CITE.findall(answer):
        if d in docs_by_id and d not in order:
            order.append(d)
    num = {d: CIRCLED[i] if i < len(CIRCLED) else str(i + 1) for i, d in enumerate(order)}
    pieces, last = [], 0
    for m in _CITE.finditer(answer):
        pieces.append(esc(answer[last:m.start()]))
        d = m.group(1)
        if d in num:
            pieces.append(f"<span class='sd-cite' title='{esc(docs_by_id[d]['metadata']['title'])}'>"
                          f"{num[d]} {esc(cite_label(docs_by_id[d]))}</span>")
        last = m.end()
    pieces.append(esc(answer[last:]))
    return "".join(pieces).replace("\n", "<br>"), [docs_by_id[d] for d in order]


def plain_answer_text(answer: str, docs_by_id: dict) -> str:
    """存進筆記用的純文字版：[doc_id] → ①、②…"""
    order: list[str] = []
    for d in _CITE.findall(answer):
        if d in docs_by_id and d not in order:
            order.append(d)
    num = {d: CIRCLED[i] if i < len(CIRCLED) else f"({i + 1})" for i, d in enumerate(order)}
    return _CITE.sub(lambda m: num.get(m.group(1), ""), answer).strip()


def tip_html(text: str) -> str:
    return f"<div class='sd-tip'>{text}</div>"


__all__ = ["TOKENS"]
