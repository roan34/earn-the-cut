"""Top-level MP4 box inspection using only the Python standard library.

Honest scope note: box structure (for example moov before mdat) is faststart
evidence only. It is NOT playback or codec validation, and a file that passes
here is not necessarily a playable video.

MP4 identification policy (conservative, documented):

* The first top-level box must be a well-formed ``ftyp`` box whose body holds
  at least a major brand (4 bytes) and a minor version (4 bytes).
* At least one recognized MP4 / ISO-BMFF brand must appear in the major brand
  or the compatible-brands list. Recognized brands: ``mp41``, ``mp42``,
  ``isom``, ``iso2``.
* QuickTime-only files (major brand ``qt  ``) and files with missing,
  truncated, or unrecognized ``ftyp`` are rejected, even when their box order
  would otherwise look fine.

This is intentionally narrow: it covers the ISO-BMFF/MP4 scope this tool
documents and rejects everything else. It is not a codec registry, and a
recognized brand does not imply any particular codec is supported.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# Brands accepted as MP4/ISO-BMFF evidence. Conservative by design: only the
# brands this tool's documented scope needs; anything else (including Apple
# QuickTime's "qt  ") is rejected rather than guessed at.
ACCEPTED_BRANDS = frozenset({"mp41", "mp42", "isom", "iso2"})

# ftyp body layout: major brand (4), minor version (4), compatible brands
# (n x 4). Fewer than 8 body bytes cannot hold a usable ftyp.
_FTYP_MIN_BODY = 8
# Bound streaming reads. A compatible brand can appear anywhere in the
# list, so both inspectors reject oversized bodies instead of checking a prefix.
_FTYP_BODY_CAP = 1024 * 1024


def parse_boxes(data: bytes) -> Tuple[Optional[List[Dict[str, Any]]], Optional[str]]:
    """Parse top-level MP4 boxes sequentially.

    Handles 32-bit sizes, 64-bit largesize (size == 1), and size 0 (extends
    to EOF). Returns (boxes, None) on success or (None, error message) when
    the file is truncated or structurally invalid.
    """
    boxes: List[Dict[str, Any]] = []
    pos = 0
    n = len(data)
    while pos < n:
        if n - pos < 8:
            return None, (
                f"truncated box header at offset {pos} ({n - pos} bytes remain)"
            )
        size = int.from_bytes(data[pos : pos + 4], "big")
        box_type = data[pos + 4 : pos + 8].decode("latin-1")
        header_size = 8
        if size == 1:
            # 64-bit largesize follows the type.
            if n - pos < 16:
                return None, (
                    f"truncated largesize for box '{box_type}' at offset {pos}"
                )
            size = int.from_bytes(data[pos + 8 : pos + 16], "big")
            header_size = 16
        elif size == 0:
            # Size 0 means the box extends to EOF (only valid for the last box).
            size = n - pos
        if size < header_size:
            return None, (
                f"box '{box_type}' at offset {pos} has invalid size {size}"
            )
        if pos + size > n:
            return None, (
                f"box '{box_type}' at offset {pos} extends past EOF "
                f"(needs {size} bytes, {n - pos} bytes remain)"
            )
        boxes.append(
            {
                "offset": pos,
                "type": box_type,
                "size": size,
                "header_size": header_size,
            }
        )
        pos += size
    return boxes, None


def iter_box_headers(
    fp, file_size: int
) -> Tuple[Optional[List[Dict[str, Any]]], Optional[str]]:
    """Stream top-level box headers from an open binary file.

    Only box headers (8 or 16 bytes each) are read; box bodies are never
    pulled into memory, so very large media files (and boxes whose declared
    size exceeds the file) are handled without reading them whole.
    """
    boxes: List[Dict[str, Any]] = []
    pos = 0
    while pos < file_size:
        fp.seek(pos)
        header = fp.read(8)
        if len(header) < 8:
            return None, (
                f"truncated box header at offset {pos} ({file_size - pos} bytes remain)"
            )
        size = int.from_bytes(header[:4], "big")
        box_type = header[4:8].decode("latin-1")
        header_size = 8
        if size == 1:
            fp.seek(pos + 8)
            large = fp.read(8)
            if len(large) < 8:
                return None, (
                    f"truncated largesize for box '{box_type}' at offset {pos}"
                )
            size = int.from_bytes(large, "big")
            header_size = 16
        elif size == 0:
            size = file_size - pos
        if size < header_size:
            return None, (
                f"box '{box_type}' at offset {pos} has invalid size {size}"
            )
        if pos + size > file_size:
            return None, (
                f"box '{box_type}' at offset {pos} extends past EOF "
                f"(needs {size} bytes, {file_size - pos} bytes remain)"
            )
        boxes.append(
            {
                "offset": pos,
                "type": box_type,
                "size": size,
                "header_size": header_size,
            }
        )
        pos += size
    return boxes, None


def parse_ftyp_body(body: bytes, declared_body_len: Optional[int] = None) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """Parse an ``ftyp`` body into major brand, minor version, compatible brands.

    Returns (info, None) or (None, error) when the body is too short to hold
    a major brand and minor version, when the compatible-brand tail length is
    not a multiple of 4, or when the declared box body length exceeds the
    provided body data.
    """
    if len(body) < _FTYP_MIN_BODY:
        return None, (
            f"ftyp body is truncated ({len(body)} bytes, needs at least {_FTYP_MIN_BODY})"
        )
    # Compatible brands must be complete 4-byte chunks after the 8-byte header.
    tail_len = len(body) - _FTYP_MIN_BODY
    if tail_len % 4 != 0:
        return None, (
            f"ftyp compatible-brands tail length {tail_len} is not a multiple of 4"
        )
    # If the box declares a larger body than we have, it's truncated.
    if declared_body_len is not None and declared_body_len > len(body):
        return None, (
            f"ftyp body is truncated ({len(body)} bytes, box declares {declared_body_len})"
        )
    major = body[0:4].decode("latin-1")
    minor = int.from_bytes(body[4:8], "big")
    compatible: List[str] = []
    pos = 8
    while pos + 4 <= len(body):
        compatible.append(body[pos : pos + 4].decode("latin-1"))
        pos += 4
    return (
        {"major": major, "minor": minor, "compatible": compatible},
        None,
    )


def ftyp_has_accepted_brand(info: Dict[str, Any]) -> bool:
    """True when the major brand or any compatible brand is recognized."""
    if info["major"] in ACCEPTED_BRANDS:
        return True
    return any(brand in ACCEPTED_BRANDS for brand in info["compatible"])


def _first_box_index(boxes: List[Dict[str, Any]], box_type: str) -> Optional[int]:
    for index, box in enumerate(boxes):
        if box["type"] == box_type:
            return index
    return None


def _inspect_boxes(
    boxes: List[Dict[str, Any]],
    ftyp_info: Optional[Dict[str, Any]] = None,
    ftyp_error: Optional[str] = None,
) -> Dict[str, Any]:
    """Common verdict logic for a parsed box list (plus optional ftyp info/error)."""
    result: Dict[str, Any] = {
        "parse_error": None,
        "boxes": boxes,
        "has_ftyp": False,
        "ftyp": None,
        "brand_accepted": False,
        "moov_index": None,
        "mdat_index": None,
        "moov_before_mdat": False,
        "verified": False,
    }
    if boxes and boxes[0]["type"] == "ftyp":
        result["has_ftyp"] = True
        if ftyp_info is not None:
            result["ftyp"] = ftyp_info
            result["brand_accepted"] = ftyp_has_accepted_brand(ftyp_info)

    moov = _first_box_index(boxes, "moov")
    mdat = _first_box_index(boxes, "mdat")
    result["moov_index"] = moov
    result["mdat_index"] = mdat

    errors: List[str] = []
    if not result["has_ftyp"]:
        errors.append("first top-level box is not ftyp (no MP4 file type box)")
    elif ftyp_info is None:
        errors.append(ftyp_error or "ftyp body could not be read or is too short")
    elif not result["brand_accepted"]:
        major = ftyp_info["major"]
        compatible = ftyp_info["compatible"]
        errors.append(
            "ftyp brand is not a recognized MP4/ISO-BMFF brand "
            f"(major {major!r}, compatible {compatible!r}); "
            f"accepted brands: {sorted(ACCEPTED_BRANDS)}"
        )
    if moov is None:
        errors.append("no moov box found")
    if mdat is None:
        errors.append("no mdat box found")
    if moov is not None and mdat is not None:
        if moov < mdat:
            result["moov_before_mdat"] = True
        else:
            errors.append("mdat appears before moov (not faststart)")

    if errors:
        result["parse_error"] = "; ".join(errors)
    else:
        result["verified"] = True
    return result


def inspect_mp4_bytes(data: bytes) -> Dict[str, Any]:
    """Inspect an MP4 byte string in memory.

    ``verified`` is True only when the boxes parse cleanly, the first box is a
    well-formed ``ftyp`` carrying a recognized MP4/ISO-BMFF brand, and a moov
    box appears before an mdat box. Box-order evidence
    (``moov_before_mdat``) is reported separately from the verdict.
    """
    result: Dict[str, Any] = {
        "parse_error": None,
        "boxes": [],
        "has_ftyp": False,
        "ftyp": None,
        "brand_accepted": False,
        "moov_index": None,
        "mdat_index": None,
        "moov_before_mdat": False,
        "verified": False,
    }
    if len(data) == 0:
        result["parse_error"] = "file is empty"
        return result

    boxes, error = parse_boxes(data)
    if error is not None:
        result["parse_error"] = error
        return result

    result["boxes"] = boxes
    ftyp_info: Optional[Dict[str, Any]] = None
    ftyp_error: Optional[str] = None
    if boxes and boxes[0]["type"] == "ftyp":
        first = boxes[0]
        body_start = first["header_size"]
        body = data[body_start : first["offset"] + first["size"]]
        declared_body_len = first["size"] - first["header_size"]
        if declared_body_len > _FTYP_BODY_CAP:
            # In-memory and streaming agree: ftyp larger than cap is rejected.
            ftyp_info, ftyp_error = None, (
                f"ftyp body exceeds streaming cap "
                f"({_FTYP_BODY_CAP} bytes, declared {declared_body_len})"
            )
        else:
            ftyp_info, ftyp_error = parse_ftyp_body(body, declared_body_len)

    return _inspect_boxes(boxes, ftyp_info, ftyp_error)


def _read_ftyp_body(fp, offset: int, header_size: int, size: int) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """Read and parse an ftyp body, capped so huge boxes stay cheap.

    Returns (info, None) on success or (None, error) when the body is too
    short, the compatible-brand tail is malformed, the declared body exceeds
    the cap, or the declared body is larger than what we could read.
    """
    body_len = size - header_size
    if body_len > _FTYP_BODY_CAP:
        return None, (
            f"ftyp body exceeds streaming cap "
            f"({_FTYP_BODY_CAP} bytes, declared {body_len}); "
            "streaming and in-memory agree on rejection"
        )
    read_len = min(body_len, _FTYP_BODY_CAP)
    fp.seek(offset + header_size)
    body = fp.read(read_len)
    if len(body) < _FTYP_MIN_BODY:
        return None, "ftyp body is truncated or too short"
    info, err = parse_ftyp_body(body, body_len)
    return info, err


def inspect_mp4_file(path: str | Path) -> Dict[str, Any]:
    """Inspect an MP4 file on disk, streaming box headers instead of
    reading the whole file into memory. Pass a string to retain literal path
    components that Path construction would discard."""
    media: Dict[str, Any] = {
        "supplied": True,
        "path": str(path),
        "resolved": str(path),
        "exists": False,
        "non_empty": False,
        "verified": False,
        "reason": None,
        "ftyp": None,
        "brand_accepted": False,
        "moov_before_mdat": False,
        "boxes": [],
        "has_ftyp": False,
        "parse_error": None,
    }
    if not os.path.isfile(path):
        media["reason"] = "media file does not exist"
        return media
    media["exists"] = True
    try:
        file_size = os.stat(path).st_size
        media["resolved"] = str(Path(path).resolve())
    except OSError as exc:
        media["reason"] = f"cannot stat media file: {exc}"
        return media
    except ValueError as exc:
        media["reason"] = f"cannot resolve media path: {exc}"
        return media

    media["non_empty"] = file_size > 0
    if not media["non_empty"]:
        media["reason"] = "media file is empty"
        return media

    boxes: Optional[List[Dict[str, Any]]] = None
    error: Optional[str] = None
    ftyp_info: Optional[Dict[str, Any]] = None
    ftyp_error: Optional[str] = None
    try:
        with open(path, "rb") as fp:
            boxes, error = iter_box_headers(fp, file_size)
            if error is None and boxes and boxes[0]["type"] == "ftyp":
                first = boxes[0]
                try:
                    ftyp_info, ftyp_error = _read_ftyp_body(
                        fp, first["offset"], first["header_size"], first["size"]
                    )
                except (OSError, ValueError):
                    ftyp_info = None
                    ftyp_error = "ftyp body could not be read"
    except (OSError, ValueError) as exc:
        media["reason"] = f"cannot inspect media file: {exc}"
        return media

    if error is not None:
        media["parse_error"] = error
        media["boxes"] = boxes or []
        media["reason"] = error
        return media

    media["boxes"] = boxes or []
    verdict = _inspect_boxes(boxes or [], ftyp_info, ftyp_error)
    media["has_ftyp"] = verdict["has_ftyp"]
    media["ftyp"] = verdict["ftyp"]
    media["brand_accepted"] = verdict["brand_accepted"]
    media["moov_index"] = verdict["moov_index"]
    media["mdat_index"] = verdict["mdat_index"]
    media["moov_before_mdat"] = verdict["moov_before_mdat"]
    media["parse_error"] = verdict["parse_error"]
    media["verified"] = verdict["verified"]
    if not media["verified"]:
        media["reason"] = media["parse_error"] or "media structure is not verified"
    return media
