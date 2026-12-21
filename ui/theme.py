"""設計規範（Design Tokens）與全站 CSS。CSS 只在這裡集中注入一次。

定位特定元件用 st.container(key="xxx") → CSS 選擇器 .st-key-xxx，避免依賴 Streamlit 內部 class 名稱。
"""
from __future__ import annotations

from sdg import config

TOKENS = {
    "paper": "#FAFAF5", "card": "#FFFFFF", "forest": "#1F4D2E", "forest_ink": "#14301D",
    "leaf": "#DCE8CF", "leaf_soft": "#EEF4E7", "line": "#E4E7DF", "muted": "#6B7468",
}
SDG_COLORS = {g["sdg"]: g["color"].upper() for g in config.load_goals()}   # 聯合國 SDG 官方 17 色
SDG_SHORT = {1: "消除貧窮", 2: "消除飢餓", 3: "健康福祉", 4: "優質教育", 5: "性別平等", 6: "淨水衛生",
             7: "潔淨能源", 8: "就業經濟", 9: "產業創新", 10: "減少不平等", 11: "永續城市", 12: "責任消費",
             13: "氣候行動", 14: "海洋生態", 15: "陸域生態", 16: "和平正義", 17: "夥伴關係"}
DARK_TEXT_ON = {2, 6, 7, 9, 11, 12}   # 這幾色的色塊上用深色字
DARKEN_AS_TEXT = {2, 6, 7, 11}        # 這幾色當白底上的文字色時加深 30%


def darken(hex_color: str, pct: float) -> str:
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    f = 1 - pct
    return "#{:02X}{:02X}{:02X}".format(round(r * f), round(g * f), round(b * f))


def text_on(n: int) -> str:
    """SDG 色塊上的文字顏色（對比規則）。"""
    return TOKENS["forest_ink"] if n in DARK_TEXT_ON else "#FFFFFF"


def sdg_text_color(n: int) -> str:
    """SDG 色當作白底上的文字色：黃、橙、土黃、淺藍加深 30%，其他用官方色。"""
    c = SDG_COLORS[n]
    return darken(c, 0.30) if n in DARKEN_AS_TEXT else c


def _tile_css() -> str:
    """筆記頁 17 格 SDG 色塊（＋綜合）的按鈕顏色。"""
    rules = []
    for n, c in SDG_COLORS.items():
        rules.append(f".st-key-sdg_tile_{n} button{{background:{c} !important;color:{text_on(n)} !important;border:none !important}}")
        rules.append(f".st-key-sdg_tile_{n} button p{{color:{text_on(n)} !important}}")
    rules.append(f".st-key-sdg_tile_0 button{{background:{TOKENS['forest']} !important;color:#fff !important;border:none !important}}")
    rules.append(".st-key-sdg_tile_0 button p{color:#fff !important}")
    return "\n".join(rules)


def css() -> str:
    t = TOKENS
    return f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Outfit:wght@400;500;600;700&family=Noto+Sans+TC:wght@400;500;700&display=swap');
html, body, .stApp, .stMarkdown, button, input, textarea, select, label, p, li, h1, h2, h3 {{
  font-family: 'Outfit', 'Noto Sans TC', -apple-system, 'PingFang TC', 'Microsoft JhengHei', sans-serif;
}}
/* Streamlit 圖示是 Material Symbols 字型（文字連字），不能被上面的字型覆蓋，否則會顯示成「arrow_right」 */
[data-testid="stIconMaterial"], .material-symbols-rounded, [class*="material-symbols"] {{
  font-family: 'Material Symbols Rounded' !important;
}}
.stApp {{ background: {t['paper']}; color: {t['forest_ink']}; }}
h1, h2, h3 {{ color: {t['forest']}; font-weight: 600; letter-spacing: -0.02em; }}
.block-container {{ padding-top: 2.6rem; }}

/* 卡片：大圓角＋細邊框＋極淡陰影（st.container(border=True) 也一起套用） */
[data-testid="stVerticalBlockBorderWrapper"]:has(> div > [data-testid="stVerticalBlock"]) {{ border-radius: 24px; }}
.st-key-focus_card, .st-key-chart_card, .st-key-ai_card, .st-key-qa_head {{
  background: {t['card']}; border: 1px solid {t['line']}; border-radius: 24px; padding: 24px;
  box-shadow: 0 2px 12px rgba(20,48,29,.05);
}}
/* 膠囊形按鈕 */
.stButton button, .stDownloadButton button, [data-testid="stPopover"] button {{ border-radius: 999px !important; }}
.stButton button[kind="primary"], .stButton button[data-testid="stBaseButton-primary"] {{
  background: {t['forest']}; border-color: {t['forest']}; color: #fff;
}}
.stButton button[kind="secondary"] {{ background: {t['card']}; border: 1px solid {t['line']}; }}
.stTextInput input, .stChatInput textarea {{ border-radius: 999px !important; }}
.stTextInput > div > div {{ border-radius: 999px !important; }}

