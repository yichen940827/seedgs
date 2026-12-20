# 知識庫 v3 評估：v3

- 時間：2026-12-20 21:58
- 模型：gemini-3.5-flash-lite／gemini-embedding-001（768 維）
- 知識庫：238 篇（documents.json SHA-256 363275d81f80…）
- **完整問答：9/9 題答對**（有答案 3/3、跨文件／兩國比較 3/3、無答案 3/3）

## 1. 檢索比較（top-k=4，只看檢索、不回答）

預期文件全部出現在 top-k 才算 ✅（無答案題沒有預期文件）。

| 題型 | 問題 | 偵測到的國家／SDG | 中文＋metadata 優先 | 中文、不分 metadata | 英文＋metadata 優先 | 英文、不分 metadata |
|---|---|---|---|---|---|---|
| 有答案 | 日本的失業率現況如何？<br>英文：Japan unemployment rate SDG 8 | ['JPN']／[8] | ✅ JPN-08、G08-status、G08-2030、G08-gaps | ✅ JPN-08、DEU-08、GBR-08、USA-08 | ✅ JPN-08、G08-status、G08-2030、G08-actions | ✅ JPN-08、DEU-08、KOR-08、G08-status |
| 有答案 | 全球電力普及率這幾年有進步嗎？<br>英文：UN SDG 7 global electricity access progress statistics | —／[7] | ✅ G07-status、G07-2030、G07-gaps、G07-actions | ✅ G07-status、G07-2030、G07-gaps、G04-status | ✅ G07-status、G07-2030、G07-gaps、G07-actions | ✅ G07-status、G07-2030、G07-gaps、G07-actions |
| 有答案 | 哪些地區的極端貧窮最嚴重？<br>英文：regions with highest extreme poverty SDG 1 | —／[1] | ✅ G01-gaps、G01-status、USA-01、G01-2030 | ✅ G01-gaps、G01-status、USA-01、G01-2030 | ✅ G01-gaps、G01-status、G01-2030、AUS-01 | ✅ G01-gaps、G01-status、G01-2030、AUS-01 |
| 跨文件／兩國比較 | 日本和南韓的再生能源比例誰比較高？<br>英文：Japan South Korea renewable energy share comparison | ['JPN', 'KOR']／[7] | ✅ KOR-07、JPN-07、G07-status、G07-gaps | ✅ KOR-07、JPN-07、KOR-12、DEU-07 | ✅ KOR-07、JPN-07、G07-status、G07-actions | ✅ KOR-07、JPN-07、KOR-12、JPN-12 |
| 跨文件／兩國比較 | 美國和德國的人均碳排放近 5 年變化如何？<br>英文：per capita carbon emissions USA Germany last 5 years | ['USA', 'DEU']／[13] | ✅ DEU-13、USA-13、G13-status、G13-2030 | ✅ DEU-13、USA-13、GBR-13、AUS-13 | ✅ DEU-13、USA-13、G13-status、G13-2030 | ✅ DEU-13、USA-13、FRA-13、JPN-13 |
| 跨文件／兩國比較 | 瑞典的森林覆蓋率和全球森林面積的趨勢相比如何？<br>英文：Sweden forest coverage trend compared to global forest area trend | ['SWE']／[15] | ✅ SWE-15、G15-gaps、G15-status、G15-actions | ❌ SWE-15、SWE-14、G15-gaps、SWE-13 | ✅ SWE-15、G15-gaps、G15-status、G15-actions | ❌ SWE-15、SWE-14、SWE-13、G15-gaps |
| 無答案 | 政大附近哪家店最環保？<br>英文：NCCU eco-friendly sustainable stores zero waste | —／— | CHN-15、KOR-15、KOR-12、USA-15 | CHN-15、KOR-15、KOR-12、USA-15 | G12-2030、G12-status、USA-15、CHN-15 | G12-2030、G12-status、USA-15、CHN-15 |
| 無答案 | 台積電明年的股價會漲嗎？<br>英文：UN Sustainable Development Goals TSMC stock price forecast | —／— | G17-status、G13-2030、G09-status、G07-actions | G17-status、G13-2030、G09-status、G07-actions | G17-status、G13-2030、USA-17、G09-status | G17-status、G13-2030、USA-17、G09-status |
| 無答案 | 巴西的失業率是多少？<br>英文：Brazil unemployment rate SDG | —／[8] | G08-status、DEU-08、KOR-08、CHN-08 | G08-status、DEU-08、KOR-08、CHN-08 | DEU-08、G08-status、IND-08、CHN-08 | DEU-08、G08-status、IND-08、CHN-08 |

