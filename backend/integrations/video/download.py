"""Download completed remote video into the local workplace directory."""

from __future__ import annotations

import re
from pathlib import Path

import httpx

from backend.core.config import get_settings

MAX_VIDEO_BYTES = 200 * 1024 * 1024


async def save_video_to_workplace(url: str, job_id: str) -> Path:
    """Fetch the remote MP4 once and persist it under workplace/.

    Returns the local path; raises ValueError for non-HTTPS URLs so mock
    providers and unsafe redirects never trigger a download.
    """
    if not url.startswith("https://"):
        raise ValueError("仅支持下载 HTTPS 视频链接")
    directory = Path(get_settings().video_dir)
    directory.mkdir(parents=True, exist_ok=True)

    async with httpx.AsyncClient(follow_redirects=True, timeout=120) as client:
        async with client.stream("GET", url) as response:
            response.raise_for_status()
            target = directory / f"{re.sub(r'[^A-Za-z0-9_-]', '', job_id)}.mp4"
            size = 0
            with target.open("wb") as stream:
                async for chunk in response.aiter_bytes(1024 * 256):
                    size += len(chunk)
                    if size > MAX_VIDEO_BYTES:
                        target.unlink(missing_ok=True)
                        raise ValueError("视频文件超过 200MB，未保存")
                    stream.write(chunk)
    return target.resolve()
