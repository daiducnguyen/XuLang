import html
import math
import os
import re
from typing import Dict, List

import streamlit as st
from xulang import Interpreter, SymbolTable, analyse
from xulang.checker import fmt_money


st.set_page_config(page_title="XuLang", page_icon="💸", layout="wide")


# ------------------------------------------------------------ UI asset loaders
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UI_DIR = os.path.join(BASE_DIR, "ui")
DB_PATH = os.path.join(BASE_DIR, "xu.db")

LAYOUT_CSS = {
    "chat": ".block-container { max-width: 760px !important; padding-top: 2.6rem !important; }",
    "dashboard": (
        "header[data-testid='stHeader'] { height: 0 !important; min-height: 0 !important; pointer-events: none !important; }"
        ".block-container { max-width: 1380px !important; padding-top: 2.0rem !important; padding-bottom: 1.5rem !important; }"
    ),
}


def load_css(mode: str):
    """Inject ui/styles.css plus layout width rules for 'chat' or 'dashboard'."""
    css_path = os.path.join(UI_DIR, "styles.css")
    with open(css_path, encoding="utf-8") as f:
        css = f.read()
    st.markdown(f"<style>{css}\n{LAYOUT_CSS[mode]}</style>", unsafe_allow_html=True)


def load_templates() -> Dict[str, str]:
    """Load named HTML snippets from ui/components.html."""
    tpl_path = os.path.join(UI_DIR, "components.html")
    with open(tpl_path, encoding="utf-8") as f:
        raw = f.read()
    parts = re.split(r"<!--\s*template:\s*(\w+)\s*-->", raw)
    return {parts[i]: parts[i + 1].strip() for i in range(1, len(parts), 2)}


TPL = load_templates()


# ------------------------------------------------------------ constants
SAMPLE_SCRIPT = """nhóm cafe = cf, trà sữa, highlands
nhóm ăn uống = cơm, phở, bún, cafe
nhóm đi lại = grab, xăng
nhóm nhà cửa = tiền nhà, điện, nước
ngân sách cafe 500k / tháng
ngân sách ăn uống 3tr / tháng
ngân sách tất cả 8tr / tháng
thu nhập lương 10tr / tháng
tiết kiệm 2tr / tháng
khi chi(cafe, tháng) > 0.8 * ngân sách(cafe) thì báo "Sắp vượt ngân sách cafe!"
hôm qua: cơm tấm 40k, grab 52k, highlands 350k
hôm nay: cơm sườn 45k, cf 29k, trà sữa 45k"""

DASHBOARD_COMMANDS = {
    "/tongquan",
    "/dashboard",
    "/bieudo",
    "tổng quan",
    "xem tổng quan",
    "mở tổng quan",
    "biểu đồ",
    "xem biểu đồ",
}

CHAT_COMMANDS = {"/chat", "quay lại chat", "về chat"}


# --------------------------------------------------------- session helpers
def init_state():
    if "interpreter" not in st.session_state:
        interp = Interpreter(db_path=DB_PATH)
        st.session_state.interpreter = interp
        st.session_state.symbol_table = interp.load_state()
    if "symbol_table" not in st.session_state:
        st.session_state.symbol_table = st.session_state.interpreter.load_state()
    if "messages" not in st.session_state:
        st.session_state.messages = []
    if "last_execution" not in st.session_state:
        st.session_state.last_execution = []
    if "last_analysis" not in st.session_state:
        st.session_state.last_analysis = None
    if "view" not in st.session_state:
        st.session_state.view = "chat"


def build_ring_svg(pct: float, label: str, sub: str) -> str:
    clamped = max(0.0, min(pct, 100.0))
    radius = 32
    circumference = 2 * math.pi * radius
    offset = circumference * (1.0 - clamped / 100.0)

    if pct >= 90:
        stroke = "#dc2626"
    elif pct >= 70:
        stroke = "#c59b27"
    elif pct >= 45:
        stroke = "#059669"
    else:
        stroke = "#64748b"

    return TPL["ring_item"].format(
        stroke=stroke,
        circumference=f"{circumference:.1f}",
        offset=f"{offset:.1f}",
        pct_round=round(pct),
        label=html.escape(label),
        sub=html.escape(sub),
    )


