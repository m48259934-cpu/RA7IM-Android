"""Private HTML artifact sharing through an isolated Cloudflare Worker + Workers KV namespace."""
import json
import os
import re
import uuid
from email.parser import BytesParser
from email.policy import default
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

MAX_ARTIFACT_BYTES = 16 * 1024 * 1024
TOKEN_RE = re.compile(r"^[a-f0-9]{64}$")


def extract_html_upload(raw, content_type):
    if not isinstance(raw, bytes) or not raw:
        raise ValueError("ملف HTML فارغ")
    message = BytesParser(policy=default).parsebytes(
        b"Content-Type: " + content_type.encode("latin-1")
        + b"\r\nMIME-Version: 1.0\r\n\r\n" + raw
    )
    if not message.is_multipart():
        raise ValueError("صيغة رفع الملف غير صالحة")
    for part in message.iter_parts():
        if part.get_param("name", header="content-disposition") != "file":
            continue
        filename = (part.get_filename() or "artifact.html").replace("\\", "/").split("/")[-1]
        if not filename.lower().endswith((".html", ".htm")):
            raise ValueError("المشاركة متاحة لملفات HTML فقط")
        data = part.get_payload(decode=True) or b""
        if not data:
            raise ValueError("ملف HTML فارغ")
        if len(data) > MAX_ARTIFACT_BYTES:
            raise ValueError("الحد الأقصى لملف HTML هو 16MB")
        return filename, data
    raise ValueError("لم يتم العثور على ملف HTML")


def _configuration():
    endpoint = os.environ.get("RA7IM_ARTIFACT_SHARE_API", "").rstrip("/")
    secret = os.environ.get("RA7IM_ARTIFACT_SHARE_TOKEN", "")
    if not endpoint or not secret:
        raise RuntimeError(
            "مشاركة Artifacts غير مهيأة: اضبط RA7IM_ARTIFACT_SHARE_API وRA7IM_ARTIFACT_SHARE_TOKEN بعد نشر Worker"
        )
    if not endpoint.startswith("https://"):
        raise RuntimeError("يجب أن يكون عنوان خدمة المشاركة HTTPS")
    return endpoint, secret


def _request(path, method="GET", body=None, content_type=None):
    endpoint, secret = _configuration()
    headers = {"Authorization": "Bearer " + secret}
    if content_type:
        headers["Content-Type"] = content_type
    request = Request(endpoint + path, data=body, headers=headers, method=method)
    try:
        with urlopen(request, timeout=60) as response:
            payload = json.loads(response.read(1024 * 1024).decode("utf-8"))
    except HTTPError as exc:
        raise RuntimeError("خدمة مشاركة Artifacts رفضت الطلب (HTTP " + str(exc.code) + ")") from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise RuntimeError("تعذر الاتصال بخدمة مشاركة Artifacts") from exc
    except (ValueError, UnicodeDecodeError) as exc:
        raise RuntimeError("استجابة خدمة المشاركة غير صالحة") from exc
    if not isinstance(payload, dict) or payload.get("ok") is not True:
        raise RuntimeError("فشلت عملية مشاركة Artifacts")
    return payload


def share_html(data, filename):
    if not isinstance(data, bytes) or not data or len(data) > MAX_ARTIFACT_BYTES:
        raise ValueError("ملف HTML فارغ أو يتجاوز 16MB")
    boundary = "ra7im-" + uuid.uuid4().hex
    safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", filename or "artifact.html")[:120]
    body = (
        ("--" + boundary + "\r\n").encode("ascii")
        + ('Content-Disposition: form-data; name="file"; filename="' + safe_name + '"\r\n').encode("ascii")
        + b"Content-Type: text/html; charset=utf-8\r\n\r\n"
        + data + b"\r\n--" + boundary.encode("ascii") + b"--\r\n"
    )
    payload = _request("/api/shares", method="POST", body=body,
                       content_type="multipart/form-data; boundary=" + boundary)
    token = payload.get("token")
    url = payload.get("url")
    if not isinstance(token, str) or not TOKEN_RE.fullmatch(token):
        raise RuntimeError("خدمة المشاركة أعادت رمزًا غير صالح")
    if not isinstance(url, str) or not url.startswith("https://"):
        raise RuntimeError("خدمة المشاركة أعادت رابطًا غير آمن")
    return {"token": token, "url": url, "filename": safe_name, "size": len(data)}


def revoke_share(token):
    if not isinstance(token, str) or not TOKEN_RE.fullmatch(token):
        raise ValueError("رمز المشاركة غير صالح")
    return _request("/api/shares/" + token, method="DELETE")
