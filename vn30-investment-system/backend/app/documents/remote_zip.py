"""Read one member of a large remote ZIP with HTTP range requests.

The Zenodo archives are 0.1–60 GB; Zenodo answers ``Range`` with 206 Partial Content, so
``zipfile`` can read the central directory and a single PDF without downloading the archive
(checked 12/10/2026: 4 requests / 0.47 MB for the directory of the 2021–2025 archive, then
the PDF itself; its SHA-256 matched the index).
"""

from __future__ import annotations

import hashlib
import io
import zipfile
from collections.abc import Callable

import requests

USER_AGENT = "VN30Research/0.1 (educational document index; contact via repository)"


class RangeFile(io.RawIOBase):
    """Seekable read-only file over HTTP; each read is one ``Range`` request."""

    def __init__(self, url: str, timeout: float = 180, session: requests.Session | None = None):
        self.url, self.timeout, self.pos, self.requests = url, timeout, 0, 0
        self.session = session or requests.Session()
        self.session.headers.setdefault("User-Agent", USER_AGENT)
        head = self.session.head(url, allow_redirects=True, timeout=timeout)
        head.raise_for_status()
        self.size = int(head.headers["content-length"])

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self.pos

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        base = {io.SEEK_SET: 0, io.SEEK_CUR: self.pos, io.SEEK_END: self.size}[whence]
        self.pos = base + offset
        return self.pos

    def readinto(self, buffer) -> int:
        if self.pos >= self.size or not len(buffer):
            return 0
        end = min(self.size, self.pos + len(buffer)) - 1
        response = self.session.get(
            self.url, headers={"Range": f"bytes={self.pos}-{end}"}, timeout=self.timeout
        )
        response.raise_for_status()
        if response.status_code != 206:  # a full 200 body would be the whole archive
            raise OSError("RANGE_NOT_SUPPORTED")
        data = response.content
        buffer[: len(data)] = data
        self.pos += len(data)
        self.requests += 1
        return len(data)


def read_member(
    url: str,
    member: str,
    expected_sha256: str,
    expected_size: int | None = None,
    opener: Callable[[str], io.IOBase] | None = None,
) -> bytes:
    """Bytes of ``member``; refuses anything whose SHA-256 differs from the index."""
    raw = opener(url) if opener else io.BufferedReader(RangeFile(url), buffer_size=1 << 20)
    with zipfile.ZipFile(raw) as archive:
        try:
            info = archive.getinfo(member)
        except KeyError:
            raise FileNotFoundError(member) from None
        if expected_size is not None and info.file_size != expected_size:
            raise ValueError("ZIP_MEMBER_SIZE_MISMATCH")
        data = archive.read(info)
    if hashlib.sha256(data).hexdigest() != expected_sha256.lower():
        raise ValueError("ZIP_MEMBER_SHA256_MISMATCH")
    return data
