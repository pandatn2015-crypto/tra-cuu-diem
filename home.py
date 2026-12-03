import streamlit as st
import pandas as pd
from pathlib import Path
import re
import io
import html
import json
from difflib import SequenceMatcher

# =====================================================
# CẤU HÌNH TRANG
# =====================================================

st.set_page_config(
    page_title="Tra cứu điểm - THCS Lý Tự Trọng",
    page_icon="📘",
    layout="wide",
    initial_sidebar_state="expanded"
)

ROOT = Path(__file__).resolve().parent
KNOWLEDGE_FILE = ROOT / "ai_knowledge.json"

# =====================================================
# CSS GIAO DIỆN
# =====================================================

st.markdown("""
<style>

/* Nền trang */
.stApp {
    background-color: #f4f7fb;
}

/* Giới hạn nội dung */
.block-container {
    padding-top: 2rem;
    padding-bottom: 3rem;
    max-width: 1250px;
}

/* Tiêu đề chính */
.main-title {
    color: #174b85;
    font-size: 28px;
    font-weight: 800;
    text-align: center;
    margin-bottom: 5px;
}

.sub-title {
    color: #64748b;
    text-align: center;
    font-size: 15px;
    margin-bottom: 25px;
}

/* Thanh tiêu đề */
.header-box {
    background: linear-gradient(120deg, #174b85, #287ac2);
    padding: 25px;
    border-radius: 15px;
    color: white;
    text-align: center;
    margin-bottom: 25px;
    box-shadow: 0 5px 15px rgba(23,75,133,0.15);
}

.header-box h1 {
    color: white;
    font-size: 27px;
    font-weight: 800;
    margin: 0;
}

.header-box p {
    color: #e5efff;
    margin-top: 8px;
    margin-bottom: 0;
    font-size: 15px;
}

/* Thông tin học sinh */
.student-card {
    background: white;
    padding: 22px 25px;
    border-radius: 14px;
    border-left: 6px solid #287ac2;
    box-shadow: 0 3px 12px rgba(0,0,0,0.05);
    margin: 15px 0 20px 0;
}

.student-label {
    color: #64748b;
    font-size: 13px;
    font-weight: 600;
    letter-spacing: 1px;
    margin-bottom: 5px;
}

.student-name {
    color: #174b85;
    font-size: 27px;
    font-weight: 800;
    line-height: 1.5;
    overflow-wrap: anywhere;
}

/* Thẻ thông tin */
.info-card {
    background: white;
    padding: 16px;
    border-radius: 12px;
    text-align: center;
    border: 1px solid #e2e8f0;
    box-shadow: 0 2px 8px rgba(0,0,0,0.03);
    min-height: 95px;
}

.info-label {
    color: #64748b;
    font-size: 13px;
    margin-bottom: 8px;
}

.info-value {
    color: #174b85;
    font-size: 19px;
    font-weight: 750;
    overflow-wrap: anywhere;
}

/* Khu vực tra cứu */
.search-box {
    background: white;
    padding: 20px;
    border-radius: 14px;
    border: 1px solid #e2e8f0;
    margin-bottom: 20px;
}

/* Tiêu đề phần */
.section-title {
    color: #174b85;
    font-size: 20px;
    font-weight: 750;
    margin-top: 25px;
    margin-bottom: 12px;
}

/* Nút */
.stButton > button {
    border-radius: 9px;
    font-weight: 650;
    min-height: 42px;
}

.stDownloadButton > button {
    background-color: #16834a;
    color: white;
    border-radius: 9px;
    font-weight: 700;
    min-height: 45px;
    border: none;
}

.stDownloadButton > button:hover {
    background-color: #11683b;
    color: white;
}

/* Sidebar */
section[data-testid="stSidebar"] {
    background-color: #ffffff;
    border-right: 1px solid #e2e8f0;
}

/* Bảng điểm */
div[data-testid="stDataFrame"] {
    border: 1px solid #e2e8f0;
    border-radius: 10px;
    overflow: hidden;
}

/* Khung MiniAI */
.ai-header {
    background: linear-gradient(120deg, #0f766e, #14b8a6);
    color: white;
    padding: 14px 20px;
    border-radius: 12px;
    margin-top: 30px;
    margin-bottom: 12px;
    font-weight: 750;
    font-size: 18px;
    box-shadow: 0 3px 10px rgba(15, 118, 110, 0.15);
}

/* Footer */
.footer {
    text-align: center;
    color: #94a3b8;
    font-size: 13px;
    padding-top: 25px;
    margin-top: 40px;
    border-top: 1px solid #e2e8f0;
}

@media (max-width: 768px) {
    .header-box h1 {
        font-size: 21px;
    }

    .student-name {
        font-size: 22px;
    }

    .block-container {
        padding-left: 1rem;
        padding-right: 1rem;
    }
}
/* Lưới hiển thị điểm tự co giãn */
.score-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
    gap: 10px;
    width: 100%;
    margin-top: 10px;
}

.score-item {
    background: #ffffff;
    border: 1px solid #e2e8f0;
    border-radius: 10px;
    padding: 12px;
    min-width: 0;
    box-shadow: 0 2px 5px rgba(0,0,0,0.03);
}

.score-label {
    color: #64748b;
    font-size: 13px;
    font-weight: 600;
    overflow-wrap: anywhere;
    margin-bottom: 8px;
}

.score-value {
    color: #174b85;
    font-size: 20px;
    font-weight: 800;
    overflow-wrap: anywhere;
}

/* Điện thoại */
@media (max-width: 480px) {
    .score-grid {
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 7px;
    }

    .score-item {
        padding: 10px;
    }

    .score-label {
        font-size: 12px;
    }

    .score-value {
        font-size: 18px;
    }
}
</style>
""", unsafe_allow_html=True)


