"""世界銀行 API：國家清單、指標數據。

API 文件：https://datahelpdesk.worldbank.org/knowledgebase/articles/889392
回傳格式為 [metadata, rows]。
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import requests

WB_BASE = "https://api.worldbank.org/v2"
TIMEOUT = 20


class WorldBankUnavailable(Exception):
    """世界銀行 API 暫時無法連線（5xx、連線錯誤、回應不是 JSON）。和「真的沒有資料」分開處理。"""


def _get(url: str, params: dict) -> list:
    """呼叫世界銀行 API，自動翻頁。

    - 連線失敗、HTTP 錯誤、回應不是 JSON → 丟出 WorldBankUnavailable
    - 世界銀行回傳錯誤訊息（例如指標代碼不存在）或沒有資料 → 回傳 []
    """
    params = {"format": "json", "per_page": 20000, **params}
    rows: list = []
    page = 1
    while True:
        try:
            # 第 1 頁不帶 page 參數：網址和以前一樣，世界銀行後端故障時仍可能命中 Cloudflare 快取
            r = requests.get(url, params=params if page == 1 else {**params, "page": page}, timeout=TIMEOUT)
            r.raise_for_status()
            payload = r.json()
        except (requests.RequestException, ValueError) as e:
            raise WorldBankUnavailable(f"{type(e).__name__}: {e}") from e
        # 錯誤時世界銀行會回 [{"message": [...]}]；沒資料時 payload[1] 是 None
        if not isinstance(payload, list) or len(payload) < 2 or payload[1] is None:
            return rows
        rows += payload[1]
        pages = int((payload[0] or {}).get("pages") or 1)
        if page >= pages:
            return rows
        page += 1


def parse_countries(rows: list) -> pd.DataFrame:
    """把世界銀行 /country 回應轉成國家表，排除「區域與收入組別」等彙總項目。"""
    records = []
    for row in rows:
        region = (row.get("region") or {}).get("value", "")
        if region == "Aggregates" or not row.get("iso2Code"):
            continue
        records.append({
            "iso3": row["id"],
            "name": row["name"],
            "region": region.strip(),
            "income": (row.get("incomeLevel") or {}).get("value", ""),
        })
    return pd.DataFrame(records).sort_values("name").reset_index(drop=True)


def fetch_countries() -> pd.DataFrame:
    return parse_countries(_get(f"{WB_BASE}/country", {}))


def parse_indicator(rows: list) -> pd.DataFrame:
    """把指標回應轉成長表：iso3, country, year, value（缺值保留為 NaN，不補值）。"""
    records = []
    for row in rows:
        records.append({
            "iso3": row.get("countryiso3code") or (row.get("country") or {}).get("id"),
            "country": (row.get("country") or {}).get("value"),
            "year": int(row["date"]),
            "value": row.get("value"),
            "indicator": (row.get("indicator") or {}).get("id"),
        })
    if not records:
        return pd.DataFrame(columns=["iso3", "country", "year", "value", "indicator"])
    df = pd.DataFrame(records)
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    return df.sort_values(["country", "year"]).reset_index(drop=True)


def fetch_indicator(code: str, iso3_list: list[str], start: int, end: int) -> pd.DataFrame:
    """先試帶年份的請求；失敗就改抓全部年份，再在程式裡篩選。兩種都失敗丟出 WorldBankUnavailable。"""
    if not iso3_list:
        return parse_indicator([])
    url = f"{WB_BASE}/country/{';'.join(iso3_list)}/indicator/{code}"
    try:
        return parse_indicator(_get(url, {"date": f"{start}:{end}"}))
    except WorldBankUnavailable:
        df = parse_indicator(_get(url, {}))
        return df[df["year"].between(start, end)].reset_index(drop=True)


def fetch_goal_data(goal: dict, iso3_list: list[str], start: int, end: int) -> tuple[pd.DataFrame, str | None]:
    """依設定檔的 candidates 順序嘗試，回傳第一個有資料的指標。

    所有候選都沒資料時：只要有任何一個是因為連不上，就丟出 WorldBankUnavailable（不能說成「沒有資料」）。
    """
    unavailable: list[str] = []
    for code in goal["indicator"]["candidates"]:
        try:
            df = fetch_indicator(code, iso3_list, start, end)
        except WorldBankUnavailable as e:
            unavailable.append(f"{code}（{e}）")
            continue
        if df["value"].notna().any():
            return df, code
    if unavailable:
        raise WorldBankUnavailable("；".join(unavailable))
    return parse_indicator([]), None


def coverage_note(df: pd.DataFrame) -> list[str]:
    """列出哪些國家完全沒資料、或最新資料年份較舊，供介面提醒。"""
    notes = []
    for country, g in df.groupby("country"):
        valid = g.dropna(subset=["value"])
        if valid.empty:
            notes.append(f"{country}：此期間沒有資料")
        else:
            notes.append(f"{country}：有資料的年份 {valid['year'].min()}–{valid['year'].max()}（共 {len(valid)} 年）")
    return notes


# ---------------------------------------------------------------- 本機快照（API 無法連線時的備援）
# 由 scripts/snapshot.py 產生：data/snapshot/<指標代碼>.csv、countries.csv、meta.json

SNAPSHOT_COLUMNS = ["iso3", "country", "year", "value", "indicator"]


def snapshot_meta(snapshot_dir: Path) -> dict | None:
    f = Path(snapshot_dir) / "meta.json"
    if not f.exists():
        return None
    return json.loads(f.read_text(encoding="utf-8"))


def load_snapshot_countries(snapshot_dir: Path) -> pd.DataFrame | None:
    f = Path(snapshot_dir) / "countries.csv"
    if not f.exists():
        return None
    return pd.read_csv(f, keep_default_na=False)  # 避免把納米比亞的 iso2「NA」讀成缺值


def load_snapshot_goal(goal: dict, iso3_list: list[str], start: int, end: int,
                       snapshot_dir: Path) -> tuple[pd.DataFrame, str | None, str | None]:
    """從快照讀取：依 candidates 順序找第一個有快照檔、且有資料的指標。回傳 (df, 代碼, 快照日期)。缺值保留。"""
    meta = snapshot_meta(snapshot_dir)
    if meta is None:
        return parse_indicator([]), None, None
    for code in goal["indicator"]["candidates"]:
        f = Path(snapshot_dir) / f"{code}.csv"
        if not f.exists():
            continue
        df = pd.read_csv(f, dtype={"iso3": str})
        df = df[df["iso3"].isin(iso3_list) & df["year"].between(start, end)]
        if df["value"].notna().any():
            df = df[SNAPSHOT_COLUMNS].sort_values(["country", "year"]).reset_index(drop=True)
            return df, code, meta["date"]
    return parse_indicator([]), None, meta["date"]


def parse_bulk_csv(csv_text: str, code: str, names: dict[str, str], start: int, end: int) -> tuple[pd.DataFrame, str | None]:
    """把世界銀行網站「Download CSV」的寬表（每年一欄）轉成快照長表。

    - 只保留 names（iso3 → 國名，來自快照 countries.csv）中的國家，國名統一用 names，排除區域彙總
    - 只保留 start–end 年；缺值保留為 NaN，不補值
    - 檔案中的指標代碼必須等於 code，否則丟出 ValueError
    回傳 (df, 檔案標示的 Last Updated Date)。
    """
    import io
    import re

    m = re.search(r'"Last Updated Date","([\d-]+)"', csv_text[:500])
    lines = csv_text.lstrip("﻿").splitlines()
    header = next(i for i, line in enumerate(lines) if line.startswith('"Country Name"'))
    wide = pd.read_csv(io.StringIO("\n".join(lines[header:])), dtype={"Country Code": str}, keep_default_na=False, na_values=[""])
    codes = set(wide["Indicator Code"].dropna())
    if codes != {code}:
        raise ValueError(f"檔案中的指標代碼 {codes} 與預期的 {code} 不符")
    years = [c for c in wide.columns if str(c).isdigit() and start <= int(c) <= end]
    wide = wide[wide["Country Code"].isin(names)]
    long = wide.melt(id_vars=["Country Code"], value_vars=years, var_name="year", value_name="value")
    long = long.rename(columns={"Country Code": "iso3"})
    long["year"] = long["year"].astype(int)
    long["value"] = pd.to_numeric(long["value"], errors="coerce")
    long["country"] = long["iso3"].map(names)
    long["indicator"] = code
    df = long[SNAPSHOT_COLUMNS].sort_values(["country", "year"]).reset_index(drop=True)
    return df, (m.group(1) if m else None)


# ---------------------------------------------------------------- 數據頁與報告頁共用

def load_goal_data(goal: dict, iso3_list: list[str], start: int, end: int, snapshot_dir: Path,
                   fetch=None, snapshot=None) -> tuple[pd.DataFrame, str | None, str | None, str | None]:
    """先抓世界銀行 API；連不上時改用本機快照。數據頁與「報告怎麼說」頁用同一套資料。

    fetch(goal, iso3_list, start, end) -> (df, code)；snapshot(goal, iso3_list, start, end) -> (df, code, date)
    （網站傳入有快取的版本）。回傳 (df, 指標代碼或 None, 快照日期或 None, API 錯誤訊息或 None)。
    """
    fetch = fetch or fetch_goal_data
    snapshot = snapshot or (lambda g, i, s, e: load_snapshot_goal(g, i, s, e, snapshot_dir))
    try:
        df, code = fetch(goal, iso3_list, start, end)
        return df, code, None, None
    except WorldBankUnavailable as e:
        df, code, snap_date = snapshot(goal, iso3_list, start, end)
        return df, code, snap_date, str(e)


def first_last(df: pd.DataFrame) -> list[dict]:
    """每個國家最早與最新一筆「有值」的資料（不補值、不計算新數字）。"""
    rows = []
    for (iso3, country), g in df.dropna(subset=["value"]).groupby(["iso3", "country"]):
        g = g.sort_values("year")
        f, last = g.iloc[0], g.iloc[-1]
        rows.append({"iso3": iso3, "country": country,
                     "first_year": int(f.year), "first_value": float(f.value),
                     "last_year": int(last.year), "last_value": float(last.value)})
    return rows


def trend_direction(row: dict) -> str:
    """最早→最新的方向（只給 AI 推論用，不給數字）。"""
    if row["first_year"] == row["last_year"]:
        return "只有一年資料"
    diff = row["last_value"] - row["first_value"]
    if abs(diff) < 1e-9:
        return "持平"
    return "上升" if diff > 0 else "下降"
