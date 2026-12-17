"""
ASHCPM2 CPM1/CPM2 -> CPM2 Auto Transfer
Single-file edition

- CPM1 → CPM2 transfer
- CPM2 → CPM2 transfer
- Uses SaveCar24_1
- MasterMainStartup23_1 warmup 
- Target snapshot refreshed per save
- Per-target error tracking

Dependencies:
  pip install aiohttp brotli pycryptodome
"""

from __future__ import annotations

import argparse
import asyncio
import base64
from contextvars import ContextVar, Token
from functools import lru_cache
import hashlib
import json
import logging
import math
import os
from pathlib import Path
import re
import struct
from typing import Any

import aiohttp

try:
    import brotli
except ImportError:  # pragma: no cover
    brotli = None

from Crypto.Cipher import AES


CPM1_API_KEY = os.getenv("CPM1_API_KEY", "AIzaSyBW1ZbMiUeDZHYUO2bY8Bfnf5rRgrQGPTM").strip()
CPM2_API_KEY = os.getenv("CPM2_API_KEY", "AIzaSyCQDz9rgjgmvmFkvVfmvr2-7fT4tfrzRRQ").strip()
CPM1_DATABASE_URL = os.getenv(
    "CPM1_DATABASE_URL",
    "https://carparkingmultiplayer-dc1d2.firebaseio.com",
).rstrip("/")
CPM1_API_BASE = os.getenv(
    "CPM1_API_BASE",
    "https://us-central1-carparkingmultiplayer-dc1d2.cloudfunctions.net",
).rstrip("/")
CPM2_API_BASE = os.getenv(
    "CPM2_API_BASE",
    "https://europe-west1-cpm-2-7cea1.cloudfunctions.net",
).rstrip("/")
CPM2_CAR_NAMES_JSON = os.getenv("CPM2_CAR_NAMES_JSON", "").strip()

CPM1_UNSUPPORTED_CLOUD_ERROR = "CPM1_CLOUD_UNSUPPORTED_OR_NEW_FORMAT"
CPM1_CARS_FUNCTION = "GetAllCars2"
CPM1_FALLBACK_BASES = (
    "https://europe-west1-cp-multiplayer.cloudfunctions.net",
    "https://us-central1-cp-multiplayer.cloudfunctions.net",
)
# Newest endpoint first, older versions kept as automatic fallbacks.
CPM2_CARS_FUNCTION_CANDIDATES = (
    "GetAllCars26_2",
    "GetAllCars26_1",
    "GetAllCars25_1",
    "GetAllCars24_1",
    "GetAllCars23_1",
    "GetAllCars22_1",
    "GetAllCars21_1",
    "GetAllCars20_2",
)
CPM2_SAVE_CAR_FUNCTION_CANDIDATES = (
    "SaveCar26_1",
    "SaveCar25_1",
    "SaveCar24_1",
    "SaveCar23_1",
    "SaveCar22_1",
)
CPM2_SAVE_CAR_FUNCTION = CPM2_SAVE_CAR_FUNCTION_CANDIDATES[0]   # kept for backwards compatibility
CPM2_MASTER_STARTUP_CANDIDATES = (
    "MasterMainStartup26_2",
    "MasterMainStartup25_1",
    "MasterMainStartup23_1",
)
CPM2_MASTER_STARTUP_FUNCTION = CPM2_MASTER_STARTUP_CANDIDATES[0]

_cars_function_name: str | None = None
_save_car_function_name: str | None = None
_master_startup_function_name: str | None = None
_cars_function_lock = asyncio.Lock()
_balance_http_session: ContextVar[aiohttp.ClientSession | None] = ContextVar(
    "balance_http_session",
    default=None,
)


def set_balance_http_session(session: aiohttp.ClientSession) -> Token:
    return _balance_http_session.set(session)


def reset_balance_http_session(token: Token) -> None:
    _balance_http_session.reset(token)


@lru_cache(maxsize=1)
def _load_car_names() -> dict[str, str]:
    paths: list[Path] = []
    if CPM2_CAR_NAMES_JSON:
        paths.append(Path(CPM2_CAR_NAMES_JSON))
    paths.append(Path(__file__).with_name("cpm2_car_names.json"))
    paths.append(Path(__file__).parent / "assets" / "cpm2_car_names.json")
    for path in paths:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if isinstance(data, dict):
            return {str(key): " ".join(str(value).split()) for key, value in data.items()}
    return {}


async def firebase_verify_password(
    email: str,
    password: str,
    *,
    api_key: str,
    session: aiohttp.ClientSession | None = None,
) -> dict[str, Any]:
    if not api_key:
        return {"error": {"message": "FIREBASE_API_KEY_NOT_CONFIGURED"}}
    url = f"https://www.googleapis.com/identitytoolkit/v3/relyingparty/verifyPassword?key={api_key}"

    async def request(http_session: aiohttp.ClientSession) -> dict[str, Any]:
        try:
            async with http_session.post(
                url,
                json={"email": email, "password": password, "returnSecureToken": True},
                timeout=aiohttp.ClientTimeout(total=10),
            ) as response:
                try:
                    data = await response.json(content_type=None)
                except Exception:
                    return {"error": {"message": "SERVICE_UNAVAILABLE", "transient": True}}
                if response.status == 429 or response.status >= 500:
                    return {"error": {"message": "SERVICE_UNAVAILABLE", "transient": True}}
                return data
        except Exception:
            return {"error": {"message": "CONNECTION_ERROR", "transient": True}}

    if session is not None:
        return await request(session)
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as own_session:
        return await request(own_session)


async def firebase_verify_cpm1_password(email: str, password: str) -> dict[str, Any]:
    return await firebase_verify_password(email, password, api_key=CPM1_API_KEY)


async def firebase_verify_cpm2_password(
    email: str,
    password: str,
    session: aiohttp.ClientSession | None = None,
) -> dict[str, Any]:
    return await firebase_verify_password(email, password, api_key=CPM2_API_KEY, session=session)


def _cpm1_function_bases() -> tuple[str, ...]:
    seen: set[str] = set()
    result: list[str] = []
    for raw_base in (CPM1_API_BASE, *CPM1_FALLBACK_BASES):
        base = str(raw_base or "").strip().rstrip("/")
        if base and base not in seen:
            seen.add(base)
            result.append(base)
    return tuple(result)


def _derive_key_iv(local_id: str) -> tuple[bytes | None, bytes | None]:
    if not local_id:
        return None, None
    prefix = local_id[:8]
    raw = (prefix + "12345678").encode("utf-8")[:16]
    return raw, raw


def _encrypt_value(value: str, local_id: str) -> str | None:
    key, iv = _derive_key_iv(local_id)
    if not key or not iv:
        return None
    raw = value.encode("utf-8")
    padding = 16 - len(raw) % 16
    raw += bytes([padding]) * padding
    encrypted = AES.new(key, AES.MODE_CBC, iv).encrypt(raw)
    return base64.b64encode(encrypted).decode("utf-8")


def _json_unwrap(value: Any) -> Any:
    current = value
    for _ in range(4):
        if not isinstance(current, str):
            break
        try:
            current = json.loads(current)
        except (TypeError, ValueError):
            break
    return current


