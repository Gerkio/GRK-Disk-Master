"""
Carving engine — pure, GUI-free implementation of GRK Disk Master's file
recovery core: signature table, container disambiguation, audio sizing,
structural validators, the block scanner and the parallel scan orchestrator.

Extracted from main.DiskManagerApp so the engine can be imported, tested and
reused without pulling in customtkinter. Both main.py (legacy UI) and
forensic_engine.py delegate here as the single source of truth.
"""
from __future__ import annotations

import hashlib
import queue
import threading
# NOTE: `struct` is imported locally inside the walker functions (as in the
# original implementation), so it is intentionally not imported here.


# ============================================================
#   Signature table
# ============================================================
FILE_SIGNATURES = {
    # Images
    b'\xFF\xD8\xFF\xE0': {'type': 'JPEG', 'ext': '.jpg', 'footer': b'\xFF\xD9', 'max_size': 20*1024*1024, 'category': 'image'},
    b'\xFF\xD8\xFF\xE1': {'type': 'JPEG/EXIF', 'ext': '.jpg', 'footer': b'\xFF\xD9', 'max_size': 20*1024*1024, 'category': 'image'},
    b'\xFF\xD8\xFF\xDB': {'type': 'JPEG', 'ext': '.jpg', 'footer': b'\xFF\xD9', 'max_size': 20*1024*1024, 'category': 'image'},
    b'\x89PNG\r\n\x1A\n': {'type': 'PNG', 'ext': '.png', 'footer': b'IEND\xAE\x42\x60\x82', 'max_size': 10*1024*1024, 'category': 'image'},
    b'GIF87a': {'type': 'GIF', 'ext': '.gif', 'footer': b'\x00\x3B', 'max_size': 5*1024*1024, 'category': 'image'},
    b'GIF89a': {'type': 'GIF', 'ext': '.gif', 'footer': b'\x00\x3B', 'max_size': 5*1024*1024, 'category': 'image'},
    b'BM': {'type': 'BMP', 'ext': '.bmp', 'footer': None, 'max_size': 50*1024*1024, 'category': 'image', 'requires_validation': True, 'validator': 'bmp'},
    b'\x00\x00\x01\x00': {'type': 'ICO', 'ext': '.ico', 'footer': None, 'max_size': 1*1024*1024, 'category': 'image', 'requires_validation': True, 'validator': 'ico'},
    # NOTE: RIFF and ftyp are handled via _identify_special() before generic matching,
    # so the entries below are only fallbacks if the dispatcher returns nothing useful.

    # Documents
    b'%PDF': {'type': 'PDF', 'ext': '.pdf', 'footer': b'%%EOF', 'max_size': 100*1024*1024, 'category': 'doc'},
    b'PK\x03\x04': {'type': 'ZIP/DOCX/XLSX', 'ext': '.zip', 'footer': b'PK\x05\x06', 'max_size': 500*1024*1024, 'category': 'doc'},
    b'\xD0\xCF\x11\xE0': {'type': 'DOC/XLS/PPT', 'ext': '.doc', 'footer': None, 'max_size': 50*1024*1024, 'category': 'doc'},
    b'{\\rtf': {'type': 'RTF', 'ext': '.rtf', 'footer': b'}', 'max_size': 10*1024*1024, 'category': 'doc'},

    # Audio - MPEG family (sync-word based; require validation pass to reduce false positives)
    b'ID3': {'type': 'MP3', 'ext': '.mp3', 'footer': None, 'max_size': 200*1024*1024, 'category': 'audio', 'container': 'mp3-id3'},
    b'\xFF\xFB': {'type': 'MP3', 'ext': '.mp3', 'footer': None, 'max_size': 200*1024*1024, 'category': 'audio', 'container': 'mpeg', 'requires_validation': True},
    b'\xFF\xFA': {'type': 'MP3', 'ext': '.mp3', 'footer': None, 'max_size': 200*1024*1024, 'category': 'audio', 'container': 'mpeg', 'requires_validation': True},
    b'\xFF\xF3': {'type': 'MP3', 'ext': '.mp3', 'footer': None, 'max_size': 200*1024*1024, 'category': 'audio', 'container': 'mpeg', 'requires_validation': True},
    b'\xFF\xF2': {'type': 'MP3', 'ext': '.mp3', 'footer': None, 'max_size': 200*1024*1024, 'category': 'audio', 'container': 'mpeg', 'requires_validation': True},
    b'\xFF\xF1': {'type': 'AAC', 'ext': '.aac', 'footer': None, 'max_size': 200*1024*1024, 'category': 'audio', 'container': 'adts', 'requires_validation': True},
    b'\xFF\xF9': {'type': 'AAC', 'ext': '.aac', 'footer': None, 'max_size': 200*1024*1024, 'category': 'audio', 'container': 'adts', 'requires_validation': True},

    # Audio - lossless / specialty
    b'fLaC': {'type': 'FLAC', 'ext': '.flac', 'footer': None, 'max_size': 500*1024*1024, 'category': 'audio', 'container': 'flac'},
    b'OggS': {'type': 'OGG', 'ext': '.ogg', 'footer': None, 'max_size': 500*1024*1024, 'category': 'audio', 'container': 'ogg'},
    b'FORM': {'type': 'AIFF', 'ext': '.aiff', 'footer': None, 'max_size': 500*1024*1024, 'category': 'audio', 'container': 'aiff'},
    b'\x30\x26\xB2\x75\x8E\x66\xCF\x11\xA6\xD9\x00\xAA\x00\x62\xCE\x6C': {'type': 'WMA/ASF', 'ext': '.wma', 'footer': None, 'max_size': 500*1024*1024, 'category': 'audio', 'container': 'asf'},
    b'#!AMR\n': {'type': 'AMR', 'ext': '.amr', 'footer': None, 'max_size': 50*1024*1024, 'category': 'audio'},
    b'#!AMR-WB\n': {'type': 'AMR-WB', 'ext': '.awb', 'footer': None, 'max_size': 50*1024*1024, 'category': 'audio'},
    b'MThd': {'type': 'MIDI', 'ext': '.mid', 'footer': None, 'max_size': 5*1024*1024, 'category': 'audio', 'requires_validation': True, 'validator': 'midi'},
    b'.snd': {'type': 'AU', 'ext': '.au', 'footer': None, 'max_size': 200*1024*1024, 'category': 'audio'},
    b'DSD ': {'type': 'DSF', 'ext': '.dsf', 'footer': None, 'max_size': 2*1024*1024*1024, 'category': 'audio', 'container': 'dsf'},
    b'FRM8': {'type': 'DFF', 'ext': '.dff', 'footer': None, 'max_size': 2*1024*1024*1024, 'category': 'audio'},
    b'MAC ': {'type': 'APE', 'ext': '.ape', 'footer': None, 'max_size': 500*1024*1024, 'category': 'audio', 'requires_validation': True, 'validator': 'ape'},
    b'wvpk': {'type': 'WavPack', 'ext': '.wv', 'footer': None, 'max_size': 500*1024*1024, 'category': 'audio'},
    b'TTA1': {'type': 'TTA', 'ext': '.tta', 'footer': None, 'max_size': 500*1024*1024, 'category': 'audio'},
    b'caff': {'type': 'CAF', 'ext': '.caf', 'footer': None, 'max_size': 500*1024*1024, 'category': 'audio'},
    b'MPCK': {'type': 'Musepack', 'ext': '.mpc', 'footer': None, 'max_size': 500*1024*1024, 'category': 'audio'},

    # Video
    b'\x1A\x45\xDF\xA3': {'type': 'MKV/WEBM', 'ext': '.mkv', 'footer': None, 'max_size': 4*1024*1024*1024, 'category': 'video'},

    # Executables
    b'MZ': {'type': 'EXE/DLL', 'ext': '.exe', 'footer': None, 'max_size': 100*1024*1024, 'category': 'other', 'requires_validation': True, 'validator': 'pe'},

    # Archives
    b'Rar!\x1A\x07': {'type': 'RAR', 'ext': '.rar', 'footer': None, 'max_size': 500*1024*1024, 'category': 'other'},
    b'7z\xBC\xAF\x27\x1C': {'type': '7Z', 'ext': '.7z', 'footer': None, 'max_size': 500*1024*1024, 'category': 'other'},
    b'\x1F\x8B\x08': {'type': 'GZIP', 'ext': '.gz', 'footer': None, 'max_size': 500*1024*1024, 'category': 'other', 'requires_validation': True, 'validator': 'gzip'},

    # Database
    b'SQLite format 3': {'type': 'SQLite', 'ext': '.db', 'footer': None, 'max_size': 100*1024*1024, 'category': 'doc'},

    # TIFF-based images & camera RAW (CR2/NEF/ARW/DNG share the TIFF header and
    # are recovered as .tif; structural validation keeps false positives down).
    b'II*\x00': {'type': 'TIFF/RAW', 'ext': '.tif', 'footer': None, 'max_size': 500*1024*1024, 'category': 'image', 'requires_validation': True, 'validator': 'tiff'},
    b'MM\x00*': {'type': 'TIFF/RAW', 'ext': '.tif', 'footer': None, 'max_size': 500*1024*1024, 'category': 'image', 'requires_validation': True, 'validator': 'tiff'},
    b'8BPS': {'type': 'PSD', 'ext': '.psd', 'footer': None, 'max_size': 2*1024*1024*1024, 'category': 'image', 'requires_validation': True, 'validator': 'psd'},

    # System / executables
    b'\x7fELF': {'type': 'ELF', 'ext': '.elf', 'footer': None, 'max_size': 200*1024*1024, 'category': 'other', 'requires_validation': True, 'validator': 'elf'},

    # Email store (Outlook PST/OST)
    b'!BDN': {'type': 'PST/OST', 'ext': '.pst', 'footer': None, 'max_size': 2*1024*1024*1024, 'category': 'doc', 'requires_validation': True, 'validator': 'pst'},
}


