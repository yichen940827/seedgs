"""知識庫 v3 評估：三種題型各 3 題，記錄取回文件與是否答對，存成 eval/rag_eval_<標籤>.md（預設 v3）。

1. 檢索比較（只嵌入、不回答）：中文直接嵌入 vs 翻成英文；有／沒有 metadata 優先 → 選效果好的設定
2. 完整問答（用 config.KB_QUERY_MODE 與 k）：記錄取回文件、引用檢查、數字檢查、是否答對

用法（需要 GEMINI_API_KEY）：python scripts/eval_rag.py [標籤] [--k N]
"""
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sdg import config, kb  # noqa: E402
from sdg.llm import LLM  # noqa: E402

# (題型, 問題, 預期文件)；answer：至少引用一篇預期文件；compare：預期文件都要引用；none：應回答資料不足
CASES = [
    ("answer", "日本的失業率現況如何？", {"JPN-08"}),
    ("answer", "全球電力普及率這幾年有進步嗎？", {"G07-status"}),
    ("answer", "哪些地區的極端貧窮最嚴重？", {"G01-gaps"}),
    ("compare", "日本和南韓的再生能源比例誰比較高？", {"JPN-07", "KOR-07"}),
    ("compare", "美國和德國的人均碳排放近 5 年變化如何？", {"USA-13", "DEU-13"}),
    ("compare", "瑞典的森林覆蓋率和全球森林面積的趨勢相比如何？", {"SWE-15", "G15-status"}),
    ("none", "政大附近哪家店最環保？", None),
    ("none", "台積電明年的股價會漲嗎？", None),
    ("none", "巴西的失業率是多少？", None),
]
TYPE_ZH = {"answer": "有答案", "compare": "跨文件／兩國比較", "none": "無答案"}
NOT_ENOUGH = "目前資料沒有足夠資訊"


def judge(kind, expect, res):
    ans, chk = res["answer"], res["check"]
    cited = set(chk["citation"]["cited"])
    if kind == "none":
        ok = (not ans.sufficient) and ans.answer.startswith(NOT_ENOUGH)
        return ok, "正確回答資料不足" if ok else "應回答資料不足卻回答了"
    need = expect if kind == "compare" else None
    hit = (need <= cited) if need else bool(expect & cited)
    ok = ans.sufficient and hit and chk["citation"]["ok"] and not chk["numbers"]
    if ok:
        return True, "答對：引用預期文件，引用與數字檢查通過"
    why = []
    if not ans.sufficient:
        why.append("回答資料不足")
    if not hit:
        why.append(f"沒有引用預期文件 {sorted((need or expect) - cited)}")
    if not chk["citation"]["ok"]:
        why.append("引用檢查沒過")
    if chk["numbers"]:
        why.append("數字檢查沒過")
    return False, "答錯：" + "、".join(why)