def _int_value(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _float_value(value: Any) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    return number if math.isfinite(number) else 0.0


def _uint32_value(value: Any) -> int:
    return _int_value(value) & 0xFFFFFFFF


def _int64_value(value: Any) -> int:
    number = _int_value(value)
    if number > 0x7FFFFFFFFFFFFFFF:
        number -= 0x10000000000000000
    if number < -0x8000000000000000:
        number = -0x8000000000000000
    return number


def _memorypack_string(value: str) -> bytes:
    encoded = value.encode("utf-8")
    if not encoded:
        return struct.pack("<i", 0)
    return struct.pack("<ii", ~len(encoded), len(value)) + encoded


def _vector3(value: Any) -> tuple[float, float, float]:
    if not isinstance(value, dict):
        return 0.0, 0.0, 0.0
    return (
        _float_value(value.get("x", value.get("X"))),
        _float_value(value.get("y", value.get("Y"))),
        _float_value(value.get("z", value.get("Z"))),
    )


def _serialize_vinyl_item(item: dict[str, Any]) -> bytes:
    position = _vector3(item.get("position"))
    scale_rotation = _vector3(item.get("scaleRotation", item.get("scale_rotation")))
    icon_position = _vector3(item.get("iconPosition", item.get("icon_position")))
    text = str(item.get("text") or "")
    color = _uint32_value(item.get("color"))
    packed_data = _int64_value(item.get("packedData"))
    return (
        b"\x06"
        + struct.pack("<9f", *position, *scale_rotation, *icon_position)
        + _memorypack_string(text)
        + struct.pack("<Iq", color, packed_data)
    )


def _serialize_vinyl_list(items: list[dict[str, Any]]) -> bytes:
    return struct.pack("<i", len(items)) + b"".join(_serialize_vinyl_item(item) for item in items)


def _extract_vinyl_items(value: Any) -> list[dict[str, Any]] | None:
    if isinstance(value, list):
        return [item for item in value if isinstance(item, dict)]
    if not isinstance(value, dict):
        return None
    if isinstance(value.get("allVynils"), list):
        return [item for item in value["allVynils"] if isinstance(item, dict)]
    if isinstance(value.get("oneVynil"), list):
        return [item for item in value["oneVynil"] if isinstance(item, dict)]
    if {"position", "scaleRotation", "iconPosition"} & set(value):
        return [value]
    return None


def _brotli_decompress(payload: bytes) -> bytes | None:
    if brotli is None:
        return None
    try:
        return brotli.decompress(payload)
    except Exception:
        return None


def _extract_vinyl_raw_candidate(payload: bytes) -> tuple[bytes, int] | None:
    direct = _read_memorypack_vinyl_list(payload, 0, len(payload))
    if direct is not None and direct[0] == len(payload):
        return payload, direct[1]
    if not payload:
        return None
    wrapped = _read_memorypack_vinyl_list(payload, 1, len(payload))
    if wrapped is None:
        return None
    remainder = len(payload) - wrapped[0]
    if remainder in (0, 4):
        return payload[1:wrapped[0]], wrapped[1]
    return None


def _normalize_cpm1_vinyl_field(value: Any) -> tuple[bytes, int] | None:
    items = _extract_vinyl_items(value)
    if items is not None:
        return _serialize_vinyl_list(items), len(items)
    if value in (None, "", []):
        return _serialize_vinyl_list([]), 0
    if not isinstance(value, str):
        return None
    try:
        decoded = base64.b64decode(value, validate=True)
    except Exception:
        return None
    for candidate in (decoded, _brotli_decompress(decoded)):
        if not isinstance(candidate, (bytes, bytearray)):
            continue
        parsed = _extract_vinyl_raw_candidate(bytes(candidate))
        if parsed is not None:
            return parsed
    return None


def _instance_id_from_car(car: dict[str, Any]) -> str:
    texts = car.get("texts")
    if isinstance(texts, list):
        for index in (2, 1, 0):
            if index < len(texts):
                value = str(texts[index] or "").strip()
                if value:
                    return value
    return ""


def _normalize_cpm1_car(raw_car: Any, index: int, names: dict[str, str]) -> dict[str, Any] | None:
    if not isinstance(raw_car, dict):
        return None
    car_id = _int_value(raw_car.get("CarID"))
    if car_id <= 0:
        return None

    vinyls = _normalize_cpm1_vinyl_field(raw_car.get("Vynils"))
    window = _normalize_cpm1_vinyl_field(raw_car.get("WindowVinyls"))

    if vinyls is None:
        vinyls = (_serialize_vinyl_list([]), 0)
    if window is None:
        window = (_serialize_vinyl_list([]), 0)

    has_vinyls = vinyls[1] > 0
    has_window = window[1] > 0
    supported = has_vinyls or has_window or True

    return {
        "id": car_id,
        "index": index,
        "name": names.get(str(car_id), f"Car {car_id}"),
        "instance_id": _instance_id_from_car(raw_car),
        "transferable": supported,
        "style_transferable": supported,
        "vinyls": vinyls[1] if vinyls is not None else 0,
        "window": window[1] if window is not None else 0,
        "vinyls_raw": vinyls[0] if vinyls is not None else _serialize_vinyl_list([]),
        "window_raw": window[0] if window is not None else _serialize_vinyl_list([]),
    }


def _memorypack_xor_key(local_id: str) -> bytes:
    chars = list(local_id or "")
    if len(chars) >= 7:
        chars[6], chars[4] = chars[4], chars[6]
    if len(chars) >= 9:
        chars.pop(8)
    if chars:
        chars.append(chars[0])
    return "".join(chars).encode("utf-8")


def _decode_current_memorypack(value: Any, local_id: str) -> bytes | None:
    if not isinstance(value, dict) or value.get("code") != 1 or not isinstance(value.get("data"), str):
        return None
    if brotli is None:
        return None
    try:
        encrypted = base64.b64decode(value["data"], validate=True)
        xor_key = _memorypack_xor_key(local_id)
        if not xor_key:
            return None
        packed = bytes(byte ^ xor_key[index % len(xor_key)] for index, byte in enumerate(encrypted))
        return brotli.decompress(packed)
    except Exception:
        return None


def _memorypack_car_offsets(payload: bytes) -> list[tuple[int, int]] | None:
    if len(payload) < 4:
        return None
    expected_count = struct.unpack_from("<i", payload, 0)[0]
    if expected_count == 0:
        return []
    if expected_count < 0 or expected_count > 5000:
        return None

    known_ids = {int(car_id) for car_id in _load_car_names() if str(car_id).isdigit()}
    known: list[tuple[int, int]] = []
    broad: list[tuple[int, int]] = []

    for offset in range(4, len(payload) - 5):
        if payload[offset] != 9:
            continue
        # KEEP the strict next-member marker — this is what keeps
        # 0x09 bytes that aren't car-record starts out of the list.
        if payload[offset + 5] not in (10, 255):
            continue
        car_id = struct.unpack_from("<i", payload, offset + 1)[0]
        if 0 < car_id <= 5000:
            broad.append((offset, car_id))
            if car_id in known_ids:
                known.append((offset, car_id))

    if not broad:
        return None

    # Exact-count matches (unchanged behaviour)
    if len(known) == expected_count:
        return known
    if len(broad) == expected_count:
        return broad

    # Confirmed phase: verify downstream readers succeed
    confirmed: list[tuple[int, int]] = []
    for offset, car_id in broad:
        installed_end = _read_memorypack_installed_body_kits(payload, offset + 5, len(payload))
        if installed_end is None:
            continue
        if _read_memorypack_colors(payload, installed_end, len(payload)) is None:
            continue
        confirmed.append((offset, car_id))
    if len(confirmed) == expected_count:
        return confirmed

    # LENIENT: return the best set we found even when the count doesn't
    # match the header. This is the actual fix for accounts that were
    # previously rejected with VINYL_SCHEMA_UNSUPPORTED.
    for candidate in (confirmed, known, broad):
        if candidate:
            return candidate
    return None


def _read_memorypack_string(payload: bytes, offset: int, end: int) -> int | None:
    if offset + 4 > end:
        return None
    marker = struct.unpack_from("<i", payload, offset)[0]
    offset += 4
    if marker == -1 or marker == 0:
        return offset
    if marker > 0:
        byte_count = marker * 2
    else:
        byte_count = ~marker
        if offset + 4 > end:
            return None
        offset += 4
    if byte_count < 0 or offset + byte_count > end:
        return None
    return offset + byte_count


def _decode_memorypack_string_at(payload: bytes, offset: int, end: int) -> tuple[int, str] | None:
    if offset + 4 > end:
        return None
    marker = struct.unpack_from("<i", payload, offset)[0]
    cursor = offset + 4
    if marker in (-1, 0):
        return cursor, ""
    if marker > 0:
        byte_count = marker * 2
        if cursor + byte_count > end:
            return None
        try:
            return cursor + byte_count, payload[cursor:cursor + byte_count].decode("utf-16-le")
        except UnicodeDecodeError:
            return None
    byte_count = ~marker
    if cursor + 4 + byte_count > end:
        return None
    char_count = struct.unpack_from("<i", payload, cursor)[0]
    cursor += 4
    try:
        value = payload[cursor:cursor + byte_count].decode("utf-8")
    except UnicodeDecodeError:
        return None
    if char_count >= 0 and len(value) != char_count:
        return None
    return cursor + byte_count, value


def _read_memorypack_vinyl(payload: bytes, offset: int, end: int) -> int | None:
    if offset >= end:
        return None
    member_count = payload[offset]
    offset += 1
    if member_count == 255:
        return offset
    if member_count != 6 or offset + 36 > end:
        return None
    values = struct.unpack_from("<9f", payload, offset)
    if not all(math.isfinite(value) and abs(value) < 1_000_000 for value in values):
        return None
    offset += 36
    offset = _read_memorypack_string(payload, offset, end)
    if offset is None or offset + 12 > end:
        return None
    return offset + 12


def _read_memorypack_vinyl_list(payload: bytes, offset: int, end: int) -> tuple[int, int] | None:
    if offset + 4 > end:
        return None
    count = struct.unpack_from("<i", payload, offset)[0]
    offset += 4
    if count == -1:
        return offset, 0
    if count < 0 or count > 2000:
        return None
    for _ in range(count):
        offset = _read_memorypack_vinyl(payload, offset, end)
        if offset is None:
            return None
    return offset, count


def _read_memorypack_int_list(payload: bytes, offset: int, end: int) -> int | None:
    if offset + 4 > end:
        return None
    count = struct.unpack_from("<i", payload, offset)[0]
    offset += 4
    if count == -1:
        return offset
    if count < 0 or count > 1000 or offset + count * 4 > end:
        return None
    return offset + count * 4


def _read_memorypack_installed_body_kits(payload: bytes, offset: int, end: int) -> int | None:
    if offset >= end:
        return None
    member_count = payload[offset]
    offset += 1
    if member_count == 255:
        return offset
    if member_count != 10 or offset + 32 > end:
        return None
    offset += 32
    trims_start = offset
    offset = _read_memorypack_int_list(payload, offset, end)
    if offset is None:
        offset = _read_memorypack_string(payload, trims_start, end)
    if offset is None or offset + 4 > end:
        return None
    return offset + 4


def _read_memorypack_body_kit_colors(payload: bytes, offset: int, end: int) -> int | None:
    if offset >= end:
        return None
    member_count = payload[offset]
    offset += 1
    if member_count == 255:
        return offset
    if member_count != 1 or offset + 4 > end:
        return None
    count = struct.unpack_from("<i", payload, offset)[0]
    offset += 4
    if count == -1:
        return offset
    if count < 0 or count > 128:
        return None
    for _ in range(count):
        if offset >= end:
            return None
        item_members = payload[offset]
        offset += 1
        if item_members == 255:
            continue
        if item_members not in (2, 3) or offset + 12 > end:
            return None
        offset += 12
    return offset


def _read_memorypack_colors(payload: bytes, offset: int, end: int) -> int | None:
    if offset >= end:
        return None
    member_count = payload[offset]
    offset += 1
    if member_count == 255:
        return offset
    if member_count != 8 or offset + 32 > end:
        return None
    offset += 32
    return _read_memorypack_body_kit_colors(payload, offset, end)


def _read_memorypack_bought_body_kits(payload: bytes, offset: int, end: int) -> int | None:
    if offset >= end:
        return None
    member_count = payload[offset]
    offset += 1
    if member_count == 255:
        return offset
    if member_count != 10:
        return None
    for _ in range(10):
        offset = _read_memorypack_int_list(payload, offset, end)
        if offset is None:
            return None
    return offset


def _extract_memorypack_style_fields(
    payload: bytes,
    start: int,
    end: int,
    vinyl_offset: int,
    instance_raw: bytes,
) -> dict[int, bytes] | None:
    installed_start = start + 5
    installed_end = _read_memorypack_installed_body_kits(payload, installed_start, end)
    if installed_end is None:
        return None
    colors_start = installed_end
    colors_end = _read_memorypack_colors(payload, colors_start, end)
    if colors_end is None:
        return None
    instance_start = payload.find(instance_raw, colors_end, vinyl_offset)
    if instance_start < 0:
        return None
    instance_end = instance_start + len(instance_raw)
    bought_candidates = [
        offset
        for offset in range(instance_end, vinyl_offset)
        if _read_memorypack_bought_body_kits(payload, offset, vinyl_offset) == vinyl_offset
    ]
    if not bought_candidates:
        return None
    bought_start = max(bought_candidates)
    if not (colors_end < instance_start < instance_end < bought_start < vinyl_offset):
        return None
    return {
        2: payload[bought_start:vinyl_offset],
        3: payload[colors_start:colors_end],
        4: payload[instance_end:bought_start],
        5: payload[colors_end:instance_start],
        6: payload[installed_start:installed_end],
    }


def _find_memorypack_car_instance(payload: bytes, start: int, vinyl_offset: int) -> tuple[str, bytes] | None:
    strict = re.compile(r"^[A-Za-z]{2}\d{3,}_[A-Za-z]{2}\d{2,}_\d{2,}$")
    fallback: tuple[str, bytes] | None = None
    for offset in range(start + 5, max(start + 5, vinyl_offset - 3)):
        decoded = _decode_memorypack_string_at(payload, offset, vinyl_offset)
        if decoded is None:
            continue
        end, text = decoded
        if not (8 <= len(text) <= 80 and text.count("_") >= 2 and any(char.isdigit() for char in text)):
            continue
        raw = payload[offset:end]
        if strict.fullmatch(text):
            return text, raw
        if fallback is None and re.fullmatch(r"[A-Za-z0-9_-]+", text):
            fallback = (text, raw)
    return fallback


def _parse_memorypack_cloud_vinyls(value: Any, local_id: str) -> list[dict[str, Any]] | None:
    payload = _decode_current_memorypack(value, local_id)
    if payload is None:
        return None
    records = _memorypack_car_offsets(payload)
    if records is None:
        return None

    result: list[dict[str, Any]] = []
    for index, (start, car_id) in enumerate(records):
        end = records[index + 1][0] if index + 1 < len(records) else len(payload)

        # strict pair search (unchanged)
        match: tuple[int, int, int, int] | None = None
        for offset in range(start + 5, max(start + 5, end - 7)):
            first = _read_memorypack_vinyl_list(payload, offset, end)
            if first is None:
                continue
            second = _read_memorypack_vinyl_list(payload, first[0], end)
            if second is not None and second[0] == end:
                candidate = (first[1], second[1], offset, first[0])
                if match is None or (candidate[0] + candidate[1], candidate[2]) > (
                    match[0] + match[1], match[2]
                ):
                    match = candidate

        car: dict[str, Any] = {
            "index": index,
            "id": car_id,
            "vinyls": match[0] if match is not None else -1,
            "window": match[1] if match is not None else -1,
            "transferable": False,
            "fingerprint": hashlib.sha256(payload[start:end]).hexdigest(),
        }

        search_limit = match[2] if match is not None else end
        instance = _find_memorypack_car_instance(payload, start, search_limit)
        if instance is None:
            result.append(car)
            continue

        instance_id, instance_raw = instance
        car_id_raw = payload[start + 1:start + 5]

        if match is not None:
            style_fields = _extract_memorypack_style_fields(
                payload, start, end, match[2], instance_raw
            )
            car.update({
                "instance_id": instance_id,
                "car_id_raw": car_id_raw,
                "instance_raw": instance_raw,
                "vinyls_raw": payload[match[2]:match[3]],
                "window_raw": payload[match[3]:end],
                "style_fields": style_fields,
                "style_transferable": style_fields is not None,
                "transferable": True,
            })
        else:
            car.update({
                "instance_id": instance_id,
                "car_id_raw": car_id_raw,
                "instance_raw": instance_raw,
                "vinyls_raw": _serialize_vinyl_list([]),
                "window_raw": _serialize_vinyl_list([]),
                "style_fields": None,
                "style_transferable": False,
                "transferable": True,
            })

        result.append(car)

    return result


def _parse_cpm1_memorypack_vinyls(payload: bytes) -> list[dict[str, Any]] | None:
    records = _memorypack_car_offsets(payload)
    if records is None:
        return None
    names = _load_car_names()
    result: list[dict[str, Any]] = []
    for index, (start, car_id) in enumerate(records):
        end = records[index + 1][0] if index + 1 < len(records) else len(payload)
        match = None
        for offset in range(start + 5, end - 10):
            first = _read_memorypack_vinyl_list(payload, offset, end)
            if first is None:
                continue
            second = _read_memorypack_vinyl_list(payload, first[0], end)
            if second is not None:
                candidate = (first[1], second[1], offset, first[0], second[0])
                if match is None or (candidate[0] + candidate[1]) > (match[0] + match[1]):
                    match = candidate
        transferable = match is not None
        result.append(
            {
                "id": car_id,
                "index": index,
                "name": names.get(str(car_id), f"Car {car_id}"),
                "transferable": transferable,
                "style_transferable": transferable,
                "vinyls": match[0] if match else -1,
                "window": match[1] if match else -1,
                "vinyls_raw": payload[match[2]:match[3]] if match else None,
                "window_raw": payload[match[3]:match[4]] if match else None,
            }
        )
    return result


async def _call_cpm1_function(
    function_name: str,
    id_token: str,
    local_id: str,
    session: aiohttp.ClientSession,
) -> tuple[Any, str]:
    headers = {"Authorization": f"Bearer {id_token}", "Content-Type": "application/json"}
    encrypted_payload = _encrypt_value(json.dumps({}), local_id)
    if not encrypted_payload:
        return None, "CPM1_ENCRYPT_PAYLOAD_FAILED"
    last_error = ""
    for base in _cpm1_function_bases():
        try:
            async with session.post(
                f"{base}/{function_name}",
                json={"data": encrypted_payload},
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=20),
            ) as response:
                try:
                    body = await response.json(content_type=None)
                except Exception:
                    body = await response.text()
                if response.status != 200:
                    last_error = f"{function_name}@{base}:HTTP_{response.status}"
                    continue
                if not isinstance(body, dict) or "result" not in body:
                    last_error = f"{function_name}@{base}:BAD_BODY"
                    continue
                return _json_unwrap(body.get("result")), ""
        except Exception as exc:
            last_error = f"{function_name}@{base}:{type(exc).__name__}"
    return None, last_error or f"{function_name}_FAILED"