# ============================================================
#   Audio walker data tables
# ============================================================
# MPEG audio bitrate table: [version_idx][layer_idx][bitrate_idx]
# version_idx: 0=MPEG2.5, 2=MPEG2, 3=MPEG1 ; layer_idx: 1=LayerIII, 2=LayerII, 3=LayerI
_MPEG_BITRATES = {
    (3, 3): [0,32,64,96,128,160,192,224,256,288,320,352,384,416,448,0],   # V1 L1
    (3, 2): [0,32,48,56,64,80,96,112,128,160,192,224,256,320,384,0],      # V1 L2
    (3, 1): [0,32,40,48,56,64,80,96,112,128,160,192,224,256,320,0],       # V1 L3
    (2, 3): [0,32,48,56,64,80,96,112,128,144,160,176,192,224,256,0],      # V2 L1
    (2, 2): [0,8,16,24,32,40,48,56,64,80,96,112,128,144,160,0],           # V2 L2
    (2, 1): [0,8,16,24,32,40,48,56,64,80,96,112,128,144,160,0],           # V2 L3
    (0, 3): [0,32,48,56,64,80,96,112,128,144,160,176,192,224,256,0],      # V2.5 L1
    (0, 2): [0,8,16,24,32,40,48,56,64,80,96,112,128,144,160,0],           # V2.5 L2
    (0, 1): [0,8,16,24,32,40,48,56,64,80,96,112,128,144,160,0],           # V2.5 L3
}
_MPEG_SAMPLERATES = {3: [44100, 48000, 32000, 0], 2: [22050, 24000, 16000, 0], 0: [11025, 12000, 8000, 0]}