| 設定 | 預期文件全部取回 |
|---|---|
| 中文直接嵌入＋metadata 優先 | 6/6 |
| 中文直接嵌入（不分 metadata） | 5/6 |
| 翻成英文＋metadata 優先 | 6/6 |
| 翻成英文（不分 metadata） | 5/6 |

**選用：中文直接嵌入＋metadata 優先**（目前設定 config.KB_QUERY_MODE = "zh"）

## 2. 完整問答（中文直接嵌入＋metadata 優先，top-k=4）

### ✅ [有答案] 日本的失業率現況如何？

- 預期文件：['JPN-08']
- 偵測：國家 ['JPN']，SDG [8]
- 取回文件：1. JPN-08（0.734，metadata 優先）、2. G08-status（0.638，metadata 優先）、3. G08-2030（0.604，metadata 優先）、4. G08-gaps（0.596，metadata 優先）
- sufficient=True；引用 ['JPN-08']；引用檢查 ✅；數字檢查 ✅；生成 1 次

> 日本在 SDG 8「就業與經濟成長」的代表指標為失業率 [JPN-08]。根據 2024 年的最新資料，日本的失業率為 2.5% [JPN-08]。近 5 年（2019–2024 年）該指標從 2.35% 上升到 2.5%，變化 +0.15 個百分點 [JPN-08]。依此指標越低越好的標準來看，屬於退步 [JPN-08]。

**判定：答對：引用預期文件，引用與數字檢查通過**

### ✅ [有答案] 全球電力普及率這幾年有進步嗎？

- 預期文件：['G07-status']
- 偵測：國家 —，SDG [7]
- 取回文件：1. G07-status（0.751，metadata 優先）、2. G07-2030（0.725，metadata 優先）、3. G07-gaps（0.674，metadata 優先）、4. G07-actions（0.638，metadata 優先）
- sufficient=True；引用 ['G07-status']；引用檢查 ✅；數字檢查 ✅；生成 1 次

> 從2015年到2024年，全球電力普及率從87%增長到92% [G07-status]。這顯示全球電力普及率在這幾年間有所進步 [G07-status]。

**判定：答對：引用預期文件，引用與數字檢查通過**

### ✅ [有答案] 哪些地區的極端貧窮最嚴重？

- 預期文件：['G01-gaps']
- 偵測：國家 —，SDG [1]
- 取回文件：1. G01-gaps（0.753，metadata 優先）、2. G01-status（0.691，metadata 優先）、3. USA-01（0.665，metadata 優先）、4. G01-2030（0.665，metadata 優先）
- sufficient=True；引用 ['G01-gaps']；引用檢查 ✅；數字檢查 ✅；生成 1 次

> 在撒哈拉以南非洲、中東和北非以及大洋洲，極端貧窮問題仍然是嚴重的例外 [G01-gaps]。其中，撒哈拉以南非洲集中了全球 71 % 的極端貧窮人口 [G01-gaps]。此外，在內陸發展中國家和大洋洲，將近三分之一的就業人口生活在極端貧窮中 [G01-gaps]。年輕人的工作貧窮風險是成年人的兩倍以上，在撒哈拉以南非洲更有將近一半的就業青年生活在工作貧窮中 [G01-gaps]。

**判定：答對：引用預期文件，引用與數字檢查通過**

### ✅ [跨文件／兩國比較] 日本和南韓的再生能源比例誰比較高？

- 預期文件：['JPN-07', 'KOR-07']
- 偵測：國家 ['JPN', 'KOR']，SDG [7]
- 取回文件：1. KOR-07（0.723，metadata 優先）、2. JPN-07（0.696，metadata 優先）、3. G07-status（0.627，metadata 優先）、4. G07-gaps（0.602，metadata 優先）
- sufficient=True；引用 ['JPN-07', 'KOR-07']；引用檢查 ✅；數字檢查 ✅；生成 1 次

