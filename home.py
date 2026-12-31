import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
from pathlib import Path
import os
import re
import io
import html
import json
import base64
import secrets
import string
import urllib.request
import urllib.error
from urllib.parse import quote
from difflib import SequenceMatcher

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
ACCOUNTS_FILE = ROOT / "accounts.xlsx"

# Mật khẩu Admin (Ưu tiên lấy từ st.secrets nếu deploy online, mặc định là "admin123")
try:
    ADMIN_PASSWORD = st.secrets["ADMIN_PASSWORD"]
except Exception:
    ADMIN_PASSWORD = "admin123"


def github_settings():
    """Đọc cấu hình hệ thống từ Streamlit secrets, không ghi token vào mã nguồn."""
    try:
        token = st.secrets["GITHUB_TOKEN"]
        if not token:
            return None
        return {
            "token": token,
            "repo": st.secrets.get("GITHUB_REPO", "tranphuthcs0101-beep/tracuudiem"),
            "branch": st.secrets.get("GITHUB_BRANCH", "main"),
            "directory": st.secrets.get("GITHUB_DATA_DIR", "").strip("/"),
        }
    except Exception:
        return None


def github_request(method, api_path, payload=None):
    """Gọi GitHub Contents API; trả về dữ liệu JSON hoặc phát sinh lỗi rõ ràng."""
    config = github_settings()
    if not config:
        raise RuntimeError("Chưa cấu hình GITHUB_TOKEN trong Streamlit Secrets.")

    encoded_path = quote(api_path.lstrip("/"), safe="/")
    base_url = f"https://api.github.com/repos/{config['repo']}/contents/{encoded_path}"
    sep = "&" if "?" in base_url else "?"
    url = f"{base_url}{sep}ref={quote(config['branch'], safe='')}"

    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(
        url, data=body, method=method,
        headers={
            "Authorization": f"Bearer {config['token']}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type": "application/json",
            "User-Agent": "Streamlit-Grade-Lookup-App",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=25) as response:
            raw = response.read().decode("utf-8")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        try:
            detail = json.loads(detail).get("message", detail)
        except Exception:
            pass
        raise RuntimeError(f"GitHub trả lỗi {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Không kết nối được GitHub: {exc.reason}") from exc


def _repo_relative_path(filename: str) -> str:
    config = github_settings()
    clean_name = filename.strip("/")
    if config and config["directory"]:
        return f"{config['directory']}/{clean_name}" if clean_name else config["directory"]
    return clean_name


@st.cache_data(ttl=20, show_spinner=False)
def _cached_github_items(repo: str, branch: str, directory: str):
    items = github_request("GET", directory) if directory else github_request("GET", "")
    return [items] if isinstance(items, dict) else (items or [])


def github_excel_files():
    config = github_settings()
    if not config:
        raise RuntimeError("Chưa cấu hình GITHUB_TOKEN trong Streamlit Secrets.")
    items = _cached_github_items(config["repo"], config["branch"], config["directory"])
    return sorted(
        item["name"] for item in items
        if item.get("type") == "file"
        and item.get("name", "").lower().endswith(".xlsx")
        and not item.get("name", "").startswith(("~$", "ket_qua_"))
        and item.get("name", "").casefold() != ACCOUNTS_FILE.name.casefold()
    )


def upload_excel_to_github(filename: str, file_bytes: bytes):
    """Tải hoặc cập nhật file Excel lên đúng nhánh GitHub qua Contents API."""
    config = github_settings()
    if not config:
        raise RuntimeError("Chưa cấu hình GITHUB_TOKEN trong Streamlit Secrets.")

    safe_name = os.path.basename(filename).strip()
    if safe_name != filename.strip() or not safe_name.lower().endswith(".xlsx") or safe_name.startswith("~$"):
        raise RuntimeError("Tên file không hợp lệ.")

    relative_path = _repo_relative_path(safe_name)
    payload = {
        "message": f"Upload/update {safe_name} via Streamlit admin",
        "content": base64.b64encode(file_bytes).decode("ascii"),
        "branch": config["branch"],
    }

    try:
        current = github_request("GET", relative_path)
        if isinstance(current, dict) and current.get("sha"):
            payload["sha"] = current["sha"]
    except RuntimeError as exc:
        if "404" not in str(exc):
            raise

    github_request("PUT", relative_path, payload)
    _cached_github_items.clear()


def delete_excel_from_github(filename):
    """Xóa file Excel trên đúng nhánh GitHub sau khi lấy SHA hiện tại."""
    config = github_settings()
    if not config:
        raise RuntimeError("Chưa cấu hình GITHUB_TOKEN trong Streamlit Secrets.")
    safe_name = os.path.basename(filename)
    if safe_name != filename or not safe_name.lower().endswith(".xlsx"):
        raise RuntimeError("Tên file không hợp lệ.")
    relative_path = _repo_relative_path(safe_name)
    current = github_request("GET", relative_path)
    if isinstance(current, list) or not current.get("sha"):
        raise RuntimeError("Không tìm thấy file hoặc không lấy được SHA của file trên hệ thống.")
    github_request("DELETE", relative_path, {
        "message": f"Delete {safe_name} via Streamlit admin",
        "sha": current["sha"],
        "branch": config["branch"],
    })
    _cached_github_items.clear()


def _load_status_from_github():
    if not github_settings():
        return None
    try:
        res = github_request("GET", _repo_relative_path("system_status.json"))
        if isinstance(res, dict) and res.get("content"):
            decoded = base64.b64decode(res["content"]).decode("utf-8")
            data = json.loads(decoded)
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return None


def _save_status_to_github(state_dict: dict):
    config = github_settings()
    if not config:
        return
    path = _repo_relative_path("system_status.json")
    raw_bytes = json.dumps(state_dict, ensure_ascii=False, indent=2).encode("utf-8")
    payload = {
        "message": "Update system_status.json via Streamlit admin",
        "content": base64.b64encode(raw_bytes).decode("ascii"),
        "branch": config["branch"],
    }
    try:
        current = github_request("GET", path)
        if isinstance(current, dict) and current.get("sha"):
            payload["sha"] = current["sha"]
    except RuntimeError as exc:
        if "404" not in str(exc):
            raise
    github_request("PUT", path, payload)


def get_maintenance_status() -> dict:
    """Đọc trạng thái đang cập nhật điểm (mặc định luôn mở: is_updating=False)."""
    default_state = {
        "is_updating": False,
        "message": "Hệ thống đang 'tút tát' lại bảng điểm cho thật mượt mà và chính xác. Quý phụ huynh và các em vui lòng đợi trong giây lát rồi bấm tra cứu lại nhé!"
    }
    if STATUS_FILE.exists():
        try:
            with open(STATUS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    default_state.update(data)
        except Exception:
            pass

    gh_data = _load_status_from_github()
    if gh_data:
        default_state.update(gh_data)

    default_state["is_updating"] = bool(default_state.get("is_updating", False))
    return default_state


def save_maintenance_status(is_updating: bool, message: str):
    """Lưu trạng thái cập nhật điểm vào file JSON cục bộ và đồng bộ lên hệ thống nếu có."""
    payload = {"is_updating": bool(is_updating), "message": message.strip()}
    try:
        with open(STATUS_FILE, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
    except Exception as e:
        st.error(f"Lỗi khi lưu trạng thái hệ thống: {e}")

    try:
        _save_status_to_github(payload)
    except Exception:
        pass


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
# HÀM XỬ LÝ DỮ LIỆU & TÀI KHOẢN EXCEL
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


def norm_account_key(value) -> str:
    """Khóa tra cứu tài khoản: giữ nguyên dãy số (bỏ .0 nếu Excel ép số), không ép zfill."""
    s = clean(value)
    if re.fullmatch(r"\d+\.0", s):
        s = s[:-2]
    return re.sub(r"\s+", "", s).casefold()


def generate_random_password(length: int = 8) -> str:
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(length))


def _load_accounts_from_github():
    if not github_settings():
        return None
    try:
        res = github_request("GET", _repo_relative_path(ACCOUNTS_FILE.name))
        if isinstance(res, dict) and res.get("content"):
            return base64.b64decode(res["content"])
    except Exception:
        pass
    return None


def _save_accounts_to_github(file_bytes: bytes):
    config = github_settings()
    if not config:
        return
    path = _repo_relative_path(ACCOUNTS_FILE.name)
    payload = {
        "message": f"Update {ACCOUNTS_FILE.name} via Streamlit admin",
        "content": base64.b64encode(file_bytes).decode("ascii"),
        "branch": config["branch"],
    }
    try:
        current = github_request("GET", path)
        if isinstance(current, dict) and current.get("sha"):
            payload["sha"] = current["sha"]
    except RuntimeError as exc:
        if "404" not in str(exc):
            raise
    github_request("PUT", path, payload)
    _cached_github_items.clear()


@st.cache_data(ttl=20, show_spinner=False)
def load_accounts_dataframe(local_mtime: float, gh_enabled: bool):
    """Đọc bảng tài khoản (STT, Mã lớp, Tài khoản, Họ tên, Trạng thái, Mật khẩu)."""
    raw_bytes = None
    if ACCOUNTS_FILE.exists():
        raw_bytes = ACCOUNTS_FILE.read_bytes()
    elif gh_enabled:
        raw_bytes = _load_accounts_from_github()
        if raw_bytes:
            ACCOUNTS_FILE.write_bytes(raw_bytes)

    if not raw_bytes:
        return pd.DataFrame(columns=["STT", "Mã lớp", "Tài khoản", "Họ tên", "Trạng thái", "Mật khẩu"]), None

    try:
        xls = pd.ExcelFile(io.BytesIO(raw_bytes), engine="openpyxl")
        first_sheet = xls.sheet_names[0]
        df = pd.read_excel(io.BytesIO(raw_bytes), sheet_name=first_sheet, dtype=str, engine="openpyxl")
        df = df.fillna("")
        for col in df.columns:
            df[col] = df[col].map(clean)
        return df, None
    except Exception as e:
        return pd.DataFrame(columns=["STT", "Mã lớp", "Tài khoản", "Họ tên", "Trạng thái", "Mật khẩu"]), str(e)


def _find_col(df: pd.DataFrame, candidates: list[str]):
    norm_cols = {norm(c): c for c in df.columns}
    for cand in candidates:
        if norm(cand) in norm_cols:
            return norm_cols[norm(cand)]
    return None


def build_accounts_map(df: pd.DataFrame) -> dict:
    c_acc = _find_col(df, ["tài khoản", "tai khoan", "mã định danh", "username"])
    c_pwd = _find_col(df, ["mật khẩu", "mat khau", "password"])
    if not c_acc or not c_pwd:
        return {}

    c_stt = _find_col(df, ["stt"])
    c_class = _find_col(df, ["mã lớp", "ma lop", "lớp", "lop"])
    c_name = _find_col(df, ["họ tên", "ho ten", "họ và tên", "ho va ten"])
    c_status = _find_col(df, ["trạng thái", "trang thai", "status"])

    accounts = {}
    for idx, row in df.iterrows():
        raw_acc = clean(row.get(c_acc, ""))
        key = norm_account_key(raw_acc)
        if not key:
            continue

        status_raw = norm(row.get(c_status, "hoat_dong")) if c_status else "hoat_dong"
        is_active = status_raw not in {"khoa", "khóa", "bi_khoa", "bị khóa", "locked", "inactive", "0", "false"}

        accounts[key] = {
            "row_index": idx,
            "stt": clean(row.get(c_stt, "")) if c_stt else "",
            "class_code": clean(row.get(c_class, "")) if c_class else "",
            "account": raw_acc,
            "name": clean(row.get(c_name, "")) if c_name else "",
            "status": status_raw or "hoat_dong",
            "is_active": is_active,
            "password": clean(row.get(c_pwd, "")),
        }
    return accounts


def update_account_in_excel(
    account_key: str,
    new_status: str | None = None,
    new_password: str | None = None,
) -> tuple[bool, str]:
    """Cập nhật Trạng thái và/hoặc Mật khẩu trong accounts.xlsx, đồng bộ GitHub nếu có."""
    gh_enabled = github_settings() is not None
    local_mtime = ACCOUNTS_FILE.stat().st_mtime if ACCOUNTS_FILE.exists() else 0.0
    df, err = load_accounts_dataframe(local_mtime, gh_enabled)
    if err:
        return False, f"Không đọc được {ACCOUNTS_FILE.name}: {err}"

    c_acc = _find_col(df, ["tài khoản", "tai khoan", "mã định danh", "username"])
    c_pwd = _find_col(df, ["mật khẩu", "mat khau", "password"])
    if not c_acc or not c_pwd:
        return False, "File accounts.xlsx thiếu cột Tài khoản hoặc Mật khẩu."

    c_status = _find_col(df, ["trạng thái", "trang thai", "status"])
    if not c_status:
        df["Trạng thái"] = "hoat_dong"
        c_status = "Trạng thái"

    matched_rows = [
        i for i, val in enumerate(df[c_acc].tolist())
        if norm_account_key(val) == account_key
    ]
    if not matched_rows:
        return False, f"Không tìm thấy tài khoản '{account_key}' trong {ACCOUNTS_FILE.name}."

    for r_idx in matched_rows:
        if new_status is not None:
            df.at[r_idx, c_status] = new_status
        if new_password is not None:
            df.at[r_idx, c_pwd] = new_password

    out = io.BytesIO()
    with pd.ExcelWriter(out, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Accounts")
        ws = writer.sheets["Accounts"]
        # Giữ cột Tài khoản ở dạng Text để không mất số 0 đầu
        acc_col_idx = list(df.columns).index(c_acc) + 1
        for row_cells in ws.iter_rows(min_row=2, max_row=ws.max_row, min_col=acc_col_idx, max_col=acc_col_idx):
            for cell in row_cells:
                cell.number_format = "@"

    file_bytes = out.getvalue()
    ACCOUNTS_FILE.write_bytes(file_bytes)

    if gh_enabled:
        try:
            _save_accounts_to_github(file_bytes)
        except Exception as e:
            load_accounts_dataframe.clear()
            return True, f"Đã lưu cục bộ, nhưng đồng bộ GitHub lỗi: {e}"

    load_accounts_dataframe.clear()
    return True, "Đã cập nhật file accounts.xlsx thành công."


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
    "cách tra cứu điểm": "Để tra cứu điểm, bạn đăng nhập bằng **Tài khoản (Mã định danh Bộ GD&ĐT)** và **Mật khẩu** được cấp. Sau khi đăng nhập thành công, hệ thống hiển thị đầy đủ điểm các môn và cho phép tải file Excel.",
    "quên mã định danh": "Nếu quên Mã định danh Bộ GD&ĐT hoặc mật khẩu, phụ huynh và học sinh vui lòng liên hệ trực tiếp **Giáo viên chủ nhiệm** hoặc **Văn phòng nhà trường** để được cấp lại/reset.",
    "không tìm thấy học sinh": "Nếu hệ thống báo không tìm thấy: 1) Kiểm tra lại tài khoản và mật khẩu. 2) Tài khoản có thể đang bị tạm khóa hoặc dữ liệu lớp chưa được cập nhật lên hệ thống.",
    "điểm sai": "Nếu phát hiện điểm số trên hệ thống chưa chính xác so với bài kiểm tra thực tế, em hãy báo ngay cho **Giáo viên bộ môn** hoặc **Giáo viên chủ nhiệm** để đối chiếu sổ điểm gốc và chỉnh sửa.",
    "cách tính điểm trung bình": "Theo quy định Thông tư 22/2021/TT-BGDĐT, Điểm trung bình môn học kỳ (ĐTBmhk) được tính bằng: **(Tổng điểm ĐGTX + 2 × Điểm ĐGGK + 3 × Điểm ĐGCK) / (Số bài ĐGTX + 5)**.",
    "địa chỉ trường": "Trường THCS Lý Tự Trọng tọa lạc tại Phường Long Hoa, Tỉnh Tây Ninh.",
    "tải bảng điểm": "Sau khi đăng nhập và thấy bảng điểm hiện ra, bạn kéo xuống dưới cùng của phần kết quả và nhấn nút màu xanh **'⬇️ TẢI KẾT QUẢ HỌC TẬP EXCEL'**."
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
            return "💡 Bạn hãy **đăng nhập tài khoản & mật khẩu** ở khung tra cứu phía trên trước, sau đó hỏi lại để tôi phân tích bảng điểm nhé!"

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
# ĐỌC FILE EXCEL ĐIỂM LỚP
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
# LẤY TRẠNG THÁI HỆ THỐNG & TÀI KHOẢN
# =====================================================

status_data = get_maintenance_status()
is_updating = bool(status_data["is_updating"])
updating_msg = status_data["message"]

st.session_state.setdefault("is_admin", False)
st.session_state.setdefault("logged_in_account_key", "")

gh_enabled = github_settings() is not None
acc_mtime = ACCOUNTS_FILE.stat().st_mtime if ACCOUNTS_FILE.exists() else 0.0
accounts_df, accounts_err = load_accounts_dataframe(acc_mtime, gh_enabled)
accounts_map = build_accounts_map(accounts_df) if not accounts_err else {}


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
                THCS Lý Tự Trọng
            </div>
            <div style="font-size:14px; color:#64748b;">
                PHƯỜNG LONG HOA
            </div>
        </div>
        """,
        unsafe_allow_html=True
    )

    st.divider()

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

        if st.button("🔄 ĐỌC LẠI DỮ LIỆU", use_container_width=True):
            _cached_github_items.clear()
            load_accounts_dataframe.clear()
            st.cache_data.clear()
            st.rerun()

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
            if st.button("⬆️ LƯU & CẬP NHẬT NGAY", use_container_width=True):
                saved_count = 0
                upload_errors = []

                for up_file in uploaded_files:
                    safe_name = os.path.basename(up_file.name).strip()
                    if not safe_name.lower().endswith(".xlsx") or safe_name.startswith("~$"):
                        upload_errors.append(f"Bỏ qua file không hợp lệ: {safe_name}")
                        continue

                    target_path = (ROOT / safe_name).resolve()
                    if target_path.parent != ROOT.resolve():
                        upload_errors.append(f"Tên file không hợp lệ: {safe_name}")
                        continue

                    try:
                        file_bytes = bytes(up_file.getbuffer())
                        upload_excel_to_github(safe_name, file_bytes)
                        with open(target_path, "wb") as f:
                            f.write(file_bytes)
                        saved_count += 1
                    except Exception as e:
                        upload_errors.append(f"{safe_name}: {e}")

                for err in upload_errors:
                    st.error(err)

                if saved_count > 0:
                    st.cache_data.clear()
                    st.toast(f"Đã tải lên {saved_count} file Excel lên hệ thống!", icon="✅")
                    st.rerun()

        st.markdown("---")
        st.markdown("### 🗑️ XÓA NHANH FILE EXCEL LỚP")

        try:
            current_excel_files = github_excel_files()
            github_list_error = None
        except Exception as e:
            current_excel_files = []
            github_list_error = str(e)

        if github_list_error:
            st.error(f"Không đọc được danh sách file trên hệ thống: {github_list_error}")
        elif current_excel_files:
            files_to_delete = st.multiselect(
                "Chọn file cần xóa trên hệ thống:",
                options=current_excel_files,
                key="admin_excel_delete_select"
            )
            confirm_delete = st.checkbox(
                "Tôi xác nhận xóa vĩnh viễn các file đã chọn",
                key="admin_confirm_delete"
            )

            if st.button("🗑️ XÓA FILE ĐÃ CHỌN", use_container_width=True):
                if not files_to_delete:
                    st.warning("Bạn chưa chọn file nào để xóa.")
                elif not confirm_delete:
                    st.warning("Vui lòng tích vào ô xác nhận trước khi xóa.")
                else:
                    deleted_count = 0
                    delete_errors = []
                    for fname in files_to_delete:
                        try:
                            delete_excel_from_github(fname)
                            local_path = (ROOT / os.path.basename(fname)).resolve()
                            if local_path.parent == ROOT.resolve() and local_path.exists():
                                local_path.unlink()
                            deleted_count += 1
                        except Exception as e:
                            delete_errors.append(f"{fname}: {e}")

                    st.cache_data.clear()
                    for err in delete_errors:
                        st.error(err)
                    if deleted_count:
                        st.success(f"Đã xóa {deleted_count} file khỏi hệ thống thành công.")
                    if not delete_errors:
                        st.session_state.pop("admin_excel_delete_select", None)
                        st.session_state.pop("admin_confirm_delete", None)
                        st.rerun()
        else:
            st.caption("Không có file Excel lớp nào trong thư mục hệ thống đã cấu hình.")

        st.markdown("---")
        st.markdown("### 👤 QUẢN LÝ TÀI KHOẢN (accounts.xlsx)")

        acc_upload = st.file_uploader(
            "Cập nhật file accounts.xlsx",
            type=["xlsx"],
            key="admin_accounts_uploader"
        )
        if acc_upload is not None and st.button("📥 Lưu accounts.xlsx", use_container_width=True):
            raw_acc_bytes = bytes(acc_upload.getbuffer())
            ACCOUNTS_FILE.write_bytes(raw_acc_bytes)
            if gh_enabled:
                try:
                    _save_accounts_to_github(raw_acc_bytes)
                except Exception as e:
                    st.warning(f"Đã lưu local, lỗi đồng bộ GitHub: {e}")
            load_accounts_dataframe.clear()
            st.toast("Đã cập nhật file tài khoản!", icon="✅")
            st.rerun()

        if accounts_err:
            st.error(f"Lỗi đọc accounts.xlsx: {accounts_err}")
        elif accounts_map:
            acc_options = sorted(accounts_map.keys())
            selected_acc_key = st.selectbox(
                "Chọn tài khoản (Mã định danh)",
                options=acc_options,
                format_func=lambda k: f"{accounts_map[k]['account']} - {accounts_map[k]['name']} ({accounts_map[k]['class_code']})"
            )
            acc_detail = accounts_map[selected_acc_key]
            st.caption(f"Trạng thái hiện tại: **{acc_detail['status']}** | MK: `{acc_detail['password']}`")

            b_lock, b_unlock = st.columns(2)
            with b_lock:
                if st.button("🔒 Tạm khóa", use_container_width=True):
                    ok, msg = update_account_in_excel(selected_acc_key, new_status="khoa")
                    if ok:
                        if st.session_state["logged_in_account_key"] == selected_acc_key:
                            st.session_state["logged_in_account_key"] = ""
                        st.success(msg)
                        st.rerun()
                    else:
                        st.error(msg)
            with b_unlock:
                if st.button("🔓 Mở khóa", use_container_width=True):
                    ok, msg = update_account_in_excel(selected_acc_key, new_status="hoat_dong")
                    if ok:
                        st.success(msg)
                        st.rerun()
                    else:
                        st.error(msg)

            custom_new_pwd = st.text_input(
                "Mật khẩu reset (để trống = tự sinh 8 ký tự)",
                key="admin_reset_pwd_input"
            ).strip()
            if st.button("🔁 Reset mật khẩu", use_container_width=True):
                pwd_to_set = custom_new_pwd or generate_random_password(8)
                ok, msg = update_account_in_excel(selected_acc_key, new_password=pwd_to_set)
                if ok:
                    st.success(f"{msg} Mật khẩu mới: `{pwd_to_set}`")
                    st.rerun()
                else:
                    st.error(msg)
        else:
            st.caption("Chưa có dữ liệu trong accounts.xlsx.")

        st.markdown("---")
        st.markdown("### 🚧 TRẠNG THÁI TRA CỨU")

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
# TẢI TOÀN BỘ DỮ LIỆU ĐIỂM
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
    if not p.name.startswith(("~$", "ket_qua_"))
    and p.name.casefold() != ACCOUNTS_FILE.name.casefold()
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
show_updating_banner = is_updating
effective_updating_msg = updating_msg


# =====================================================
# HEADER TRANG CHỦ
# =====================================================

st.markdown(
    """
    <div class="header-box">
        <h1>📘 TRA CỨU ĐIỂM HỌC SINH</h1>
        <h1>TRƯỜNG THCS Lý Tự Trọng - PHƯỜNG LONG HOA</h1>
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
# KHU VỰC ĐĂNG NHẬP & TRA CỨU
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
        st.info("ℹ️ **Ghi chú dành cho Admin:** Chế độ đang cập nhật điểm đang BẬT. Học sinh hiện chỉ thấy thông báo trên và tạm thời không tra cứu được điểm cho đến khi bạn tắt chế độ này ở thanh bên trái.")

else:
    st.markdown(
        '<div class="section-title">🔎 TRA CỨU THÔNG TIN KẾT QUẢ HỌC TẬP CỦA HỌC SINH</div>',
        unsafe_allow_html=True
    )

    if no_files_mode:
        st.info("ℹ️ Hiện chưa có file Excel lớp nào trong thư mục. Nếu bạn là Admin, hãy tải file Excel lên ở thanh bên trái.")

    active_key = st.session_state["logged_in_account_key"]
    # Nếu tài khoản vừa bị Admin khóa thì tự hủy phiên
    if active_key and not st.session_state.is_admin:
        acc_now = accounts_map.get(active_key)
        if not acc_now or not acc_now["is_active"]:
            st.session_state["logged_in_account_key"] = ""
            active_key = ""
            st.error("🔒 Tài khoản của bạn đã bị tạm khóa hoặc không còn hiệu lực.")

    if not active_key and not st.session_state.is_admin:
        if accounts_err:
            st.error(f"❌ Không thể đọc file tài khoản: {accounts_err}")
        elif not accounts_map:
            st.warning("⚠️ Hệ thống chưa có dữ liệu tài khoản học sinh (`accounts.xlsx`). Vui lòng liên hệ nhà trường.")

        with st.form("student_login_form"):
            c_acc, c_pwd = st.columns([2, 1.6])
            with c_acc:
                login_acc = st.text_input(
                    "Tài khoản (Mã định danh Bộ GD&ĐT)",
                    placeholder="Ví dụ: 7264766420",
                    help="Nhập tài khoản được cấp trong file accounts.xlsx."
                ).strip()
            with c_pwd:
                login_pwd = st.text_input(
                    "Mật khẩu",
                    type="password",
                    placeholder="Nhập mật khẩu (phân biệt hoa/thường)",
                    help="Nhập đúng mật khẩu được cấp."
                ).strip()
            submitted_login = st.form_submit_button("🔓 ĐĂNG NHẬP & TRA CỨU", use_container_width=True)

        if submitted_login:
            key = norm_account_key(login_acc)
            acc = accounts_map.get(key)
            if not key or not acc:
                st.error("❌ Tài khoản không tồn tại trong hệ thống.")
            elif not acc["is_active"]:
                st.error("🔒 Tài khoản này đang bị tạm khóa. Vui lòng liên hệ GVCN hoặc nhà trường.")
            elif not login_pwd or login_pwd != acc["password"]:
                st.error("❌ Mật khẩu không đúng. Vui lòng kiểm tra lại.")
            else:
                st.session_state["logged_in_account_key"] = key
                st.rerun()
    else:
        top_left, top_right = st.columns([4, 1])
        with top_left:
            if st.session_state.is_admin:
                admin_query = st.text_input(
                    "Admin tra cứu nhanh Tài khoản (Mã định danh)",
                    placeholder="Ví dụ: 7264766420",
                    key="admin_quick_lookup"
                ).strip()
                target_key = norm_account_key(admin_query)
            else:
                target_key = active_key
                info = accounts_map.get(target_key, {})
                st.success(
                    f"✅ Đã đăng nhập: **{info.get('name') or target_key}** "
                    f"| Lớp: **{info.get('class_code') or '—'}** "
                    f"| Tài khoản: **{info.get('account') or target_key}**"
                )
        with top_right:
            if not st.session_state.is_admin and st.button("🚪 Đăng xuất", use_container_width=True):
                st.session_state["logged_in_account_key"] = ""
                st.rerun()

        if target_key:
            candidates = {target_key, norm_id(target_key)}
            if target_key.isdigit() and len(target_key) < 12:
                candidates.add(target_key.zfill(12))

            matches = [
                r for r in records
                if norm_account_key(r["Mã định danh"]) in candidates
                or norm_id(r["Mã định danh"]) in candidates
            ]

            if not matches:
                st.error(
                    "❌ Không tìm thấy bảng điểm tương ứng với tài khoản này. "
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
                    file_name=f"ket_qua_{clean(target_key)}.xlsx",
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
        <b>TRƯỜNG THCS Lý Tự Trọng - PHƯỜNG LONG HOA</b>
        <br>
        Hệ thống tra cứu kết quả học tập học sinh miễn phí, không thương mại
        <br>
        © 2026 - Bản quyền thuộc TK và nhà trường
    </div>
    """,
    unsafe_allow_html=True
)