# Minimum consecutive valid frames to accept a sync-word audio recovery.
# 10 frames ≈ 0.26 s of MP3 audio @ 128 kbps. Real MP3 files are seconds long,
# so this is a comfortable floor; in random data the false-positive probability
# of 10 consistent frames is vanishingly small.
_MPEG_MIN_FRAMES = 10
_ADTS_MIN_FRAMES = 10
_MPEG_GAP_TOLERANCE = 16


# ============================================================
#   Engine functions
# ============================================================
def _identify_special(header_data):
    """Disambiguate RIFF (WAV/AVI/WEBP/RMID) and MP4-family ftyp boxes.
    Returns a signature-info dict (same shape as FILE_SIGNATURES values) or None.
    Runs BEFORE generic signature matching so brand-specific dispatch wins.
    """
    if len(header_data) < 12:
        return None
    # MP4 family: any size + 'ftyp' at offset 4 + 4-byte brand at offset 8
    if header_data[4:8] == b'ftyp':
        brand = header_data[8:12]
        if brand in (b'M4A ', b'M4B ', b'M4P ', b'mp42', b'mp41'):
            if brand == b'M4A ':
                return {'type': 'M4A', 'ext': '.m4a', 'footer': None, 'max_size': 500*1024*1024, 'category': 'audio', 'container': 'mp4'}
            if brand == b'M4B ':
                return {'type': 'M4B', 'ext': '.m4b', 'footer': None, 'max_size': 2*1024*1024*1024, 'category': 'audio', 'container': 'mp4'}
            if brand == b'M4P ':
                return {'type': 'M4P', 'ext': '.m4p', 'footer': None, 'max_size': 500*1024*1024, 'category': 'audio', 'container': 'mp4'}
            # mp42/mp41 may carry audio-only or video; treat as MP4 video by default
            return {'type': 'MP4', 'ext': '.mp4', 'footer': None, 'max_size': 2*1024*1024*1024, 'category': 'video', 'container': 'mp4'}
        if brand == b'qt  ':
            return {'type': 'MOV', 'ext': '.mov', 'footer': None, 'max_size': 2*1024*1024*1024, 'category': 'video', 'container': 'mp4'}
        if brand in (b'3gp4', b'3gp5', b'3gp6'):
            return {'type': '3GP', 'ext': '.3gp', 'footer': None, 'max_size': 500*1024*1024, 'category': 'video', 'container': 'mp4'}
        if brand in (b'isom', b'iso2', b'avc1', b'mp71', b'dash'):
            return {'type': 'MP4', 'ext': '.mp4', 'footer': None, 'max_size': 2*1024*1024*1024, 'category': 'video', 'container': 'mp4'}
        if brand == b'M4V ':
            return {'type': 'M4V', 'ext': '.m4v', 'footer': None, 'max_size': 2*1024*1024*1024, 'category': 'video', 'container': 'mp4'}
        # HEIF/HEIC photos (iPhone/Android)
        if brand in (b'heic', b'heix', b'heim', b'heis', b'hevc', b'hevx', b'mif1', b'msf1'):
            return {'type': 'HEIC', 'ext': '.heic', 'footer': None, 'max_size': 100*1024*1024, 'category': 'image', 'container': 'mp4'}
        # AVIF images
        if brand in (b'avif', b'avis'):
            return {'type': 'AVIF', 'ext': '.avif', 'footer': None, 'max_size': 100*1024*1024, 'category': 'image', 'container': 'mp4'}
        # Canon RAW v3 (CR3) — ISO-BMFF based
        if brand == b'crx ':
            return {'type': 'CR3', 'ext': '.cr3', 'footer': None, 'max_size': 200*1024*1024, 'category': 'image', 'container': 'mp4'}
        # Unknown brand but valid ftyp: still recover as MP4 generic
        return {'type': 'MP4', 'ext': '.mp4', 'footer': None, 'max_size': 2*1024*1024*1024, 'category': 'video', 'container': 'mp4'}
    # RIFF disambiguation
    if header_data[:4] == b'RIFF':
        sub = header_data[8:12]
        if sub == b'WAVE':
            return {'type': 'WAV', 'ext': '.wav', 'footer': None, 'max_size': 2*1024*1024*1024, 'category': 'audio', 'container': 'riff'}
        if sub == b'AVI ':
            return {'type': 'AVI', 'ext': '.avi', 'footer': None, 'max_size': 4*1024*1024*1024, 'category': 'video', 'container': 'riff'}
        if sub == b'WEBP':
            return {'type': 'WEBP', 'ext': '.webp', 'footer': None, 'max_size': 100*1024*1024, 'category': 'image', 'container': 'riff'}
        if sub == b'RMID':
            return {'type': 'RMID', 'ext': '.rmi', 'footer': None, 'max_size': 10*1024*1024, 'category': 'audio', 'container': 'riff'}
        return None
    return None


