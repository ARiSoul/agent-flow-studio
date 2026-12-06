"""Files the person attaches to an assistant message: images, PDFs and text files.

They are kept with the conversation (`runs/chats/<flow>/<id>.files/<hash>.<ext>`, outside git) so
the history shows them again, and go to the model as content blocks of the person's turn: an
`image` or `document` block (base64), or a text block with the file's text (secrets masked). The
type comes from the bytes, never from the name or the browser.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shutil
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from ..claude_sessions import mask
from ..tools import media
from .chats import _path

MAX_FILES = 5               # per message
MAX_BYTES = 5 * 1024 * 1024  # an image or a text file
MAX_PDF = 10 * 1024 * 1024
MAX_TEXT = 200_000          # characters of a text file sent to the model
_STORED = re.compile(r"^[0-9a-f]{16}\.(png|jpg|gif|webp|pdf|txt)$")
_LABEL = re.compile(r"[^\w .()\-]+")
_EXT = {"image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp",
        "application/pdf": "pdf", "text/plain": "txt"}
_TYPE = {v: k for k, v in _EXT.items()}


class FileError(ValueError):
    pass


def folder(flow: str, chat_id: str) -> Path:
    p = _path(flow, chat_id)  # checks the names
    return p.with_name(f"{chat_id}.files")


def kind_of(data: bytes) -> str:
    """The media type from the bytes: an image, a PDF or UTF-8 text; else FileError."""
    img = media.image_type(data[:16])
    if img:
        return img
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    if b"\x00" not in data[:8192]:
        try:
            data.decode("utf-8")
            return "text/plain"
        except UnicodeDecodeError:
            pass
    raise FileError("only images (PNG, JPEG, GIF, WebP), PDFs and text files can be attached")


def label(name: str) -> str:
    """The file name the person sees (no folders, no odd characters)."""
    base = _LABEL.sub("_", Path(name.replace("\\", "/")).name).strip(" .")
    return base[:80] or "file"


def save(flow: str, chat_id: str, name: str, data: bytes) -> dict[str, Any]:
    """Keeps an attached file; returns what the message refers to it by."""
    if not data:
        raise FileError("the file is empty")
    mt = kind_of(data)
    limit = MAX_PDF if mt == "application/pdf" else MAX_BYTES
    if len(data) > limit:
        raise FileError(f"the file is larger than {limit // (1024 * 1024)} MB")
    d = folder(flow, chat_id)
    d.mkdir(parents=True, exist_ok=True)
    stored = f"{hashlib.sha256(data).hexdigest()[:16]}.{_EXT[mt]}"
    path = d / stored
    if not path.exists():
        tmp = path.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_bytes(data)
        os.replace(tmp, path)
    info = {"file": stored, "name": label(name), "type": mt, "size": len(data)}
    (d / f"{stored}.json").write_text(json.dumps(info), encoding="utf-8")
    return info


def path_of(flow: str, chat_id: str, stored: str) -> tuple[Path, str]:
    if not _STORED.fullmatch(stored):
        raise FileError("no such file")
    p = folder(flow, chat_id) / stored
    if not p.is_file():
        raise FileError("no such file")
    return p, _TYPE[stored.rsplit(".", 1)[1]]


def remove_all(flow: str, chat_id: str) -> None:
    shutil.rmtree(folder(flow, chat_id), ignore_errors=True)


def blocks(flow: str, chat_id: str, stored: list[str]) -> list[dict[str, Any]]:
    """The content blocks of the attached files (in the order given)."""
    if len(stored) > MAX_FILES:
        raise FileError(f"at most {MAX_FILES} files per message")
    out: list[dict[str, Any]] = []
    for s in stored:
        p, mt = path_of(flow, chat_id, s)
        meta = p.with_name(f"{s}.json")
        name = (json.loads(meta.read_text(encoding="utf-8")).get("name", s)
                if meta.is_file() else s)
        data = p.read_bytes()
        if mt == "text/plain":
            text = data.decode("utf-8", errors="replace")
            cut = len(text) > MAX_TEXT
            out.append({"type": "text", "text": f"[File attached by the person: {name}]\n"
                        + mask(text[:MAX_TEXT]) + ("\n[… the rest of the file is cut]" if cut
                                                   else "") + "\n[End of file]"})
            continue
        src = {"type": "base64", "media_type": mt,
               "data": base64.standard_b64encode(data).decode("ascii")}
        out.append({"type": "document" if mt == "application/pdf" else "image", "source": src})
        out.append({"type": "text", "text": f"[Above: {name}, attached by the person]"})
    return out


def user_turn(prompt: str, files: list[dict[str, Any]] | None) -> Any:
    """The person's turn: the text alone, or (with files) a stream of one user message whose
    content is the files' blocks then the text."""
    if not files:
        return prompt

    async def one() -> AsyncIterator[dict[str, Any]]:
        yield {"type": "user", "message": {"role": "user", "content": [*files, {
            "type": "text", "text": prompt}]}, "parent_tool_use_id": None}

    return one()
