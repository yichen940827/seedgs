"""世界銀行 API 無法連線時的替代方案：用世界銀行網站的批次下載（每個指標的「Download CSV」）補進快照。

下載網址（每個指標一個 zip）：https://api.worldbank.org/v2/en/indicator/<指標代碼>?downloadformat=csv
用法（在專案資料夾）：
  python scripts/snapshot_from_csv.py 下載的zip或csv [更多檔案…]
輸出格式與 scripts/snapshot.py 相同：data/snapshot/<指標代碼>.csv，並合併更新 meta.json。
需要先有 data/snapshot/countries.csv（由 scripts/snapshot.py 產生）。
"""
import datetime as dt
import json
import re
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sdg import config, data  # noqa: E402

START, END = config.DEFAULT_YEARS
out = config.SNAPSHOT_DIR
countries = data.load_snapshot_countries(out)
if countries is None:
    sys.exit("找不到 data/snapshot/countries.csv，請先在國家清單 API 可用時跑一次 scripts/snapshot.py")
names = dict(zip(countries["iso3"], countries["name"]))

# 指標代碼 → 使用它的 SDG（只接受設定檔 candidates 裡的代碼）
code_to_sdg = {c: g["sdg"] for g in config.load_goals() for c in g["indicator"]["candidates"]}


def read_csv_text(path: Path) -> tuple[str, str]:
    """回傳 (指標代碼, CSV 文字)。zip 只讀主資料檔 API_<代碼>_...csv，不解壓到磁碟。"""
    if path.suffix == ".zip":
        with zipfile.ZipFile(path) as z:
            member = next(n for n in z.namelist() if n.startswith("API_") and n.endswith(".csv"))
            text = z.read(member).decode("utf-8-sig")
    else:
        member, text = path.name, path.read_text(encoding="utf-8-sig")
    m = re.match(r"API_(.+?)_DS2", Path(member).name)
    if not m:
        raise ValueError(f"{path.name}：檔名不是世界銀行批次下載格式（API_<代碼>_DS2_...）")
    return m.group(1), text


meta = data.snapshot_meta(out) or {}
indicators, dates, sources = meta.get("indicators", {}), meta.get("dates", {}), meta.get("sources", {})
today = dt.date.today().isoformat()
for arg in sys.argv[1:]:
    code, text = read_csv_text(Path(arg))
    if code not in code_to_sdg:
        print(f"⚠️ {code}：不在 data/sdg_indicators.json 的 candidates 中，略過")
        continue
    df, updated = data.parse_bulk_csv(text, code, names, START, END)
    sdg = str(code_to_sdg[code])
    if not df["value"].notna().any():
        print(f"❌ SDG {sdg:>2} {code}：檔案中 {START}–{END} 年沒有資料")
        continue
    df.to_csv(out / f"{code}.csv", index=False)  # 缺值存成空白，不補值
    indicators[sdg], dates[sdg] = code, today
    sources[sdg] = f"World Bank bulk CSV download (Last Updated {updated})"
    print(f"✅ SDG {sdg:>2} {code}：{df['value'].notna().sum()} 筆有值 / {len(df)} 列（世界銀行更新日 {updated}）")

meta.update({"date": min(dates.values()), "dates": dates, "years": [START, END],
             "indicators": dict(sorted(indicators.items(), key=lambda kv: int(kv[0]))), "sources": sources})
(out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
