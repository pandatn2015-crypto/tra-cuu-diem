import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
from pathlib import Path
import os
import re
import io
import html
import json
from difflib import SequenceMatcher
import requests
import base64

# =====================================================
# CẤU HÌNH TRANG & HỆ THỐNG
# =====================================================

st.set_page_config(
    page_title="Tra cứu điểm - THCS Lý Tự Trọng",
    page_icon="📘",
    layout="wide",
    initial_sidebar_state="expanded"
)

ROOT = Path(__file__).resolve().parent
KNOWLEDGE_FILE = ROOT / "ai_knowledge.json"
STATUS_FILE = ROOT / "system_status.json"

# Mật khẩu Admin (Ưu tiên lấy từ st.secrets nếu deploy online, mặc định là "admin123")
try:
    ADMIN_PASSWORD = st.secrets["ADMIN_PASSWORD"]
except Exception:
    ADMIN_PASSWORD = "admin123"


# =====================================================
# CẤU HÌNH VÀ HÀM LÀM VIỆC VỚI GITHUB
# =====================================================

def get_secret(name, default=""):
    """Đọc cấu hình từ Streamlit Secrets."""
    try:
        return str(st.secrets.get(name, default)).strip()
    except Exception:
        return default


GITHUB_TOKEN = get_secret("GITHUB_TOKEN")
GITHUB_REPO = get_secret("GITHUB_REPO")       # dạng: username/repository
GITHUB_BRANCH = get_secret("GITHUB_BRANCH", "main") or "main"
GITHUB_DATA_DIR = get_secret("GITHUB_DATA_DIR").strip("/")


def github_is_configured():
    return bool(GITHUB_TOKEN and GITHUB_REPO)


def github_headers():
    if not github_is_configured():
        raise RuntimeError(
            "Chưa cấu hình GITHUB_TOKEN và GITHUB_REPO trong Streamlit Secrets."
        )

    return {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28"
    }


def github_file_path(filename):
    """Tạo đường dẫn file trong repository, không cho phép đi ra ngoài thư mục."""
    safe_name = os.path.basename(str(filename)).strip()
    if not safe_name or safe_name != str(filename).strip():
        raise ValueError("Tên file không hợp lệ.")

    if not safe_name.lower().endswith(".xlsx") or safe_name.startswith("~$"):
        raise ValueError("Chỉ chấp nhận file Excel .xlsx hợp lệ.")

    parts = [p for p in [GITHUB_DATA_DIR, safe_name] if p]
    return "/".join(parts)


def github_api_url(path=""):
    base = f"https://api.github.com/repos/{GITHUB_REPO}"
    return f"{base}/{path}" if path else base


def github_request_error(response):
    """Thông báo lỗi dễ hiểu từ GitHub API."""
    try:
        detail = response.json().get("message", response.text)
    except Exception:
        detail = response.text

    if response.status_code == 401:
        return "GitHub Token không hợp lệ hoặc đã hết hạn (401)."
    if response.status_code == 403:
        return (
            "GitHub từ chối quyền truy cập (403). Kiểm tra quyền Contents "
            "Read and write, quyền truy cập repository và giới hạn API."
        )
    if response.status_code == 404:
        return (
            "Không tìm thấy repository/nhánh/thư mục hoặc token chưa được "
            "cấp quyền truy cập (404)."
        )
    if response.status_code == 409:
        return "Repository đang có thay đổi xung đột. Hãy tải lại danh sách rồi thử lại."
    if response.status_code == 422:
        return f"GitHub không chấp nhận dữ liệu (422): {detail}"
    return f"GitHub API lỗi HTTP {response.status_code}: {detail}"


def github_list_excel_files():
    """Lấy danh sách file Excel trực tiếp từ GitHub."""
    folder = GITHUB_DATA_DIR
    path = f"contents/{folder}" if folder else "contents"
    url = github_api_url(path)

    response = requests.get(
        url,
        headers=github_headers(),
        params={"ref": GITHUB_BRANCH},
        timeout=30
    )

    if not response.ok:
        raise RuntimeError(github_request_error(response))

    items = response.json()
    if not isinstance(items, list):
        raise RuntimeError(
            "Đường dẫn GITHUB_DATA_DIR không phải thư mục. "
            "Hãy kiểm tra lại cấu hình trong Secrets."
        )

    return sorted(
        [
            item for item in items
            if item.get("type") == "file"
            and item.get("name", "").lower().endswith(".xlsx")
            and not item.get("name", "").startswith(("~$", "ket_qua_"))
        ],
        key=lambda x: x["name"].lower()
    )