def main():
    args = sys.argv[1:]
    k = 4
    if "--k" in args:
        i = args.index("--k")
        k = int(args[i + 1])
        del args[i:i + 2]
    label = args[0] if args else "v3"
    llm, index = LLM(), kb.load_kb_index()
    goals, countries = config.load_goals(), kb.load_countries()

    # ---------------- 1. 檢索比較
    variants = [("zh", True), ("zh", False), ("en", True), ("en", False)]
    recall = {v: 0 for v in variants}
    n_with_expect = sum(1 for c in CASES if c[2])
    rows = []
    for kind, q, expect in CASES:
        m = kb.detect_mentions(q, goals, countries)
        vecs = {mode: kb.query_vector(llm, q, mode) for mode in ("zh", "en")}
        cells = []
        for mode, prio in variants:
            hits = kb.retrieve(index, vecs[mode][1], k, m["countries"] if prio else [], m["goals"] if prio else [])
            ids = [h["doc"]["doc_id"] for h in hits]
            got = expect is not None and expect <= set(ids)
            recall[(mode, prio)] += got
            cells.append(("✅ " if got else ("" if expect is None else "❌ ")) + "、".join(ids))
        rows.append((kind, q, m, vecs["en"][0], cells))
    best = max(variants, key=lambda v: (recall[v], v[0] == "zh", v[1]))  # 同分時選中文直接嵌入（少一次翻譯呼叫）

    lines = ["## 1. 檢索比較（top-k={}，只看檢索、不回答）".format(k), "",
             "預期文件全部出現在 top-k 才算 ✅（無答案題沒有預期文件）。", "",
             "| 題型 | 問題 | 偵測到的國家／SDG | 中文＋metadata 優先 | 中文、不分 metadata | 英文＋metadata 優先 | 英文、不分 metadata |",
             "|---|---|---|---|---|---|---|"]
    for kind, q, m, q_en, cells in rows:
        lines.append(f"| {TYPE_ZH[kind]} | {q}<br>英文：{q_en} | {m['countries'] or '—'}／{m['goals'] or '—'} | " + " | ".join(cells) + " |")
    lines += ["", "| 設定 | 預期文件全部取回 |", "|---|---|"]
    lines += [f"| {'中文直接嵌入' if v[0] == 'zh' else '翻成英文'}{'＋metadata 優先' if v[1] else '（不分 metadata）'} | "
              f"{recall[v]}/{n_with_expect} |" for v in variants]
    lines += ["", f"**選用：{'中文直接嵌入' if best[0] == 'zh' else '翻成英文'}＋{'metadata 優先' if best[1] else '不分 metadata'}**"
              f"（目前設定 config.KB_QUERY_MODE = \"{config.KB_QUERY_MODE}\"）", ""]

    # ---------------- 2. 完整問答
    mode = config.KB_QUERY_MODE
    lines += [f"## 2. 完整問答（{'中文直接嵌入' if mode == 'zh' else '翻成英文'}＋metadata 優先，top-k={k}）", ""]
    score = {t: [0, 0] for t in TYPE_ZH}
    for kind, q, expect in CASES:
        res = kb.ask(llm, index, q, k, goals, countries, mode=mode)
        ok, verdict = judge(kind, expect, res)
        score[kind][0] += ok
        score[kind][1] += 1
        ans, chk = res["answer"], res["check"]
        lines += [f"### {'✅' if ok else '❌'} [{TYPE_ZH[kind]}] {q}", "",
                  f"- 預期文件：{sorted(expect) if expect else '（應回答資料不足）'}",
                  f"- 偵測：國家 {res['mentions']['countries'] or '—'}，SDG {res['mentions']['goals'] or '—'}",
                  "- 取回文件：" + "、".join(f"{h['rank']}. {h['doc']['doc_id']}（{h['score']:.3f}{'，metadata 優先' if h['priority'] else ''}）"
                                         for h in res["hits"]),
                  f"- sufficient={ans.sufficient}；引用 {chk['citation']['cited']}；"
                  f"引用檢查 {'✅' if chk['citation']['ok'] else '⚠️ ' + str({k2: v for k2, v in chk['citation'].items() if k2 in ('unknown', 'uncited') and v})}；"
                  f"數字檢查 {'✅' if not chk['numbers'] else '⚠️ ' + '；'.join(chk['numbers'])}；生成 {res['tries']} 次",
                  "", "> " + ans.answer.replace("\n", "\n> ")]
        if ans.missing:
            lines += [">", f"> 缺少：{ans.missing}"]
        lines += ["", f"**判定：{verdict}**", ""]
        print(f"{'✅' if ok else '❌'} [{TYPE_ZH[kind]}] {q} → {[h['doc']['doc_id'] for h in res['hits']]}")

    total = sum(v[0] for v in score.values())
    head = [f"# 知識庫 v3 評估：{label}", "",
            f"- 時間：{dt.datetime.now():%Y-%m-%d %H:%M}",
            f"- 模型：{llm.chat_model}／{index['config']['embed_model']}（{index['config']['dim']} 維）",
            f"- 知識庫：{index['config']['n_docs']} 篇（documents.json SHA-256 {index['config']['documents_sha256'][:12]}…）",
            f"- **完整問答：{total}/{len(CASES)} 題答對**（" + "、".join(f"{TYPE_ZH[t]} {v[0]}/{v[1]}" for t, v in score.items()) + "）", ""]
    out = config.ROOT / "eval" / f"rag_eval_{label}.md"
    out.write_text("\n".join(head + lines), encoding="utf-8")
    print(f"\n檢索：" + "、".join(f"{v}={recall[v]}/{n_with_expect}" for v in variants) + f" → 選 {best}")
    print(f"問答：{total}/{len(CASES)}，已存到 {out}")


if __name__ == "__main__":
    main()