def load_sample_data():
    """Reset SQLite DB to a clean sample session so clicking never duplicates data."""
    interp: Interpreter = st.session_state.interpreter
    fresh_table = interp.reset_all()
    result = analyse(SAMPLE_SCRIPT, fresh_table)
    if result.ok:
        exec_results = interp.execute(result.program, result.table)
        st.session_state.symbol_table = result.table
        st.session_state.messages = [
            {"role": "user", "content": "hôm nay: cơm sườn 45k, cf 29k, trà sữa 45k"},
            {
                "role": "assistant",
                "content": (
                    "✨ Đã nạp dữ liệu mẫu (4 nhóm, 3 ngân sách, thu nhập 10tr/tháng, "
                    "tiết kiệm 2tr/tháng và 6 khoản chi).\n\n"
                    "Đã ghi chi tiêu hôm nay: cơm sườn 45.000đ, cf 29.000đ, trà sữa 45.000đ"
                ),
            },
        ]
        st.session_state.last_analysis = {
            "tokens": result.tokens,
            "tree": result.tree,
            "ast": result.ast,
        }
        st.session_state.last_execution = [
            {
                "kind": item.kind,
                "message": item.message,
                "sql": item.sql,
                "data": item.data,
            }
            for item in exec_results
        ]


def run_xulang_input(prompt: str):
    """Run analyse() + interpreter.execute() and append natural Vietnamese replies."""
    st.session_state.messages.append({"role": "user", "content": prompt})

    result = analyse(prompt, st.session_state.symbol_table)
    execution_results = []
    parts: List[str] = []

    if result.ok:
        st.session_state.symbol_table = result.table
        execution_results = st.session_state.interpreter.execute(
            result.program,
            result.table,
        )
        if execution_results:
            parts.extend(item.message for item in execution_results)
        for w in result.warnings:
            parts.append(f"Lưu ý: {w.message}")
    elif result.syntax_ok:
        errs = result.errors
        if len(errs) == 1:
            parts.append(f"Chưa thực hiện được: {errs[0].message}")
        else:
            lines = "\n".join(f"- {e.message}" for e in errs)
            parts.append(f"Chưa thực hiện được:\n{lines}")
    else:
        errs = result.errors
        if len(errs) == 1:
            parts.append(f"Chưa hiểu câu lệnh này: {errs[0].message}")
        else:
            lines = "\n".join(f"- {e.message}" for e in errs)
            parts.append(f"Chưa hiểu câu lệnh này:\n{lines}")

    reply = "\n\n".join(parts) if parts else "Đã xử lý."
    st.session_state.messages.append({"role": "assistant", "content": reply})

    st.session_state.last_analysis = {
        "tokens": result.tokens,
        "tree": result.tree,
        "ast": result.ast,
        "diagnostics": [
            {
                "level": d.level,
                "code": d.code,
                "line": d.line,
                "col": d.col,
                "message": d.message,
            }
            for d in result.diagnostics
        ],
    }
    st.session_state.last_execution = [
        {
            "kind": item.kind,
            "message": item.message,
            "sql": item.sql,
            "data": item.data,
        }
        for item in execution_results
    ]


def render_inside_view():
    """Shared 'Xem bên trong: tokens → parse tree → AST → SQL' renderer."""
    if not st.session_state.last_analysis:
        st.caption("Chưa có câu lệnh nào được phân tích.")
        return

    diags = st.session_state.last_analysis.get("diagnostics") or []
    if diags:
        st.subheader("Chẩn đoán (Diagnostics)")
        for d in diags:
            st.markdown(
                f"- **{d['code']}** ({d['level']}) — dòng {d['line']}, cột {d['col']}: {d['message']}"
            )

    st.subheader("Tokens")
    st.table(
        [
            {"Tên token": name, "Văn bản": text.replace("\r", "\\r").replace("\n", "\\n")}
            for name, text in st.session_state.last_analysis["tokens"]
        ]
    )

    st.subheader("Parse tree")
    st.code(st.session_state.last_analysis["tree"], language="lisp")

    st.subheader("AST")
    ast_text = st.session_state.last_analysis["ast"]
    if ast_text:
        st.code(ast_text, language="text")
    else:
        st.write("Không có AST vì câu lệnh bị lỗi cú pháp.")

    st.subheader("Kết quả thực thi")
    if not st.session_state.last_execution:
        st.write("Không có kết quả thực thi.")
    else:
        for item in st.session_state.last_execution:
            st.markdown(f"**{item['kind']}** — {item['message']}")
            if item["sql"]:
                st.code(item["sql"], language="sql")
            if item["data"] is not None:
                st.json(item["data"])


