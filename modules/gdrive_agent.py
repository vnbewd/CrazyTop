from __future__ import annotations



import io

import json

import os

import sys

from pathlib import Path

from typing import Any, Callable



from google.auth.transport.requests import Request

from google.oauth2.credentials import Credentials

from google_auth_oauthlib.flow import InstalledAppFlow

from googleapiclient.discovery import build

from googleapiclient.errors import HttpError

from googleapiclient.http import MediaIoBaseDownload



BASE_DIR = Path(os.environ.get("CRAZYTOP_BASE_DIR", r"D:\JARVIS_AI"))

CREDENTIALS_FILE = BASE_DIR / "credentials.json"

TOKEN_FILE = BASE_DIR / "token_drive.json"



# Quyền đọc, tìm kiếm và đưa file vào thùng rác

SCOPES = ["https://www.googleapis.com/auth/drive"]



GOOGLE_DOC_MIME = "application/vnd.google-apps.document"

GOOGLE_SHEET_MIME = "application/vnd.google-apps.spreadsheet"

GOOGLE_SLIDE_MIME = "application/vnd.google-apps.presentation"

GOOGLE_FOLDER_MIME = "application/vnd.google-apps.folder"

TEXT_MIMES = {

    "text/plain",

    "text/markdown",

    "text/csv",

    "application/json",

    "application/x-python-code",

    "text/x-python",

}





def get_drive_service():

    """Khởi tạo kết nối Google Drive API v3. Lần đầu sẽ mở trình duyệt để đăng nhập."""

    if not CREDENTIALS_FILE.exists():

        raise FileNotFoundError(

            f"Không tìm thấy {CREDENTIALS_FILE}. Hãy tải credentials.json từ Google Cloud Console."

        )



    creds: Credentials | None = None

    if TOKEN_FILE.exists():

        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)



    if not creds or not creds.valid:

        if creds and creds.expired and creds.refresh_token:

            creds.refresh(Request())

        else:

            flow = InstalledAppFlow.from_client_secrets_file(str(CREDENTIALS_FILE), SCOPES)

            creds = flow.run_local_server(port=0)

        TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")



    return build("drive", "v3", credentials=creds, cache_discovery=False)





def drive_search(query: str, limit: int = 10) -> str:

    """Tìm kiếm file trên Google Drive theo tên hoặc nội dung (bỏ qua file trong thùng rác)."""

    try:

        service = get_drive_service()

        safe_q = (query or "").replace("'", "\\'").strip()

        if safe_q:

            q_expr = f"trashed = false and (name contains '{safe_q}' or fullText contains '{safe_q}')"

        else:

            q_expr = "trashed = false"



        res = (

            service.files()

            .list(

                q=q_expr,

                pageSize=max(1, min(limit, 30)),

                fields="files(id, name, mimeType, modifiedTime, size)",

                orderBy="modifiedTime desc",

            )

            .execute()

        )

        files = res.get("files", [])

        return json.dumps({"ok": True, "count": len(files), "files": files}, ensure_ascii=False)

    except Exception as exc:

        return json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False)





def _extract_pdf_text(raw_bytes: bytes) -> str:

    try:

        from pypdf import PdfReader

    except ImportError:

        return "(Chưa cài thư viện pypdf để đọc file PDF. Hãy chạy: pip install pypdf)"



    reader = PdfReader(io.BytesIO(raw_bytes))

    pages: list[str] = []

    for idx, page in enumerate(reader.pages, start=1):

        txt = (page.extract_text() or "").strip()

        if txt:

            pages.append(f"--- Trang {idx} ---\n{txt}")

    return "\n\n".join(pages) if pages else "(File PDF không có lớp văn bản để trích xuất.)"





