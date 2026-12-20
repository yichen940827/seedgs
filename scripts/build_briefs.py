"""產生「本章重點卡」：17 個 SDG 章節各整理 3–4 點繁體中文重點（附頁碼），存成 data/goal_briefs.json。

每點的數字都用 check_numbers 比對該章英文原文中出現的數字（含億、萬換算），對不上的點要求重寫，仍不通過就刪掉。
網站直接讀這個檔案，不會每次呼叫 LLM。需要先建好 RAG 索引（data/rag_index.json）。

用法（需要 GEMINI_API_KEY）：python scripts/build_briefs.py [SDG 編號…] [--rounds N]
  不指定編號就全部 17 章；--rounds 為每章最多重寫輪數（預設 3）。新結果通過的點數比現有的少時保留現有版本。
"""
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sdg import briefs, config, rag  # noqa: E402
from sdg.llm import LLM  # noqa: E402

index = rag.load_index()
if index is None:
    sys.exit("找不到 data/rag_index.json，請先跑 scripts/build_index.py")
llm = LLM()
goals = {g["sdg"]: g for g in config.load_goals()}
args = sys.argv[1:]
rounds = 3
if "--rounds" in args:
    i = args.index("--rounds")
    rounds = int(args[i + 1])
    del args[i:i + 2]
only = [int(a) for a in args] or list(goals)

out = briefs.load_briefs() or {}
result = out.get("goals", {})
for n in only:
    label = f"SDG {n} {goals[n]['name']}（{goals[n]['en']}）"
    b = briefs.build_goal_brief(llm, index, n, label, max_rounds=rounds)
    for r in b["log"]:
        print(f"SDG {n:>2} 第 {r['round']} 輪：通過 {r['passed']} 點，退回 {len(r['rejected'])} 點")
        for bad in r["rejected"]:
            print(f"      ✗ {bad['text'][:60]}… → {'；'.join(bad['problems'])}")
    if len(b["points"]) < 3:
        print(f"⚠️ SDG {n}：只有 {len(b['points'])} 點通過檢查")
    old = result.get(str(n), {}).get("points", [])
    if len(b["points"]) < len(old):
        print(f"   SDG {n}：新結果 {len(b['points'])} 點少於現有 {len(old)} 點，保留現有版本")
        continue
    result[str(n)] = {"points": b["points"], "rounds": len(b["log"])}

out = {"source": config.REPORT_TITLE, "model": llm.chat_model, "generated": dt.date.today().isoformat(),
       "note": "每點數字已用 check_numbers 比對該章原文；頁碼為 PDF 頁碼",
       "goals": dict(sorted(result.items(), key=lambda kv: int(kv[0])))}
config.BRIEFS_FILE.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"\n完成：{len(out['goals'])} 章 → {config.BRIEFS_FILE}")
