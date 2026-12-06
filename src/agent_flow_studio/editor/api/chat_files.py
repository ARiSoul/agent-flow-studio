"""Routes of the files attached to an assistant message (kept with the conversation)."""
from __future__ import annotations

from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse

from .. import chat_files
from ..chats import ChatError
from .common import Ctx, person_only


def blocks_for(flow: str, chat_id: str | None, files: list[str]) -> list[dict[str, Any]]:
    """The content blocks of a message's attachments (422 when one is missing or not allowed)."""
    if not files:
        return []
    if not chat_id:
        raise HTTPException(422, "attachments need the conversation id")
    try:
        return chat_files.blocks(flow, chat_id, files)
    except (chat_files.FileError, ChatError, OSError) as e:
        raise HTTPException(422, str(e) or "attachment not found") from e


def register(app: FastAPI, ctx: Ctx) -> None:
    @app.put("/api/chats/{flow}/{chat_id}/files", dependencies=[Depends(ctx.csrf)])
    async def attach(flow: str, chat_id: str, request: Request, name: str = "file"
                     ) -> dict[str, Any]:
        """One attached file (the raw bytes as the body); the person attaches it in the page."""
        person_only(request)
        data = bytearray()
        async for chunk in request.stream():
            data += chunk
            if len(data) > chat_files.MAX_PDF:
                raise HTTPException(413, "the file is larger than "
                                         f"{chat_files.MAX_PDF // (1024 * 1024)} MB")
        try:
            return chat_files.save(flow, chat_id, name, bytes(data))
        except (chat_files.FileError, ChatError) as e:
            raise HTTPException(422, str(e)) from e

    @app.get("/api/chats/{flow}/{chat_id}/files/{stored}")
    def attached(flow: str, chat_id: str, stored: str) -> FileResponse:
        try:
            path, mt = chat_files.path_of(flow, chat_id, stored)
        except (chat_files.FileError, ChatError) as e:
            raise HTTPException(404, "no such file") from e
        return FileResponse(path, media_type=mt if mt != "text/plain"
                            else "text/plain; charset=utf-8",
                            headers={"X-Content-Type-Options": "nosniff",
                                     "Content-Security-Policy": "default-src 'none'; sandbox"})