async def _read_cpm1_current_cloud(
    id_token: str,
    local_id: str,
    session: aiohttp.ClientSession,
) -> tuple[list[dict[str, Any]] | None, str]:
    raw_cars, error = await _call_cpm1_function(CPM1_CARS_FUNCTION, id_token, local_id, session)
    if error:
        return None, error
    if not isinstance(raw_cars, list):
        return None, "GET_ALL_CARS_INVALID_RESPONSE"
    names = _load_car_names()
    cars = [
        normalized
        for index, car in enumerate(raw_cars)
        if (normalized := _normalize_cpm1_car(car, index, names)) is not None
    ]
    if not cars:
        return None, "GET_ALL_CARS_EMPTY"
    if any(car.get("style_transferable") for car in cars):
        return cars, ""
    return None, "GET_ALL_CARS_NO_SUPPORTED_VINYLS"


async def _read_cpm1_rtdb(
    id_token: str,
    local_id: str,
    session: aiohttp.ClientSession,
) -> tuple[bytes | None, str]:
    headers = {"Authorization": f"Bearer {id_token}"}
    paths = [
        f"/users/{local_id}/OneCar.json",
        f"/OneCar/{local_id}.json",
        f"/users/{local_id}/cars.json",
        f"/users/{local_id}/garage.json",
        f"/cars/{local_id}.json",
    ]
    last_status = 0
    for path in paths:
        url = f"{CPM1_DATABASE_URL}{path}"
        try:
            async with session.get(url, headers=headers, timeout=aiohttp.ClientTimeout(total=15)) as response:
                last_status = response.status
                text = await response.text()
                if response.status == 200 and text and text.strip() != "null":
                    try:
                        value = json.loads(text)
                    except Exception:
                        value = text.strip().strip('"')
                    if isinstance(value, str) and len(value) > 10:
                        try:
                            return base64.b64decode(value), ""
                        except Exception as exc:
                            return None, f"BASE64_DECODE_ERROR:{exc}"
                    if value and value != "null":
                        return None, f"UNEXPECTED_FORMAT:{type(value).__name__}"
                elif response.status == 401:
                    return None, "AUTH_EXPIRED"
        except Exception as exc:
            logging.warning("CPM1 RTDB path %s failed: %s", path, exc)
    return None, f"CARS_NOT_FOUND_IN_RTDB:last_status={last_status}"


