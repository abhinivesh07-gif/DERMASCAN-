"""
In-memory chat attachment handling for DermaScan Chitti.

Users can attach a photo, PDF, or text/Word document to a chat message. The file is
read strictly in memory, handed to the AI for that single reply, and then discarded:
nothing is written to disk or stored in the database (zero-retention privacy).
"""

from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass
from typing import Optional

MAX_ATTACHMENT_BYTES = 8 * 1024 * 1024  # 8 MB keeps requests fast on mobile and Railway
MAX_AUDIO_BYTES = 5 * 1024 * 1024  # 5 MB (~30-60s compressed voice recording)
MAX_IMAGE_OPTIMIZE_BYTES = 1_500_000  # 1.5 MB threshold for in-memory resize/JPEG compression
MAX_IMAGE_SIDE = 1600
MAX_TEXT_CHARS = 30000

IMAGE_MIMES = {"image/jpeg", "image/png", "image/webp", "image/heic", "image/heif"}
TEXT_EXTS = {".txt", ".md", ".csv", ".json", ".log", ".rtf", ".xml", ".html", ".htm"}
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
ALLOWED_AUDIO_MIMES = {
    "audio/webm",
    "audio/ogg",
    "audio/mp4",
    "audio/mpeg",
    "audio/mp3",
    "audio/wav",
    "audio/x-wav",
    "audio/aac",
    "audio/flac",
    "video/webm",
}
_AUDIO_EXT_TO_MIME = {
    ".webm": "audio/webm",
    ".ogg": "audio/ogg",
    ".oga": "audio/ogg",
    ".opus": "audio/ogg",
    ".mp4": "audio/mp4",
    ".m4a": "audio/mp4",
    ".mp3": "audio/mp3",
    ".mpeg": "audio/mpeg",
    ".wav": "audio/wav",
    ".aac": "audio/aac",
    ".flac": "audio/flac",
}

SUPPORTED_DESCRIPTION = "photos (JPG, PNG, WEBP), PDF, Word (.docx), and text files (.txt, .md, .csv, .json)"


class AttachmentError(ValueError):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


@dataclass
class ChatAttachment:
    kind: str  # "image" | "pdf" | "text"
    name: str
    mime: str
    data: Optional[bytes] = None  # raw bytes for image / pdf
    text: str = ""  # extracted text for docx / text files
    truncated: bool = False


def _ext(name: str) -> str:
    m = re.search(r"(\.[A-Za-z0-9]+)$", name or "")
    return m.group(1).lower() if m else ""


def _sniff_image_mime(data: bytes, declared: str) -> Optional[str]:
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[4:12] in (b"ftypheic", b"ftypheix", b"ftypmif1", b"ftypheif"):
        return "image/heic"
    return declared if declared in IMAGE_MIMES else None


def _docx_to_text(data: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            xml = zf.read("word/document.xml").decode("utf-8", errors="ignore")
    except Exception as exc:
        raise AttachmentError("That Word document could not be opened. Please save it again as .docx or PDF.") from exc
    xml = re.sub(r"</w:p>", "\n", xml)
    xml = re.sub(r"<w:tab[^>]*/>", "\t", xml)
    text = re.sub(r"<[^>]+>", "", xml)
    text = (
        text.replace("&amp;", "&")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&quot;", '"')
        .replace("&apos;", "'")
    )
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _optimize_image_bytes(data: bytes, mime: str) -> tuple[bytes, str]:
    """Shrink oversized smartphone photos in memory so uploads stay fast and never time out."""
    try:
        from PIL import Image, ImageOps

        with Image.open(io.BytesIO(data)) as img:
            w, h = img.size
            if len(data) <= MAX_IMAGE_OPTIMIZE_BYTES and max(w, h) <= MAX_IMAGE_SIDE:
                return data, mime
            fixed = ImageOps.exif_transpose(img).convert("RGB")
            fixed.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            fixed.save(buf, format="JPEG", quality=85, optimize=True)
            out = buf.getvalue()
            if out and (len(out) < len(data) or max(w, h) > MAX_IMAGE_SIDE):
                return out, "image/jpeg"
    except Exception:
        # Keep raw bytes if Pillow cannot decode (e.g. HEIC without libheif).
        pass
    return data, mime


def normalize_audio_mime(filename: str, content_type: str) -> str:
    """Normalize browser MediaRecorder MIME strings into a Gemini-accepted audio MIME type."""
    declared = (content_type or "").split(";")[0].strip().lower()
    if declared in ALLOWED_AUDIO_MIMES:
        if declared == "video/webm":
            return "audio/webm"
        if declared == "audio/x-wav":
            return "audio/wav"
        return declared
    ext = _ext(filename)
    if ext in _AUDIO_EXT_TO_MIME:
        return _AUDIO_EXT_TO_MIME[ext]
    raise AttachmentError(
        "Unsupported audio format. Please record using your microphone (WebM, MP4, OGG, MP3, or WAV).",
        status_code=415,
    )


def parse_attachment(filename: str, content_type: str, data: bytes) -> ChatAttachment:
    name = (filename or "attachment").strip()[:120] or "attachment"
    declared = (content_type or "").split(";")[0].strip().lower()
    if not data:
        raise AttachmentError("The attached file is empty.")
    if len(data) > MAX_ATTACHMENT_BYTES:
        raise AttachmentError(
            f"That file is larger than {MAX_ATTACHMENT_BYTES // (1024 * 1024)} MB. Please attach a smaller file.",
            status_code=413,
        )
    ext = _ext(name)

    img_mime = _sniff_image_mime(data, declared)
    if img_mime:
        opt_bytes, opt_mime = _optimize_image_bytes(data, img_mime)
        return ChatAttachment(kind="image", name=name, mime=opt_mime, data=opt_bytes)

    if data[:5] == b"%PDF-" or declared == "application/pdf" or ext == ".pdf":
        if data[:5] != b"%PDF-":
            raise AttachmentError("That file does not look like a valid PDF.")
        return ChatAttachment(kind="pdf", name=name, mime="application/pdf", data=data)

    if ext == ".docx" or declared == DOCX_MIME:
        text = _docx_to_text(data)
        if not text:
            raise AttachmentError("I could not find any readable text in that Word document.")
        truncated = len(text) > MAX_TEXT_CHARS
        return ChatAttachment(kind="text", name=name, mime=DOCX_MIME, text=text[:MAX_TEXT_CHARS], truncated=truncated)

    if ext in TEXT_EXTS or declared.startswith("text/") or declared in {"application/json", "application/xml"}:
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            text = data.decode("latin-1", errors="ignore")
        text = text.strip()
        if not text:
            raise AttachmentError("That text file is empty.")
        truncated = len(text) > MAX_TEXT_CHARS
        return ChatAttachment(kind="text", name=name, mime="text/plain", text=text[:MAX_TEXT_CHARS], truncated=truncated)

    raise AttachmentError(f"This file type is not supported yet. Please attach {SUPPORTED_DESCRIPTION}.", status_code=415)
