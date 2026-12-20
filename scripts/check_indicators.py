"""連網檢查：17 項 SDG 的指標代碼是否都抓得到資料。

用法（在專案資料夾）：python scripts/check_indicators.py            （連網檢查）
                     python scripts/check_indicators.py --snapshot （檢查本機快照 data/snapshot/）
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sdg import config, data  # noqa: E402

TEST_COUNTRIES = ["USA", "DEU", "JPN", "KOR"]

USE_SNAPSHOT = "--snapshot" in sys.argv

if USE_SNAPSHOT:
    meta = data.snapshot_meta(config.SNAPSHOT_DIR)
    if meta is None:
        sys.exit("找不到快照 data/snapshot/meta.json")
    print(f"檢查本機快照（快照日期 {meta['date']}）\n")
    ok = True
    for g in config.load_goals():
        df, code, _ = data.load_snapshot_goal(g, TEST_COUNTRIES, 2000, 2024, config.SNAPSHOT_DIR)
        if code is None:
            ok = False
            print(f"❌ SDG {g['sdg']:>2} {g['name']}：快照中沒有資料 {g['indicator']['candidates']}")
            continue
        n = df["value"].notna().sum()
        per = df.dropna(subset=["value"]).groupby("iso3")["year"].max().to_dict()
        src = "批次CSV" if str(g["sdg"]) in meta.get("sources", {}) else "API"
        print(f"✅ SDG {g['sdg']:>2} {g['name']}：{code}（{n} 筆，來源 {src}，各國最新年份 {per}）")
    print("\n全部通過" if ok else "\n快照有缺，請補齊")
    sys.exit(0 if ok else 1)

ok, down = True, []
for g in config.load_goals():
    try:
        # fetch_goal_data 會先試帶年份的請求，失敗再改抓全部年份後篩選
        df, code = data.fetch_goal_data(g, TEST_COUNTRIES, 2000, 2024)
    except data.WorldBankUnavailable as e:
        down.append(g["sdg"])
        print(f"⚠️ SDG {g['sdg']:>2} {g['name']}：世界銀行 API 無法連線，無法判斷（{str(e)[:120]}）")
        continue
    if code is None:
        ok = False
        print(f"❌ SDG {g['sdg']:>2} {g['name']}：所有候選代碼都沒有資料 {g['indicator']['candidates']}")
    else:
        n = df["value"].notna().sum()
        print(f"✅ SDG {g['sdg']:>2} {g['name']}：{code}（{n} 筆）")
if down:
    print(f"\n世界銀行 API 無法連線的 SDG：{down}，請稍後再跑一次")
print("\n全部通過" if ok and not down else ("\n有指標需要更換，請修改 data/sdg_indicators.json 的 candidates" if not ok else ""))