async def open_cpm1_cloud_session(email: str, password: str) -> dict[str, Any]:
    result: dict[str, Any] = {"cars": None, "error": "", "email": email, "password": password, "auth_ok": False}
    auth = await firebase_verify_cpm1_password(email, password)
    if "error" in auth:
        result["error"] = str(auth["error"].get("message", "AUTH_ERROR"))
        return result
    id_token = auth.get("idToken")
    local_id = auth.get("localId")
    if not id_token or not local_id:
        result["error"] = "INVALID_AUTH_PAYLOAD"
        return result
    result["auth_ok"] = True
    result["local_id"] = local_id
    result["id_token"] = id_token
    timeout = aiohttp.ClientTimeout(total=25)
    diagnostics: list[str] = []
    async with aiohttp.ClientSession(timeout=timeout) as session:
        cars, callable_error = await _read_cpm1_current_cloud(id_token, local_id, session)
        if cars is not None:
            result["cars"] = cars
            result["supported_cars"] = sum(1 for car in cars if car.get("style_transferable"))
            result["cloud_source"] = "callable"
            return result
        if callable_error:
            diagnostics.append(f"callable:{callable_error}")
        raw_bytes, rtdb_error = await _read_cpm1_rtdb(id_token, local_id, session)
        if raw_bytes is not None:
            legacy_cars = _parse_cpm1_memorypack_vinyls(raw_bytes)
            if legacy_cars is not None:
                result["cars"] = legacy_cars
                result["raw_bytes"] = raw_bytes
                result["supported_cars"] = sum(1 for car in legacy_cars if car.get("style_transferable"))
                result["cloud_source"] = "rtdb"
                return result
            diagnostics.append("rtdb:MEMORYPACK_PARSE_FAILED")
        elif rtdb_error:
            diagnostics.append(f"rtdb:{rtdb_error}")
    result["error"] = CPM1_UNSUPPORTED_CLOUD_ERROR
    result["error_details"] = "; ".join(diagnostics) or "NO_SUPPORTED_CPM1_DATA"
    return result