/* 膠囊／分段按鈕：選中＝森林綠底白字，未選＝淺綠底（用 data-variant／aria-checked 定位，不依賴內部 class） */
button[data-variant="segmented_control"], button[data-variant="pills"] {{
  background: {t['leaf_soft']} !important; border-color: {t['line']} !important; color: {t['forest_ink']} !important;
  border-radius: 999px !important;
}}
button[data-variant="segmented_control"][aria-checked="true"], button[data-variant="pills"][aria-checked="true"] {{
  background: {t['forest']} !important; border-color: {t['forest']} !important; color: #fff !important;
}}
button[data-variant][aria-checked="true"] p, button[data-variant][aria-checked="true"] span {{ color: #fff !important; }}

/* 頂部導覽：整排滑軌式分頁（軌道＝stButtonGroup，三顆按鈕平均分配寬度） */
.st-key-topnav [data-testid="stButtonGroup"] {{ background:{t['leaf_soft']}; border-radius:999px; padding:6px; }}
.st-key-topnav [role="radiogroup"] {{ display:flex !important; width:100%; gap:6px !important; flex-wrap:nowrap !important; }}
.st-key-topnav button[data-variant="segmented_control"] {{
  flex:1 1 0 !important; min-width:0; height:52px; margin:0 !important; padding:0 12px !important;
  border:none !important; border-radius:999px !important; background:transparent !important;
  color:{t['forest_ink']} !important; box-shadow:none !important; transition: background .15s, box-shadow .15s;
}}
.st-key-topnav button[data-variant="segmented_control"] p {{
  font-size:1.05rem !important; font-weight:600 !important; color:inherit !important; white-space:nowrap; margin:0;
}}
.st-key-topnav button[data-variant="segmented_control"] em {{ font-style:normal; }}
.st-key-topnav button[data-variant="segmented_control"]:not([aria-checked="true"]):hover {{ background:{t['leaf']} !important; }}
.st-key-topnav button[data-variant="segmented_control"][aria-checked="true"] {{
  background:{t['forest']} !important; color:#fff !important; box-shadow:0 4px 14px rgba(31,77,46,.25) !important;
}}
.st-key-topnav button[data-variant="segmented_control"][aria-checked="true"] p {{ color:#fff !important; }}

/* 頂部導覽列（固定） */
.st-key-topnav {{
  position: sticky; top: 3.75rem; z-index: 99; background: {t['paper']};
  padding: 10px 0 8px; border-bottom: 1px solid {t['line']}; margin-bottom: 0;
}}
.sd-logo {{ display:flex; align-items:center; gap:10px; font-weight:700; font-size:1.15rem; color:{t['forest']}; white-space:nowrap; }}
.sd-logo .wheel {{ width:28px; height:28px; border-radius:50%; flex:none;
  background: conic-gradient({", ".join(SDG_COLORS[n] + f" {(n - 1) * 100 / 17:.2f}% {n * 100 / 17:.2f}%" for n in range(1, 18))}); }}
.sd-logo .wheel::after {{ content:""; display:block; width:12px; height:12px; margin:8px; border-radius:50%; background:{t['paper']}; }}

/* SDG 跑馬燈（低調版）：軌道透明無框、兩端淡出、70 秒一圈 */
.sd-marquee {{ overflow:hidden; height:40px; background:transparent; border:none; margin:12px 0 24px;
  -webkit-mask-image: linear-gradient(to right, transparent, #000 8%, #000 92%, transparent);
          mask-image: linear-gradient(to right, transparent, #000 8%, #000 92%, transparent); }}
.sd-marquee .track {{ display:flex; width:max-content; padding:4px 0; animation: sd-scroll 70s linear infinite; }}
.sd-mchip {{ display:inline-flex; align-items:center; gap:8px; height:32px; padding:0 14px 0 5px; margin-right:10px;
  background:{t['card']}; border:1px solid {t['line']}; border-radius:999px; color:{t['forest_ink']};
  font-size:.85rem; font-weight:500; white-space:nowrap; }}
.sd-mchip .num {{ width:22px; height:22px; border-radius:50%; display:inline-flex; align-items:center; justify-content:center;
  font-size:.72rem; font-weight:700; flex:none; }}
.sd-marquee:hover .track {{ animation-play-state: paused; }}
@keyframes sd-scroll {{ from {{ transform: translateX(0); }} to {{ transform: translateX(-50%); }} }}
@media (prefers-reduced-motion: reduce) {{ .sd-marquee .track {{ animation: none; }} }}

/* SDG 標籤 */
.sd-chip {{ display:inline-flex; align-items:center; gap:6px; border-radius:999px; padding:3px 12px; font-size:.85rem; font-weight:600; white-space:nowrap; }}
.sd-dot {{ display:inline-block; width:12px; height:12px; border-radius:50%; vertical-align:middle; }}

/* Hero */
.sd-hero {{ text-align:center; margin: 8px 0 20px; }}
.sd-hero h1 {{ font-size: clamp(2rem, 5vw, 3.1rem); line-height:1.2; margin:0 0 10px; color:{t['forest_ink']}; }}
.sd-hero .pill {{ background:{t['leaf']}; color:{t['forest']}; border-radius:999px; padding:0 .35em; }}
.sd-hero p {{ color:{t['muted']}; font-size:1.05rem; margin:0; }}
.sd-section {{ display:flex; align-items:center; gap:10px; font-weight:600; font-size:1.1rem; color:{t['forest']}; margin: 4px 0 8px; }}
.sd-icon {{ width:40px; height:40px; border-radius:50%; background:{t['leaf']}; display:inline-flex; align-items:center; justify-content:center; font-size:1.2rem; flex:none; }}
.sd-muted {{ color:{t['muted']}; font-size:.9rem; }}

/* 深綠數據色帶 */
.sd-band {{ background:{t['forest']}; border-radius:24px; padding:20px 8px; margin: 12px 0 20px; overflow-x:auto; }}
.sd-band .row {{ display:flex; gap:0; min-width:min-content; }}
.sd-band .cell {{ flex:1 0 150px; padding: 4px 18px; border-left:1px solid rgba(255,255,255,.18); color:#fff; }}
.sd-band .cell:first-child {{ border-left:none; }}
.sd-band .name {{ font-size:.92rem; opacity:.9; white-space:nowrap; }}
.sd-band .val {{ font-family:'Outfit',sans-serif; font-size:2rem; font-weight:600; letter-spacing:-0.02em; line-height:1.15; }}
.sd-band .up {{ color:#B9F3B0; font-size:.88rem; }} .sd-band .down {{ color:#FFB4A8; font-size:.88rem; }} .sd-band .flat {{ color:#E4E7DF; font-size:.88rem; }}
.sd-band .yr {{ font-size:.78rem; opacity:.7; }}

/* 提示卡 */
.sd-tip {{ background:{t['leaf_soft']}; border-radius:18px; padding:14px 18px; color:{t['forest_ink']}; }}
/* 引用膠囊 */
.sd-cite {{ display:inline-block; background:{t['leaf']}; color:{t['forest']}; border-radius:999px; padding:0 8px; margin:0 2px;
  font-size:.78rem; font-weight:600; line-height:1.6; vertical-align: baseline; white-space:nowrap; }}
.sd-status {{ color:{t['muted']}; font-size:.8rem; }}

/* 筆記卡 */
.sd-note-meta {{ color:{t['muted']}; font-size:.8rem; }}
.st-key-sdg_tiles button {{ border-radius:16px !important; min-height:58px; font-weight:600; }}
.st-key-sdg_tiles button p {{ font-size:.85rem; line-height:1.25; }}
{_tile_css()}

/* 手機 */
@media (max-width: 640px) {{
  .block-container {{ padding-left: 1rem; padding-right: 1rem; }}
  .sd-band .cell {{ flex: 0 0 140px; }}
  .sd-band .val {{ font-size: 1.6rem; }}
  .st-key-focus_card, .st-key-chart_card, .st-key-ai_card, .st-key-qa_head {{ padding: 16px; border-radius: 20px; }}
  .st-key-sdg_tiles [data-testid="stHorizontalBlock"] {{ flex-wrap: wrap !important; gap: 6px !important; }}
  .st-key-sdg_tiles [data-testid="stColumn"] {{ min-width: calc(33.3% - 6px) !important; flex: 1 1 calc(33.3% - 6px) !important; }}
  .st-key-topnav {{ top: 3.5rem; }}
  /* 手機：三顆仍同一排，只留 emoji＋短名稱（隱藏 *斜體* 部分） */
  .st-key-topnav button[data-variant="segmented_control"] {{ height:46px; padding:0 4px !important; }}
  .st-key-topnav button[data-variant="segmented_control"] p {{ font-size:.9rem !important; }}
  .st-key-topnav button[data-variant="segmented_control"] em {{ display:none; }}
  .st-key-sdg_tiles [data-testid="stVerticalBlock"] {{ gap: 6px !important; }}
  .sd-logo {{ font-size: 1rem; }}
}}
</style>
"""