def _smart_audio_size(data, info):
    """Compute precise file size from container metadata when possible.
    Returns 0 when we cannot determine and the caller should fall back to footer/heuristic.
    """
    import struct
    container = info.get('container')
    if not container:
        return 0
    n = len(data)
    try:
        # RIFF / WAVE / AVI / WEBP: bytes 4..8 little-endian = chunk size, total = +8
        if container == 'riff' and n >= 8:
            size = struct.unpack('<I', data[4:8])[0] + 8
            return size if 12 <= size <= n else 0
        # AIFF / AIFC: 'FORM' + BE size + 'AIFF'/'AIFC'
        if container == 'aiff' and n >= 12:
            if data[8:12] not in (b'AIFF', b'AIFC'):
                return 0
            size = struct.unpack('>I', data[4:8])[0] + 8
            return size if 12 <= size <= n else 0
        # ID3v2 + MP3: synchsafe tag size at bytes 6..10, then audio frames
        if container == 'mp3-id3' and n >= 10 and data[:3] == b'ID3':
            s = data[6:10]
            if any(b & 0x80 for b in s):
                return 0
            tag_size = (s[0] << 21) | (s[1] << 14) | (s[2] << 7) | s[3]
            tag_total = tag_size + 10
            if data[5] & 0x10:  # ID3v2.4 footer present
                tag_total += 10
            if tag_total > n:
                return 0
            # Walk MP3 frames after the tag; cap at max_size
            end = _mp3_frame_walk(data, tag_total, info.get('max_size', 200*1024*1024))
            # Detect ID3v1 trailer (TAG + 125 bytes)
            if end + 128 <= n and data[end:end+3] == b'TAG':
                end += 128
            return end if end > tag_total else 0
        # Raw MP3 frames
        if container == 'mpeg':
            end = _mp3_frame_walk(data, 0, info.get('max_size', 200*1024*1024))
            if end + 128 <= n and data[end:end+3] == b'TAG':
                end += 128
            return end if end >= 1024 else 0
        # ADTS AAC: walk ADTS frames
        if container == 'adts':
            end = _adts_walk(data, info.get('max_size', 200*1024*1024))
            return end if end >= 1024 else 0
        # FLAC: walk metadata blocks then estimate audio frames
        if container == 'flac' and n >= 8 and data[:4] == b'fLaC':
            end = _flac_walk(data, info.get('max_size', 500*1024*1024))
            return end if end > 8 else 0
        # OGG: walk pages until last-page flag
        if container == 'ogg':
            end = _ogg_walk(data, info.get('max_size', 500*1024*1024))
            return end if end >= 28 else 0
        # MP4 family: walk top-level atoms, sum their sizes
        if container == 'mp4':
            end = _mp4_walk(data)
            return end if end >= 16 else 0
        # DSF: total file size at bytes 12..20 (LE uint64) of DSD chunk
        if container == 'dsf' and n >= 28 and data[:4] == b'DSD ':
            size = struct.unpack('<Q', data[12:20])[0]
            return size if 28 <= size <= n else 0
        # ASF/WMA: total size in Header Object at bytes 16..24 (LE uint64)
        if container == 'asf' and n >= 30:
            hdr_size = struct.unpack('<Q', data[16:24])[0]
            # hdr_size is size of header object only; need File Properties Object for full size.
            # As a usable lower bound, treat header as a partial-recovery floor.
            return 0  # let footer/heuristic continue scanning
    except (struct.error, IndexError):
        return 0
    return 0


