"""「🌐 報告怎麼說」分頁的診斷：用固定題目跑網站同一套流程（sdg/report_qa.py），存成 eval/rag_eval_<標籤>.md。

A. 自由提問 6 題（原本的題目，走 ask_free；台積電股價題應拒答）
B. 四個問題按鈕 × 3 個 SDG（走 ask_chapter，只用該章回答）
C. 國家題：「為什麼日本失業率會減少？」（三段式：📊 數據／🌐 報告／💡 AI 推論）

（v2 舊版，評估舊的「報告怎麼說」流程 sdg/report_qa.py；網站已改用知識庫 v3）
用法（需要 GEMINI_API_KEY）：python scripts/eval_rag_v2.py [標籤，預設 v2] [--goal N]
  --goal N：A 組題目都當成使用者選了 SDG N（模擬沒切換 SDG 就發問）
"""
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sdg import config, data, rag, report_qa  # noqa: E402
from sdg.llm import LLM, forbidden_numbers  # noqa: E402

# A. (問題, 使用者選的 SDG, 預期頁碼；None = 應該拒答)
FREE_CASES = [
    ("為什麼還有很多人用不到電？", 7, {24, 25}),
    ("全球青年失業的狀況如何？", 8, {26, 27}),
    ("森林面積有在減少嗎？", 15, {40, 41}),
    ("女性在國會的比例有進步嗎？", 5, {20, 21}),
    ("極端貧窮人口有減少嗎？", 1, {10, 11}),
    ("台積電明年的股價會漲嗎？", 9, None),
]
BUTTON_GOALS = [3, 7, 13]  # B
COUNTRY_CASES = [("為什麼日本失業率會減少？", 7, 8, "JPN")]  # C. (問題, 選的 SDG, 應辨識出的 SDG, 國家)

GOALS = {g["sdg"]: g for g in config.load_goals()}


def fmt_hits(hits):
    return "、".join(f"p.{h['page']}(SDG {h['goal'] or '總覽'}, {h['score']:.3f})" for h in hits)


def get_data(goal_n, iso3s, years):
    """和網站相同：先 API，連不上改用快照。"""
    return data.load_goal_data(GOALS[goal_n], iso3s, *years, config.SNAPSHOT_DIR)


def answer_lines(res):
    ans = res["answer"]
    out = [f"- 英文查詢：`{res['query_en']}`",
           f"- 檢索（{'整份報告（改搜）' if res.get('widened') else f'SDG {res['goal']} 章節＋總覽'}）：{fmt_hits(res['hits'])}",
           f"- found：{ans.found}；引用頁碼：{ans.pages}；數字檢查：{'✅ 通過' if not ans.number_issues else '⚠️ ' + '；'.join(ans.number_issues)}"
           + (f"；🔧 自動更正 {ans.auto_fixes}" if ans.auto_fixes else "")]
    return out + ["", "> " + ans.answer.replace("\n", "\n> "), ""]


