import streamlit as st
from xulang import SymbolTable, analyse


st.set_page_config(page_title="XuLang", page_icon="💸")
st.title("XuLang — trợ lý chi tiêu")
st.caption("Nhập câu lệnh XuLang bằng tiếng Việt để kiểm tra.")

st.info(
    "Hiện app kiểm tra cú pháp và ý nghĩa câu lệnh. "
    "Phần thực thi truy vấn, lưu chi tiêu và tính tổng chưa được triển khai."
)

if "messages" not in st.session_state:
    st.session_state.messages = []

if "symbol_table" not in st.session_state:
    st.session_state.symbol_table = SymbolTable()

if "last_analysis" not in st.session_state:
    st.session_state.last_analysis = None


for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])


prompt = st.chat_input("Ví dụ: hôm nay: cf 29k")

if prompt:
    st.session_state.messages.append({"role": "user", "content": prompt})

    result = analyse(prompt, st.session_state.symbol_table)

    if result.ok:
        st.session_state.symbol_table = result.table

    if result.ok:
        if result.warnings:
            reply = "Đã kiểm tra xong. Câu lệnh hợp lệ nhưng có cảnh báo."
        else:
            reply = (
                "Đã kiểm tra xong. Cú pháp và ý nghĩa hợp lệ. "
                "Lưu ý: câu lệnh chưa được thực thi vì interpreter chưa có."
            )
    elif result.syntax_ok:
        reply = "Câu lệnh có lỗi ngữ nghĩa nên chưa được chấp nhận."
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

    st.session_state.messages.append({"role": "assistant", "content": reply})

    st.session_state.last_analysis = {
        "tokens": result.tokens,
        "tree": result.tree,
        "ast": result.ast,
    }

    st.rerun()


if st.session_state.last_analysis:
    with st.expander("Xem bên trong: tokens → parse tree → AST"):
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