# --------------------------------------------------------- VIEW 1: Bảo's Chat
def render_chat_view():
    load_css("chat")

    col_title, col_dash, col_reset = st.columns([10, 1, 1], vertical_alignment="center")
    with col_title:
        st.title("💸 XuLang — trợ lý chi tiêu")
        st.caption("🌿 Nhập câu lệnh XuLang bằng tiếng Việt.")
    with col_dash:
        st.markdown('<div class="xu-icon-btn">', unsafe_allow_html=True)
        if st.button("✨", key="btn_open_dash", help="Mở bảng tổng quan chi tiêu"):
            st.session_state.view = "dashboard"
            st.rerun()
        st.markdown("</div>", unsafe_allow_html=True)
    with col_reset:
        st.markdown('<div class="xu-icon-btn">', unsafe_allow_html=True)
        if st.button("🧹", key="btn_reset_chat", help="Làm mới cuộc trò chuyện và xoá dữ liệu"):
            st.session_state.symbol_table = st.session_state.interpreter.reset_all()
            st.session_state.messages = []
            st.session_state.last_analysis = None
            st.session_state.last_execution = []
            st.rerun()
        st.markdown("</div>", unsafe_allow_html=True)

    if not st.session_state.messages:
        st.markdown(TPL["welcome"], unsafe_allow_html=True)
        q1, q2, q3 = st.columns(3, gap="small")
        with q1:
            st.markdown('<div class="xu-chip">', unsafe_allow_html=True)
            if st.button("☕ cf 29k, trà sữa 45k", use_container_width=True):
                run_xulang_input("hôm nay: cf 29k, trà sữa 45k")
                st.rerun()
            st.markdown("</div>", unsafe_allow_html=True)
        with q2:
            st.markdown('<div class="xu-chip">', unsafe_allow_html=True)
            if st.button("🍜 cơm tấm 40k", use_container_width=True):
                run_xulang_input("hôm nay: cơm tấm 40k")
                st.rerun()
            st.markdown("</div>", unsafe_allow_html=True)
        with q3:
            st.markdown('<div class="xu-chip">', unsafe_allow_html=True)
            if st.button("🪄 Nạp dữ liệu mẫu", use_container_width=True):
                load_sample_data()
                st.rerun()
            st.markdown("</div>", unsafe_allow_html=True)

    for message in st.session_state.messages:
        avatar = "🌸" if message["role"] == "user" else "💸"
        with st.chat_message(message["role"], avatar=avatar):
            st.markdown(message["content"])

    prompt = st.chat_input("💬 Ví dụ: hôm nay: cf 29k")
    if prompt:
        if prompt.strip().casefold() in DASHBOARD_COMMANDS:
            st.session_state.view = "dashboard"
            st.rerun()
        run_xulang_input(prompt)
        st.rerun()

    if st.session_state.last_analysis:
        with st.expander("🔍 Xem bên trong: tokens → parse tree → AST → SQL"):
            render_inside_view()