def github_get_file_info(filename):
    path = github_file_path(filename)
    url = github_api_url("contents/" + requests.utils.requote_uri(path))

    response = requests.get(
        url,
        headers=github_headers(),
        params={"ref": GITHUB_BRANCH},
        timeout=30
    )

    if response.status_code == 404:
        return None

    if not response.ok:
        raise RuntimeError(github_request_error(response))

    return response.json()


def github_upload_file(filename, file_bytes):
    """Tạo mới hoặc cập nhật file Excel trên GitHub."""
    path = github_file_path(filename)
    old_file = github_get_file_info(filename)

    payload = {
        "message": f"Upload/Update {filename}",
        "content": base64.b64encode(file_bytes).decode("ascii"),
        "branch": GITHUB_BRANCH
    }

    if old_file:
        payload["sha"] = old_file["sha"]

    url = github_api_url("contents/" + requests.utils.requote_uri(path))
    response = requests.put(
        url,
        headers=github_headers(),
        json=payload,
        timeout=60
    )

    if not response.ok:
        raise RuntimeError(github_request_error(response))

    return response.json()


def github_delete_file(filename):
    """Xóa file Excel trên GitHub bằng SHA hiện tại."""
    path = github_file_path(filename)
    old_file = github_get_file_info(filename)

    if not old_file:
        raise FileNotFoundError(f"Không tìm thấy file {filename} trên GitHub.")

    payload = {
        "message": f"Delete {filename}",
        "sha": old_file["sha"],
        "branch": GITHUB_BRANCH
    }

    url = github_api_url("contents/" + requests.utils.requote_uri(path))
    response = requests.delete(
        url,
        headers=github_headers(),
        json=payload,
        timeout=30
    )

    if not response.ok:
        raise RuntimeError(github_request_error(response))

    return True


def sync_github_files():
    """
    Đồng bộ các file Excel trong thư mục GitHub về thư mục ứng dụng.
    GitHub là nguồn dữ liệu chính.
    """
    remote_files = github_list_excel_files()
    remote_names = {item["name"] for item in remote_files}

    # Xóa các file Excel cũ ở máy chủ nếu chúng không còn trên GitHub.
    for local_file in ROOT.glob("*.xlsx"):
        if (
            not local_file.name.startswith(("~$", "ket_qua_"))
            and local_file.name not in remote_names
        ):
            local_file.unlink(missing_ok=True)

    # Tải từng file từ GitHub về máy chủ.
    for item in remote_files:
        filename = item["name"]
        file_info = github_get_file_info(filename)

        if not file_info:
            raise RuntimeError(f"File {filename} biến mất trong lúc đồng bộ.")

        # Dùng API contents để lấy nội dung; hỗ trợ file thông thường.
        download_url = file_info.get("download_url")
        if not download_url:
            raise RuntimeError(f"GitHub không cung cấp đường dẫn tải {filename}.")

        download_response = requests.get(
            download_url,
            headers=github_headers(),
            timeout=60
        )

        if not download_response.ok:
            raise RuntimeError(
                f"Không tải được {filename}: "
                f"{github_request_error(download_response)}"
            )

        (ROOT / filename).write_bytes(download_response.content)

    return len(remote_files)