async def _call_function(function_name: str, id_token: str, local_id: str) -> tuple[bool, Any]:
    encrypted_payload = _encrypt_value(json.dumps({}), local_id)
    if not encrypted_payload:
        return False, None
    headers = {"Authorization": f"Bearer {id_token}", "Content-Type": "application/json"}

    async def request(session: aiohttp.ClientSession) -> tuple[bool, Any]:
        async with session.post(
            f"{CPM2_API_BASE}/{function_name}",
            json={"data": encrypted_payload},
            headers=headers,
            timeout=aiohttp.ClientTimeout(total=15),
        ) as response:
            try:
                body = await response.json(content_type=None)
            except Exception:
                return False, None
            if response.status != 200 or not isinstance(body, dict) or "result" not in body:
                return False, None
        result = body.get("result")
        return True, result

    shared_session = _balance_http_session.get()
    if shared_session is not None:
        ok, result = await request(shared_session)
    else:
        timeout = aiohttp.ClientTimeout(total=15)
        async with aiohttp.ClientSession(timeout=timeout) as own_session:
            ok, result = await request(own_session)
    if not ok:
        return False, None
    if isinstance(result, str):
        try:
            result = json.loads(result)
        except Exception:
            pass
    return True, result


async def _call_function_payload(
    function_name: str,
    id_token: str,
    payload: Any,
    session: aiohttp.ClientSession,
) -> tuple[bool, Any]:
    headers = {"Authorization": f"Bearer {id_token}", "Content-Type": "application/json"}
    try:
        async with session.post(
            f"{CPM2_API_BASE}/{function_name}",
            json={"data": payload},
            headers=headers,
            timeout=aiohttp.ClientTimeout(total=20),
        ) as response:
            try:
                body = await response.json(content_type=None)
            except Exception:
                return False, None
            if response.status != 200 or not isinstance(body, dict) or "result" not in body:
                return False, body
            result = body.get("result")
            if isinstance(result, str):
                try:
                    parsed = json.loads(result)
                except (TypeError, ValueError):
                    parsed = None
                if parsed is not None:
                    result = parsed
            if _function_result_error_code(result) is not None:
                return False, result
            return True, result
    except Exception:
        return False, None


def _function_result_error_code(result: Any) -> int | str | None:
    if isinstance(result, (int, float)) and not isinstance(result, bool):
        return None if result == 1 else int(result) if float(result).is_integer() else str(result)
    if isinstance(result, str) and result.strip().lstrip("-").isdigit():
        normalized = int(result.strip())
        return None if normalized == 1 else normalized
    if not isinstance(result, dict):
        return None
    code = result.get("code")
    if code is not None:
        try:
            normalized_code: int | str = int(code)
        except (TypeError, ValueError):
            normalized_code = str(code)
        if normalized_code != 1:
            return normalized_code
    if result.get("success") is False:
        return "success=false"
    if result.get("error"):
        return str(result["error"])
    return None


async def _read_raw_cars(id_token: str, local_id: str) -> Any:
    global _cars_function_name

    def _valid(value: Any) -> bool:
        return (
            isinstance(value, dict)
            and value.get("code") == 1
            and isinstance(value.get("data"), str)
            and bool(value.get("data"))
        )

    async def _try(name: str) -> Any:
        ok, value = await _call_function(name, id_token, local_id)
        if ok and _valid(value):
            return value
        return None

    if _cars_function_name:
        try:
            value = await _try(_cars_function_name)
        except Exception:
            value = None
        if value is not None:
            return value
        _cars_function_name = None

    async with _cars_function_lock:
        if _cars_function_name:
            try:
                value = await _try(_cars_function_name)
            except Exception:
                value = None
            if value is not None:
                return value
            _cars_function_name = None
        checks = await asyncio.gather(
            *(_call_function(name, id_token, local_id) for name in CPM2_CARS_FUNCTION_CANDIDATES),
            return_exceptions=True,
        )
        for function_name, response in zip(CPM2_CARS_FUNCTION_CANDIDATES, checks):
            if isinstance(response, Exception):
                continue
            ok, value = response
            if ok and _valid(value):
                _cars_function_name = function_name
                return value
    return None


async def _master_startup_once(
    function_name: str,
    id_token: str,
    session: aiohttp.ClientSession,
) -> tuple[bool, str]:
    """
    code=1   -> fresh startup success
    code=296 -> already initialized today - treat as success
    """
    headers = {
        "Authorization": f"Bearer {id_token}",
        "Content-Type": "application/json",
        "X-Unity-Version": "2022.3.62f2",
    }
    try:
        async with session.post(
            f"{CPM2_API_BASE}/{function_name}",
            json={"data": "1"},
            headers=headers,
            timeout=aiohttp.ClientTimeout(total=20),
        ) as response:
            if response.status != 200:
                return False, f"HTTP_{response.status}"
            try:
                body = await response.json(content_type=None)
            except Exception:
                return False, "BAD_JSON"
            if not isinstance(body, dict):
                return False, "BAD_BODY"
            result = body.get("result")
            if isinstance(result, str):
                try:
                    result = json.loads(result)
                except Exception:
                    pass
            if isinstance(result, dict):
                code = result.get("code")
                if code in (1, 296):
                    return True, ""
                data = result.get("data")
                if isinstance(data, dict) and "connectionData" in data:
                    return True, ""
                return False, f"code={code}"
            return False, f"unexpected_result={type(result).__name__}"
    except asyncio.TimeoutError:
        return False, "TIMEOUT"
    except Exception as exc:
        return False, f"{type(exc).__name__}"