# =====================================================
# HÀM XỬ LÝ DỮ LIỆU
# =====================================================

def norm(value):
    if value is None or pd.isna(value):
        return ""

    return re.sub(
        r"\s+", " ", str(value)
    ).strip().casefold()


def clean(value):
    if value is None or pd.isna(value):
        return ""

    if isinstance(value, float) and value.is_integer():
        return str(int(value))

    return str(value).strip()


# =====================================================
# MODULE MINIAI (TỰ HỌC & KIỂM DUYỆT NỘI DUNG)
# =====================================================

SENSITIVE_KEYWORDS = [
    "đm", "đkm", "vcl", "vl", "cc", "cl", "ngu", "chó", "lồn", "cặc", "buồi",
    "đĩ", "phò", "chết", "giết", "tự tử", "đánh nhau", "ma túy", "cờ bạc",
    "sex", "xxx", "khiêu dâm", "phản động", "chống phá", "khủng bố", "hack",
    "xúc phạm", "địt", "mẹ mày", "bố mày", "súc vật", "khốn nạn"
]

DEFAULT_KNOWLEDGE = {
    "xin chào": "Xin chào! Tôi là Trợ lý ảo MiniAI của Trường THCS Lý Tự Trọng. Tôi có thể giúp gì cho bạn về việc tra cứu điểm số và thông tin học tập?",
    "hello": "Chào bạn! Bạn cần hỗ trợ tra cứu điểm hay hỏi thông tin gì về trường THCS Lý Tự Trọng?",
    "cách tra cứu điểm": "Để tra cứu điểm, bạn nhập chính xác **Mã định danh Bộ GD&ĐT** (gồm 12 chữ số) vào ô tìm kiếm phía trên. Hệ thống sẽ hiển thị đầy đủ điểm các môn và cho phép tải file Excel.",
    "quên mã định danh": "Nếu quên Mã định danh Bộ GD&ĐT, phụ huynh và học sinh vui lòng liên hệ trực tiếp **Giáo viên chủ nhiệm** hoặc **Văn phòng nhà trường** để được cấp lại.",
    "không tìm thấy học sinh": "Nếu hệ thống báo không tìm thấy: 1) Kiểm tra lại xem đã gõ đúng đủ 12 số chưa (không có dấu cách thừa). 2) Có thể dữ liệu lớp của bạn đang được giáo viên cập nhật lên hệ thống.",
    "điểm sai": "Nếu phát hiện điểm số trên hệ thống chưa chính xác so với bài kiểm tra thực tế, em hãy báo ngay cho **Giáo viên bộ môn** hoặc **Giáo viên chủ nhiệm** để đối chiếu sổ điểm gốc và chỉnh sửa.",
    "cách tính điểm trung bình": "Theo quy định Thông tư 22/2021/TT-BGDĐT, Điểm trung bình môn học kỳ (ĐTBmhk) được tính bằng: **(Tổng điểm ĐGTX + 2 × Điểm ĐGGK + 3 × Điểm ĐGCK) / (Số bài ĐGTX + 5)**.",
    "địa chỉ trường": "Trường THCS Lý Tự Trọng tọa lạc tại Phường Long Hoa, Thị xã Hòa Thành, Tỉnh Tây Ninh.",
    "tải bảng điểm": "Sau khi nhập Mã định danh và thấy bảng điểm hiện ra, bạn kéo xuống dưới cùng của phần kết quả và nhấn nút màu xanh **'⬇️ TẢI KẾT QUẢ HỌC TẬP EXCEL'**."
}