def get_maintenance_status() -> dict:
    """Đọc trạng thái đang cập nhật điểm từ file JSON để áp dụng cho mọi người dùng."""
    default_state = {
        "is_updating": False,
        "message": "Hệ thống đang 'tút tát' lại bảng điểm cho thật mượt mà và chính xác. Quý phụ huynh và các em vui lòng đợi trong giây lát rồi bấm tra cứu lại nhé!"
    }
    if STATUS_FILE.exists():
        try:
            with open(STATUS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                default_state.update(data)
        except Exception:
            pass
    return default_state


def save_maintenance_status(is_updating: bool, message: str):
    """Lưu trạng thái cập nhật điểm vào file JSON."""
    try:
        with open(STATUS_FILE, "w", encoding="utf-8") as f:
            json.dump(
                {"is_updating": is_updating, "message": message.strip()},
                f,
                ensure_ascii=False,
                indent=2
            )
    except Exception as e:
        st.error(f"Lỗi khi lưu trạng thái hệ thống: {e}")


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

/* Thông báo đang cập nhật điểm */
.maintenance-banner {
    background: linear-gradient(135deg, #fffbeb, #fef3c7);
    border: 2px solid #f59e0b;
    border-left: 8px solid #d97706;
    border-radius: 14px;
    padding: 24px;
    margin: 20px 0 25px 0;
    box-shadow: 0 4px 12px rgba(217, 119, 6, 0.12);
}

.maintenance-title {
    color: #b45309;
    font-size: 21px;
    font-weight: 800;
    margin-bottom: 8px;
}

.maintenance-text {
    color: #78350f;
    font-size: 16px;
    line-height: 1.6;
    margin: 0;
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
    return re.sub(r"\s+", " ", str(value)).strip().casefold()


def clean(value):
    if value is None or pd.isna(value):
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def norm_id(value):
    """Chuẩn hóa mã định danh: bỏ khoảng trắng thừa và giữ đủ 12 chữ số nếu là dãy số."""
    s = re.sub(r"\s+", "", clean(value)).casefold()
    if s.isdigit() and len(s) < 12:
        return s.zfill(12)
    return s


# =====================================================
# MODULE MINIAI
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


@st.cache_data(show_spinner=False)
def load_ai_knowledge(file_mtime: float = 0.0):
    merged = DEFAULT_KNOWLEDGE.copy()
    if KNOWLEDGE_FILE.exists():
        try:
            with open(KNOWLEDGE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    for k, v in data.items():
                        merged[norm(k)] = str(v).strip()
                elif isinstance(data, list):
                    for item in data:
                        if isinstance(item, dict) and "question" in item and "answer" in item:
                            merged[norm(item["question"])] = str(item["answer"]).strip()
        except Exception:
            pass
    return merged


def contains_sensitive_content(text: str) -> bool:
    normalized = norm(text)
    for bad_word in SENSITIVE_KEYWORDS:
        pattern = r"(?:^|\W)" + re.escape(bad_word) + r"(?:$|\W)"
        if re.search(pattern, normalized):
            return True
    return False


def analyze_student_scores(matches):
    if not matches:
        return None

    student_name = matches[0]["Họ và tên"]
    subject_avgs = {}

    for rec in matches:
        subj = rec["Môn học"]
        scores = rec["Điểm"]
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


def get_ai_response(user_input: str, current_matches=None, is_updating: bool = False) -> str:
    if contains_sensitive_content(user_input):
        return (
            "🚫 **Cảnh báo:** Nội dung của bạn chứa từ ngữ không phù hợp với môi trường học đường. "
            "MiniAI xin phép từ chối trả lời."
        )

    q_norm = norm(user_input)

    if any(kw in q_norm for kw in ["nhận xét", "phân tích", "điểm của em", "điểm của tôi", "môn nào cao", "học lực"]):
        if is_updating:
            return "🚧 Hệ thống hiện **đang cập nhật dữ liệu điểm** nên tạm khóa tra cứu. Bạn vui lòng quay lại sau khi nhà trường hoàn tất cập nhật nhé!"
        if current_matches:
            analysis = analyze_student_scores(current_matches)
            if analysis:
                return analysis
        else:
            return "💡 Bạn hãy nhập **Mã định danh** ở khung tra cứu phía trên trước, sau đó hỏi lại để tôi phân tích bảng điểm nhé!"

    kb_mtime = KNOWLEDGE_FILE.stat().st_mtime if KNOWLEDGE_FILE.exists() else 0.0
    kb = load_ai_knowledge(kb_mtime)

    for k, v in kb.items():
        if k in q_norm or q_norm in k:
            return v

    best_match_key = None
    best_score = 0.0
    for k in kb.keys():
        score = SequenceMatcher(None, q_norm, k).ratio()
        if score > best_score:
            best_score = score
            best_match_key = k

    if best_score >= 0.65 and best_match_key:
        return kb[best_match_key]

    return (
        "🤔 Xin lỗi, hiện tại tôi chưa có dữ liệu về câu hỏi này.\n\n"
        "Bạn có thể hỏi về **cách tra cứu điểm, cách tính điểm trung bình, thông tin trường** "
        "hoặc liên hệ **Giáo viên chủ nhiệm** để được hỗ trợ trực tiếp."
    )


# =====================================================
# ĐỌC FILE EXCEL
# =====================================================

def read_workbook(path: Path):
    records = []
    xls = pd.ExcelFile(path, engine="openpyxl")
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

        for r in range(min(len(raw), 20)):
            for c in range(raw.shape[1]):
                cell = norm(raw.iat[r, c])
                if "mã định danh" in cell and ("gd" in cell or "đt" in cell):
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

            top = re.sub(r"\s+", " ", top.replace("\n", " ")).strip()
            sub = re.sub(r"\s+", " ", sub.replace("\n", " ")).strip()

            if c >= 5 and top:
                current_group = top
            elif c >= 5 and not top and current_group:
                top = current_group

            if top and sub and norm(top) != norm(sub):
                label = f"{top} - {sub}"
            else:
                label = top or sub or f"Cột {c + 1}"

            headers.append(re.sub(r"\s+", " ", label).strip())

        name_col = next(
            (c for c in range(raw.shape[1]) if "họ và tên" in norm(raw.iat[header_row, c])),
            2
        )
        dob_col = next(
            (c for c in range(raw.shape[1]) if "ngày sinh" in norm(raw.iat[header_row, c])),
            3
        )
        gender_col = next(
            (c for c in range(raw.shape[1]) if "giới tính" in norm(raw.iat[header_row, c])),
            4
        )

        for r in range(header_row + 2, len(raw)):
            student_id = clean(raw.iat[r, id_col])
            if not student_id or not re.search(r"\d", student_id):
                continue

            row = raw.iloc[r]
            scores = {}

            for c in range(raw.shape[1]):
                if c <= max(id_col, name_col, dob_col, gender_col):
                    continue

                value = row.iloc[c]
                if value is None or pd.isna(value) or clean(value) == "":
                    continue

                label = headers[c]
                if label and not label.startswith("Cột "):
                    scores[label] = clean(value)

            records.append({
                "Mã định danh": student_id,
                "Họ và tên": clean(row.iloc[name_col]),
                "Ngày sinh": clean(row.iloc[dob_col]),
                "Giới tính": clean(row.iloc[gender_col]),
                "Lớp": class_name,
                "Môn học": sheet_name,
                "Điểm": scores
            })

    return records


# =====================================================
# LẤY TRẠNG THÁI HỆ THỐNG HIỆN TẠI
# =====================================================

status_data = get_maintenance_status()
is_updating = status_data["is_updating"]
updating_msg = status_data["message"]

if "is_admin" not in st.session_state:
    st.session_state.is_admin = False

# Đồng bộ GitHub một lần cho mỗi phiên người dùng.
# Tránh gọi GitHub API liên tục ở mọi lần Streamlit rerun.
if "github_sync_done" not in st.session_state:
    st.session_state.github_sync_done = True
    st.session_state.github_sync_error = ""

    if github_is_configured():
        try:
            sync_github_files()
        except Exception as e:
            st.session_state.github_sync_error = str(e)


# =====================================================
# SIDEBAR (CHỈ ADMIN ĐĂNG NHẬP MỚI THẤY QUẢN LÝ DỮ LIỆU)
# =====================================================

logo1_path = ROOT / "logoltt.jpg"
logo2_path = ROOT / "K.png"

with st.sidebar:
    col1, col2 = st.columns(2)
    with col1:
        if logo1_path.exists():
            st.image(str(logo1_path), use_container_width=True)
    with col2:
        if logo2_path.exists():
            st.image(str(logo2_path), use_container_width=True)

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

    # Khu vực đăng nhập & quản trị dành riêng cho Admin
    if not st.session_state.is_admin:
        with st.expander("🔐 Quản trị viên (Admin)", expanded=False):
            with st.form("admin_login_form", clear_on_submit=True):
                pwd_input = st.text_input(
                    "Mật khẩu quản trị",
                    type="password",
                    placeholder="Nhập mật khẩu Admin..."
                )
                login_btn = st.form_submit_button("Đăng nhập", use_container_width=True)
                if login_btn:
                    if pwd_input == ADMIN_PASSWORD:
                        st.session_state.is_admin = True
                        st.rerun()
                    else:
                        st.error("Sai mật khẩu quản trị!")
    else:
        st.success("✅ Đã đăng nhập quyền Admin")
        st.markdown("### ⚙️ QUẢN LÝ DỮ LIỆU")

        # Đồng bộ dữ liệu trực tiếp từ GitHub
        if not github_is_configured():
            st.error(
                "Chưa cấu hình GitHub. Hãy khai báo GITHUB_TOKEN và "
                "GITHUB_REPO trong Streamlit Secrets."
            )
        elif st.session_state.get("github_sync_error"):
            st.error(
                "Lỗi đồng bộ GitHub: "
                + st.session_state.github_sync_error
            )

        if st.button("🔄 ĐỒNG BỘ / ĐỌC LẠI TỪ GITHUB",
                     use_container_width=True):
            if not github_is_configured():
                st.error("Chưa cấu hình GitHub trong Streamlit Secrets.")
            else:
                try:
                    with st.spinner("Đang đồng bộ dữ liệu từ GitHub..."):
                        total = sync_github_files()
                    st.session_state.github_sync_error = ""
                    st.cache_data.clear()
                    st.success(f"Đã đồng bộ {total} file Excel từ GitHub.")
                    st.rerun()
                except Exception as e:
                    st.error(f"Đồng bộ thất bại: {e}")

        st.markdown("---")
        st.markdown("### 📤 UP NHANH FILE EXCEL LỚP")

        uploaded_files = st.file_uploader(
            "Chọn file Excel (.xlsx)",
            type=["xlsx"],
            accept_multiple_files=True,
            key="admin_excel_uploader",
            help="Ví dụ: 6A1.xlsx, 7A2.xlsx... Tên file sẽ là tên lớp."
        )

        if uploaded_files:
            if st.button("⬆️ LƯU & CẬP NHẬT NGAY",
                         use_container_width=True):
                if not github_is_configured():
                    st.error("Chưa cấu hình GitHub trong Streamlit Secrets.")
                else:
                    saved_count = 0

                    for up_file in uploaded_files:
                        safe_name = os.path.basename(up_file.name).strip()

                        if (
                            not safe_name.lower().endswith(".xlsx")
                            or safe_name.startswith(("~$", "ket_qua_"))
                        ):
                            st.error(f"File không hợp lệ: {safe_name}")
                            continue

                        try:
                            file_bytes = up_file.getvalue()

                            with st.spinner(
                                f"Đang tải {safe_name} lên GitHub..."
                            ):
                                github_upload_file(safe_name, file_bytes)

                            # Cập nhật bản làm việc trên máy chủ sau khi GitHub thành công.
                            (ROOT / safe_name).write_bytes(file_bytes)
                            saved_count += 1
                            st.success(f"Đã tải {safe_name} lên GitHub.")
                        except Exception as e:
                            st.error(f"Không tải được {safe_name}: {e}")

                    if saved_count:
                        st.cache_data.clear()
                        st.session_state.github_sync_error = ""
                        st.rerun()

        st.markdown("---")
        st.markdown("### 🗑️ XÓA NHANH FILE EXCEL LỚP")

        # Danh sách file lấy trực tiếp từ GitHub, không lấy theo file cache local.
        current_excel_files = []

        if github_is_configured():
            try:
                current_excel_files = [
                    item["name"] for item in github_list_excel_files()
                ]
            except Exception as e:
                st.error(f"Không đọc được danh sách file GitHub: {e}")
        else:
            st.info("Cần cấu hình GitHub để quản lý file trực tuyến.")

        if current_excel_files:
            files_to_delete = st.multiselect(
                "Chọn file cần xóa trên GitHub:",
                options=current_excel_files,
                key="admin_excel_delete_select"
            )
            confirm_delete = st.checkbox(
                "Xác nhận xóa vĩnh viễn các file đã chọn trên GitHub",
                key="admin_confirm_delete"
            )

            if st.button("🗑️ XÓA FILE ĐÃ CHỌN",
                         use_container_width=True):
                if not files_to_delete:
                    st.warning("Bạn chưa chọn file nào.")
                elif not confirm_delete:
                    st.warning("Vui lòng tích vào ô xác nhận trước khi xóa.")
                elif not github_is_configured():
                    st.error("Chưa cấu hình GitHub trong Streamlit Secrets.")
                else:
                    deleted_count = 0

                    for fname in files_to_delete:
                        try:
                            with st.spinner(
                                f"Đang xóa {fname} trên GitHub..."
                            ):
                                github_delete_file(fname)

                            local_file = ROOT / os.path.basename(fname)
                            local_file.unlink(missing_ok=True)

                            deleted_count += 1
                            st.success(f"Đã xóa {fname} trên GitHub.")
                        except Exception as e:
                            st.error(f"Không xóa được {fname}: {e}")

                    if deleted_count:
                        st.cache_data.clear()
                        st.session_state.github_sync_error = ""
                        st.rerun()
        else:
            st.caption("Không có file Excel nào trên GitHub.")

        st.markdown("---")
        st.markdown("### 🚧 TRẠNG THÁI TRA CỨU")

        # 2. Chức năng bật/tắt thông báo đang cập nhật điểm
        new_updating_state = st.toggle(
            "Bật thông báo đang cập nhật điểm",
            value=is_updating,
            help="Khi bật, học sinh sẽ thấy thông báo hệ thống đang cập nhật điểm."
        )

        custom_msg = st.text_area(
            "Nội dung thông báo hiển thị:",
            value=updating_msg,
            height=110
        )

        if st.button("💾 LƯU TRẠNG THÁI", use_container_width=True):
            save_maintenance_status(new_updating_state, custom_msg)
            st.toast("Đã cập nhật trạng thái hệ thống!", icon="✅")
            st.rerun()

        st.markdown("---")
        if st.button("🚪 Đăng xuất Admin", use_container_width=True):
            st.session_state.is_admin = False
            st.rerun()

    st.divider()
    st.caption("© THCS Lý Tự Trọng - Phường Long Hoa")


# =====================================================
# TẢI TOÀN BỘ DỮ LIỆU
# =====================================================

@st.cache_data(show_spinner=False)
def load_all_data(file_paths, file_mtimes):
    all_records = []
    errors = []

    for file_path in file_paths:
        try:
            all_records.extend(read_workbook(Path(file_path)))
        except Exception as e:
            errors.append(f"{Path(file_path).name}: {e}")

    return all_records, errors


files = sorted(
    p for p in ROOT.glob("*.xlsx")
    if not p.name.startswith("~$")
    and not p.name.startswith("ket_qua_")
)

no_files_mode = len(files) == 0
records = []
errors = []

if not no_files_mode:
    file_paths = tuple(str(p) for p in files)
    file_mtimes = tuple(p.stat().st_mtime for p in files)

    with st.spinner("⏳ Đang tải dữ liệu điểm học sinh..."):
        records, errors = load_all_data(file_paths, file_mtimes)

    if errors and st.session_state.is_admin:
        with st.expander("⚠️ Các file gặp lỗi khi đọc (Chỉ Admin thấy)"):
            for err in errors:
                st.warning(err)

total_students = len(set(norm_id(x["Mã định danh"]) for x in records)) if records else 0
show_updating_banner = is_updating or no_files_mode

if no_files_mode and not is_updating:
    effective_updating_msg = (
        "Nhà trường đang chuẩn bị và cập nhật bảng điểm các lớp lên hệ thống. "
        "Quý phụ huynh và các em vui lòng quay lại sau ít phút nhé!"
    )
else:
    effective_updating_msg = updating_msg


# =====================================================
# HEADER TRANG CHỦ
# =====================================================

st.markdown(
    """
    <div class="header-box">
        <h1>📘 TRA CỨU ĐIỂM HỌC SINH</h1>
        <h1>TRƯỜNG THCS LÝ TỰ TRỌNG - PHƯỜNG LONG HOA</h1>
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
# KHU VỰC TRA CỨU (HOẶC THÔNG BÁO ĐANG CẬP NHẬT ĐIỂM)
# =====================================================

matches = []

if show_updating_banner:
    safe_updating_msg = html.escape(effective_updating_msg).replace("\n", "<br>")
    st.markdown(
        f"""
        <div class="maintenance-banner">
            <div class="maintenance-title">🚧 THÔNG BÁO: HỆ THỐNG ĐANG CẬP NHẬT ĐIỂM</div>
            <p class="maintenance-text">{safe_updating_msg}</p>
        </div>
        """,
        unsafe_allow_html=True
    )

    if st.session_state.is_admin:
        if no_files_mode:
            st.info("ℹ️ **Ghi chú dành cho Admin:** Hiện chưa có file Excel lớp nào trong thư mục nên hệ thống tự động hiển thị thông báo đang cập nhật điểm. Bạn hãy tải file Excel lên ở thanh bên trái để mở tra cứu.")
        else:
            st.info("ℹ️ **Ghi chú dành cho Admin:** Chế độ đang cập nhật điểm đang BẬT. Học sinh hiện chỉ thấy thông báo trên và tạm thời không tra cứu được điểm cho đến khi bạn tắt chế độ này ở thanh bên trái.")

else:
    st.markdown(
        '<div class="section-title">🔎 TRA CỨU THÔNG TIN KẾT QUẢ HỌC TẬP CỦA HỌC SINH</div>',
        unsafe_allow_html=True
    )

    query = st.text_input(
        "Nhập Mã định danh Bộ GD&ĐT",
        placeholder="Ví dụ: 012345678901",
        help="Nhập chính xác mã định danh của học sinh."
    ).strip()

    if query:
        target_id = norm_id(query)
        matches = [
            r for r in records
            if norm_id(r["Mã định danh"]) == target_id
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

            safe_name = html.escape(first["Họ và tên"] or "—")

            st.markdown(
                f"""
                <div class="student-card">
                    <div class="student-label">HỌ VÀ TÊN HỌC SINH</div>
                    <div class="student-name">{safe_name}</div>
                </div>
                """,
                unsafe_allow_html=True
            )

            classes = ", ".join(sorted(set(r["Lớp"] for r in matches)))

            c1, c2, c3 = st.columns(3)

            with c1:
                st.markdown(
                    f"""
                    <div class="info-card">
                        <div class="info-label">🏫 LỚP</div>
                        <div class="info-value">{html.escape(classes or "—")}</div>
                    </div>
                    """,
                    unsafe_allow_html=True
                )

            with c2:
                st.markdown(
                    f"""
                    <div class="info-card">
                        <div class="info-label">🎂 NGÀY SINH</div>
                        <div class="info-value">{html.escape(first["Ngày sinh"] or "—")}</div>
                    </div>
                    """,
                    unsafe_allow_html=True
                )

            with c3:
                st.markdown(
                    f"""
                    <div class="info-card">
                        <div class="info-label">👤 GIỚI TÍNH</div>
                        <div class="info-value">{html.escape(first["Giới tính"] or "—")}</div>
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

            st.caption(f"Tìm thấy {len(matches)} bảng điểm tương ứng với học sinh.")

            for i, rec in enumerate(matches):
                subject = rec["Môn học"]
                class_name = rec["Lớp"]

                with st.expander(f"📖 {subject}  |  Lớp {class_name}", expanded=True):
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

                        score_html = '<div class="score-grid">' + "".join(score_items) + '</div>'
                        st.markdown(score_html, unsafe_allow_html=True)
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
            with pd.ExcelWriter(out, engine="openpyxl") as writer:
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

if "ai_messages" not in st.session_state:
    st.session_state.ai_messages = [
        {
            "role": "assistant",
            "content": (
                "Xin chào! Tôi là **MiniAI** của Trường THCS Lý Tự Trọng. "
                "Bạn có thể chọn nhanh câu hỏi bên dưới hoặc nhập câu hỏi cần giải đáp về tra cứu điểm và thông tin nhà trường."
            )
        }
    ]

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

chat_container = st.container(height=320)
with chat_container:
    for msg in st.session_state.ai_messages:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

    if len(st.session_state.ai_messages) > 1:
        components.html(
            """
            <script>
            const containers = window.parent.document.querySelectorAll('[data-testid="stVerticalBlockBorderWrapper"]');
            containers.forEach(c => {
                if (c.scrollHeight > c.clientHeight) {
                    c.scrollTop = c.scrollHeight;
                }
            });
            </script>
            """,
            height=0,
        )

with st.form(key="mini_ai_form", clear_on_submit=True):
    in_col1, in_col2 = st.columns([5, 1])
    with in_col1:
        user_text = st.text_input(
            "Nhập câu hỏi cho MiniAI",
            placeholder="Ví dụ: Cách tính điểm trung bình? hoặc Địa chỉ trường ở đâu?",
            label_visibility="collapsed"
        )
    with in_col2:
        submit_chat = st.form_submit_button("Gửi ✉️", use_container_width=True)

final_prompt = quick_prompt if quick_prompt else (user_text.strip() if submit_chat and user_text.strip() else None)

if final_prompt:
    st.session_state.ai_messages.append({"role": "user", "content": final_prompt})
    reply = get_ai_response(final_prompt, current_matches=matches, is_updating=is_updating)
    st.session_state.ai_messages.append({"role": "assistant", "content": reply})
    st.rerun()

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