> 日本在SDG 7可負擔的潔淨能源代表指標「再生能源占最終能源消費比例」最新資料是2021年的8.8% [JPN-07]。南韓在同指標的最新資料則是2021年的3.6% [KOR-07]。因此，日本的再生能源比例較南韓高 [JPN-07][KOR-07]。

**判定：答對：引用預期文件，引用與數字檢查通過**

### ✅ [跨文件／兩國比較] 美國和德國的人均碳排放近 5 年變化如何？

- 預期文件：['DEU-13', 'USA-13']
- 偵測：國家 ['USA', 'DEU']，SDG [13]
- 取回文件：1. DEU-13（0.735，metadata 優先）、2. USA-13（0.711，metadata 優先）、3. G13-status（0.611，metadata 優先）、4. G13-2030（0.567，metadata 優先）
- sufficient=True；引用 ['DEU-13', 'USA-13']；引用檢查 ✅；數字檢查 ✅；生成 1 次

> 美國在近 5 年（2019–2024 年）的人均二氧化碳排放量從 15.04 噸 CO₂e下降到 13.62 噸 CO₂e，變化為 -1.42 噸 CO₂e [USA-13]。德國在近 5 年（2019–2024 年）的人均二氧化碳排放量從 8.38 噸 CO₂e下降到 6.94 噸 CO₂e，變化為 -1.44 噸 CO₂e [DEU-13]。由於此指標越低越好，兩國的表現皆屬於改善 [USA-13][DEU-13]。

**判定：答對：引用預期文件，引用與數字檢查通過**

### ✅ [跨文件／兩國比較] 瑞典的森林覆蓋率和全球森林面積的趨勢相比如何？

- 預期文件：['G15-status', 'SWE-15']
- 偵測：國家 ['SWE']，SDG [15]
- 取回文件：1. SWE-15（0.747，metadata 優先）、2. G15-gaps（0.653，metadata 優先）、3. G15-status（0.648，metadata 優先）、4. G15-actions（0.599，metadata 優先）
- sufficient=True；引用 ['G15-status', 'SWE-15']；引用檢查 ✅；數字檢查 ✅；生成 1 次

> 瑞典在 2024 年的森林覆蓋率為 68.59%，近 5 年從 68.61%下降到 68.59%，變化 -0.02 個百分點，屬於退步 [SWE-15]。全球森林面積從 1990 年佔地球土地的 33.3%下降至今日的 31.8%，過去 35 年間縮減了 2.031 億公頃 [G15-status]。兩者皆呈現下降或縮減的趨勢 [SWE-15][G15-status]。

**判定：答對：引用預期文件，引用與數字檢查通過**

### ✅ [無答案] 政大附近哪家店最環保？

- 預期文件：（應回答資料不足）
- 偵測：國家 —，SDG —
- 取回文件：1. CHN-15（0.568）、2. KOR-15（0.568）、3. KOR-12（0.560）、4. USA-15（0.557）
- sufficient=False；引用 []；引用檢查 ✅；數字檢查 ✅；生成 1 次

> 目前資料沒有足夠資訊回答這個問題。
>
> 缺少：知識庫中沒有關於政大附近店家環保程度的文件資料。

**判定：正確回答資料不足**

### ✅ [無答案] 台積電明年的股價會漲嗎？

- 預期文件：（應回答資料不足）
- 偵測：國家 —，SDG —
- 取回文件：1. G17-status（0.533）、2. G13-2030（0.525）、3. G09-status（0.519）、4. G07-actions（0.517）
- sufficient=False；引用 []；引用檢查 ✅；數字檢查 ✅；生成 1 次

> 目前資料沒有足夠資訊回答這個問題。
>
> 缺少：知識庫中沒有關於台積電股價預測的相關文件。

**判定：正確回答資料不足**

### ✅ [無答案] 巴西的失業率是多少？

- 預期文件：（應回答資料不足）
- 偵測：國家 —，SDG [8]
- 取回文件：1. G08-status（0.622，metadata 優先）、2. DEU-08（0.607，metadata 優先）、3. KOR-08（0.605，metadata 優先）、4. CHN-08（0.604，metadata 優先）
- sufficient=False；引用 []；引用檢查 ✅；數字檢查 ✅；生成 1 次

> 目前資料沒有足夠資訊回答這個問題。
>
> 缺少：知識庫沒有巴西的相關文件。

**判定：正確回答資料不足**