# -------------------------------------------- VIEW 2: Light Luxury Dashboard
def render_dashboard_view():
    load_css("dashboard")

    table: SymbolTable = st.session_state.symbol_table
    interp: Interpreter = st.session_state.interpreter
    interp.table = table

    expenses = interp.get_recent_expenses(limit=100)
    summary = interp.get_monthly_summary()
    budgets_progress = interp.get_budget_progress()
    spent_month = summary["spent_month"]
    has_income = summary["has_income"]

    # Top header bar
    t_left, t_sample, t_back, t_right = st.columns([1.4, 1.3, 1.1, 2.2], vertical_alignment="center")
    with t_left:
        st.markdown(TPL["brand"], unsafe_allow_html=True)
    with t_sample:
        if st.button("✨ Nạp dữ liệu mẫu", use_container_width=True):
            load_sample_data()
            st.rerun()
    with t_back:
        if st.button("← Quay lại Chat", use_container_width=True):
            st.session_state.view = "chat"
            st.rerun()
    with t_right:
        val = (
            f"{fmt_money(max(0.0, summary['daily_allowance']))}/ngày"
            if has_income
            else fmt_money(spent_month)
        )
        lbl = "Hạn mức hôm nay" if has_income else "Đã chi tháng này"
        st.markdown(TPL["allowance_header"].format(val=val, lbl=lbl), unsafe_allow_html=True)

    st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)

    dash_col, chat_col = st.columns([2.65, 1.05], gap="large")

    with dash_col:
        tab_overview, tab_budget, tab_ppl = st.tabs(
            ["Tổng quan", "Ngân sách & Lịch sử", "Xem bên trong (PPL)"]
        )

        with tab_overview:
            rail_col, body_col = st.columns([0.95, 3.3], gap="medium")

            with rail_col:
                if budgets_progress:
                    rings_html = "".join(
                        build_ring_svg(
                            b["pct"],
                            b["label"],
                            f"{fmt_money(b['spent'])} / {fmt_money(b['limit'])}",
                        )
                        for b in budgets_progress[:4]
                    )
                else:
                    rings_html = (
                        '<div class="xu-ring-caption" style="padding:18px 4px;">'
                        "Chưa có ngân sách.<br><br>"
                        '<span class="xu-ring-sub">Bấm <b>Nạp dữ liệu mẫu</b> hoặc gõ bên phải.</span>'
                        "</div>"
                    )
                st.markdown(f'<div class="xu-rail">{rings_html}</div>', unsafe_allow_html=True)

            with body_col:
                k1, k2, k3 = st.columns(3, gap="small")
                income_text = fmt_money(summary["monthly_income"]) if has_income else "0đ"
                saving_text = (
                    fmt_money(summary["monthly_saving"])
                    if summary["has_saving_goal"]
                    else "0đ"
                )
                income_hint = (
                    ""
                    if has_income
                    else '<div class="xu-kpi-hint">Gõ: thu nhập lương 10tr / tháng</div>'
                )
                saving_hint = (
                    ""
                    if summary["has_saving_goal"]
                    else '<div class="xu-kpi-hint">Gõ: tiết kiệm 3tr / tháng</div>'
                )
                with k1:
                    st.markdown(
                        TPL["kpi_card"].format(
                            icon="💳",
                            val_class="xu-value-gold",
                            value=income_text,
                            label="Thu nhập / tháng",
                            hint=income_hint,
                        ),
                        unsafe_allow_html=True,
                    )
                with k2:
                    st.markdown(
                        TPL["kpi_card"].format(
                            icon="🧾",
                            val_class="xu-value-rose",
                            value=fmt_money(spent_month),
                            label="Đã chi tháng này",
                            hint="",
                        ),
                        unsafe_allow_html=True,
                    )
                with k3:
                    st.markdown(
                        TPL["kpi_card"].format(
                            icon="🐷",
                            val_class="xu-value-gold",
                            value=saving_text,
                            label="Mục tiêu tiết kiệm",
                            hint=saving_hint,
                        ),
                        unsafe_allow_html=True,
                    )

                st.markdown("<div style='height:16px'></div>", unsafe_allow_html=True)
                st.markdown('<div class="xu-title-sm">Thống kê tháng này</div>', unsafe_allow_html=True)

                m1, m2 = st.columns(2, gap="small")
                with m1:
                    st.markdown(
                        TPL["stats_card"].format(
                            month=summary["month"],
                            tx_count=len(expenses),
                            group_count=summary["group_count"],
                            budget_count=summary["budget_count"],
                            rule_count=summary["rule_count"],
                        ),
                        unsafe_allow_html=True,
                    )
                with m2:
                    if has_income:
                        rem = summary["remaining"]
                        days_left = summary["days_left"]
                        tip = (
                            f"Bạn còn <b>{fmt_money(rem)}</b> cho <b>{days_left} ngày</b> còn lại trong tháng."
                            if rem >= 0
                            else f"Bạn đã vượt kế hoạch tháng này <b>{fmt_money(-rem)}</b>."
                        )
                        if budgets_progress:
                            top_b = max(budgets_progress, key=lambda b: b["pct"])
                            tip += (
                                f" {html.escape(top_b['label'])} đã dùng "
                                f"{fmt_money(top_b['spent'])} / {fmt_money(top_b['limit'])}."
                            )
                    else:
                        tip = (
                            "Chưa khai báo thu nhập. Hãy bấm <b>Nạp dữ liệu mẫu</b> hoặc nhập "
                            "<code>thu nhập lương 10tr / tháng</code> ở khung chat bên phải."
                        )
                    st.markdown(TPL["tip_card"].format(tip=tip), unsafe_allow_html=True)

                st.markdown("<div style='height:16px'></div>", unsafe_allow_html=True)
                st.markdown('<div class="xu-title-sm">Khoản chi gần đây</div>', unsafe_allow_html=True)

                if expenses:
                    cards = [
                        TPL["tx_card"].format(
                            card_class="xu-tx-card-first" if idx == 0 else "xu-tx-card",
                            item=html.escape(tx["item"]),
                            amount=fmt_money(tx["amount"]),
                            group=html.escape(tx["group"]),
                            date_short=html.escape(tx["date_short"]),
                        )
                        for idx, tx in enumerate(expenses[:4])
                    ]
                    st.markdown(f'<div class="xu-tx-grid">{"".join(cards)}</div>', unsafe_allow_html=True)
                    latest = expenses[0]
                    date_cmd = latest["date_short"].lower()
                    amt_cmd = (
                        f"{latest['amount'] // 1000}k"
                        if latest["amount"] % 1000 == 0
                        else f"{latest['amount']}đ"
                    )
                    st.markdown(
                        '<div class="xu-kpi-hint" style="margin-top:10px;">'
                        f'💡 Nhập sai khoản chi? Gõ: <code>xoá {html.escape(date_cmd)}: '
                        f'{html.escape(latest["item"])} {amt_cmd}</code>'
                        "</div>",
                        unsafe_allow_html=True,
                    )
                else:
                    st.markdown(
                        '<div class="xu-card"><div class="xu-label">Chưa có khoản chi nào được ghi nhận.</div></div>',
                        unsafe_allow_html=True,
                    )

        with tab_budget:
            if expenses:
                st.subheader("Toàn bộ khoản chi")
                st.caption("💡 Nhập sai khoản chi? Gõ: `xoá hôm nay: <tên mục> <số tiền>` (vd: `xoá hôm nay: cf 29k`)")
                st.dataframe(
                    [
                        {
                            "Ngày": tx["date"],
                            "Mục chi": tx["item"],
                            "Nhóm": tx["group"],
                            "Số tiền": fmt_money(tx["amount"]),
                        }
                        for tx in expenses
                    ],
                    use_container_width=True,
                    hide_index=True,
                )
            else:
                st.info("Chưa có khoản chi nào.")

            c1, c2 = st.columns(2)
            with c1:
                st.subheader("Nhóm đã khai báo")
                if table.groups:
                    for g in table.groups.values():
                        st.markdown(f"- **{g.name}**: {', '.join(g.members)}")
                else:
                    st.caption("Chưa có nhóm nào.")
            with c2:
                st.subheader("Quy tắc cảnh báo")
                if interp.rules:
                    for r in interp.rules:
                        st.markdown(f'- ⚠️ "{r.message}"')
                else:
                    st.caption("Chưa có quy tắc cảnh báo nào.")

        with tab_ppl:
            render_inside_view()

    with chat_col:
        st.markdown(TPL["orb"], unsafe_allow_html=True)

        recent_msgs = st.session_state.messages[-4:]
        if not recent_msgs:
            bubbles_html = '<div class="xu-chat-bubble-bot">Chào bạn! Nhập câu lệnh XuLang bên dưới:</div>'
        else:
            parts = []
            for msg in recent_msgs:
                safe_text = html.escape(msg["content"]).replace("\n", "<br>")
                cls = "xu-chat-bubble-user" if msg["role"] == "user" else "xu-chat-bubble-bot"
                parts.append(f'<div class="{cls}">{safe_text}</div>')
            bubbles_html = "".join(parts)
        st.markdown(f'<div class="xu-chat-scroll">{bubbles_html}</div>', unsafe_allow_html=True)

        for item in st.session_state.last_execution:
            if item["kind"] == "alert":
                st.markdown(
                    f'<div class="xu-alert-pill">{html.escape(item["message"])}</div>',
                    unsafe_allow_html=True,
                )

        if st.session_state.last_analysis:
            with st.expander("🔍 Xem bên trong: tokens → parse tree → AST → SQL"):
                render_inside_view()

        prompt = st.chat_input("💬 Ví dụ: hôm nay: cf 29k")
        if prompt:
            if prompt.strip().casefold() in CHAT_COMMANDS:
                st.session_state.view = "chat"
                st.rerun()
            run_xulang_input(prompt)
            st.rerun()


# --------------------------------------------------------------- router
init_state()
if st.session_state.view == "dashboard":
    render_dashboard_view()
else:
    render_chat_view()