def load_ai_knowledge():
    if KNOWLEDGE_FILE.exists():
        try:
            with open(KNOWLEDGE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                # Gộp kiến thức mặc định và kiến thức đã học
                merged = DEFAULT_KNOWLEDGE.copy()
                merged.update(data)
                return merged
        except Exception:
            return DEFAULT_KNOWLEDGE.copy()
    return DEFAULT_KNOWLEDGE.copy()


def save_ai_knowledge(knowledge_dict):
    try:
        # Chỉ lưu phần kiến thức mới học thêm để file gọn nhẹ
        learned_only = {
            k: v for k, v in knowledge_dict.items()
            if k not in DEFAULT_KNOWLEDGE or DEFAULT_KNOWLEDGE[k] != v
        }
        with open(KNOWLEDGE_FILE, "w", encoding="utf-8") as f:
            json.dump(learned_only, f, ensure_ascii=False, indent=2)
        return True
    except Exception:
        return False


def contains_sensitive_content(text: str) -> bool:
    normalized = norm(text)
    # Kiểm tra từ khóa nhạy cảm theo ranh giới từ hoặc cụm từ
    for bad_word in SENSITIVE_KEYWORDS:
        pattern = r"(?:^|\W)" + re.escape(bad_word) + r"(?:$|\W)"
        if re.search(pattern, normalized):
            return True
    return False


def analyze_student_scores(matches):
    """Phân tích nhanh kết quả nếu người dùng đang tra cứu một học sinh cụ thể."""
    if not matches:
        return None
    
    student_name = matches[0]["Họ và tên"]
    subject_avgs = {}
    
    for rec in matches:
        subj = rec["Môn học"]
        scores = rec["Điểm"]
        # Tìm cột điểm trung bình hoặc cuối kỳ
        for k, v in scores.items():
            k_norm = norm(k)
            if "đtb" in k_norm or "trung bình" in k_norm or "cuối kỳ" in k_norm:
                try:
                    val = float(str(v).replace(",", "."))
                    subject_avgs[subj] = val
                    break
                except ValueError:
                    pass

    if not subject_avgs:
        return f"Hiện tại hệ thống đã ghi nhận **{len(matches)} môn học** của em **{student_name}**, nhưng chưa có cột điểm tổng kết bằng số để thống kê tự động."

    best_subj = max(subject_avgs, key=subject_avgs.get)
    lowest_subj = min(subject_avgs, key=subject_avgs.get)
    avg_all = sum(subject_avgs.values()) / len(subject_avgs)

    return (
        f"📊 **Phân tích nhanh kết quả của {student_name}:**\n"
        f"- Điểm nổi bật nhất: Môn **{best_subj}** ({subject_avgs[best_subj]})\n"
        f"- Môn cần cố gắng thêm: Môn **{lowest_subj}** ({subject_avgs[lowest_subj]})\n"
        f"- Trung bình các môn có điểm tổng kết: **{avg_all:.2f}**"
    )


def get_ai_response(user_input: str, current_matches=None) -> str:
    # 1. Kiểm duyệt nội dung nhạy cảm
    if contains_sensitive_content(user_input):
        return (
            "🚫 **Cảnh báo:** Nội dung của bạn chứa từ ngữ không phù hợp với môi trường học đường. "
            "MiniAI xin phép từ chối trả lời và không tiếp thu nội dung này."
        )

    cleaned_input = user_input.strip()

    # 2. Cơ chế tự học: Cú pháp "Dạy: Câu hỏi | Câu trả lời"
    if norm(cleaned_input).startswith("dạy:") or norm(cleaned_input).startswith("day:"):
        content = cleaned_input.split(":", 1)[1].strip()
        if "|" not in content:
            return (
                "⚠️ Sai cú pháp dạy học. Để dạy cho MiniAI, bạn hãy nhập theo mẫu:\n\n"
                "`Dạy: Câu hỏi | Câu trả lời`\n\n"
                "*Ví dụ: `Dạy: Lịch thi học kỳ 1 khi nào? | Lịch thi dự kiến vào tuần 18.`*"
            )
        
        q_part, a_part = content.split("|", 1)
        q_norm = norm(q_part)
        a_clean = a_part.strip()

        if len(q_norm) < 3 or len(a_clean) < 3:
            return "⚠️ Câu hỏi hoặc câu trả lời quá ngắn. Vui lòng nhập nội dung rõ ràng hơn."

        if contains_sensitive_content(q_norm) or contains_sensitive_content(a_clean):
            return "🚫 Nội dung dạy học vi phạm quy tắc ngôn từ học đường nên đã bị chặn!"

        kb = load_ai_knowledge()
        kb[q_norm] = a_clean
        if save_ai_knowledge(kb):
            return f"✅ **Đã ghi nhớ kiến thức mới!**\n- **Khi hỏi:** *{q_part.strip()}*\n- **Tôi sẽ trả lời:** *{a_clean}*"
        else:
            return "❌ Có lỗi xảy ra khi lưu dữ liệu học tập vào bộ nhớ."

    # 3. Kiểm tra yêu cầu phân tích điểm của học sinh đang tra cứu
    q_norm = norm(cleaned_input)
    if any(kw in q_norm for kw in ["nhận xét", "phân tích", "điểm của em", "điểm của tôi", "môn nào cao", "học lực"]):
        if current_matches:
            analysis = analyze_student_scores(current_matches)
            if analysis:
                return analysis
        else:
            return "💡 Bạn hãy nhập **Mã định danh** ở khung tra cứu phía trên trước, sau đó hỏi lại để tôi phân tích bảng điểm nhé!"

    # 4. Tìm kiếm trong kho kiến thức (Khớp chính xác hoặc tương đồng)
    kb = load_ai_knowledge()

    # Khớp chứa từ khóa
    for k, v in kb.items():
        if k in q_norm or q_norm in k:
            return v

    # Khớp độ tương đồng (Fuzzy matching >= 65%)
    best_match_key = None
    best_score = 0.0
    for k in kb.keys():
        score = SequenceMatcher(None, q_norm, k).ratio()
        if score > best_score:
            best_score = score
            best_match_key = k

    if best_score >= 0.65 and best_match_key:
        return kb[best_match_key]

    # 5. Nếu chưa biết -> Gợi ý người dùng dạy cho AI
    return (
        "🤔 Xin lỗi, hiện tại tôi chưa có thông tin về câu hỏi này.\n\n"
        "💡 **Bạn có thể dạy cho tôi biết câu trả lời bằng cách gõ theo cú pháp:**\n"
        f"`Dạy: {cleaned_input} | [Nhập câu trả lời đúng tại đây]`"
    )


# =====================================================
# ĐỌC FILE EXCEL
# =====================================================

def read_workbook(path: Path):

    records = []

    xls = pd.ExcelFile(
        path,
        engine="openpyxl"
    )

    class_name = path.stem

    for sheet_name in xls.sheet_names:

        raw = pd.read_excel(
            path,
            sheet_name=sheet_name,
            header=None,
            dtype=object,
            engine="openpyxl"
        )

        header_row = None
        id_col = None

        # Tìm dòng tiêu đề
        for r in range(min(len(raw), 20)):

            for c in range(raw.shape[1]):

                cell = norm(raw.iat[r, c])

                if "mã định danh" in cell and (
                    "gd" in cell or "đt" in cell
                ):
                    header_row = r
                    id_col = c
                    break

            if header_row is not None:
                break

        if header_row is None:
            continue

        top_headers = raw.iloc[header_row]

        sub_headers = (
            raw.iloc[header_row + 1]
            if header_row + 1 < len(raw)
            else pd.Series(dtype=object)
        )

        headers = []
        current_group = ""

        for c in range(raw.shape[1]):

            top = clean(top_headers.iloc[c])
            sub = clean(sub_headers.iloc[c])

            top = re.sub(
                r"\s+", " ", top.replace("\n", " ")
            ).strip()

            sub = re.sub(
                r"\s+", " ", sub.replace("\n", " ")
            ).strip()

            if c >= 5 and top:
                current_group = top

            elif c >= 5 and not top and current_group:
                top = current_group

            if top and sub and norm(top) != norm(sub):
                label = f"{top} - {sub}"
            else:
                label = top or sub or f"Cột {c + 1}"

            headers.append(
                re.sub(r"\s+", " ", label).strip()
            )

        # Xác định cột thông tin
        name_col = next(
            (
                c for c in range(raw.shape[1])
                if "họ và tên" in norm(raw.iat[header_row, c])
            ),
            2
        )

        dob_col = next(
            (
                c for c in range(raw.shape[1])
                if "ngày sinh" in norm(raw.iat[header_row, c])
            ),
            3
        )

        gender_col = next(
            (
                c for c in range(raw.shape[1])
                if "giới tính" in norm(raw.iat[header_row, c])
            ),
            4
        )

        # Đọc từng học sinh
        for r in range(header_row + 2, len(raw)):

            student_id = clean(raw.iat[r, id_col])

            if not student_id or not re.search(r"\d", student_id):
                continue

            row = raw.iloc[r]
            scores = {}

            for c in range(raw.shape[1]):

                if c <= max(
                    id_col,
                    name_col,
                    dob_col,
                    gender_col
                ):
                    continue

                value = row.iloc[c]

                if value is None or pd.isna(value):
                    continue

                if clean(value) == "":
                    continue

                label = headers[c]

                if label and not label.startswith("Cột "):
                    scores[label] = clean(value)

            records.append({

                "Mã định danh": student_id,

                "Họ và tên": clean(
                    row.iloc[name_col]
                ),

                "Ngày sinh": clean(
                    row.iloc[dob_col]
                ),

                "Giới tính": clean(
                    row.iloc[gender_col]
                ),

                "Lớp": class_name,

                "Môn học": sheet_name,

                "Điểm": scores

            })

    return records


# =====================================================
# SIDEBAR
# =====================================================

logo1_path = ROOT / "logoltt.jpg"
logo2_path = ROOT / "K.png"

with st.sidebar:

    col1, col2 = st.columns(2)

    with col1:
        if logo1_path.exists():
            st.image(
                str(logo1_path),
                use_container_width=True
            )

    with col2:
        if logo2_path.exists():
            st.image(
                str(logo2_path),
                use_container_width=True
            )

    st.markdown(
        """
        <div style="text-align:center; padding:10px 0;">
            <div style="font-size:19px; font-weight:800; color:#174b85;">
                THCS LÝ TỰ TRỌNG
            </div>
            <div style="font-size:14px; color:#64748b;">
                PHƯỜNG LONG HOA
            </div>
        </div>
        """,
        unsafe_allow_html=True
    )

    st.divider()

    st.markdown("### ⚙️ QUẢN LÝ DỮ LIỆU")

    st.caption(
        "Hệ thống tự động đọc các file Excel "
        "được đặt cùng thư mục với home.py."
    )

    refresh = st.button(
        "🔄 ĐỌC LẠI DỮ LIỆU",
        use_container_width=True
    )

    if refresh:
        st.cache_data.clear()
        st.rerun()

    st.divider()

    st.markdown("### 📂 CẤU TRÚC DỮ LIỆU")

    st.caption(
        """
        Các file Excel được đặt cùng cấp với home.py.

        Ví dụ:

- 6A1.xlsx
- 6A2.xlsx
- 7A1.xlsx
- 8A1.xlsx
- 9A1.xlsx
        """
    )

    st.divider()

    st.caption(
        "© THCS Lý Tự Trọng - Phường Long Hoa"
    )


# =====================================================
# TẢI TOÀN BỘ DỮ LIỆU
# =====================================================

@st.cache_data(show_spinner=False)
def load_all_data(file_paths, file_mtimes):

    all_records = []
    errors = []

    for file_path in file_paths:

        try:
            all_records.extend(
                read_workbook(Path(file_path))
            )

        except Exception as e:

            errors.append(
                f"{Path(file_path).name}: {e}"
            )

    return all_records, errors


files = sorted(
    p for p in ROOT.glob("*.xlsx")
    if not p.name.startswith("~$")
    and not p.name.startswith("ket_qua_")
)

if not files:

    st.warning(
        "Chưa tìm thấy file Excel. "
        "Hãy tải các file lớp như 6A1.xlsx, 6A2.xlsx "
        "lên cùng cấp với home.py."
    )

    st.stop()


file_paths = tuple(str(p) for p in files)

file_mtimes = tuple(
    p.stat().st_mtime for p in files
)

with st.spinner("⏳ Đang tải dữ liệu điểm học sinh..."):

    records, errors = load_all_data(
        file_paths,
        file_mtimes
    )


if errors:

    with st.expander("⚠️ Các file gặp lỗi khi đọc"):

        for err in errors:
            st.warning(err)


if not records:

    st.error(
        "Không tìm thấy dữ liệu học sinh. "
        "Vui lòng kiểm tra cột Mã định danh Bộ GD&ĐT."
    )

    st.stop()


total_students = len(
    set(norm(x["Mã định danh"]) for x in records)
)


# =====================================================
# HEADER TRANG CHỦ
# =====================================================

st.markdown(
    """
    <div class="header-box">
        <h1>📘 TRA CỨU ĐIỂM HỌC SINH</h1>
        <h1> TRƯỜNG THCS LÝ TỰ TRỌNG - PHƯỜNG LONG HOA</h1>
    </div>
    """,
    unsafe_allow_html=True
)


# =====================================================
# THỐNG KÊ DỮ LIỆU
# =====================================================

st.markdown(
    '<div class="section-title">📊 THÔNG TIN HỆ THỐNG</div>',
    unsafe_allow_html=True
)

col1, col2, col3 = st.columns(3)

with col1:

    st.markdown(
        f"""
        <div class="info-card">
            <div class="info-label">📁 SỐ FILE LỚP</div>
            <div class="info-value">{len(files)}</div>
        </div>
        """,
        unsafe_allow_html=True
    )

with col2:

    st.markdown(
        f"""
        <div class="info-card">
            <div class="info-label">👨‍🎓 SỐ HỌC SINH</div>
            <div class="info-value">{total_students:,}</div>
        </div>
        """,
        unsafe_allow_html=True
    )

with col3:

    st.markdown(
        f"""
        <div class="info-card">
            <div class="info-label">📋 SỐ BẢN GHI</div>
            <div class="info-value">{len(records):,}</div>
        </div>
        """,
        unsafe_allow_html=True
    )


# =====================================================
# KHU VỰC TRA CỨU
# =====================================================

st.markdown(
    '<div class="section-title">🔎 TRA CỨU THÔNG TIN KẾT QUẢ HỌC TẬP CỦA HỌC SINH</div>',
    unsafe_allow_html=True
)

query = st.text_input(
    "Nhập Mã định danh Bộ GD&ĐT",
    placeholder="Ví dụ: 012345678901",
    help="Nhập chính xác mã định danh của học sinh."
).strip()

st.markdown(
    """
    <div style="font-size:13px; color:#64748b; margin-top:5px;">
        💡 Nhập mã định danh Bộ GD và ĐT để xem thông tin và kết quả học tập.
    </div>
    """,
    unsafe_allow_html=True
)


# =====================================================
# HIỂN THỊ KẾT QUẢ
# =====================================================

matches = []

if query:

    matches = [
        r for r in records
        if norm(r["Mã định danh"]) == norm(query)
    ]

    if not matches:

        st.error(
            "❌ Không tìm thấy học sinh có mã định danh này. "
            "Vui lòng kiểm tra lại thông tin."
        )

    else:

        first = matches[0]

        # ---------------------------------------------
        # THÔNG TIN CÁ NHÂN
        # ---------------------------------------------

        st.markdown(
            '<div class="section-title">👨‍🎓 THÔNG TIN HỌC SINH</div>',
            unsafe_allow_html=True
        )

        safe_name = html.escape(
            first["Họ và tên"] or "—"
        )

        st.markdown(
            f"""
            <div class="student-card">
                <div class="student-label">
                    HỌ VÀ TÊN HỌC SINH
                </div>
                <div class="student-name">
                    {safe_name}
                </div>
            </div>
            """,
            unsafe_allow_html=True
        )

        # Các lớp
        classes = ", ".join(
            sorted(set(r["Lớp"] for r in matches))
        )

        c1, c2, c3 = st.columns(3)

        with c1:

            st.markdown(
                f"""
                <div class="info-card">
                    <div class="info-label">🏫 LỚP</div>
                    <div class="info-value">
                        {html.escape(classes or "—")}
                    </div>
                </div>
                """,
                unsafe_allow_html=True
            )

        with c2:

            st.markdown(
                f"""
                <div class="info-card">
                    <div class="info-label">🎂 NGÀY SINH</div>
                    <div class="info-value">
                        {html.escape(first["Ngày sinh"] or "—")}
                    </div>
                </div>
                """,
                unsafe_allow_html=True
            )

        with c3:

            st.markdown(
                f"""
                <div class="info-card">
                    <div class="info-label">👤 GIỚI TÍNH</div>
                    <div class="info-value">
                        {html.escape(first["Giới tính"] or "—")}
                    </div>
                </div>
                """,
                unsafe_allow_html=True
            )

        # ---------------------------------------------
        # ĐIỂM THEO TỪNG MÔN
        # ---------------------------------------------

        st.markdown(
            '<div class="section-title">📚 KẾT QUẢ HỌC TẬP</div>',
            unsafe_allow_html=True
        )

        st.caption(
            f"Tìm thấy {len(matches)} bảng điểm tương ứng với học sinh."
        )

        for i, rec in enumerate(matches):

            subject = rec["Môn học"]
            class_name = rec["Lớp"]

            with st.expander(
                f"📖 {subject}  |  Lớp {class_name}",
                expanded=True
            ):

                if rec["Điểm"]:

                    score_items = []

                    for k, v in rec["Điểm"].items():

                        ten_cot = html.escape(str(k))
                        gia_tri = html.escape(str(v))

                        score_items.append(
                            f'<div class="score-item">'
                            f'<div class="score-label">{ten_cot}</div>'
                            f'<div class="score-value">{gia_tri}</div>'
                            f'</div>'
                        )

                    score_html = (
                        '<div class="score-grid">'
                        + "".join(score_items)
                        + '</div>'
                    )

                    st.markdown(
                        score_html,
                        unsafe_allow_html=True
                    )

                else:

                    st.info("Chưa có dữ liệu điểm cho môn học này.")

        # ---------------------------------------------
        # XUẤT EXCEL
        # ---------------------------------------------

        st.markdown(
            '<div class="section-title">📥 TẢI KẾT QUẢ HỌC TẬP</div>',
            unsafe_allow_html=True
        )

        export_rows = []

        for rec in matches:

            row = {

                "Mã định danh": rec["Mã định danh"],

                "Họ và tên": rec["Họ và tên"],

                "Lớp": rec["Lớp"],

                "Môn học": rec["Môn học"]

            }

            row.update(rec["Điểm"])

            export_rows.append(row)

        out = io.BytesIO()

        with pd.ExcelWriter(
            out,
            engine="openpyxl"
        ) as writer:

            pd.DataFrame(export_rows).to_excel(
                writer,
                index=False,
                sheet_name="KetQua"
            )

        st.download_button(
            label="⬇️ TẢI KẾT QUẢ HỌC TẬP EXCEL",
            data=out.getvalue(),
            file_name=f"ket_qua_{clean(query)}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True
        )

        st.success(
            "Tra cứu thành công! "
            "Bạn có thể tải kết quả học tập về máy tính."
        )


# =====================================================
# THÔNG TIN FILE DỮ LIỆU
# =====================================================

with st.expander("📂 DANH SÁCH FILE EXCEL ĐANG SỬ DỤNG"):

    for p in files:

        st.write(f"📄 {p.name}")


# =====================================================
# TRỢ LÝ ẢO MINIAI (PHÍA DƯỚI TRA CỨU, TRÊN FOOTER)
# =====================================================

st.markdown(
    """
    <div class="ai-header">
        🤖 TRỢ LÝ ẢO MINIAI - HỖ TRỢ HỌC TẬP & TRA CỨU
    </div>
    """,
    unsafe_allow_html=True
)

# Khởi tạo lịch sử hội thoại
if "ai_messages" not in st.session_state:
    st.session_state.ai_messages = [
        {
            "role": "assistant",
            "content": (
                "Xin chào! Tôi là **MiniAI** của Trường THCS Lý Tự Trọng. "
                "Bạn có thể chọn nhanh câu hỏi bên dưới hoặc nhập câu hỏi của riêng mình.\n\n"
                "💡 *Mẹo: Bạn có thể dạy kiến thức mới cho tôi bằng cú pháp:* `Dạy: Câu hỏi | Câu trả lời`"
            )
        }
    ]

# Các nút gợi ý câu hỏi nhanh
st.caption("⚡ Câu hỏi gợi ý nhanh:")
q_col1, q_col2, q_col3, q_col4 = st.columns(4)

quick_prompt = None
with q_col1:
    if st.button("❓ Quên mã định danh?", use_container_width=True):
        quick_prompt = "Quên mã định danh"
with q_col2:
    if st.button("🧮 Cách tính điểm TB?", use_container_width=True):
        quick_prompt = "Cách tính điểm trung bình"
with q_col3:
    if st.button("⚠️ Điểm bị sai sót?", use_container_width=True):
        quick_prompt = "Điểm sai"
with q_col4:
    if st.button("📊 Phân tích điểm của em", use_container_width=True):
        quick_prompt = "Phân tích điểm của em"

# Hiển thị khung chat trong container có chiều cao cố định để gọn giao diện
chat_container = st.container(height=320)
with chat_container:
    for msg in st.session_state.ai_messages:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

# Form nhập câu hỏi (dùng form thay vì st.chat_input để đặt cố định phía trên Footer)
with st.form(key="mini_ai_form", clear_on_submit=True):
    in_col1, in_col2 = st.columns([5, 1])
    with in_col1:
        user_text = st.text_input(
            "Nhập câu hỏi cho MiniAI",
            placeholder="Ví dụ: Cách tính điểm trung bình? hoặc Dạy: Câu hỏi | Câu trả lời",
            label_visibility="collapsed"
        )
    with in_col2:
        submit_chat = st.form_submit_button("Gửi ✉️", use_container_width=True)

# Xử lý câu hỏi từ nút bấm nhanh hoặc ô nhập liệu
final_prompt = quick_prompt if quick_prompt else (user_text.strip() if submit_chat and user_text.strip() else None)

if final_prompt:
    st.session_state.ai_messages.append({"role": "user", "content": final_prompt})
    reply = get_ai_response(final_prompt, current_matches=matches)
    st.session_state.ai_messages.append({"role": "assistant", "content": reply})
    st.rerun()

# Nút xóa lịch sử trò chuyện nhỏ gọn
if len(st.session_state.ai_messages) > 1:
    if st.button("🗑️ Xóa lịch sử trò chuyện MiniAI"):
        st.session_state.ai_messages = [st.session_state.ai_messages[0]]
        st.rerun()


# =====================================================
# FOOTER
# =====================================================

st.markdown(
    """
    <div class="footer">
        <b>TRƯỜNG THCS LÝ TỰ TRỌNG - PHƯỜNG LONG HOA</b>
        <br>
        Hệ thống tra cứu kết quả học tập học sinh miễn phí, không thương mại
        <br>
        © 2026 - Bản quyền thuộc TK và nhà trường
    </div>
    """,
    unsafe_allow_html=True
)
