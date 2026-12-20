"""知識庫國家篇：用 data/snapshot 的世界銀行資料，以文字範本產生「某國 × 某 SDG」概況。不用 LLM。

國家清單在 data/kb/countries.json。每篇包含：最新值與年份、近 5 年變化（程式計算）、越高越好或越低越好。
（SDSN 評等尚未加入本專案，之後加入時在 country_doc_text 補一句即可。）

用法：python scripts/build_country_docs.py
"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sdg import config, data, kb  # noqa: E402

meta = data.snapshot_meta(config.SNAPSHOT_DIR)
if meta is None:
    sys.exit("找不到快照 data/snapshot/meta.json，請先跑 scripts/snapshot.py")
countries = kb.load_countries()
years = tuple(meta["years"])
new = []
for g in config.load_goals():
    code = meta["indicators"].get(str(g["sdg"]))
    snap_date = meta.get("dates", {}).get(str(g["sdg"]), meta["date"])
    df = pd.read_csv(config.SNAPSHOT_DIR / f"{code}.csv", dtype={"iso3": str}) if code else pd.DataFrame(columns=["iso3", "year", "value"])
    for iso3, info in countries.items():
        series = df[df["iso3"] == iso3]
        new.append(kb.make_country_doc(iso3, info["zh"], g, code, series, snap_date, years))

docs = kb.merge_documents(kb.load_documents(), new, replace=lambda d: d["metadata"]["type"] == "國家概況")
problems = kb.validate_documents(docs)
if problems:
    sys.exit("文件格式有問題：\n" + "\n".join(problems))
kb.save_documents(docs)
no_data = [d["doc_id"] for d in new if "沒有" in d["text"] and "數值" in d["text"]]
print(f"國家篇 {len(new)} 篇（{len(countries)} 國 × 17 SDG）→ {config.KB_DOCS_FILE}；全部文件 {len(docs)} 篇")
print(f"其中沒有資料的：{no_data or '無'}")
