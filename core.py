"""Image preparation and verified copying. No device discovery or UI dependencies."""
from __future__ import annotations

import hashlib
import os
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Callable

CHUNK = 4 * 1024 * 1024
Progress = Callable[[str, int, int], None]


class Cancelled(Exception):
    pass


def check_cancel(cancel: threading.Event):
    if cancel.is_set():
        raise Cancelled("작업이 취소되었습니다. 기록 중이던 카드는 다시 기록해야 합니다.")


@dataclass
class PreparedImage:
    path: Path
    name: str
    size: int
    sha256: str

    def cleanup(self):
        self.path.unlink(missing_ok=True)


def prepare_image(source: Path, cancel: threading.Event, progress: Progress) -> PreparedImage:
    """Stage even raw images so changing the source cannot change an approved batch."""
    import zstandard

    if not (source.name.lower().endswith('.img') or source.name.lower().endswith('.img.zst')):
        raise ValueError('.img 또는 .img.zst 파일을 선택하세요.')
    fd, filename = tempfile.mkstemp(prefix='sd-flash-image-', suffix='.img')
    path = Path(filename)
    digest = hashlib.sha256()
    size = 0
    try:
        with os.fdopen(fd, 'wb') as out, source.open('rb') as src:
            total = os.fstat(src.fileno()).st_size
            compressed = source.name.lower().endswith('.zst')
            decoder = None
            frames = 0
            while True:
                check_cancel(cancel)
                # Small compressed input bounds the transient expanded buffer.
                block = src.read(1024 if compressed else CHUNK)
                if not block:
                    break
                if compressed:
                    pending = block
                    while pending:
                        if decoder is None:
                            decoder = zstandard.ZstdDecompressor(max_window_size=512 * 1024 * 1024).decompressobj()
                        data = decoder.decompress(pending)
                        out.write(data)
                        digest.update(data)
                        size += len(data)
                        pending = decoder.unused_data if decoder.eof else b''
                        if decoder.eof:
                            frames += 1
                            decoder = None
                else:
                    out.write(block)
                    digest.update(block)
                    size += len(block)
                progress('이미지 준비', src.tell(), total)
            if compressed and (decoder is not None or not frames):
                raise ValueError('Zstandard 파일이 잘렸거나 완전한 프레임이 아닙니다.')
            if size == 0 or size % 512:
                raise ValueError('이미지 크기는 0보다 크고 512바이트의 배수여야 합니다.')
            out.flush()
            os.fsync(out.fileno())
        return PreparedImage(path, source.name, size, digest.hexdigest())
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def write_all(target: BinaryIO, data: bytes):
    remaining = memoryview(data)
    while remaining:
        count = target.write(remaining)
        if count is None or count <= 0:
            raise OSError('장치에 데이터를 쓸 수 없습니다.')
        remaining = remaining[count:]


def flash_stream(image: PreparedImage, target: BinaryIO, capacity: int,
                 sector_size: int, cancel: threading.Event, progress: Progress):
    """Caller must hold an exclusive device handle through write AND verification."""
    if image.size > capacity:
        raise ValueError('카드 용량이 이미지보다 작습니다.')
    if sector_size <= 0 or image.size % sector_size:
        raise ValueError('이미지 크기가 장치의 논리 섹터 크기와 맞지 않습니다.')
    check_cancel(cancel)
    target.seek(0)
    written = 0
    digest = hashlib.sha256()
    with image.path.open('rb') as src:
        while block := src.read(CHUNK):
            check_cancel(cancel)
            if written + len(block) > image.size:
                raise ValueError('준비된 이미지 크기가 변경되었습니다.')
            write_all(target, block)
            digest.update(block)
            written += len(block)
            progress('기록 중', written, image.size)
    if written != image.size or digest.hexdigest() != image.sha256:
        raise ValueError('준비된 이미지가 변경되었습니다. 카드를 다시 기록하세요.')
    progress('디스크 동기화', image.size, image.size)
    target.flush()
    os.fsync(target.fileno())
    check_cancel(cancel)
    target.seek(0)
    digest = hashlib.sha256()
    read = 0
    while read < image.size:
        check_cancel(cancel)
        block = target.read(min(CHUNK, image.size - read))
        if not block:
            raise OSError('검증 중 장치 읽기가 중단되었습니다.')
        read += len(block)
        digest.update(block)
        progress('검증 중', read, image.size)
    if digest.hexdigest() != image.sha256:
        raise ValueError('SHA-256 검증 실패: 이미지와 카드의 내용이 다릅니다.')
    progress('완료', image.size, image.size)
