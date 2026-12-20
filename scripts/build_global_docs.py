"""知識庫全球篇：從 2026 SDG 報告每個 SDG 的頁面，用 Gemini 整理成 4 篇中文短文
（全球現況／落後地區或族群／離 2030 還差多少／報告建議），每句附頁碼。

每一句的數字都用 check_numbers（含億萬換算、分數、中文數字檢查）對照本章原文：
單位換算錯誤且原文只有一種單位時依原文自動更正；其他對不上的句子直接刪掉。
document_type 標「AI 整理摘要（數字已對照原文）」。

報告每頁原文存成 data/kb/report_pages.json（數字對照與離線測試用）。
用法（需要 GEMINI_API_KEY）：python scripts/build_global_docs.py [SDG 編號…]
"""
import json
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sdg import config, kb  # noqa: E402
from sdg.llm import LLM  # noqa: E402

if config.KB_REPORT_PAGES_FILE.exists():
    pages = json.loads(config.KB_REPORT_PAGES_FILE.read_text(encoding="utf-8"))
else:
    if config.REPORT_PDF.exists():
        pdf = config.REPORT_PDF.read_bytes()
    else:
        print(f"下載 {config.REPORT_URL}")
        r = requests.get(config.REPORT_URL, timeout=180)
        r.raise_for_status()
        pdf = r.content
    pages = kb.report_pages(pdf)
    config.KB_REPORT_PAGES_FILE.parent.mkdir(parents=True, exist_ok=True)
    config.KB_REPORT_PAGES_FILE.write_text(json.dumps(pages, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"報告原文 {len(pages)} 頁 → {config.KB_REPORT_PAGES_FILE}")

llm = LLM()
goals = {g["sdg"]: g for g in config.load_goals()}
only = [int(a) for a in sys.argv[1:]] or list(goals)
new, total_kept, total_dropped, total_fixed = [], 0, 0, 0
for n in only:
    docs, log = kb.make_global_docs(llm, goals[n], pages)
    new += docs
    total_kept += log["kept"]
    total_dropped += len(log["dropped"])
    total_fixed += len(log["fixes"])
    print(f"SDG {n:>2}：{len(docs)} 篇，保留 {log['kept']} 句，刪掉 {len(log['dropped'])} 句，自動更正 {log['fixes'] or '無'}")
    for d in log["dropped"]:
        print(f"      ✗ [{d['type']}] {d['text'][:55]}… → {'；'.join(d['problems'])}")

redo = {f"G{n:02d}-" for n in only}
docs = kb.merge_documents(kb.load_documents(), new, replace=lambda d: d["doc_id"][:4] in redo)
problems = kb.validate_documents(docs)
if problems:
    sys.exit("文件格式有問題：\n" + "\n".join(problems))
kb.save_documents(docs)
print(f"\n全球篇 {len(new)} 篇（保留 {total_kept} 句、刪掉 {total_dropped} 句、自動更正 {total_fixed} 處）→ {config.KB_DOCS_FILE}；全部文件 {len(docs)} 篇")