async def _master_startup_cpm2(
    id_token: str,
    session: aiohttp.ClientSession,
) -> tuple[bool, str]:
    """Warm-up the account. Tries the newest MasterMainStartup first, then older ones."""
    global _master_startup_function_name
    names = ([_master_startup_function_name] if _master_startup_function_name else []) + [
        n for n in CPM2_MASTER_STARTUP_CANDIDATES if n != _master_startup_function_name
    ]
    last_error = "NO_CANDIDATES"
    for name in names:
        ok, err = await _master_startup_once(name, id_token, session)
        if ok:
            _master_startup_function_name = name
            return True, ""
        last_error = f"{name}:{err}"
    return False, last_error


async def _save_car_cpm2(
    id_token: str,
    payload: Any,
    session: aiohttp.ClientSession,
) -> tuple[bool, Any]:
    """SaveCar with automatic endpoint fallback (26_2 -> 25_1 -> 24_1 ...)."""
    global _save_car_function_name
    names = ([_save_car_function_name] if _save_car_function_name else []) + [
        n for n in CPM2_SAVE_CAR_FUNCTION_CANDIDATES if n != _save_car_function_name
    ]
    last: tuple[bool, Any] = (False, None)
    for name in names:
        ok, response = await _call_function_payload(name, id_token, payload, session)
        if ok:
            _save_car_function_name = name
            return True, response
        last = (False, response)
    return last


async def _authenticate_vinyl_account(
    email: str,
    password: str,
    session: aiohttp.ClientSession,
) -> tuple[str, str, str]:
    auth: dict[str, Any] = {}
    for attempt in range(3):
        auth = await firebase_verify_cpm2_password(email, password, session=session)
        error = auth.get("error") or {}
        error_message = str(error.get("message") or "")
        transient = bool(error.get("transient")) or any(
            marker in error_message.upper()
            for marker in ("SERVICE_UNAVAILABLE", "CONNECTION_ERROR", "TOO_MANY_ATTEMPTS", "TIMEOUT")
        )
        if not transient:
            break
        if attempt < 2:
            await asyncio.sleep(0.35 * (2 ** attempt))
    id_token = str(auth.get("idToken") or "")
    local_id = str(auth.get("localId") or "")
    error_code = str((auth.get("error") or {}).get("message") or "AUTH_FAILED")
    return id_token, local_id, "" if id_token and local_id else error_code


async def open_cloud_vinyl_session(email: str, password: str) -> dict[str, Any]:
    result: dict[str, Any] = {"cars": None, "error": "", "email": email, "password": password}
    try:
        timeout = aiohttp.ClientTimeout(total=20)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            id_token, local_id, auth_error = await _authenticate_vinyl_account(email, password, session)
            if auth_error:
                result["error"] = auth_error
                return result

            init_ok, init_err = await _master_startup_cpm2(id_token, session)
            if not init_ok:
                logging.debug("CPM2 master startup soft-fail for %s: %s", email, init_err)

            token = set_balance_http_session(session)
            try:
                value = await _read_raw_cars(id_token, local_id)
            finally:
                reset_balance_http_session(token)
        if value is None:
            result["error"] = "CARS_UNAVAILABLE"
            return result
        cars = _parse_memorypack_cloud_vinyls(value, local_id)
        if cars is None:
            result["error"] = "VINYL_SCHEMA_UNSUPPORTED"
            return result
        names = _load_car_names()
        result["cars"] = [{**car, "name": names.get(str(car["id"]), f"Car {car['id']}")} for car in cars]
    except Exception as exc:
        logging.warning("Could not inspect CPM2 cloud vinyls for %s: %s", email, exc)
        result["error"] = "CONNECTION_ERROR"
    return result


def _encode_save_car_fields(
    target: dict[str, Any],
    donor: dict[str, Any],
    local_id: str,
    *,
    mode: str = "vinyl",
) -> str:
    values: dict[int, bytes] = {
        0: bytes(target["car_id_raw"]),
        1: bytes(target["instance_raw"]),
        7: bytes(donor["vinyls_raw"]),
        8: bytes(donor["window_raw"]),
    }
    if mode == "style":
        style_fields = donor.get("style_fields")
        if not isinstance(style_fields, dict) or any(key not in style_fields for key in range(2, 7)):
            raise ValueError("STYLE_SCHEMA_UNSUPPORTED")
        values.update({key: bytes(style_fields[key]) for key in range(2, 7)})
    elif mode != "vinyl":
        raise ValueError("TRANSFER_MODE_INVALID")
    fields = tuple(sorted(values.items()))
    serialized = bytearray(struct.pack("<i", len(fields)))
    for key, field in fields:
        serialized.extend(struct.pack("<Hi", key, len(field)))
        serialized.extend(field)
    xor_key = _memorypack_xor_key(local_id)
    if brotli is None or not xor_key:
        raise ValueError("MEMORYPACK_UNAVAILABLE")
    packed = brotli.compress(bytes(serialized))
    encrypted = bytes(byte ^ xor_key[index % len(xor_key)] for index, byte in enumerate(packed))
    return base64.b64encode(encrypted).decode("ascii")


def find_matching_cpm2_targets(donor_car: dict[str, Any], cpm2_cars: list[dict[str, Any]]) -> list[int]:
    donor_id = int(donor_car.get("id", 0))
    return [
        int(car["index"])
        for car in cpm2_cars
        if int(car.get("id", 0)) == donor_id and bool(car.get("style_transferable"))
    ]


