"""（選用）在自己電腦上先建好 RAG 知識庫，再一起上傳 GitHub，部署後就不用在網頁上按「建立知識庫」。

用法：
  1. 設定金鑰：export GEMINI_API_KEY=你的金鑰   （Windows PowerShell：$env:GEMINI_API_KEY="你的金鑰"）
  2. （建議）把聯合國報告 PDF 下載到 data/sdg_report.pdf
  3. python scripts/build_index.py
"""
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sdg import config, rag  # noqa: E402
from sdg.llm import LLM  # noqa: E402

if config.REPORT_PDF.exists():
    pdf = config.REPORT_PDF.read_bytes()
else:
    print(f"下載 {config.REPORT_URL}")
    r = requests.get(config.REPORT_URL, timeout=180)
    r.raise_for_status()
    pdf = r.content

llm = LLM()
index = rag.build_index(pdf, llm, progress=lambda p: print(f"\r建立中 {p:.0%}", end=""))
rag.save_index(index)
goals = sorted({c["goal"] for c in index["chunks"]})
print(f"\n完成：{len(index['chunks'])} 個段落，涵蓋章節 {goals}（0 = 總覽）→ {config.RAG_INDEX_FILE}")
