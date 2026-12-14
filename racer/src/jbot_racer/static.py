import asyncio
from dataclasses import dataclass, field
from http import HTTPStatus
from pathlib import Path, PurePosixPath
from typing import Final
from urllib.parse import unquote

INDEX: Final = "index.html"
NOT_BUILT: Final = b"The dashboard is not built: run `just dashboard-build`.\n"

_CONTENT_TYPES: Final = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml",
    ".json": "application/json",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".woff2": "font/woff2",
    ".ico": "image/x-icon",
}


@dataclass(frozen=True)
class StaticResponse:
    status: HTTPStatus
    body: bytes
    headers: list[tuple[str, str]] = field(default_factory=list[tuple[str, str]])


_NOT_FOUND: Final = StaticResponse(
    HTTPStatus.NOT_FOUND, b"Not found\n", [("Content-Type", "text/plain; charset=utf-8")]
)


class StaticFiles:
    """The built dashboard in `directory`, looked up on every request so a build made while
    the racer runs is served without a restart. Nothing outside `directory` is served."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory

    def found(self) -> bool:
        return (self.directory / INDEX).is_file()

    async def get(self, url_path: str) -> StaticResponse:
        """The response to `GET url_path` (path only, no query). Reads the file off the event
        loop."""
        relative = _relative(url_path)
        if relative is None:
            return _NOT_FOUND
        if relative == PurePosixPath("."):
            relative = PurePosixPath(INDEX)
        body = await asyncio.to_thread(self._read, relative)
        if body is None:
            if relative.as_posix() == INDEX:
                return StaticResponse(
                    HTTPStatus.NOT_FOUND, NOT_BUILT, [("Content-Type", "text/plain; charset=utf-8")]
                )
            return _NOT_FOUND
        content_type = _CONTENT_TYPES.get(relative.suffix.lower(), "application/octet-stream")
        headers = [("Content-Type", content_type)]
        if relative.as_posix() == INDEX:
            headers.append(("Cache-Control", "no-cache"))
        return StaticResponse(HTTPStatus.OK, body, headers)

    def _read(self, relative: PurePosixPath) -> bytes | None:
        root = self.directory.resolve()
        file = (root / relative).resolve()
        # resolve() follows symlinks, so a link out of the directory is refused as well.
        if not file.is_relative_to(root) or not file.is_file():
            return None
        return file.read_bytes()


def _relative(url_path: str) -> PurePosixPath | None:
    """The path below the directory that `url_path` names, None if it would leave it."""
    decoded = unquote(url_path)
    if not decoded.startswith("/") or "\\" in decoded or "\0" in decoded:
        return None
    relative = PurePosixPath(decoded.lstrip("/"))
    if relative.is_absolute() or ".." in relative.parts:
        return None
    return relative