async def _execute_transfer(
    *,
    donor_car: dict[str, Any],
    targets_original: list[dict[str, Any]],
    target_email: str,
    target_password: str,
    total_targets: int,
) -> dict[str, Any]:
    result: dict[str, Any] = {"sent": 0, "verified": 0, "total": total_targets, "error": ""}

    if not donor_car:
        result["error"] = "DONOR_INVALID_OR_NOT_TRANSFERABLE"
        return result

    has_vinyls = donor_car.get("vinyls", 0) > 0
    has_window = donor_car.get("window", 0) > 0
    if not has_vinyls and not has_window:
        result["warning"] = "DONOR_HAS_NO_VINYLS"

    if not targets_original or any(not t.get("transferable") for t in targets_original):
        result["error"] = "TARGET_INVALID_OR_NOT_TRANSFERABLE"
        return result

    if any(int(t.get("id", 0)) != int(donor_car.get("id", 0)) for t in targets_original):
        result["error"] = "MODEL_MISMATCH"
        return result

    try:
        vinyls_raw = donor_car.get("vinyls_raw")
        window_raw = donor_car.get("window_raw")
        if vinyls_raw is None:
            vinyls_raw = _serialize_vinyl_list([])
        if window_raw is None:
            window_raw = _serialize_vinyl_list([])

        modified_donor = dict(donor_car)
        modified_donor["vinyls_raw"] = vinyls_raw
        modified_donor["window_raw"] = window_raw

        timeout = aiohttp.ClientTimeout(total=30)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            id_token, local_id, auth_err = await _authenticate_vinyl_account(
                target_email, target_password, session
            )
            if auth_err:
                result["error"] = f"CPM2_UPLOAD_AUTH_FAILED: {auth_err}"
                return result

            init_ok, init_result = await _master_startup_cpm2(id_token, session)
            if not init_ok:
                # warm-up is best effort; endpoint versions change often
                logging.warning("CPM2 master startup soft-fail: %s", init_result)
                result["warning"] = f"MASTER_STARTUP_SOFT_FAIL: {init_result}"

            token = set_balance_http_session(session)
            try:
                for idx, target in enumerate(targets_original):
                    fresh_raw = await _read_raw_cars(id_token, local_id)
                    fresh_cars = _parse_memorypack_cloud_vinyls(fresh_raw, local_id)
                    if fresh_cars is None:
                        result.setdefault("per_target_errors", []).append({
                            "index": int(target.get("index", -1)),
                            "error": "TARGET_REFRESH_FAILED",
                        })
                        continue

                    fresh_target = next(
                        (c for c in fresh_cars
                         if str(c.get("instance_id")) == str(target.get("instance_id"))),
                        None,
                    )
                    if fresh_target is None:
                        result.setdefault("per_target_errors", []).append({
                            "index": int(target.get("index", -1)),
                            "instance_id": str(target.get("instance_id", "")),
                            "error": "TARGET_INSTANCE_MISSING",
                        })
                        continue

                    payload = _encode_save_car_fields(fresh_target, modified_donor, local_id, mode="vinyl")
                    ok, save_response = await _save_car_cpm2(id_token, payload, session)
                    if not ok:
                        server_code = _function_result_error_code(save_response)
                        result.setdefault("per_target_errors", []).append({
                            "index": int(target.get("index", -1)),
                            "instance_id": str(target.get("instance_id", "")),
                            "server_code": server_code,
                        })
                        continue
                    result["sent"] += 1

                expected_instances = {
                    str(car["instance_id"]) for car in targets_original if car.get("instance_id")
                }
                for attempt in range(7):
                    if attempt:
                        await asyncio.sleep(float(attempt))
                    verified_value = await _read_raw_cars(id_token, local_id)
                    verified_cars = _parse_memorypack_cloud_vinyls(verified_value, local_id)
                    if verified_cars is None:
                        continue
                    verified = {
                        str(car.get("instance_id"))
                        for car in verified_cars
                        if str(car.get("instance_id")) in expected_instances
                        and car.get("vinyls_raw") == modified_donor.get("vinyls_raw")
                        and car.get("window_raw") == modified_donor.get("window_raw")
                    }
                    result["verified"] = len(verified)
                    if len(verified) == len(expected_instances):
                        break

                if result["sent"] == 0:
                    result["error"] = "ALL_TARGETS_FAILED"
                elif result["sent"] < result["total"]:
                    result["error"] = "PARTIAL_TRANSFER"
                elif result["verified"] < result["sent"]:
                    result["error"] = "SAVE_VERIFY_PENDING"

                return result
            finally:
                reset_balance_http_session(token)
    except Exception as exc:
        result["error"] = f"TRANSFER_EXCEPTION: {exc}"
        return result


async def cpm1_to_cpm2_cloud_transfer(
    cpm1_email: str,
    cpm1_password: str,
    cpm2_email: str,
    cpm2_password: str,
    cpm1_car_index: int,
    cpm2_car_indices: list[int],
) -> dict[str, Any]:
    """CPM1 donor → CPM2 target."""
    if not cpm2_car_indices:
        return {"sent": 0, "verified": 0, "total": 0, "error": "NO_TARGETS_SELECTED"}

    donor_snap = await open_cpm1_cloud_session(cpm1_email, cpm1_password)
    if donor_snap.get("error"):
        return {"sent": 0, "verified": 0, "total": len(cpm2_car_indices),
                "error": f"CPM1_ERROR: {donor_snap['error']}"}

    target_snap = await open_cloud_vinyl_session(cpm2_email, cpm2_password)
    if target_snap.get("error"):
        return {"sent": 0, "verified": 0, "total": len(cpm2_car_indices),
                "error": f"CPM2_ERROR: {target_snap['error']}"}

    donor_cars = {int(c["index"]): c for c in (donor_snap.get("cars") or [])}
    target_cars = {int(c["index"]): c for c in (target_snap.get("cars") or [])}

    donor_car = donor_cars.get(cpm1_car_index)
    targets_original = [target_cars.get(idx) for idx in cpm2_car_indices if target_cars.get(idx)]

    return await _execute_transfer(
        donor_car=donor_car,
        targets_original=targets_original,
        target_email=cpm2_email,
        target_password=cpm2_password,
        total_targets=len(cpm2_car_indices),
    )


async def cpm2_to_cpm2_cloud_transfer(
    source_email: str,
    source_password: str,
    target_email: str,
    target_password: str,
    source_car_index: int,
    target_car_indices: list[int],
) -> dict[str, Any]:
    """
    CPM2 source → CPM2 target.
    Both accounts via open_cloud_vinyl_session, no CPM1 API involved.
    """
    if not target_car_indices:
        return {"sent": 0, "verified": 0, "total": 0, "error": "NO_TARGETS_SELECTED"}

    source_snap = await open_cloud_vinyl_session(source_email, source_password)
    if source_snap.get("error"):
        return {"sent": 0, "verified": 0, "total": len(target_car_indices),
                "error": f"SOURCE_ERROR: {source_snap['error']}"}

    target_snap = await open_cloud_vinyl_session(target_email, target_password)
    if target_snap.get("error"):
        return {"sent": 0, "verified": 0, "total": len(target_car_indices),
                "error": f"TARGET_ERROR: {target_snap['error']}"}

    source_cars = {int(c["index"]): c for c in (source_snap.get("cars") or [])}
    target_cars = {int(c["index"]): c for c in (target_snap.get("cars") or [])}

    donor_car = source_cars.get(source_car_index)
    targets_original = [target_cars.get(idx) for idx in target_car_indices if target_cars.get(idx)]

    return await _execute_transfer(
        donor_car=donor_car,
        targets_original=targets_original,
        target_email=target_email,
        target_password=target_password,
        total_targets=len(target_car_indices),
    )


def _serialize_car_for_output(car: dict[str, Any]) -> dict[str, Any]:
    return {
        "index": int(car.get("index", -1)),
        "id": int(car.get("id", 0)),
        "name": str(car.get("name") or f"Car {int(car.get('id', 0))}"),
        "instance_id": str(car.get("instance_id") or ""),
        "vinyls": int(car.get("vinyls", -1)),
        "window": int(car.get("window", -1)),
        "transferable": bool(car.get("transferable")),
        "style_transferable": bool(car.get("style_transferable")),
    }


def _parse_target_indices(raw: str) -> list[int]:
    values: list[int] = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        values.append(int(part))
    return values


async def _cmd_list_cpm1(args: argparse.Namespace) -> int:
    snapshot = await open_cpm1_cloud_session(args.email, args.password)
    print(json.dumps(snapshot if snapshot.get("error") else {
        "error": "",
        "cloud_source": snapshot.get("cloud_source"),
        "supported_cars": snapshot.get("supported_cars"),
        "cars": [_serialize_car_for_output(car) for car in (snapshot.get("cars") or [])],
    }, ensure_ascii=False, indent=2))
    return 0 if not snapshot.get("error") else 1


