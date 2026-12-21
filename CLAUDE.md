# 🌍 CLAUDE.md — SeeDGs 永續透鏡

> 🤖 給 AI 協作者（Claude Code 等）的專案說明與規則。**修改任何程式前，請先讀完這份文件。**

---

## 🎯 專案目的

讓要寫 SDGs 報告的大學生和一般大眾，**用一句話**就能：

1. 📊 看懂各國在 17 項 SDG 上的真實表現（世界銀行數據）
2. 💬 問聯合國《SDG 年度報告》怎麼說，每句話都附出處
3. 🗂️ 把有用的內容收進筆記，依 SDG 分類、匯出成報告草稿

一句話定位：**AI 負責理解、白話與檢索，程式負責把關。**

---

## 🛡️ 核心原則（不可違反）

| | 原則 | 怎麼做到 |
|---|---|---|
| 🔢 | **數字只來自資料，LLM 不准產生或計算數字** | 白話重點、知識庫全球篇、問答回答都要經過數字檢查（`check_numbers`／`source_problems`），對不上就重寫或刪除 |
| ✅ | **LLM 的輸出一律驗證** | 國家代碼比對世界銀行官方清單（`validate_parsed`）；回答裡的 `[doc_id]` 只能是這次取回的文件（`citation_check`） |
| 🙅 | **找不到就說找不到** | 證據不足時回答「目前資料沒有足夠資訊」，並說明缺什麼，絕不自行補答案 |
| 🕳️ | **缺值不補** | 圖表、數據色帶與 CSV 都保留缺值，標示「沒有資料」 |
| 💡 | **推論要標示清楚** | 「可能原因」一律標示「AI 推論、未經查證」，內容不准出現數字 |
| 🔑 | **金鑰不進程式碼** | 只放在 `.streamlit/secrets.toml`（已列入 .gitignore）或 Streamlit Cloud 的 Secrets；推上 GitHub 前先掃描 `AIza`、`AQ.`、`gsk_` |

---

## 🧭 網站功能（三個頁面，在頂部導覽列切換）

| 頁面 | 功能 |
|---|---|
| 📊 **數據透鏡** | 🔍「你想研究什麼？」一句話輸入 → LLM 解析國家與 SDG → 🎯 對焦條件卡（歧義讓使用者選）→ 深綠數據色帶＋折線圖 → 🤖 AI 解讀（重點摘要／可能原因）→ 資料表與 CSV |
| 💬 **永續問答室** | 三類推薦問題（🌏 全球趨勢、🏳️ 國家現況、⚖️ 國家比較）→ 檢索知識庫 3 篇 → 只根據文件回答、每句附來源標籤 → 引用與數字檢查 |
| 🗂️ **我的永續筆記** | 各處「📌 收進筆記」→ 依 17 個 SDG 分類、色塊篩選 → 下載 Markdown／JSON、匯入 JSON（只存在本次瀏覽） |

「關於與限制」放在右上角 ⋮ 選單（`st.set_page_config` 的 `menu_items`）。

---

## 🧠 使用的模型

| 模型 | 用途 |
|---|---|
| ✨ **Gemini 3.5 Flash-Lite**（主力） | 解析一句話（JSON 結構化輸出）、白話重點、可能原因、知識庫回答 |
| 🧲 **gemini-embedding-001** | 知識庫文件與問題的向量（768 維），中文問題直接嵌入（`KB_QUERY_MODE="zh"`） |
| 🛟 **Groq gpt-oss-120b → gpt-oss-20b**（備援） | Gemini 額度不足時依序接手，狀態列顯示實際使用的模型 |

- 模型名稱都寫在 `sdg/config.py`，**換模型只改設定檔，不要寫死在程式裡**。
- Groq 模型更新快，加新模型前先用 `models.list()` 確認還能用（`llama-3.3-70b-versatile` 已下架）。
- 免費額度：嵌入每分鐘 100 次、每天 1,000 次；每日額度在太平洋時間午夜重置（台灣時間 16:00，夏令時間期間為 15:00）。建索引時每批 50 段、間隔 32 秒。

---

## 📚 知識庫 v3（一篇一主題）

共 **238 篇**短文，存在 `data/kb/documents.json`：

- 🌏 **全球篇 68 篇**：聯合國《SDG 報告 2026》每個 SDG 整理成 4 篇（全球現況／落後地區與族群／離 2030 還差多少／報告建議）。由 Gemini 整理，**每句數字都對照報告原文，對不上的句子直接刪掉**。
- 🏳️ **國家篇 170 篇**：10 國（美日韓德法英中印瑞典澳）× 17 個 SDG，用世界銀行快照套文字範本產生，**不經過 LLM**。
- 🏷️ 每篇都有 metadata：`goal`、`type`、`country`、`page`、`source`、`source_url`。
- 🔒 `data/kb/index.json` 記錄模型、維度、文件數與 documents.json 的 **SHA-256**；文件改過卻沒重建索引，系統會拒絕載入。

---

## 🗂️ 專案結構

