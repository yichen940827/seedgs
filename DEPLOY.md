# 部署步驟（約 30 分鐘）

## 推薦做法：交給 Claude Code 跑測試與上傳

把這個資料夾解壓縮，在資料夾裡打開 Claude Code，貼上：

```
請先讀 CLAUDE.md。這是我的期末專案 SeeDGs，程式已寫好但還沒連網測試過。請依序：
1. 安裝 requirements.txt，跑 python -m pytest tests -q
2. 跑 python scripts/check_indicators.py，有抓不到資料的指標就到世界銀行找替代代碼，改 data/sdg_indicators.json
3. 我會給你 GEMINI_API_KEY，請用環境變數設定（不要寫進任何檔案），跑 python scripts/build_index.py 建立 RAG 索引；
   如果聯合國報告網址失效，幫我找最新版 SDG Report 的 PDF 網址，更新 sdg/config.py 的 REPORT_URL 與 REPORT_TITLE
4. 用 streamlit run app.py 在本機開起來，我會測試
5. 建立 GitHub repo「seedgs」並推上去（確認 .streamlit/secrets.toml 沒有被上傳）
每一步遇到錯誤先告訴我原因和你打算怎麼改。
```

> 過程中請截圖（錯誤訊息、Claude Code 怎麼修），簡報的「調整與引導過程」會用到。

---

## 步驟 1：申請 Gemini 金鑰（免費）
1. 到 Google AI Studio（aistudio.google.com）用 Google 帳號登入
2. 點「Get API key」→「Create API key」，複製起來
3. **不要**把金鑰貼進任何程式檔或 GitHub

## 步驟 2：上傳到 GitHub
（用 Claude Code 推送的話可跳過）
1. GitHub 建立新的 Public repo，名稱 `seedgs`
2. 「uploading an existing file」→ 把資料夾內所有檔案和資料夾拖進去 → Commit
3. 確認 `data/rag_index.json` 有上傳（如果已經在本機建好）

## 步驟 3：部署到 Streamlit Community Cloud
1. 到 share.streamlit.io，用 GitHub 帳號登入
2. 「Create app」→ 選 repo `seedgs`、branch `main`、Main file `app.py`
3. App URL 可以自訂，例如 `seedgs`（網址會是 seedgs.streamlit.app）
4. 打開「Advanced settings」→ Python version 選 **3.12**（已測試的版本），Secrets 貼上：
   ```
   GEMINI_API_KEY = "你的金鑰"
   GROQ_API_KEY = "你的 Groq 金鑰"   # 備援：Gemini 額度用完時自動改用 Groq openai/gpt-oss-120b
   ```
5. Deploy，等 2–3 分鐘

## 步驟 4：上線後檢查
- 「數據對照」分頁：輸入「台灣跟北歐國家比再生能源」，確認有圖和 AI 重點
- 「報告怎麼說」分頁：知識庫（`data/kb/documents.json`、`data/kb/index.json`）要一起上傳；
  如果顯示「知識庫無法使用」，表示文件和索引不一致，在本機跑 `python scripts/build_kb_index.py` 後重新上傳 `data/kb/index.json`。
- 依 TESTS.md 跑 10 題測試並截圖

## 常見問題
| 症狀 | 處理 |
|---|---|
| AI 功能未啟用 | Secrets 沒設定或金鑰貼錯；改完到 App 選單按「Reboot」 |
| 429 / RESOURCE_EXHAUSTED | 有設定 GROQ_API_KEY 時會自動改用 Groq（狀態列會顯示）；沒有設定時，每分鐘次數用完等一分鐘、每日額度用完等到台灣時間 16:00 重置 |
| 模型找不到（404 model not found） | 在 Secrets 加一行 `GEMINI_MODEL = "目前可用的 flash 模型名稱"` |
| 建立知識庫失敗：下載 PDF 錯誤 | 手動下載聯合國報告 PDF，存成 `data/sdg_report.pdf` 上傳 |
| 某個 SDG 沒有圖 | 跑 `scripts/check_indicators.py`，更換該 SDG 的指標代碼 |
| 世界銀行 API 502 | 網站會自動改用 `data/snapshot/` 的快照；API 恢復後跑 `scripts/snapshot.py` 更新 |