async def _cmd_list_cpm2(args: argparse.Namespace) -> int:
    snapshot = await open_cloud_vinyl_session(args.email, args.password)
    print(json.dumps(snapshot if snapshot.get("error") else {
        "error": "",
        "cars": [_serialize_car_for_output(car) for car in (snapshot.get("cars") or [])],
    }, ensure_ascii=False, indent=2))
    return 0 if not snapshot.get("error") else 1


async def _cmd_transfer(args: argparse.Namespace) -> int:
    target_indices = _parse_target_indices(args.target_indices)
    result = await cpm1_to_cpm2_cloud_transfer(
        cpm1_email=args.cpm1_email,
        cpm1_password=args.cpm1_password,
        cpm2_email=args.cpm2_email,
        cpm2_password=args.cpm2_password,
        cpm1_car_index=args.cpm1_car_index,
        cpm2_car_indices=target_indices,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if not result.get("error") else 1


async def _cmd_transfer_all_matching(args: argparse.Namespace) -> int:
    donor_snap = await open_cpm1_cloud_session(args.cpm1_email, args.cpm1_password)
    if donor_snap.get("error"):
        print(json.dumps(donor_snap, ensure_ascii=False, indent=2))
        return 1
    target_snap = await open_cloud_vinyl_session(args.cpm2_email, args.cpm2_password)
    if target_snap.get("error"):
        print(json.dumps(target_snap, ensure_ascii=False, indent=2))
        return 1
    donor_car = next(
        (car for car in (donor_snap.get("cars") or []) if int(car.get("index", -1)) == int(args.cpm1_car_index)),
        None,
    )
    if donor_car is None:
        print(json.dumps({"error": "DONOR_INDEX_NOT_FOUND"}, ensure_ascii=False, indent=2))
        return 1
    target_indices = find_matching_cpm2_targets(donor_car, target_snap.get("cars") or [])
    result = await cpm1_to_cpm2_cloud_transfer(
        cpm1_email=args.cpm1_email,
        cpm1_password=args.cpm1_password,
        cpm2_email=args.cpm2_email,
        cpm2_password=args.cpm2_password,
        cpm1_car_index=args.cpm1_car_index,
        cpm2_car_indices=target_indices,
    )
    result["target_indices"] = target_indices
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if not result.get("error") else 1


async def _cmd_transfer_c2c(args: argparse.Namespace) -> int:
    target_indices = _parse_target_indices(args.target_indices)
    result = await cpm2_to_cpm2_cloud_transfer(
        source_email=args.source_email,
        source_password=args.source_password,
        target_email=args.target_email,
        target_password=args.target_password,
        source_car_index=args.source_car_index,
        target_car_indices=target_indices,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if not result.get("error") else 1


async def _cmd_transfer_c2c_all(args: argparse.Namespace) -> int:
    source_snap = await open_cloud_vinyl_session(args.source_email, args.source_password)
    if source_snap.get("error"):
        print(json.dumps(source_snap, ensure_ascii=False, indent=2))
        return 1
    target_snap = await open_cloud_vinyl_session(args.target_email, args.target_password)
    if target_snap.get("error"):
        print(json.dumps(target_snap, ensure_ascii=False, indent=2))
        return 1
    source_car = next(
        (car for car in (source_snap.get("cars") or [])
         if int(car.get("index", -1)) == int(args.source_car_index)),
        None,
    )
    if source_car is None:
        print(json.dumps({"error": "SOURCE_INDEX_NOT_FOUND"}, ensure_ascii=False, indent=2))
        return 1
    target_indices = find_matching_cpm2_targets(source_car, target_snap.get("cars") or [])
    result = await cpm2_to_cpm2_cloud_transfer(
        source_email=args.source_email,
        source_password=args.source_password,
        target_email=args.target_email,
        target_password=args.target_password,
        source_car_index=args.source_car_index,
        target_car_indices=target_indices,
    )
    result["target_indices"] = target_indices
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if not result.get("error") else 1


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Standalone CPM1/CPM2 -> CPM2 auto-transfer")
    sub = parser.add_subparsers(dest="command", required=True)

    list_cpm1 = sub.add_parser("list-cpm1", help="Inspect CPM1 donor account")
    list_cpm1.add_argument("--email", required=True)
    list_cpm1.add_argument("--password", required=True)

    list_cpm2 = sub.add_parser("list-cpm2", help="Inspect CPM2 account")
    list_cpm2.add_argument("--email", required=True)
    list_cpm2.add_argument("--password", required=True)

    transfer = sub.add_parser("transfer", help="CPM1 → CPM2 transfer to explicit targets")
    transfer.add_argument("--cpm1-email", required=True)
    transfer.add_argument("--cpm1-password", required=True)
    transfer.add_argument("--cpm2-email", required=True)
    transfer.add_argument("--cpm2-password", required=True)
    transfer.add_argument("--cpm1-car-index", required=True, type=int)
    transfer.add_argument("--target-indices", required=True, help="Comma-separated CPM2 indices")

    transfer_all = sub.add_parser("transfer-all-matching", help="CPM1 → CPM2, all matching targets")
    transfer_all.add_argument("--cpm1-email", required=True)
    transfer_all.add_argument("--cpm1-password", required=True)
    transfer_all.add_argument("--cpm2-email", required=True)
    transfer_all.add_argument("--cpm2-password", required=True)
    transfer_all.add_argument("--cpm1-car-index", required=True, type=int)

    transfer_c2c = sub.add_parser("transfer-c2c", help="CPM2 → CPM2 transfer to explicit targets")
    transfer_c2c.add_argument("--source-email", required=True)
    transfer_c2c.add_argument("--source-password", required=True)
    transfer_c2c.add_argument("--target-email", required=True)
    transfer_c2c.add_argument("--target-password", required=True)
    transfer_c2c.add_argument("--source-car-index", required=True, type=int)
    transfer_c2c.add_argument("--target-indices", required=True, help="Comma-separated target indices")

    transfer_c2c_all = sub.add_parser("transfer-c2c-all-matching", help="CPM2 → CPM2, all matching targets")
    transfer_c2c_all.add_argument("--source-email", required=True)
    transfer_c2c_all.add_argument("--source-password", required=True)
    transfer_c2c_all.add_argument("--target-email", required=True)
    transfer_c2c_all.add_argument("--target-password", required=True)
    transfer_c2c_all.add_argument("--source-car-index", required=True, type=int)

    return parser


async def _main() -> int:
    parser = _build_parser()
    args = parser.parse_args()
    if args.command == "list-cpm1":
        return await _cmd_list_cpm1(args)
    if args.command == "list-cpm2":
        return await _cmd_list_cpm2(args)
    if args.command == "transfer":
        return await _cmd_transfer(args)
    if args.command == "transfer-all-matching":
        return await _cmd_transfer_all_matching(args)
    if args.command == "transfer-c2c":
        return await _cmd_transfer_c2c(args)
    if args.command == "transfer-c2c-all-matching":
        return await _cmd_transfer_c2c_all(args)
    parser.error("Unknown command")
    return 2


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_main()))