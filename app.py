import streamlit as st
from xulang import Interpreter, SymbolTable, analyse


st.set_page_config(page_title="XuLang", page_icon="💸")
st.title("XuLang — trợ lý chi tiêu")
st.caption("Nhập câu lệnh XuLang bằng tiếng Việt.")


if "messages" not in st.session_state:
    st.session_state.messages = []

if "symbol_table" not in st.session_state:
    st.session_state.symbol_table = SymbolTable()

if "interpreter" not in st.session_state:
    st.session_state.interpreter = Interpreter()

if "last_execution" not in st.session_state:
    st.session_state.last_execution = []

if "last_analysis" not in st.session_state:
    st.session_state.last_analysis = None


for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])


prompt = st.chat_input("Ví dụ: hôm nay: cf 29k")

if prompt:
    st.session_state.messages.append({"role": "user", "content": prompt})

    result = analyse(prompt, st.session_state.symbol_table)
    execution_results = []

    if result.ok:
        st.session_state.symbol_table = result.table
        execution_results = st.session_state.interpreter.execute(
            result.program,
            result.table,
        )

        if result.warnings:
            reply = "Câu lệnh hợp lệ nhưng có thông báo."
        else:
            reply = "Câu lệnh hợp lệ và đã được thực thi."

        if execution_results:
            reply += "\n\n" + "\n\n".join(
                item.message for item in execution_results
            )

    elif result.syntax_ok:
        reply = "Câu lệnh có lỗi ngữ nghĩa nên chưa được thực thi."
    else:
        reply = "Câu lệnh có lỗi cú pháp nên chưa được phân tích tiếp."

    if result.diagnostics:
        details = []
        for diagnostic in result.diagnostics:
            details.append(
                f"- **{diagnostic.code}** — dòng {diagnostic.line}, "
                f"cột {diagnostic.col}: {diagnostic.message}"
            )
        reply += "\n\n" + "\n".join(details)

    st.session_state.messages.append(
        {"role": "assistant", "content": reply}
    )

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
        for item in execution_results
    ]

    st.rerun()


if st.session_state.last_analysis:
    with st.expander("Xem bên trong: tokens → parse tree → AST → SQL"):
        st.subheader("Tokens")
        st.table(
            [
                {"Tên token": name, "Văn bản": text}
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