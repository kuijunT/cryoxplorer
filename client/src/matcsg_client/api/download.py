"""Stream a version-checked scientific file through the authenticated loopback API."""

import base64
import re
from pathlib import PurePosixPath
from urllib.parse import quote

from fastapi.responses import StreamingResponse

from matcsg_client.workbench import Workbench


def _chunk(reply: dict, remaining: int, version: str) -> bytes:
    if reply["version"] != version:
        raise ValueError("File changed during download")
    block = base64.b64decode(reply["data"], validate=True)
    if len(block) > min(remaining, 1024 * 1024) or (remaining and not block):
        raise ValueError("Invalid file chunk length")
    return block


def download(work: Workbench, uid: str, data: dict) -> StreamingResponse:
    """Validate the first reply before sending headers. A truncated stream fails Content-Length."""
    reply = work.files(uid, "file_read", data)
    size, version = reply["size"], reply["version"]
    if type(size) is not int or size < 0 or not isinstance(version, str) or not version:
        raise ValueError("Invalid file metadata")
    first = _chunk(reply, size, version)

    def chunks():
        yield first
        offset = len(first)
        while offset < size:
            page = work.files(uid, "file_read", {**data, "version": version, "offset": offset})
            if page["size"] != size:
                raise ValueError("File size changed during download")
            block = _chunk(page, size - offset, version)
            offset += len(block)
            yield block

    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", PurePosixPath(data["path"]).name)
    return StreamingResponse(
        chunks(),
        media_type="application/octet-stream",
        headers={"Content-Length": str(size), "Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"},
    )