def drive_read(file_id: str, max_chars: int = 8000) -> str:

    """Đọc nội dung file trên Google Drive (hỗ trợ Google Docs, Sheets, PDF, TXT, MD, JSON...)."""

    try:

        service = get_drive_service()

        meta = service.files().get(fileId=file_id, fields="id, name, mimeType, trashed").execute()

        if meta.get("trashed"):

            return json.dumps({"ok": False, "error": "File này đang nằm trong Thùng rác."}, ensure_ascii=False)



        mime = meta.get("mimeType", "")

        name = meta.get("name", "")

        if mime == GOOGLE_FOLDER_MIME:

            return json.dumps({"ok": False, "error": f"'{name}' là thư mục, không phải file."}, ensure_ascii=False)



        buf = io.BytesIO()

        if mime == GOOGLE_DOC_MIME:

            request = service.files().export_media(fileId=file_id, mimeType="text/plain")

        elif mime == GOOGLE_SHEET_MIME:

            request = service.files().export_media(fileId=file_id, mimeType="text/csv")

        elif mime == GOOGLE_SLIDE_MIME:

            request = service.files().export_media(fileId=file_id, mimeType="text/plain")

        else:

            request = service.files().get_media(fileId=file_id)



        downloader = MediaIoBaseDownload(buf, request)

        done = False

        while not done:

            _, done = downloader.next_chunk()



        raw_bytes = buf.getvalue()

        if mime == "application/pdf" or name.lower().endswith(".pdf"):

            content = _extract_pdf_text(raw_bytes)

        elif mime in TEXT_MIMES or any(

            name.lower().endswith(ext) for ext in (".txt", ".md", ".json", ".csv", ".py", ".log", ".bat")

        ) or mime in {GOOGLE_DOC_MIME, GOOGLE_SHEET_MIME, GOOGLE_SLIDE_MIME}:

            content = raw_bytes.decode("utf-8", errors="replace")

        else:

            return json.dumps(

                {"ok": False, "error": f"Định dạng chưa hỗ trợ đọc trực tiếp ({mime})."},

                ensure_ascii=False,

            )



        truncated = len(content) > max_chars

        if truncated:

            content = content[:max_chars] + "\n...(đã cắt bớt do quá dài)"



        return json.dumps(

            {"ok": True, "name": name, "mimeType": mime, "truncated": truncated, "content": content},

            ensure_ascii=False,

        )

    except HttpError as exc:

        return json.dumps({"ok": False, "error": f"Google API lỗi: {exc}"}, ensure_ascii=False)

    except Exception as exc:

        return json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False)





def drive_trash(

    file_id: str,

    confirm_callback: Callable[[str, str, bool, str], bool] | None = None,

) -> str:

    """Chuyển file trên Google Drive vào Thùng rác (an toàn, không xóa vĩnh viễn)."""

    try:

        service = get_drive_service()

        meta = service.files().get(fileId=file_id, fields="id, name, mimeType, trashed").execute()

        name = meta.get("name", file_id)

        if meta.get("trashed"):

            return json.dumps({"ok": True, "message": f"File '{name}' đã ở trong Thùng rác từ trước."}, ensure_ascii=False)



        if confirm_callback is not None:

            approved = confirm_callback(f"GoogleDrive:{name}", "trash", True, f"Chuyển file '{name}' (ID: {file_id}) vào Thùng rác")

            if not approved:

                return json.dumps({"ok": False, "error": "Người dùng đã hủy thao tác xóa file."}, ensure_ascii=False)



        service.files().update(fileId=file_id, body={"trashed": True}).execute()

        return json.dumps({"ok": True, "message": f"Đã chuyển '{name}' vào Thùng rác Google Drive."}, ensure_ascii=False)

    except Exception as exc:

        return json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False)





if __name__ == "__main__":

    for stream in (sys.stdout, sys.stderr):

        try:

            stream.reconfigure(encoding="utf-8", errors="replace")

        except (AttributeError, ValueError):

            pass



    if len(sys.argv) < 2:

        print("Cách dùng:")

        print('  python modules/gdrive_agent.py search "từ khóa"')

        print('  python modules/gdrive_agent.py read "<file_id>"')

        print('  python modules/gdrive_agent.py trash "<file_id>"')

        sys.exit(0)



    cmd = sys.argv[1].lower()

    arg = " ".join(sys.argv[2:]).strip()

    if cmd == "search":

        print(drive_search(arg))

    elif cmd == "read":

        print(drive_read(arg))

    elif cmd == "trash":

        ans = input(f"Xác nhận chuyển file ID '{arg}' vào Thùng rác? (y/n): ").strip().lower()

        if ans == "y":

            print(drive_trash(arg))

        else:

            print("Đã hủy.")

    else:

        print(f"Lệnh không hợp lệ: {cmd}")