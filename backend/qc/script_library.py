from __future__ import annotations

import io
import hashlib
import json
import re
import unicodedata
import zipfile
from pathlib import Path


_WORD_DOCUMENT_CONTENT_TYPE = b"application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
_MACRO_ENABLED_DOCUMENT_CONTENT_TYPE = b"application/vnd.ms-word.document.macroEnabled.main+xml"


def _normalize_word_document_package(content: bytes) -> bytes:
    """Normalize a macro-enabled OOXML main-part declaration for read-only parsing.

    Some Word files are saved with a ``.docx`` filename while their package
    metadata still declares ``word/document.xml`` as a macro-enabled main
    part. ``python-docx`` rejects that metadata even when the package contains
    no VBA project. Rewriting only ``[Content_Types].xml`` in memory keeps the
    uploaded file untouched and lets the reader inspect both variants.
    """
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as source:
            content_types = source.read("[Content_Types].xml")
            if _MACRO_ENABLED_DOCUMENT_CONTENT_TYPE not in content_types:
                return content

            normalized_types = content_types.replace(
                _MACRO_ENABLED_DOCUMENT_CONTENT_TYPE,
                _WORD_DOCUMENT_CONTENT_TYPE,
            )
            output = io.BytesIO()
            with zipfile.ZipFile(output, "w") as target:
                for info in source.infolist():
                    data = source.read(info.filename)
                    if info.filename == "[Content_Types].xml":
                        data = normalized_types
                    target.writestr(info, data)
            return output.getvalue()
    except (KeyError, zipfile.BadZipFile) as exc:
        raise ValueError("Word 文件不是有效的 Office Open XML 文档。") from exc


def _normalize_script_text(value: object) -> str:
    """Normalize formatting noise while preserving the actual script text."""
    text = unicodedata.normalize("NFKC", str(value or ""))
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return "\n".join(line.rstrip() for line in text.split("\n")).strip()


def script_content_hash(episodes: list[dict[str, object]]) -> str:
    """Return a stable hash for a parsed script, independent of its filename.

    The episode order, title, and content are significant. Display settings
    and generated filenames are intentionally excluded so a renamed or
    differently oriented upload is still recognized as the same script.
    """
    canonical: list[dict[str, object]] = []
    for position, episode in enumerate(episodes, 1):
        canonical.append({
            "index": int(episode.get("index", episode.get("episode_no", position))),
            "title": _normalize_script_text(episode.get("title", "")),
            "content": _normalize_script_text(episode.get("content", "")),
        })
    if not canonical:
        return ""
    payload = json.dumps(canonical, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def extract_script_paragraphs(content: bytes, filename: str) -> list[str]:
    ext = Path(filename or "").suffix.lower().lstrip(".")
    if ext in {"docx", "docm"}:
        try:
            from docx import Document
        except ImportError as exc:
            raise ValueError("DOCX/DOCM 支持需要安装 python-docx。") from exc
        try:
            doc = Document(io.BytesIO(_normalize_word_document_package(content)))
            paragraphs: list[str] = []
            ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
            for paragraph in doc.element.body.findall(".//w:p", ns):
                parts: list[str] = []
                for node in paragraph.iter():
                    if node.tag == f"{{{ns['w']}}}t":
                        parts.append(node.text or "")
                    elif node.tag in {f"{{{ns['w']}}}br", f"{{{ns['w']}}}cr"}:
                        parts.append("\n")
                    elif node.tag == f"{{{ns['w']}}}tab":
                        parts.append("\t")
                for line in "".join(parts).splitlines():
                    text = line.strip()
                    if text:
                        paragraphs.append(text)
            return paragraphs
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError("Word 文件无法读取，请确认它是有效的 .docx 或 .docm 文件。") from exc

    if ext == "pdf":
        try:
            import fitz
        except ImportError as exc:
            raise ValueError("PDF 支持需要安装 PyMuPDF。") from exc
        paragraphs = []
        pdf = None
        try:
            pdf = fitz.open(stream=content, filetype="pdf")
            for page in pdf:
                for line in page.get_text().splitlines():
                    stripped = line.strip()
                    if stripped:
                        paragraphs.append(stripped)
        except Exception as exc:
            raise ValueError("PDF 文件无法读取，请确认它未损坏且没有密码保护。") from exc
        finally:
            if pdf is not None:
                pdf.close()
        if not paragraphs:
            raise ValueError("PDF 中没有可提取的文字，可能是扫描图片。请先对 PDF 做 OCR，或改上传 Word/TXT 文件。")
        return paragraphs

    if ext == "txt":
        text = _decode_text(content)
        return [line.strip() for line in text.splitlines() if line.strip()]

    raise ValueError("支持 .docx、.docm、.pdf 和 .txt 格式。")


def split_script_episodes(paragraphs: list[str]) -> list[dict[str, object]]:
    episode_pattern = re.compile(
        r"^\s*(?:(?:第\s*)?[一二三四五六七八九十百千零〇两\d]+\s*(?:集|话|回)"
        r"|(?:EP|Episode)\s*0*\d+)\s*(?:[:：、.．\-—_]?\s*.*)?$",
        re.IGNORECASE,
    )
    episodes: list[dict[str, object]] = []
    current_title = ""
    current_lines: list[str] = []

    for text in paragraphs:
        if episode_pattern.match(text):
            if current_title:
                episodes.append(_build_episode(len(episodes) + 1, current_title, current_lines))
            current_title = text
            current_lines = []
        else:
            current_lines.append(text)

    if current_title:
        episodes.append(_build_episode(len(episodes) + 1, current_title, current_lines))

    if not episodes and paragraphs:
        episodes.append(_build_episode(1, "第1集", paragraphs))

    return episodes


def infer_project_title(filename: str) -> str:
    stem = Path(filename or "").stem.strip()
    return stem or "未命名剧本"


def _build_episode(index: int, title: str, lines: list[str]) -> dict[str, object]:
    safe_name = re.sub(r"[第集：:\s/\\]+", "", title).strip()
    filename = f"第{index:03d}集_{safe_name}.txt" if safe_name else f"第{index:03d}集.txt"
    content = f"{title}\n\n" + "\n".join(lines)
    return {
        "index": index,
        "title": title,
        "filename": filename,
        "line_count": len(lines),
        "char_count": len(content),
        "content": content,
    }


def _decode_text(content: bytes) -> str:
    if content.startswith(b"\xff\xfe\x00\x00"):
        return content.decode("utf-32")
    if content.startswith(b"\x00\x00\xfe\xff"):
        return content.decode("utf-32")
    if content.startswith((b"\xff\xfe", b"\xfe\xff")):
        return content.decode("utf-16")

    # BOM-less UTF-16 text contains many NUL bytes; decode it before UTF-8,
    # which would otherwise accept the bytes and leave invisible characters
    # between every letter so episode headings no longer match.
    if content and content.count(b"\x00") > len(content) // 8 and len(content) % 2 == 0:
        candidates = []
        for encoding in ("utf-16-le", "utf-16-be"):
            try:
                decoded = content.decode(encoding)
            except UnicodeDecodeError:
                continue
            score = decoded.count("\x00") + decoded.count("\ufffd") * 4
            candidates.append((score, decoded))
        if candidates:
            return min(candidates, key=lambda candidate: candidate[0])[1]

    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    return content.decode("utf-8", errors="replace")
