# 🔍 SeeDGs 永續透鏡

**See ＋ SDGs：一句話看懂各國永續發展表現。**

寫 SDGs 報告時，數據散在世界銀行、聯合國等不同網站，聯合國報告動輒上百頁英文，問 AI 又不知道答案是真是假。SeeDGs 讓你：

1. **一句話輸入**：「台灣跟北歐國家比再生能源」→ 自動辨識國家與 SDG 目標（用世界銀行官方清單驗證）
2. **看對照圖**：17 項 SDG 各有代表指標，數據直接來自世界銀行 API
3. **讀白話重點**：AI 只能使用圖表上的數字，寫完自動檢查，出現來源以外的數字就重新生成
4. **追問為什麼**：中文提問 → 翻成英文 → 在聯合國 SDG 報告對應章節中檢索 → 中文回答附頁碼；找不到就說找不到
5. **下載 CSV**：資料直接帶走做報告

## 技術
Streamlit｜Google Gemini（結構化輸出、文字生成、嵌入）｜世界銀行 World Development Indicators API｜pypdf＋NumPy 向量檢索（RAG）

## 本機執行
```bash
pip install -r requirements.txt
cp .streamlit/secrets.toml.example .streamlit/secrets.toml   # 填入 GEMINI_API_KEY
streamlit run app.py
```
部署步驟見 [DEPLOY.md](DEPLOY.md)，測試清單見 [TESTS.md](TESTS.md)，AI 協作規則見 [CLAUDE.md](CLAUDE.md)。

## 限制
台灣不在世界銀行資料庫中，目前無法顯示台灣數據；每項 SDG 目前 1 個代表指標；知識庫目前只有一份聯合國年度報告。