def _mp3_frame_walk(data, start, cap):
    """Strictly walk contiguous MP3 frames starting AT `start`. The first frame
    header must validate immediately; any subsequent frame must follow with no
    gap. This is what real MP3 files look like and rejects random sync-word
    clusters that produce huge phantom recoveries."""
    n = min(len(data), cap)
    pos = start
    last_good = start
    accepted = False
    consec = 0
    ref_key = None
    bitrates = _MPEG_BITRATES
    samplerates = _MPEG_SAMPLERATES
    min_frames = _MPEG_MIN_FRAMES
    while pos + 4 <= n:
        b1, b2, b3 = data[pos], data[pos+1], data[pos+2]
        if b1 != 0xFF or (b2 & 0xE0) != 0xE0:
            return last_good if accepted else start
        ver = (b2 >> 3) & 0x03
        layer = (b2 >> 1) & 0x03
        bri = (b3 >> 4) & 0x0F
        sri = (b3 >> 2) & 0x03
        pad = (b3 >> 1) & 0x01
        key = (ver, layer)
        if ver == 1 or layer == 0 or bri in (0, 15) or sri == 3 or key not in bitrates:
            return last_good if accepted else start
        br = bitrates[key][bri] * 1000
        sr = samplerates[ver][sri]
        if br == 0 or sr == 0:
            return last_good if accepted else start
        if layer == 3:
            flen = (12 * br // sr + pad) * 4
        else:
            samples = 144 if ver == 3 else 72
            flen = samples * br // sr + pad
        if flen < 24:
            return last_good if accepted else start
        stream_key = (ver, layer, sri)
        if ref_key is None:
            ref_key = stream_key
            consec = 1
        elif ref_key == stream_key:
            consec += 1
        else:
            # Stream params changed mid-file: end here (handles inter-file gluing)
            return last_good if accepted else start
        pos += flen
        if consec >= min_frames:
            accepted = True
            last_good = pos
    return last_good if accepted else start


def _adts_walk(data, cap):
    """Strict contiguous ADTS frame walk starting at offset 0."""
    n = min(len(data), cap)
    pos = 0
    last_good = 0
    accepted = False
    consec = 0
    ref_key = None
    min_frames = _ADTS_MIN_FRAMES
    while pos + 7 <= n:
        if data[pos] != 0xFF or (data[pos+1] & 0xF6) != 0xF0:
            return last_good if accepted else 0
        profile = (data[pos+2] >> 6) & 0x03
        sri = (data[pos+2] >> 2) & 0x0F
        if sri >= 13:
            return last_good if accepted else 0
        flen = ((data[pos+3] & 0x03) << 11) | (data[pos+4] << 3) | (data[pos+5] >> 5)
        if flen < 7:
            return last_good if accepted else 0
        stream_key = (profile, sri)
        if ref_key is None:
            ref_key = stream_key
            consec = 1
        elif ref_key == stream_key:
            consec += 1
        else:
            return last_good if accepted else 0
        pos += flen
        if consec >= min_frames:
            accepted = True
            last_good = pos
    return last_good


def _flac_walk(data, cap):
    """Walk FLAC METADATA_BLOCKs then accept audio frames until decoder limit / cap."""
    n = min(len(data), cap)
    if n < 8 or data[:4] != b'fLaC':
        return 0
    pos = 4
    last_block = False
    while pos + 4 <= n and not last_block:
        header = data[pos]
        last_block = bool(header & 0x80)
        block_len = (data[pos+1] << 16) | (data[pos+2] << 8) | data[pos+3]
        pos += 4 + block_len
        if pos > n:
            return 0
    # After metadata, audio frames start. We can't trivially walk every frame here,
    # so accept up to cap (or the file end). The recovered file will be valid as long
    # as we have at least the metadata; truncation is tolerated by FLAC decoders.
    return n


def _ogg_walk(data, cap):
    """Walk OGG pages; stop at the page with the EOS flag (header_type & 0x04) or end."""
    n = min(len(data), cap)
    pos = 0
    last_good = 0
    while pos + 27 <= n:
        if data[pos:pos+4] != b'OggS':
            # OGG pages must be contiguous; mid-stream desync = end of stream
            return last_good
        header_type = data[pos+5]
        n_segments = data[pos+26]
        seg_table_end = pos + 27 + n_segments
        if seg_table_end > n:
            return last_good
        page_payload = sum(data[pos+27:seg_table_end])
        page_end = seg_table_end + page_payload
        if page_end > n:
            return last_good
        pos = page_end
        last_good = pos
        if header_type & 0x04:  # EOS
            return last_good
    return last_good


def _mp4_walk(data):
    """Walk top-level MP4 atoms, summing their sizes; stop on first invalid atom."""
    import struct
    n = len(data)
    pos = 0
    last_good = 0
    seen_ftyp = False
    while pos + 8 <= n:
        atom_size = struct.unpack('>I', data[pos:pos+4])[0]
        atom_type = data[pos+4:pos+8]
        if atom_type == b'ftyp':
            seen_ftyp = True
        if atom_size == 1:
            # 64-bit extended size at next 8 bytes
            if pos + 16 > n:
                return last_good
            atom_size = struct.unpack('>Q', data[pos+8:pos+16])[0]
        elif atom_size == 0:
            # extends to end-of-file
            return n if seen_ftyp else last_good
        if atom_size < 8 or pos + atom_size > n:
            return last_good
        # Sanity: atom type should be ASCII letters/digits/space
        if not all(0x20 <= b <= 0x7E for b in atom_type):
            return last_good
        pos += atom_size
        last_good = pos
    return last_good


def _validate_audio(data, info, computed_size):
    """Return True if the recovered audio passes a basic structural sanity check."""
    container = info.get('container')
    # Container-typed formats: trust the magic + sub-magic; tiny valid files exist (e.g. 44-byte WAV header)
    if container == 'riff':
        return len(data) >= 12 and data[:4] == b'RIFF' and data[8:12] in (b'WAVE', b'AVI ', b'WEBP', b'RMID') and computed_size >= 12
    if container == 'aiff':
        return len(data) >= 12 and data[:4] == b'FORM' and data[8:12] in (b'AIFF', b'AIFC') and computed_size >= 12
    if container == 'flac':
        return data[:4] == b'fLaC' and computed_size > 8
    if container == 'ogg':
        return data[:4] == b'OggS' and computed_size >= 28
    if container == 'mp4':
        return data[4:8] == b'ftyp' and computed_size >= 16
    if container == 'dsf':
        return data[:4] == b'DSD ' and computed_size >= 28
    # Raw-frame formats: require a meaningful payload to filter random sync-word collisions
    if container in ('mp3-id3', 'mpeg'):
        return computed_size >= 1024
    if container == 'adts':
        return computed_size >= 512
    return computed_size >= 256


def _validate_bmp(data):
    """Parse BMP file header. Returns (size, True) on valid BMP, else (0, False)."""
    import struct
    if len(data) < 30 or data[:2] != b'BM':
        return (0, False)
    try:
        file_size = struct.unpack('<I', data[2:6])[0]
        dib_size = struct.unpack('<I', data[14:18])[0]
        width = struct.unpack('<i', data[18:22])[0]
        height = struct.unpack('<i', data[22:26])[0]
        planes = struct.unpack('<H', data[26:28])[0]
        bpp = struct.unpack('<H', data[28:30])[0]
    except struct.error:
        return (0, False)
    if not (40 <= dib_size <= 124):  # known DIB header sizes
        return (0, False)
    if planes != 1 or bpp not in (1, 4, 8, 16, 24, 32):
        return (0, False)
    if not (1 <= abs(width) <= 65535) or not (1 <= abs(height) <= 65535):
        return (0, False)
    if file_size < 14 + dib_size or file_size > len(data):
        return (0, False)
    return (file_size, True)


def _validate_gzip(data):
    """GZIP header sanity: \x1F\x8B\x08 + flag/XFL/OS sanity. Size unknown without
    decompression; report len(data) on validation success."""
    if len(data) < 10 or data[:3] != b'\x1F\x8B\x08':
        return (0, False)
    flags = data[3]
    xfl = data[8]
    os_id = data[9]
    if flags & 0xE0:
        return (0, False)
    if xfl not in (0, 2, 4):
        return (0, False)
    if not (os_id <= 13 or os_id == 255):
        return (0, False)
    return (len(data), True)


def _validate_ico(data):
    """ICO header: \x00\x00\x01\x00 + image_count(LE u16) at bytes 4..6."""
    import struct
    if len(data) < 22 or data[:4] != b'\x00\x00\x01\x00':
        return (0, False)
    try:
        n_images = struct.unpack('<H', data[4:6])[0]
    except struct.error:
        return (0, False)
    if not (1 <= n_images <= 64):
        return (0, False)
    # Each ICONDIRENTRY is 16 bytes; first entry must point past the directory
    try:
        offset = struct.unpack('<I', data[18:22])[0]
    except struct.error:
        return (0, False)
    if offset < 6 + 16 * n_images:
        return (0, False)
    return (len(data), True)


def _validate_ape(data):
    """APE (Monkey's Audio): 'MAC ' + version (LE u16) in 3800..3990 for APEv2."""
    import struct
    if len(data) < 6 or data[:4] != b'MAC ':
        return (0, False)
    try:
        ver = struct.unpack('<H', data[4:6])[0]
    except struct.error:
        return (0, False)
    if not (3800 <= ver <= 3990):
        return (0, False)
    return (len(data), True)


def _validate_midi(data):
    """MIDI: MThd + length(BE u32, =6) + format(BE u16, ∈{0,1,2}) + ntrks + div."""
    import struct
    if len(data) < 14 or data[:4] != b'MThd':
        return (0, False)
    try:
        hlen = struct.unpack('>I', data[4:8])[0]
        fmt = struct.unpack('>H', data[8:10])[0]
        ntrks = struct.unpack('>H', data[10:12])[0]
        division = struct.unpack('>H', data[12:14])[0]
    except struct.error:
        return (0, False)
    if hlen != 6 or fmt not in (0, 1, 2) or ntrks == 0 or ntrks > 4096 or division == 0:
        return (0, False)
    # Walk MTrk chunks: 'MTrk' + length(BE u32) + data
    pos = 14
    for _ in range(ntrks):
        if pos + 8 > len(data) or data[pos:pos+4] != b'MTrk':
            return (pos, True) if pos > 14 else (0, False)
        try:
            tlen = struct.unpack('>I', data[pos+4:pos+8])[0]
        except struct.error:
            return (pos, True)
        pos += 8 + tlen
        if pos > len(data):
            return (len(data), True)
    return (pos, True)


def _validate_pe(data):
    """Validate MZ + PE header. Returns (size, True) on valid PE, else (0, False).
    We can't size the file without parsing all sections; return len(data) as upper
    bound on success and let the user trim if needed."""
    import struct
    if len(data) < 64 or data[:2] != b'MZ':
        return (0, False)
    try:
        e_lfanew = struct.unpack('<I', data[0x3C:0x40])[0]
    except struct.error:
        return (0, False)
    if e_lfanew < 64 or e_lfanew + 4 > len(data):
        return (0, False)
    if data[e_lfanew:e_lfanew+4] != b'PE\x00\x00':
        return (0, False)
    # Parse PE optional header to get SizeOfImage
    coff_off = e_lfanew + 4
    if coff_off + 20 > len(data):
        return (len(data), True)
    try:
        opt_hdr_size = struct.unpack('<H', data[coff_off + 16:coff_off + 18])[0]
    except struct.error:
        return (len(data), True)
    opt_hdr_off = coff_off + 24
    if opt_hdr_size < 28 or opt_hdr_off + opt_hdr_size > len(data):
        return (len(data), True)
    # SizeOfImage is at offset 56 of the optional header (PE32 and PE32+)
    try:
        size_of_image = struct.unpack('<I', data[opt_hdr_off + 56:opt_hdr_off + 60])[0]
    except struct.error:
        return (len(data), True)
    if 0x400 <= size_of_image <= len(data):
        return (size_of_image, True)
    return (len(data), True)


def _validate_tiff(data):
    """TIFF / camera-RAW header. Magic + a structurally-valid first IFD (when it
    lies inside the read window) keeps random II*/MM* coincidences out. Size
    needs a full IFD walk, so we fall back to the read length (heuristic)."""
    import struct
    if len(data) < 8:
        return (0, False)
    if data[:4] == b'II*\x00':
        endian = '<'
    elif data[:4] == b'MM\x00*':
        endian = '>'
    else:
        return (0, False)
    try:
        ifd_off = struct.unpack(endian + 'I', data[4:8])[0]
    except struct.error:
        return (0, False)
    if ifd_off < 8:
        return (0, False)
    # If the first IFD is within our window, validate its entry count.
    if ifd_off + 2 <= len(data):
        try:
            n_entries = struct.unpack(endian + 'H', data[ifd_off:ifd_off + 2])[0]
        except struct.error:
            return (0, False)
        if not (1 <= n_entries <= 512):
            return (0, False)
    return (len(data), True)


def _validate_psd(data):
    """Adobe Photoshop. Strict header (signature + version + reserved + channel
    count) rejects coincidences; document size has no single field, so heuristic."""
    import struct
    if len(data) < 26 or data[:4] != b'8BPS':
        return (0, False)
    ver = struct.unpack('>H', data[4:6])[0]
    if ver not in (1, 2):  # 1 = PSD, 2 = PSB
        return (0, False)
    if data[6:12] != b'\x00\x00\x00\x00\x00\x00':
        return (0, False)
    channels = struct.unpack('>H', data[12:14])[0]
    if not (1 <= channels <= 56):
        return (0, False)
    return (len(data), True)


def _validate_elf(data):
    """ELF executable/shared-object. The section-header table sits at the end of
    the file, so e_shoff + e_shnum*e_shentsize gives the precise size."""
    import struct
    if len(data) < 0x40 or data[:4] != b'\x7fELF':
        return (0, False)
    ei_class, ei_data = data[4], data[5]
    if ei_class not in (1, 2) or ei_data not in (1, 2):
        return (0, False)
    endian = '<' if ei_data == 1 else '>'
    try:
        if ei_class == 2:  # 64-bit
            e_shoff = struct.unpack(endian + 'Q', data[0x28:0x30])[0]
            e_shentsize = struct.unpack(endian + 'H', data[0x3A:0x3C])[0]
            e_shnum = struct.unpack(endian + 'H', data[0x3C:0x3E])[0]
        else:  # 32-bit
            e_shoff = struct.unpack(endian + 'I', data[0x20:0x24])[0]
            e_shentsize = struct.unpack(endian + 'H', data[0x2E:0x30])[0]
            e_shnum = struct.unpack(endian + 'H', data[0x30:0x32])[0]
    except struct.error:
        return (len(data), True)
    if e_shoff and e_shnum and e_shentsize:
        size = e_shoff + e_shnum * e_shentsize
        if size > 0:
            return (size, True)  # may exceed window; caller fetches the rest (capped)
    return (len(data), True)


def _validate_pst(data):
    """Outlook PST/OST store. Magic '!BDN' + wMagicClient 'SM' is highly specific;
    PST files are huge, so size falls back to the read length (heuristic)."""
    if len(data) < 12 or data[:4] != b'!BDN':
        return (0, False)
    if data[8:10] != b'SM':
        return (0, False)
    return (len(data), True)


def _build_scan_index(allowed_types=None):
    """Build precomputed lookup tables used by the block scanner.
    Returns (direct_sigs, container_patterns) where:
      direct_sigs: dict[bytes_signature] -> info dict (file starts at match)
      container_patterns: list of (search_pattern, file_offset_delta, dispatcher)
        dispatcher(header_bytes) -> info dict or None
    """
    direct = {}
    for sig, info in FILE_SIGNATURES.items():
        if allowed_types is not None and info['type'] not in allowed_types:
            continue
        direct[sig] = info
    container_patterns = []
    # RIFF dispatcher
    if allowed_types is None or any(t in allowed_types for t in ('WAV', 'AVI', 'WEBP', 'RMID')):
        container_patterns.append((b'RIFF', 0, _identify_special))
    # ftyp dispatcher (file actually starts 4 bytes before the 'ftyp' literal)
    if allowed_types is None or any(t in allowed_types for t in ('M4A', 'M4B', 'M4P', 'MP4', 'MOV', '3GP')):
        container_patterns.append((b'ftyp', -4, _identify_special))
    return direct, container_patterns


def _scan_block_for_matches(block, base_offset, direct_sigs, container_patterns):
    """Find every signature start inside a block. Returns sorted list of
    (absolute_offset, info_dict). Cross-block matches are handled by the caller
    via overlap regions; here we only scan the given bytes."""
    matches = []
    # Direct signatures: file starts at the match position.
    # PERF: this per-signature `bytes.find` loop was benchmarked against
    # single-pass multipattern alternatives (regex lookahead, C Aho-Corasick)
    # in bench/bench_carving.py. Both were SLOWER for this ~40-signature set
    # (regex ~5x slower; Aho-Corasick ~1.0x due to per-block decode overhead),
    # because `bytes.find` is a highly optimised C primitive. Keep this loop;
    # any replacement must beat it in the benchmark AND match it exactly.
    for sig, info in direct_sigs.items():
        pos = 0
        slen = len(sig)
        while True:
            i = block.find(sig, pos)
            if i < 0:
                break
            matches.append((base_offset + i, info))
            pos = i + slen  # non-overlapping; adequate for header-style sigs
    # Container patterns: dispatcher decides type from surrounding bytes
    for pattern, offset_delta, dispatcher in container_patterns:
        pos = 0
        plen = len(pattern)
        while True:
            i = block.find(pattern, pos)
            if i < 0:
                break
            file_pos = i + offset_delta
            if file_pos >= 0 and file_pos + 32 <= len(block):
                info = dispatcher(block[file_pos:file_pos + 32])
                if info is not None:
                    matches.append((base_offset + file_pos, info))
            pos = i + plen
    matches.sort(key=lambda x: x[0])
    return matches


def _classify_recovered(file_data, info):
    """Run smart-size + validate + footer fallback for a candidate file.
    Returns (actual_size, is_valid) or (0, False) if rejected."""
    # Custom structural validators (BMP, PE, etc.) take priority — they parse the
    # header to extract the true file size and reject random byte coincidences.
    validator_name = info.get('validator')
    if validator_name:
        validator = _CUSTOM_VALIDATORS.get(validator_name)
        if validator:
            size, ok = validator(file_data)
            if ok and size > 0:
                return (size, True)
            return (0, False)

    actual_size = 0
    is_valid = False
    # Audio-aware precise sizing
    if info.get('category') == 'audio' or info.get('container') in ('mp4', 'riff', 'aiff'):
        actual_size = _smart_audio_size(file_data, info)
        if actual_size > 0:
            is_valid = _validate_audio(file_data, info, actual_size)
    # Footer-based sizing (PDF/JPEG/PNG/etc.)
    footer = info.get('footer')
    if actual_size == 0 and footer:
        pos = file_data.find(footer)
        if pos > 0:
            actual_size = pos + len(footer)
            is_valid = True
    # Heuristic fallback
    if actual_size == 0:
        if info.get('requires_validation'):
            return (0, False)  # noisy sync-word formats: drop without walker confirmation
        actual_size = len(file_data)
        is_valid = len(file_data) >= 512
    return (actual_size, is_valid)


def _run_parallel_scan(disk_index, max_bytes, allowed_types,
                       n_workers, block_mb, on_match, on_progress, cancel_flag):
    """Top-level scan orchestrator. Spawns 1 reader + n_workers scanners.
    Callbacks (on_match, on_progress) run in background threads — they must be
    thread-safe (typically push to a tkinter-safe queue)."""
    direct_sigs, container_patterns = _build_scan_index(allowed_types)
    block_size = max(1, block_mb) * 1024 * 1024
    overlap = 64  # max signature length is small; 64 bytes is plenty
    disk_path = f"\\\\.\\PhysicalDrive{disk_index}"

    block_q = queue.Queue(maxsize=n_workers * 2)
    bytes_read_lock = threading.Lock()
    bytes_read = [0]
    files_found = [0]

    def reader():
        """Sequentially read big blocks, push to scanner queue."""
        try:
            with open(disk_path, "rb") as disk:
                pos = 0
                while pos < max_bytes and not cancel_flag.is_set():
                    to_read = min(block_size, max_bytes - pos)
                    try:
                        disk.seek(pos)
                        data = disk.read(to_read)
                    except OSError:
                        # Bad sector: skip ahead by one block
                        pos += block_size
                        continue
                    if not data:
                        break
                    block_q.put((pos, data))
                    pos += len(data)
        finally:
            # Sentinel for each scanner
            for _ in range(n_workers):
                block_q.put(None)

    # Carry over the last `overlap` bytes of the previous block to detect signatures
    # that straddle a block boundary. We do this in the scanner using a per-worker
    # "previous tail" — but since blocks arrive in order to a shared queue, simpler
    # is to expand the read-side window: each block before scanning gets the last
    # `overlap` bytes of the prior block prepended. Implemented inside `scanner`.
    prev_tail = bytearray()
    prev_tail_lock = threading.Lock()

    def scanner():
        try:
            # Each scanner has its own read handle for "deep reads" past the block.
            with open(disk_path, "rb") as scan_disk:
                while not cancel_flag.is_set():
                    item = block_q.get()
                    if item is None:
                        break
                    base, block = item
                    # Glue overlap from prior block (best-effort; not strict ordering)
                    with prev_tail_lock:
                        tail_copy = bytes(prev_tail) if base > 0 else b''
                        prev_tail.clear()
                        prev_tail.extend(block[-overlap:])
                    scan_data = tail_copy + block if tail_copy else block
                    scan_base = base - len(tail_copy)
                    matches = _scan_block_for_matches(scan_data, scan_base, direct_sigs, container_patterns)
                    # Skip-past: once we accept a file, ignore further matches inside its byte range.
                    # This eliminates "MP3 found inside MP3" duplicates from MPEG sync words appearing
                    # in audio payload data.
                    next_safe_offset = 0
                    for abs_off, info in matches:
                        if cancel_flag.is_set():
                            break
                        if abs_off < next_safe_offset:
                            continue
                        try:
                            scan_disk.seek(abs_off)
                            file_data = scan_disk.read(info.get('max_size', 10*1024*1024))
                        except OSError:
                            continue
                        actual_size, is_valid = _classify_recovered(file_data, info)
                        if actual_size <= 0:
                            continue
                        md5_hash = hashlib.md5(file_data[:actual_size]).hexdigest()
                        next_safe_offset = abs_off + actual_size
                        with bytes_read_lock:
                            files_found[0] += 1
                        on_match({
                            'sector': abs_off // 512,
                            'offset': abs_off,
                            'type': info['type'],
                            'ext': info['ext'],
                            'size': actual_size,
                            'valid': is_valid,
                            'md5': md5_hash,
                            'category': info.get('category', 'other'),
                        })
                    with bytes_read_lock:
                        bytes_read[0] += len(block)
                        on_progress(bytes_read[0], files_found[0])
        except Exception:
            pass

    reader_thread = threading.Thread(target=reader, daemon=True, name="grk-reader")
    scanner_threads = [threading.Thread(target=scanner, daemon=True, name=f"grk-scan-{i}")
                       for i in range(n_workers)]
    reader_thread.start()
    for t in scanner_threads:
        t.start()
    return reader_thread, scanner_threads


# ============================================================
#   Custom validator registry
# ============================================================
_CUSTOM_VALIDATORS = {
    'bmp':  _validate_bmp,
    'pe':   _validate_pe,
    'gzip': _validate_gzip,
    'ico':  _validate_ico,
    'midi': _validate_midi,
    'ape':  _validate_ape,
    'tiff': _validate_tiff,
    'psd':  _validate_psd,
    'elf':  _validate_elf,
    'pst':  _validate_pst,
}
