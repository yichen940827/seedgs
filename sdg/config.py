"""設定：指標設定檔、模型名稱、資料路徑。"""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"

INDICATORS_FILE = DATA_DIR / "sdg_indicators.json"
RAG_INDEX_FILE = DATA_DIR / "rag_index.json"
BRIEFS_FILE = DATA_DIR / "goal_briefs.json"

# 知識庫 v3：一篇一主題的短文
KB_DIR = DATA_DIR / "kb"
KB_DOCS_FILE = KB_DIR / "documents.json"
KB_INDEX_FILE = KB_DIR / "index.json"
KB_REPORT_PAGES_FILE = KB_DIR / "report_pages.json"   # 報告每頁原文（全球篇數字對照用）
KB_COUNTRIES_FILE = KB_DIR / "countries.json"
REPORT_DATE = "2026-08-04"                             # 2026 年版 PDF 的建立日期
KB_QUERY_MODE = "zh"   # 問題嵌入方式："zh" 中文直接嵌入／"en" 先翻成英文（依 eval/rag_eval_v3.md 的比較選擇）
KB_TOP_K = 3           # 網站 top-k 預設值（下拉選單 1–5）
REPORT_PDF = DATA_DIR / "sdg_report.pdf"
SNAPSHOT_DIR = DATA_DIR / "snapshot"

# 聯合國《SDG 年度報告》PDF 網址（若 data/sdg_report.pdf 不存在才會下載）
REPORT_URL = os.environ.get(
    "SDG_REPORT_URL",
    "https://unstats.un.org/sdgs/report/2026/The-Sustainable-Development-Goals-Report-2026.pdf",
)
REPORT_TITLE = os.environ.get("SDG_REPORT_TITLE", "The Sustainable Development Goals Report 2026")

# Gemini 模型（可用環境變數或 Streamlit secrets 覆寫）
DEFAULT_CHAT_MODEL = "gemini-3.5-flash-lite"
DEFAULT_EMBED_MODEL = "gemini-embedding-001"
# 備援回答模型（金鑰 GROQ_API_KEY）：Gemini → 依序嘗試下列 Groq 模型，每一層額度不足就換下一層。
# 模型名稱要先用 groq 的 models.list() 確認仍可用（llama-3.3-70b-versatile 已下架）。可用 secrets 的 GROQ_MODELS（逗號分隔）覆寫。
GROQ_MODELS = ["openai/gpt-oss-120b", "openai/gpt-oss-20b"]
EMBED_DIM = 768
# 免費額度：嵌入每分鐘 100 次（每段文字算 1 次）。每批 50 段、批次間隔 32 秒 → 任一分鐘最多 100 次。
# 付費方案可用環境變數 EMBED_PAUSE=0 取消等待。
EMBED_BATCH = 50
EMBED_PAUSE = float(os.environ.get("EMBED_PAUSE", "32"))

DEFAULT_YEARS = (2000, 2024)

# RAG 檢索：每次取幾段；總覽／附錄（goal=0）最多幾段，避免擠掉本章內容
RAG_K = 6
RAG_MAX_OVERVIEW = 2
# 其他章節的最佳段落相似度比本章最佳段落高出這麼多時，直接改搜整份報告（使用者選錯 SDG 的情況）
RAG_SWITCH_MARGIN = 0.05


def load_goals() -> list[dict]:
    with open(INDICATORS_FILE, encoding="utf-8") as f:
        return json.load(f)["goals"]


def goal_by_number(n: int) -> dict:
    for g in load_goals():
        if g["sdg"] == n:
            return g
    raise KeyError(f"找不到 SDG {n}")