def main():
    args = sys.argv[1:]
    force_goal = None
    if "--goal" in args:
        j = args.index("--goal")
        force_goal = int(args[j + 1])
        del args[j:j + 2]
    label = args[0] if args else "v2"
    index, llm = rag.load_index(), LLM()
    valid = set(data.load_snapshot_countries(config.SNAPSHOT_DIR)["iso3"])
    chapter_pages = {g: {c["page"] for c in index["chunks"] if c["goal"] == g} for g in GOALS}
    lines, results = [], {"A": [0, 0], "B": [0, 0], "C": [0, 0]}

    def record(group, ok):
        results[group][0] += ok
        results[group][1] += 1
        return "✅" if ok else "❌"

    # ---------------- A. 自由提問
    lines += ["## A. 自由提問（ask_free）", ""]
    for q, goal, expect in FREE_CASES:
        goal = force_goal or goal
        res = report_qa.ask_free(llm, index, q, goal, valid, GOALS, get_data, config.DEFAULT_YEARS)
        ans = res["answer"]
        if expect is None:
            ok = not ans.found and (res["kind"] == "rag" or not res["reasons"]["relevant"])
            verdict = "正確拒答" + ("，且沒有 AI 推論" if res["kind"] == "country" else "") if ok else "應拒答卻回答了（或給了 AI 推論）"
        else:
            ok = ans.found and bool(set(ans.pages) & expect) and not ans.number_issues
            verdict = "找到並引用預期頁碼" if ok else "沒找到、沒引用預期頁碼或數字檢查沒過"
        lines += [f"### {record('A', ok)} {q}", "",
                  f"- 選擇的 SDG：{goal}；判斷為：{res['kind']}（SDG {res['goal']}）；預期頁碼：{sorted(expect) if expect else '應拒答'}"]
        lines += answer_lines(res)
        if res["kind"] == "country":
            lines += [f"- 💡 AI 推論 relevant={res['reasons']['relevant']}", ""]
        lines += [f"**判定：{verdict}**", ""]
        print(f"A {('✅' if ok else '❌')} {q}")

    # ---------------- B. 四個問題按鈕
    lines += ["## B. 四個問題按鈕（ask_chapter，只用該章）", ""]
    for g in BUTTON_GOALS:
        for bq in report_qa.BUTTON_QUESTIONS:
            q = report_qa.button_query(GOALS[g], bq)
            res = report_qa.ask_chapter(llm, index, g, q, guide=report_qa.BUTTON_GUIDES[bq])
            ans = res["answer"]
            ok = ans.found and bool(set(ans.pages) & chapter_pages[g]) and not ans.number_issues
            lines += [f"### {record('B', ok)} {q}", "", f"- 本章頁碼：{sorted(chapter_pages[g])}"]
            lines += answer_lines(res)
            lines += [f"**判定：{'找到並引用本章頁碼，數字檢查通過' if ok else '沒找到、沒引用本章頁碼或數字檢查沒過'}**", ""]
            print(f"B {('✅' if ok else '❌')} {q}")

    # ---------------- C. 國家題（三段式）
    lines += ["## C. 國家題（ask_free 三段式）", ""]
    for q, sel, want_goal, iso3 in COUNTRY_CASES:
        res = report_qa.ask_free(llm, index, q, sel, valid, GOALS, get_data, config.DEFAULT_YEARS)
        checks = {"判斷為國家題": res["kind"] == "country"}
        if res["kind"] == "country":
            s, r = res["stats"], res["reasons"]
            rows = [x for x in s["rows"] if x["iso3"] == iso3]
            reason_digits = [d for x in r["reasons"] + r["keywords"] for d in forbidden_numbers(x)]
            checks.update({
                f"辨識出 SDG {want_goal}（使用者選的是 SDG {sel}）": res["goal"] == want_goal,
                f"📊 有 {iso3} 的最早與最新數值": bool(rows),
                "🌐 有全球或區域內容並附頁碼": res["answer"].found and bool(res["answer"].pages),
                "🌐 註明「報告沒有分析…」": res["note"].startswith("報告沒有分析"),
                "🌐 回答數字檢查通過": not res["answer"].number_issues,
                "💡 2–4 點原因": r["relevant"] and 2 <= len(r["reasons"]) <= 4,
                "💡 沒有任何數字或年份": not reason_digits,
                "💡 2–3 個查證關鍵字": 2 <= len(r["keywords"]) <= 3,
            })
        ok = all(checks.values())
        lines += [f"### {record('C', ok)} {q}", "", f"- 選擇的 SDG：{sel}"]
        lines += [f"- {'✅' if v else '❌'} {k}" for k, v in checks.items()]
        if res["kind"] == "country":
            lines += ["", "**📊 數據怎麼說**（世界銀行，未經 AI）", "",
                      f"指標：{s['label']}（{s['code']}）" + (f"，使用 {s['snapshot_date']} 的快照資料" if s["snapshot_date"] else ""), ""]
            lines += [f"- {x['country']}：{x['first_year']} 年 {x['first_value']:.2f}{s['unit']} → "
                      f"{x['last_year']} 年 {x['last_value']:.2f}{s['unit']}（{data.trend_direction(x)}）" for x in s["rows"]]
            lines += ["", "**🌐 報告怎麼說**", ""] + answer_lines(res) + [f"*{res['note']}*", "",
                      f"**💡 可能的原因（AI 推論，未經查證）**（生成 {r['tries']} 次）", ""]
            lines += [f"- {x}" for x in r["reasons"]] + ["", "查證關鍵字：" + "、".join(f"`{k}`" for k in r["keywords"]), ""]
        print(f"C {('✅' if ok else '❌')} {q}")

    total = sum(v[0] for v in results.values()), sum(v[1] for v in results.values())
    head = [f"# 報告怎麼說 診斷：{label}", "",
            f"- 時間：{dt.datetime.now():%Y-%m-%d %H:%M}",
            f"- 模型：{llm.chat_model}／{llm.embed_model}；k={config.RAG_K}；總覽最多 {config.RAG_MAX_OVERVIEW} 段；"
            f"改搜門檻 {config.RAG_SWITCH_MARGIN}",
            f"- 索引：{index['source']}，{len(index['chunks'])} 段",
            f"- **結果：{total[0]}/{total[1]} 題通過**（A 自由提問 {results['A'][0]}/{results['A'][1]}、"
            f"B 按鈕 {results['B'][0]}/{results['B'][1]}、C 國家題 {results['C'][0]}/{results['C'][1]}）", ""]
    out = config.ROOT / "eval" / f"rag_eval_{label}.md"
    out.write_text("\n".join(head + lines), encoding="utf-8")
    print(f"\n通過 {total[0]}/{total[1]}（A {results['A'][0]}/{results['A'][1]}、B {results['B'][0]}/{results['B'][1]}、"
          f"C {results['C'][0]}/{results['C'][1]}），已存到 {out}")


if __name__ == "__main__":
    main()