```
app.py                       🖥️ Streamlit 主程式（導覽列、三個頁面）
ui/theme.py                  🎨 設計規範（配色、SDG 官方 17 色、字型）與全站 CSS
ui/components.py             🧩 共用元件（Logo、跑馬燈、Hero、數據色帶、引用標籤、SDG 標籤）
sdg/config.py                ⚙️ 路徑、模型名稱、知識庫與檢索設定
sdg/data.py                  🌐 世界銀行 API（國家清單、指標）＋本機快照備援、批次 CSV 轉換
sdg/llm.py                   🤖 LLM 呼叫（Gemini＋Groq 備援）與所有驗證函式
sdg/kb.py                    📚 知識庫：全球篇／國家篇產生、索引、檢索、引用檢查、問答流程
sdg/notebook.py              🗂️ 筆記：新增（去重）、SDG 分類、Markdown／JSON 匯出匯入
sdg/report_qa.py             💡「可能原因」（get_reasons，數據透鏡仍在使用；檔案內其他函式是舊版問答）
sdg/rag.py                   📄 PDF 讀取與章節偵測（產生全球篇時使用）
data/sdg_indicators.json     📋 17 項 SDG 的代表指標、單位、越高越好或越低越好（改指標只改這裡）
data/snapshot/               💾 世界銀行數據快照（API 故障時使用；國家篇的資料來源）
data/kb/                     📚 documents.json、index.json、report_pages.json、countries.json
scripts/                     🛠️ 建資料與評估的腳本（見下方常用指令）
eval/                        📈 RAG 評估紀錄（rag_eval_v3.md 為目前版本）
tests/test_offline.py        🧪 離線測試（不呼叫任何 API）
```

🗄️ **舊版檔案**（網站已不使用，保留供對照，不要再修改）：`sdg/briefs.py`、`data/goal_briefs.json`、`data/rag_index.json`、`scripts/build_index.py`、`scripts/build_briefs.py`、`scripts/eval_rag_v2.py`。

---

## ⌨️ 常用指令

```bash
pip install -r requirements.txt          # Python 3.12
streamlit run app.py                     # 🖥️ 本機啟動網站 http://localhost:8501
python -m pytest tests -q                # 🧪 離線測試：任何修改後都必須全部通過

python scripts/check_indicators.py       # 確認 17 個指標都有資料（加 --snapshot 檢查本機快照）
python scripts/snapshot.py               # 世界銀行 API 可用時更新快照
python scripts/snapshot_from_csv.py      # API 故障時改用批次 CSV 補快照

python scripts/build_global_docs.py      # 🌏 產生全球篇（需要 GEMINI_API_KEY）
python scripts/build_country_docs.py     # 🏳️ 產生國家篇（不用 LLM）
python scripts/build_kb_index.py         # 🔒 重建索引：改過 documents.json 後一定要跑
python scripts/eval_rag.py               # 📈 知識庫評估 → eval/rag_eval_v3.md
```

---

## ✏️ 修改規則

- 📋 **換指標**：只改 `data/sdg_indicators.json`，不要把指標代碼寫死在程式裡。
- 🤖 **新增 LLM 功能**：同時新增對應的驗證函式和離線測試。
- 🎨 **改介面**：顏色、字型、CSS 集中在 `ui/theme.py`；定位元件用 `st.container(key="xxx")` 搭配 `.st-key-xxx`，不要依賴 Streamlit 內部 class 名稱。
- 🌈 **SDG 顏色**：一律用官方 17 色；黃、橙等淺色底配深色字（`text_on`）。
- 🧾 **AI 回答插進 HTML 前一定要 escape**（`html.escape`）。
- ⚡ **一般瀏覽不呼叫 LLM**：只有按按鈕或送出問題才呼叫；結果用 `st.cache_data` 快取。
- ♻️ **快取物件**：`st.cache_resource` 的 key 要包含程式檔的修改時間，避免留著改版前的舊物件。
- 🧪 **測試**：修改後跑 `pytest`，全部通過才能 commit。
- 🌿 **分支**：大改版在新分支開發，確認後才合併到 `main`（`main` 一推上去，Streamlit Cloud 的正式網站就會自動更新）。
- 🀄 **介面文字**一律用繁體中文、白話、簡短。

---

## 🚀 部署

- 平台：Streamlit Community Cloud（repo `yichen940827/seedgs`、分支 `main`、主程式 `app.py`、Python 3.12）
- Secrets 需要 `GEMINI_API_KEY` 和 `GROQ_API_KEY`
- 網站 12 小時沒人使用會休眠，打開時按喚醒按鈕等約 1 分鐘
- 詳細步驟見 `DEPLOY.md`

---

## ⚠️ 已知限制

- 🇹🇼 台灣不在世界銀行資料庫，查不到台灣的數據
- 📏 每個 SDG 只有 1 個代表指標
- 🏳️ 國家篇只有 10 國，其他國家只能用數據透鏡查
- 📝 筆記只存在本次瀏覽，離開前要下載
- 📌 頂部導覽列不會固定在畫面上方（捲動時會跟著捲走）
