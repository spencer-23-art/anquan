"""Lossless pure-Python MP4 faststart (moves moov atom before mdat)."""
import struct
import tempfile
from pathlib import Path

_CONTAINER_ATOMS = {b'moov', b'trak', b'mdia', b'minf', b'stbl', b'edts', b'udta', b'dinf'}


def _iter_atoms(buf: memoryview, start: int, end: int):
    pos = start
    while pos + 8 <= end:
        size = struct.unpack_from('>I', buf, pos)[0]
        kind = bytes(buf[pos + 4:pos + 8])
        hdr = 8
        if size == 1:
            if pos + 16 > end:
                break
            size = struct.unpack_from('>Q', buf, pos + 8)[0]
            hdr = 16
        elif size == 0:
            size = end - pos
        if size < hdr or pos + size > end:
            break
        yield pos, size, hdr, kind
        pos += size


def _shift_chunk_offsets(moov: bytearray, delta: int) -> None:
    def walk(start: int, end: int):
        view = memoryview(moov)
        for pos, size, hdr, kind in _iter_atoms(view, start, end):
            body_start = pos + hdr
            body_end = pos + size
            if kind in _CONTAINER_ATOMS:
                walk(body_start, body_end)
            elif kind == b'stco' and body_start + 8 <= body_end:
                count = struct.unpack_from('>I', moov, body_start + 4)[0]
                for i in range(count):
                    off_pos = body_start + 8 + i * 4
                    if off_pos + 4 <= body_end:
                        val = struct.unpack_from('>I', moov, off_pos)[0]
                        struct.pack_into('>I', moov, off_pos, val + delta)
            elif kind == b'co64' and body_start + 8 <= body_end:
                count = struct.unpack_from('>I', moov, body_start + 4)[0]
                for i in range(count):
                    off_pos = body_start + 8 + i * 8
                    if off_pos + 8 <= body_end:
                        val = struct.unpack_from('>Q', moov, off_pos)[0]
                        struct.pack_into('>Q', moov, off_pos, val + delta)

    walk(0, len(moov))


def ensure_faststart(path: Path) -> bool:
    """Move top-level moov before mdat if needed. Returns True if modified."""
    data = path.read_bytes()
    view = memoryview(data)
    top = list(_iter_atoms(view, 0, len(data)))
    moovs = [a for a in top if a[3] == b'moov']
    mdats = [a for a in top if a[3] == b'mdat']
    if len(moovs) != 1 or not mdats:
        return False
    moov_pos, moov_size, _, _ = moovs[0]
    first_mdat_pos = mdats[0][0]
    if moov_pos < first_mdat_pos or any(m[0] > moov_pos for m in mdats):
        return False

    moov_bytes = bytearray(data[moov_pos:moov_pos + moov_size])
    _shift_chunk_offsets(moov_bytes, moov_size)

    insert_idx = 0
    for idx, (_, _, _, kind) in enumerate(top):
        if kind == b'ftyp':
            insert_idx = idx + 1
            break

    fd, tmp_name = tempfile.mkstemp(dir=path.parent, suffix='.faststart.mp4')
    try:
        with os_fdopen(fd, 'wb') as out:
            for idx, (pos, size, _, kind) in enumerate(top):
                if idx == insert_idx:
                    out.write(moov_bytes)
                if kind == b'moov':
                    continue
                out.write(view[pos:pos + size])
        Path(tmp_name).replace(path)
        return True
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise


def os_fdopen(fd: int, mode: str):
    import os
    return os.fdopen(fd, mode)
