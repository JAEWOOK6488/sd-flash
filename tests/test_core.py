import hashlib
import io
import threading
from pathlib import Path

import pytest
import zstandard

from core import Cancelled, PreparedImage, flash_stream, prepare_image, write_all


def silent(*args):
    pass


@pytest.mark.parametrize('compressed', [False, True])
def test_prepare_and_flash(tmp_path, compressed):
    data = bytes(range(256)) * 8192
    src = tmp_path / ('test.img.zst' if compressed else 'test.img')
    src.write_bytes(zstandard.ZstdCompressor().compress(data) if compressed else data)
    image = prepare_image(src, threading.Event(), silent)
    try:
        assert image.size == len(data)
        assert image.sha256 == hashlib.sha256(data).hexdigest()
        src.write_bytes(b'changed source')
        phases = []
        with (tmp_path / 'card').open('w+b') as target:
            target.write(b'old contents')
            flash_stream(image, target, len(data), 512, threading.Event(), lambda phase, *args: phases.append(phase))
            target.seek(0)
            assert target.read() == data
        assert phases[-1] == '완료'
        assert '검증 중' in phases
    finally:
        image.cleanup()
    assert not image.path.exists()


@pytest.mark.parametrize('kind', ['truncated', 'garbage', 'empty', 'unaligned', 'corrupt'])
def test_invalid_image(tmp_path, kind):
    valid = zstandard.ZstdCompressor(write_checksum=True).compress(b'x' * 4096)
    payloads = {'truncated': valid[:-1], 'garbage': valid + b'junk', 'empty': b'',
                'unaligned': zstandard.ZstdCompressor().compress(b'abc'),
                'corrupt': valid[:-1] + bytes([valid[-1] ^ 255])}
    source = tmp_path / 'bad.img.zst'
    source.write_bytes(payloads[kind])
    with pytest.raises((ValueError, zstandard.ZstdError)):
        prepare_image(source, threading.Event(), silent)


def test_concatenated_frames(tmp_path):
    source = tmp_path / 'multi.img.zst'
    compressor = zstandard.ZstdCompressor()
    source.write_bytes(compressor.compress(b'a' * 512) + compressor.compress(b'b' * 512))
    image = prepare_image(source, threading.Event(), silent)
    try:
        assert image.path.read_bytes() == b'a' * 512 + b'b' * 512
    finally:
        image.cleanup()


@pytest.mark.parametrize('size,sector', [(511, 512), (2048, 4096)])
def test_capacity_alignment_prevent_any_write(tmp_path, size, sector):
    source = tmp_path / 'source.img'
    source.write_bytes(b'x' * 512)
    image = prepare_image(source, threading.Event(), silent)
    try:
        target = io.BytesIO(b'original')
        with pytest.raises(ValueError):
            flash_stream(image, target, size, sector, threading.Event(), silent)
        assert target.getvalue() == b'original'
    finally:
        image.cleanup()


def test_cancel_before_write(tmp_path):
    source = tmp_path / 'source.img'
    source.write_bytes(b'x' * 512)
    image = prepare_image(source, threading.Event(), silent)
    cancel = threading.Event()
    cancel.set()
    try:
        target = io.BytesIO(b'original')
        with pytest.raises(Cancelled):
            flash_stream(image, target, 512, 512, cancel, silent)
        assert target.getvalue() == b'original'
    finally:
        image.cleanup()


def test_verification_detects_corruption(tmp_path):
    source = tmp_path / 'source.img'
    source.write_bytes(b'x' * 512)
    image = prepare_image(source, threading.Event(), silent)
    try:
        with (tmp_path / 'card').open('w+b', buffering=0) as target:
            def corrupt(phase, *args):
                if phase == '디스크 동기화':
                    target.seek(0)
                    target.write(b'y')
            with pytest.raises(ValueError, match='SHA-256'):
                flash_stream(image, target, 512, 512, threading.Event(), corrupt)
    finally:
        image.cleanup()


def test_short_writes():
    class Partial(io.BytesIO):
        def write(self, data):
            return super().write(data[:3])
    stream = Partial()
    write_all(stream, b'12345678')
    assert stream.getvalue() == b'12345678'


def test_cancel_during_write(tmp_path):
    source = tmp_path / 'source.img'
    source.write_bytes(b'x' * (8 * 1024 * 1024))
    image = prepare_image(source, threading.Event(), silent)
    cancel = threading.Event()
    try:
        with (tmp_path / 'card').open('w+b') as target:
            with pytest.raises(Cancelled):
                flash_stream(image, target, image.size, 512, cancel, lambda *args: cancel.set())
            assert target.tell() < image.size
    finally:
        image.cleanup()
