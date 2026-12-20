"""重建知識庫向量索引 data/kb/index.json（gemini-embedding-001，文件用 RETRIEVAL_DOCUMENT）。

索引裡記錄 config：嵌入模型、維度、文件數、documents.json 的 SHA-256；網站載入時會檢查是否一致，
不一致（例如改了文件卻沒重建索引）會顯示錯誤，不會用錯的索引回答。
批次之間暫停 config.EMBED_PAUSE 秒（預設 32 秒），避免免費額度 429。

用法（需要 GEMINI_API_KEY）：python scripts/build_kb_index.py
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sdg import config, kb  # noqa: E402
from sdg.llm import LLM  # noqa: E402

docs = kb.load_documents()
problems = kb.validate_documents(docs)
if problems:
    sys.exit("文件格式有問題：\n" + "\n".join(problems))
llm = LLM()
index = kb.build_kb_index(docs, llm, progress=lambda p: print(f"\r嵌入中 {p:.0%}", end=""))
config.KB_INDEX_FILE.write_text(json.dumps(index), encoding="utf-8")
kb.load_kb_index()  # 立刻用載入檢查驗證一次
print(f"\n完成：{index['config']['n_docs']} 篇、{index['config']['dim']} 維、{index['config']['embed_model']}"
      f"，SHA-256 {index['config']['documents_sha256'][:12]}… → {config.KB_INDEX_FILE}")
