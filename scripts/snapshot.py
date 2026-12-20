"""在世界銀行 API 能用時，把 17 個指標、所有國家、2000–2024 年的數據存成本機快照。
app 連不上 API 時會自動改用這份快照。快照檔要一起上傳 GitHub。

用法（在專案資料夾）：python scripts/snapshot.py
輸出：data/snapshot/<指標代碼>.csv、countries.csv、meta.json
"""
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sdg import config, data  # noqa: E402

START, END = config.DEFAULT_YEARS
out = config.SNAPSHOT_DIR
out.mkdir(parents=True, exist_ok=True)

countries = data.fetch_countries()
iso3 = set(countries["iso3"])
countries.to_csv(out / "countries.csv", index=False)
print(f"國家清單：{len(countries)} 國")

used, failed = {}, []
for g in config.load_goals():
    got = None
    for code in g["indicator"]["candidates"]:
        try:
            # 用 country/all 一次抓全部，再只留官方清單中的國家（排除區域與收入組別彙總）
            df = data.fetch_indicator(code, ["all"], START, END)
        except data.WorldBankUnavailable as e:
            print(f"⚠️ SDG {g['sdg']:>2} {code}：API 無法連線（{e}）")
            continue
        df = df[df["iso3"].isin(iso3)]
        if df["value"].notna().any():
            got = (code, df)
            break
        print(f"   SDG {g['sdg']:>2} {code}：沒有資料，試下一個候選")
    if got is None:
        failed.append(g["sdg"])
        print(f"❌ SDG {g['sdg']:>2} {g['name']}：沒有存到快照")
        continue
    code, df = got
    df[data.SNAPSHOT_COLUMNS].to_csv(out / f"{code}.csv", index=False)  # 缺值存成空白，不補值
    used[str(g["sdg"])] = code
    print(f"✅ SDG {g['sdg']:>2} {g['name']}：{code}（{df['value'].notna().sum()} 筆有值 / {len(df)} 列）")

if used:
    # 分次補齊時保留之前成功的 SDG（每個 SDG 記錄自己的快照日期）
    prev = data.snapshot_meta(out) or {}
    today = dt.date.today().isoformat()
    indicators = {**prev.get("indicators", {}), **used}
    dates = {**prev.get("dates", {}), **{k: today for k in used}}
    meta = {"date": min(dates.values()), "dates": dates, "years": [START, END], "indicators": indicators,
            "source": "World Bank World Development Indicators API"}
    (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
print("\n快照完成" if not failed else f"\n以下 SDG 沒有存到快照：{failed}（API 恢復後再跑一次）")
