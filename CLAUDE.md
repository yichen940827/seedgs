# CLAUDE.md — SeeDGs 永續透鏡

> 給 AI 協作者（Claude Code 等）的規則。修改前先讀完。

## 專案目的
讓要寫 SDGs 報告的大學生，用一句話輸入國家與主題，就能看到各國 SDG 指標對照圖、AI 白話重點，並追問「為什麼」得到附頁碼的聯合國報告出處。

## 核心原則（不可違反）
1. **數字只來自世界銀行 API 或聯合國報告原文**：LLM 不可產生或計算數字。白話重點、知識庫全球篇與問答回答都必須經過數字檢查（`check_numbers`／`source_problems`）。
2. **LLM 的輸出一律驗證**：國家代碼用世界銀行官方清單驗證（`validate_parsed`）；知識庫回答的 [doc_id] 只能是這次取回的文件（`citation_check`）。
3. **找不到就說找不到**：證據不足時回答「目前資料沒有足夠資訊」並說明缺什麼。
4. **缺值不補**：圖表與 CSV 保留缺值。
5. **金鑰不進程式碼**：只放在 Streamlit secrets 或環境變數。

## 結構
```
app.py                     Streamlit 介面（三個分頁：數據對照、報告怎麼說、關於與限制）
sdg/config.py              路徑、模型名稱、指標設定檔讀取、知識庫設定（KB_QUERY_MODE、KB_TOP_K）
sdg/data.py                世界銀行 API（國家清單、指標數據）＋本機快照備援、批次 CSV 轉換
sdg/llm.py                 Gemini 呼叫＋驗證函式（check_numbers、單位換算／分數／中文數字檢查、知識庫 prompt）
sdg/kb.py                  知識庫 v3：全球篇／國家篇產生、索引（含 SHA-256 檢查）、檢索、引用檢查、問答流程
sdg/rag.py                 PDF 讀取、章節偵測（全球篇用）；舊版切段索引
data/sdg_indicators.json   17 項 SDG 的代表指標與關鍵字（改指標只改這裡）
data/snapshot/             世界銀行數據快照（API 無法連線時使用；國家篇的資料來源）
data/kb/documents.json     知識庫文件（全球篇 G07-status 等、國家篇 JPN-08 等）
data/kb/index.json         知識庫向量索引（記錄模型、維度、文件數、documents.json 的 SHA-256）
data/kb/report_pages.json  2026 SDG 報告每頁原文（全球篇數字對照與離線測試用）
data/kb/countries.json     國家篇涵蓋的國家與別名
scripts/                   snapshot.py、snapshot_from_csv.py、check_indicators.py、
                           build_global_docs.py、build_country_docs.py、build_kb_index.py、eval_rag.py
eval/                      RAG 評估紀錄（rag_eval_v3.md 為目前版本）
tests/test_offline.py      離線測試
```
舊版（網站已不使用，保留供對照）：sdg/briefs.py、sdg/report_qa.py、data/goal_briefs.json、data/rag_index.json、
scripts/build_index.py、scripts/build_briefs.py、scripts/eval_rag_v2.py。

## 常用指令
```
pip install -r requirements.txt
python -m pytest tests -q              # 離線測試，修改後必須全部通過
python scripts/check_indicators.py     # 確認 17 個指標代碼都有資料（--snapshot 檢查本機快照）
python scripts/snapshot.py             # API 可用時更新數據快照
python scripts/build_global_docs.py    # 知識庫全球篇（需要 GEMINI_API_KEY）
python scripts/build_country_docs.py   # 知識庫國家篇（不用 LLM）
python scripts/build_kb_index.py       # 重建知識庫索引（改過 documents.json 後必跑）
python scripts/eval_rag.py             # 知識庫評估 → eval/rag_eval_v3.md
streamlit run app.py
```

## 修改規則
- 新增或更換指標：只改 `data/sdg_indicators.json`，不要把代碼寫死在程式裡。
- 新增 LLM 功能：同時新增對應的驗證函式與離線測試。
- 介面文字使用繁體中文。
