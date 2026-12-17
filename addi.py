#!/usr/bin/env python3
"""
AADI Branding - All in One CPM2 API
Features: Inject, Create, Precheck, Car Transfer (CPM1->CPM2 & CPM2->CPM2)
"""

import os
import json
import asyncio
import logging
import base64
import random
import time
import struct
import string
import warnings
import math
import hashlib
import re
from pathlib import Path
from functools import lru_cache
from contextvars import ContextVar, Token
from typing import Dict, Optional, List, Any

from fastapi import FastAPI, HTTPException, Depends
from fastapi.security import APIKeyHeader
from pydantic import BaseModel
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad
import aiohttp
import requests
import urllib3
import uvicorn
import brotli

# ── Rally module (new) ──
from cpm2_rally import farm_rally_coins as _farm_rally_coins_api

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
warnings.filterwarnings("ignore")

# ====================================
# CONFIG & BRANDING
# ====================================
API_KEYS = {
    os.getenv("API_CLIENT", "client1"): os.getenv("API_KEY", "your_secret_api_key_here")
}

API_KEY     = "AIzaSyCQDz9rgjgmvmFkvVfmvr2-7fT4tfrzRRQ"
LOGIN_URL   = f"https://www.googleapis.com/identitytoolkit/v3/relyingparty/verifyPassword?key={API_KEY}"
REFRESH_URL = f"https://securetoken.googleapis.com/v1/token?key={API_KEY}"

VERSION     = "1.3.3.6"
UNITY_VER   = "2022.3.62f2"
USER_AGENT  = "UnityPlayer/2022.3.62f2 (UnityWebRequest/1.0, libcurl/8.10.1-DEV)"
CLIENT_HASH = "F05A72840B40DC4FAADF539C5E38062527AE6422"

CF_BASE = "https://europe-west1-cpm-2-7cea1.cloudfunctions.net"
OG_BASE = "https://cpm-2.ogames.kz/api"

CONFIG_URL         = "https://olzhas1.b-cdn.net/configs/cpm2/prod/android/1_3_2_2.json"
SESSION_START_URL  = f"{OG_BASE}/check-service/v1/session/start"
SESSION_EXTEND_URL = f"{OG_BASE}/check-service/v1/session/extend"
RATING_UPDATE_URL  = f"{OG_BASE}/progress-service/v1/rating/update"

MASTER_STARTUP_URL = f"{CF_BASE}/MasterMainStartup26_2"
GET_COINS_URL      = f"{CF_BASE}/GetCoins26_1"
GET_REWARDS_URL    = f"{CF_BASE}/GetRewards26_1"
GET_OFFERS_URL     = f"{CF_BASE}/GetOffersForPlayer26_1"
GET_EVENTS_URL     = f"{CF_BASE}/GetAllCurrentEvents26_1"

DRAG_URL           = f"{CF_BASE}/SetDragRacing23_1"

DRAG_WAIT_SEC   = 120
DRAG_COUNT      = 36
BULK_MAX        = 50
BULK_CONCURRENT = 10

# Transfer Configs
CPM1_API_KEY = os.getenv("CPM1_API_KEY", "AIzaSyBW1ZbMiUeDZHYUO2bY8Bfnf5rRgrQGPTM").strip()
CPM2_API_KEY = os.getenv("CPM2_API_KEY", API_KEY).strip()
CPM1_DATABASE_URL = os.getenv("CPM1_DATABASE_URL", "https://carparkingmultiplayer-dc1d2.firebaseio.com").rstrip("/")
CPM1_API_BASE = os.getenv("CPM1_API_BASE", "https://us-central1-carparkingmultiplayer-dc1d2.cloudfunctions.net").rstrip("/")
CPM2_API_BASE = os.getenv("CPM2_API_BASE", CF_BASE).rstrip("/")
CPM1_CARS_FUNCTION = "GetAllCars2"
CPM1_FALLBACK_BASES = ("https://europe-west1-cp-multiplayer.cloudfunctions.net", "https://us-central1-cp-multiplayer.cloudfunctions.net")
CPM2_CARS_FUNCTION_CANDIDATES = ("GetAllCars26_2", "GetAllCars26_1", "GetAllCars25_1", "GetAllCars24_1", "GetAllCars23_1", "GetAllCars22_1", "GetAllCars21_1", "GetAllCars20_2")
CPM2_SAVE_CAR_FUNCTION = "SaveCar26_1"
CPM2_MASTER_STARTUP_FUNCTION = "MasterMainStartup26_2"

# ====================================
# PROXY CONFIG (Proxiware)
# ====================================
PROXY_USER     = os.getenv("PROXY_USER", "")
PROXY_PASS     = os.getenv("PROXY_PASS", "")
PROXY_HOST     = os.getenv("PROXY_HOST", "proxy.proxiware.com:1337")

def get_new_proxy_session():
    proxy_url = f"http://{PROXY_USER}:{PROXY_PASS}@{PROXY_HOST}"
    local_session = requests.Session()
    local_session.proxies = {"http": proxy_url, "https": proxy_url}
    local_session.headers.update({"Connection": "close"})
    return local_session, proxy_url

async def get_async_proxy():
    return f"http://{PROXY_USER}:{PROXY_PASS}@{PROXY_HOST}"

def _game_session(proxy_url=None):
    return aiohttp.ClientSession(
        connector=aiohttp.TCPConnector(ssl=False, force_close=True, limit=0),
        proxy=proxy_url,
        timeout=aiohttp.ClientTimeout(total=90, connect=20, sock_read=60)
    )

# ====================================
# ACCOUNT CREATOR CONFIG
# ====================================
C2_API_KEY     = API_KEY
C2_FB_SIGNUP   = f'https://identitytoolkit.googleapis.com/v1/accounts:signUp?key={C2_API_KEY}'
C2_CF_BASE     = CF_BASE
C2_VERSION     = '1.3.2.3'
C2_CLIENT_HASH = CLIENT_HASH
C2_OG_BASE     = OG_BASE
C2_OG_KEY      = '320b93f3e7f4410aa52ce24da363ad04'
C2_BUNDLE      = 'com.olzhas.carparking.multyplayer2'
C2_UA          = USER_AGENT

logging.basicConfig(level=logging.INFO, format='%(asctime)s | %(levelname)s | %(message)s')
logger = logging.getLogger("aadi_api")

app = FastAPI(title="AADI Branding API", description="All-in-One CPM2 API")

# ====================================
# CRYPTO & HELPERS
# ====================================
def _ki(uid):
    first8 = uid[:8] if len(uid) >= 8 else uid.ljust(8, '0')
    return (first8 + "12345678").encode()[:16], (first8 + "01234567").encode()[:16]

def encrypt_data(data, user_id):
    key, iv = _ki(user_id)
    if isinstance(data, (dict, list)):
        s = json.dumps(data, separators=(',', ':'))
    else:
        s = str(data)
    return base64.b64encode(AES.new(key, AES.MODE_CBC, iv).encrypt(pad(s.encode(), 16))).decode()

def decrypt_data(b64, user_id):
    try:
        key, iv = _ki(user_id)
        raw = AES.new(key, AES.MODE_CBC, iv).decrypt(base64.b64decode(b64))
        try:
            return unpad(raw, 16).decode()
        except Exception:
            p = raw[-1]
            return raw[:-p].decode() if p < 16 else raw.decode()
    except Exception:
        return ""

def encode_drag(uid, class_num, cup_order, mode_int):
    key, iv = _ki(uid)
    plain = f"{class_num},{cup_order},{mode_int}".encode()
    enc = AES.new(key, AES.MODE_CBC, iv).encrypt(pad(plain, 16))
    return base64.b64encode(enc).decode()

def gen_device_id():
    return ''.join(random.choices('0123456789abcdef', k=32))

# ====================================
# CPM2 CREATOR LOGIC (50M + King Rank)
# ====================================
def mp_i32(v): return struct.pack('<i', v)
def mp_u16(v): return struct.pack('<H', v)
def mp_i64(v): return struct.pack('<q', v)
def mp_str(s):
    if s is None: return b'\xff\xff\xff\xff'
    if s == "": return mp_i32(0)
    u = s.encode('utf-8')
    return mp_i32(~len(u)) + mp_i32(len(s)) + u
def mp_int_array(a):
    b = mp_i32(len(a))
    for v in a: b += mp_i32(v)
    return b
def mp_i64_array(a):
    b = mp_i32(len(a))
    for v in a: b += mp_i64(v)
    return b
def mp_dict_ii(d):
    b = mp_i32(len(d))
    for k in sorted(d.keys()): b += mp_i32(k) + mp_i32(d[k])
    return b
def mp_dict_is(d):
    b = mp_i32(len(d))
    for k in sorted(d.keys()): b += mp_i32(k) + mp_str(d[k])
    return b
def _xor_key(uid: str) -> bytes:
    c = list(uid)
    if len(c) >= 7: c[4], c[6] = c[6], c[4]
    if len(c) >= 9: del c[8]
    if len(c) >= 1: c.append(c[0])
    return ''.join(c).encode()

def mp_encode(data: bytes, uid: str) -> str:
    k = _xor_key(uid)
    return base64.b64encode(bytes(b ^ k[i % len(k)] for i, b in enumerate(brotli.compress(data, quality=5)))).decode()

KING_RATING = {
    "cars": 100000, "car_fix": 100000, "car_collided": 100000, "car_exchange": 100000,
    "car_trade": 100000, "car_wash": 100000, "slicer_cut": 100000, "drift_max": 100000,
    "drift": 100000, "cargo": 100000, "delivery": 100000, "taxi": 100000, "levels": 100000,
    "gifts": 100000, "fuel": 100000, "offroad": 100000, "speed_banner": 100000,
    "reactions": 100000, "police": 100000, "run": 100000, "real_estate": 100000,
    "t_distance": 100000, "treasure": 100000, "block_post": 100000, "push_ups": 100000,
    "burnt_tire": 100000, "passanger_distance": 100000, "time": 9999999999, "race_win": 5000
}

def c2_worker_sync(email, password):
    for attempt in range(3):
        session, _ = get_new_proxy_session()
        device_id = gen_device_id()
        try:
            r = session.post(C2_FB_SIGNUP, json={"email": email, "password": password, "returnSecureToken": True}, timeout=20, verify=False)
            if "idToken" not in r.text:
                session.close()
                time.sleep(1.5)
                continue
            data  = r.json()
            token = data["idToken"]
            uid   = data["localId"]

            def cf(fn, payload, timeout=25):
                body = json.dumps({"data": payload})
                headers = {
                    "User-Agent": C2_UA, "Content-Type": "application/json; charset=utf-8",
                    "X-Unity-Version": "2022.3.62f2", "Authorization": f"Bearer {token}",
                    "X-Client-Hash": C2_CLIENT_HASH, "X-Client-Platform": "ANDROID",
                    "X-Client-Version": C2_VERSION, "X-Client-DeviceId": device_id,
                    "X-Api-Key": C2_OG_KEY, "X-Client-Env": "prod", "X-Bundle-Id": C2_BUNDLE,
                }
                for _ in range(2):
                    try:
                        rq = session.post(f"{C2_CF_BASE}/{fn}", headers=headers, data=body, timeout=timeout, verify=False)
                        return rq.json().get("result")
                    except Exception: time.sleep(1)
                return None

            oh = {
                "X-Firebase-Token": token, "X-Client-Platform": "ANDROID",
                "X-Client-Version": C2_VERSION, "X-Client-DeviceId": device_id,
                "X-Api-Key": C2_OG_KEY, "X-Client-Env": "prod", "X-Bundle-Id": C2_BUNDLE,
                "Content-Type": "application/json", "User-Agent": C2_UA,
                "X-Client-Hash": C2_CLIENT_HASH,
            }
            try: session.get(f"{C2_OG_BASE}/check-service/v1/hash/check", headers=oh, timeout=10, verify=False)
            except Exception: pass
            try: session.post(f"{C2_OG_BASE}/check-service/v1/session/start", headers=oh, json={}, timeout=10, verify=False)
            except Exception: pass
            time.sleep(0.3)
            cf("MasterMainStartup23_1", "0")

            cf("SaveAppVersionOnAccountCreated22_1", encrypt_data(json.dumps({"version": C2_VERSION}), uid))
            time.sleep(0.3)
            cf("GetRewards22_1", encrypt_data("", uid))
            time.sleep(0.3)
            cf("SavePlayerRecords22_1", encrypt_data("{}", uid))
            time.sleep(0.3)

            wallet = mp_encode(mp_i32(1) + mp_u16(0) + mp_i32(8) + mp_i64(50_000_000), uid)
            money_success = False
            for ep in ("SaveWalletData23_1", "SaveWalletData24_1"):
                res = cf(ep, wallet)
                if isinstance(res, dict) and res.get("code") == 1:
                    money_success = True
                    break
                time.sleep(0.3)
            if not money_success: 
                session.close()
                continue

            entries = {
                0:  mp_str(""), 1:  mp_str("PREMIUM"), 2:  mp_int_array(list(range(225))),
                3:  mp_i32(255), 4:  mp_i64(127), 5:  mp_i64(127), 6:  mp_i32(0),
            }
            for k in range(19, 30): entries[k] = mp_int_array(list(range(15)))
            entries[30] = mp_int_array(list(range(50)))
            for k in range(31, 42): entries[k] = mp_int_array(list(range(15)))
            entries[42] = mp_int_array(list(range(50)))
            entries[43] = mp_dict_ii({i: 1 for i in range(78)})
            entries[44] = mp_i64((1 << 50) - 1)
            entries[45] = mp_int_array([1, 2, 3, 4, 5, 6, 7, 8])
            entries[46] = mp_i64_array([-1, 16777215])
            entries[47] = mp_int_array([1] * 110)
            entries[48] = mp_i64(15)
            entries[49] = mp_int_array([6, -1, 0, 0, 0, 999999999, 0, 1, 0, 0, 0])
            entries[50] = mp_int_array([1] * 13)
            entries[51] = mp_int_array([0, 0, 0, 0, 0])
            entries[52] = mp_dict_is({i: "0#1#2#3#4#5#6" for i in range(5)})
            entries[53] = mp_int_array(list(range(10)))

            full = mp_i32(len(entries))
            for k in sorted(entries.keys()):
                v = entries[k]
                full += mp_u16(k) + mp_i32(len(v)) + v

            for ep in ("SavePlayerRecords23_1", "SavePlayerRecords24_1"):
                res = cf(ep, mp_encode(full, uid))
                if isinstance(res, dict) and res.get("code") == 1: break
                time.sleep(0.3)

            all_data = {
                "general":      KING_RATING, "achievements": {k: 5 for k in KING_RATING},
                "race_win":     5000, "level":        120, "score":        999.0,
                "batches":      [5, 15, 25, 45, 60, 120],
            }
            cf("SetUserRating22_1", encrypt_data(json.dumps(all_data), uid))

            try:
                rh = {
                    "Content-Type": "application/json", "X-Api-Key": C2_OG_KEY,
                    "X-Client-Version": C2_VERSION, "X-Client-Platform": "Android",
                    "X-Firebase-Token": token, "X-Client-DeviceId": device_id,
                    "X-Client-Env": "prod", "X-Bundle-Id": C2_BUNDLE,
                    "X-Client-Hash": C2_CLIENT_HASH, "User-Agent": C2_UA,
                }
                session.post(f"{C2_OG_BASE}/progress-service/v1/rating/update", headers=rh, data=json.dumps({"data": encrypt_data(json.dumps(KING_RATING), uid)}), timeout=15, verify=False)
            except Exception: pass

            return {"ok": True, "email": email, "pw": password}
        except Exception as e:
            time.sleep(1)
        finally:
            try: session.close()
            except: pass
    return {"ok": False, "error": "Signup Failed"}

def _rand_gmail():
    n = random.randint(8, 12)
    name = "".join(random.choice(string.ascii_letters) for _ in range(n))
    name = "".join(c.upper() if random.random() < 0.35 else c.lower() for c in name)
    return name + str(random.randint(10, 9999)) + "@gmail.com"

def _rand_password():
    return "".join(random.choice(string.ascii_letters + string.digits) for _ in range(random.randint(10, 14)))

# ====================================
# CAR TRANSFER LOGIC (CPM1 -> CPM2)
# ====================================
CPM1_UNSUPPORTED_CLOUD_ERROR = "CPM1_CLOUD_UNSUPPORTED_OR_NEW_FORMAT"
_cars_function_name: str | None = None
_cars_function_lock = asyncio.Lock()
_balance_http_session: ContextVar[aiohttp.ClientSession | None] = ContextVar("balance_http_session", default=None)

def set_balance_http_session(session: aiohttp.ClientSession) -> Token:
    return _balance_http_session.set(session)

def reset_balance_http_session(token: Token) -> None:
    _balance_http_session.reset(token)

@lru_cache(maxsize=1)
def _load_car_names() -> dict[str, str]:
    return {}

async def firebase_verify_password(email: str, password: str, *, api_key: str, session: aiohttp.ClientSession | None = None) -> dict[str, Any]:
    if not api_key: return {"error": {"message": "FIREBASE_API_KEY_NOT_CONFIGURED"}}
    url = f"https://www.googleapis.com/identitytoolkit/v3/relyingparty/verifyPassword?key={api_key}"
    async def request(http_session: aiohttp.ClientSession) -> dict[str, Any]:
        try:
            async with http_session.post(url, json={"email": email, "password": password, "returnSecureToken": True}, timeout=aiohttp.ClientTimeout(total=10)) as response:
                try: data = await response.json(content_type=None)
                except Exception: return {"error": {"message": "SERVICE_UNAVAILABLE", "transient": True}}
                if response.status == 429 or response.status >= 500: return {"error": {"message": "SERVICE_UNAVAILABLE", "transient": True}}
                return data
        except Exception: return {"error": {"message": "CONNECTION_ERROR", "transient": True}}

    if session is not None: return await request(session)
    proxy = await get_async_proxy()
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10), proxy=proxy, connector=aiohttp.TCPConnector(ssl=False)) as own_session:
        return await request(own_session)

async def firebase_verify_cpm1_password(email: str, password: str) -> dict[str, Any]:
    return await firebase_verify_password(email, password, api_key=CPM1_API_KEY)

async def firebase_verify_cpm2_password(email: str, password: str, session: aiohttp.ClientSession | None = None) -> dict[str, Any]:
    return await firebase_verify_password(email, password, api_key=CPM2_API_KEY, session=session)

def _cpm1_function_bases() -> tuple[str, ...]:
    seen, result = set(), []
    for raw_base in (CPM1_API_BASE, *CPM1_FALLBACK_BASES):
        base = str(raw_base or "").strip().rstrip("/")
        if base and base not in seen:
            seen.add(base); result.append(base)
    return tuple(result)

def _derive_key_iv(local_id: str) -> tuple[bytes | None, bytes | None]:
    if not local_id: return None, None
    raw = (local_id[:8] + "12345678").encode("utf-8")[:16]
    return raw, raw

def _encrypt_value(value: str, local_id: str) -> str | None:
    key, iv = _derive_key_iv(local_id)
    if not key or not iv: return None
    raw = value.encode("utf-8")
    padding = 16 - len(raw) % 16
    raw += bytes([padding]) * padding
    return base64.b64encode(AES.new(key, AES.MODE_CBC, iv).encrypt(raw)).decode("utf-8")

def _json_unwrap(value: Any) -> Any:
    current = value
    for _ in range(4):
        if not isinstance(current, str): break
        try: current = json.loads(current)
        except: break
    return current

def _int_value(value: Any, default: int = 0) -> int:
    try: return int(value)
    except: return default

def _float_value(value: Any) -> float:
    try:
        n = float(value)
        return n if math.isfinite(n) else 0.0
    except: return 0.0

def _uint32_value(value: Any) -> int: return _int_value(value) & 0xFFFFFFFF
def _int64_value(value: Any) -> int:
    n = _int_value(value)
    if n > 0x7FFFFFFFFFFFFFFF: n -= 0x10000000000000000
    if n < -0x8000000000000000: n = -0x8000000000000000
    return n

def _memorypack_string(value: str) -> bytes:
    encoded = value.encode("utf-8")
    if not encoded: return struct.pack("<i", 0)
    return struct.pack("<ii", ~len(encoded), len(value)) + encoded

def _vector3(value: Any) -> tuple[float, float, float]:
    if not isinstance(value, dict): return 0.0, 0.0, 0.0
    return (_float_value(value.get("x", value.get("X"))), _float_value(value.get("y", value.get("Y"))), _float_value(value.get("z", value.get("Z"))))

def _serialize_vinyl_item(item: dict[str, Any]) -> bytes:
    pos = _vector3(item.get("position"))
    scale = _vector3(item.get("scaleRotation", item.get("scale_rotation")))
    icon = _vector3(item.get("iconPosition", item.get("icon_position")))
    return (b"\x06" + struct.pack("<9f", *pos, *scale, *icon) + _memorypack_string(str(item.get("text") or "")) + struct.pack("<Iq", _uint32_value(item.get("color")), _int64_value(item.get("packedData"))))

def _serialize_vinyl_list(items: list[dict[str, Any]]) -> bytes: return struct.pack("<i", len(items)) + b"".join(_serialize_vinyl_item(i) for i in items)

def _extract_vinyl_items(value: Any) -> list[dict[str, Any]] | None:
    if isinstance(value, list): return [i for i in value if isinstance(i, dict)]
    if not isinstance(value, dict): return None
    if isinstance(value.get("allVynils"), list): return [i for i in value["allVynils"] if isinstance(i, dict)]
    if isinstance(value.get("oneVynil"), list): return [i for i in value["oneVynil"] if isinstance(i, dict)]
    if {"position", "scaleRotation", "iconPosition"} & set(value): return [value]
    return None

def _brotli_decompress(payload: bytes) -> bytes | None:
    if brotli is None: return None
    try: return brotli.decompress(payload)
    except: return None

def _extract_vinyl_raw_candidate(payload: bytes) -> tuple[bytes, int] | None:
    direct = _read_memorypack_vinyl_list(payload, 0, len(payload))
    if direct is not None and direct[0] == len(payload): return payload, direct[1]
    if not payload: return None
    wrapped = _read_memorypack_vinyl_list(payload, 1, len(payload))
    if wrapped is None: return None
    remainder = len(payload) - wrapped[0]
    if remainder in (0, 4): return payload[1:wrapped[0]], wrapped[1]
    return None

def _normalize_cpm1_vinyl_field(value: Any) -> tuple[bytes, int] | None:
    items = _extract_vinyl_items(value)
    if items is not None: return _serialize_vinyl_list(items), len(items)
    if value in (None, "", []): return _serialize_vinyl_list([]), 0
    if not isinstance(value, str): return None
    try: decoded = base64.b64decode(value, validate=True)
    except: return None
    for candidate in (decoded, _brotli_decompress(decoded)):
        if not isinstance(candidate, (bytes, bytearray)): continue
        parsed = _extract_vinyl_raw_candidate(bytes(candidate))
        if parsed is not None: return parsed
    return None

def _instance_id_from_car(car: dict[str, Any]) -> str:
    texts = car.get("texts")
    if isinstance(texts, list):
        for index in (2, 1, 0):
            if index < len(texts):
                val = str(texts[index] or "").strip()
                if val: return val
    return ""

def _normalize_cpm1_car(raw_car: Any, index: int, names: dict[str, str]) -> dict[str, Any] | None:
    if not isinstance(raw_car, dict): return None
    car_id = _int_value(raw_car.get("CarID"))
    if car_id <= 0: return None
    vinyls = _normalize_cpm1_vinyl_field(raw_car.get("Vynils")) or (_serialize_vinyl_list([]), 0)
    window = _normalize_cpm1_vinyl_field(raw_car.get("WindowVinyls")) or (_serialize_vinyl_list([]), 0)
    supported = vinyls[1] > 0 or window[1] > 0 or True
    return {
        "id": car_id, "index": index, "name": names.get(str(car_id), f"Car {car_id}"),
        "instance_id": _instance_id_from_car(raw_car), "transferable": supported, "style_transferable": supported,
        "vinyls": vinyls[1], "window": window[1], "vinyls_raw": vinyls[0], "window_raw": window[0]
    }

def _memorypack_xor_key(local_id: str) -> bytes:
    chars = list(local_id or "")
    if len(chars) >= 7: chars[6], chars[4] = chars[4], chars[6]
    if len(chars) >= 9: chars.pop(8)
    if chars: chars.append(chars[0])
    return "".join(chars).encode("utf-8")

def _decode_current_memorypack(value: Any, local_id: str) -> bytes | None:
    if not isinstance(value, dict) or value.get("code") != 1 or not isinstance(value.get("data"), str): return None
    if brotli is None: return None
    try:
        encrypted = base64.b64decode(value["data"], validate=True)
        xor_key = _memorypack_xor_key(local_id)
        if not xor_key: return None
        packed = bytes(byte ^ xor_key[i % len(xor_key)] for i, byte in enumerate(encrypted))
        return brotli.decompress(packed)
    except: return None

def _memorypack_car_offsets(payload: bytes) -> list[tuple[int, int]] | None:
    if len(payload) < 4: return None
    expected_count = struct.unpack_from("<i", payload, 0)[0]
    if expected_count == 0: return []
    if expected_count < 0 or expected_count > 5000: return None
    known_ids = {int(car_id) for car_id in _load_car_names() if str(car_id).isdigit()}
    known, broad = [], []
    for offset in range(4, len(payload) - 5):
        if payload[offset] != 9: continue
        if payload[offset + 5] not in (10, 255): continue
        car_id = struct.unpack_from("<i", payload, offset + 1)[0]
        if 0 < car_id <= 5000:
            broad.append((offset, car_id))
            if car_id in known_ids: known.append((offset, car_id))
    if not broad: return None
    if len(known) == expected_count: return known
    if len(broad) == expected_count: return broad
    confirmed = []
    for offset, car_id in broad:
        installed_end = _read_memorypack_installed_body_kits(payload, offset + 5, len(payload))
        if installed_end is None: continue
        if _read_memorypack_colors(payload, installed_end, len(payload)) is None: continue
        confirmed.append((offset, car_id))
    if len(confirmed) == expected_count: return confirmed
    for candidate in (confirmed, known, broad):
        if candidate: return candidate
    return None

def _read_memorypack_string(payload: bytes, offset: int, end: int) -> int | None:
    if offset + 4 > end: return None
    marker = struct.unpack_from("<i", payload, offset)[0]
    offset += 4
    if marker in (-1, 0): return offset
    byte_count = marker * 2 if marker > 0 else ~marker
    if marker < 0:
        if offset + 4 > end: return None
        offset += 4
    if byte_count < 0 or offset + byte_count > end: return None
    return offset + byte_count

def _decode_memorypack_string_at(payload: bytes, offset: int, end: int) -> tuple[int, str] | None:
    if offset + 4 > end: return None
    marker = struct.unpack_from("<i", payload, offset)[0]
    cursor = offset + 4
    if marker in (-1, 0): return cursor, ""
    if marker > 0:
        byte_count = marker * 2
        if cursor + byte_count > end: return None
        try: return cursor + byte_count, payload[cursor:cursor + byte_count].decode("utf-16-le")
        except: return None
    byte_count = ~marker
    if cursor + 4 + byte_count > end: return None
    char_count = struct.unpack_from("<i", payload, cursor)[0]
    cursor += 4
    try: value = payload[cursor:cursor + byte_count].decode("utf-8")
    except: return None
    if char_count >= 0 and len(value) != char_count: return None
    return cursor + byte_count, value

def _read_memorypack_vinyl(payload: bytes, offset: int, end: int) -> int | None:
    if offset >= end: return None
    member_count = payload[offset]; offset += 1
    if member_count == 255: return offset
    if member_count != 6 or offset + 36 > end: return None
    values = struct.unpack_from("<9f", payload, offset)
    if not all(math.isfinite(v) and abs(v) < 1000000 for v in values): return None
    offset += 36
    offset = _read_memorypack_string(payload, offset, end)
    if offset is None or offset + 12 > end: return None
    return offset + 12

def _read_memorypack_vinyl_list(payload: bytes, offset: int, end: int) -> tuple[int, int] | None:
    if offset + 4 > end: return None
    count = struct.unpack_from("<i", payload, offset)[0]
    offset += 4
    if count == -1: return offset, 0
    if count < 0 or count > 2000: return None
    for _ in range(count):
        offset = _read_memorypack_vinyl(payload, offset, end)
        if offset is None: return None
    return offset, count

def _read_memorypack_int_list(payload: bytes, offset: int, end: int) -> int | None:
    if offset + 4 > end: return None
    count = struct.unpack_from("<i", payload, offset)[0]
    offset += 4
    if count == -1: return offset
    if count < 0 or count > 1000 or offset + count * 4 > end: return None
    return offset + count * 4

def _read_memorypack_installed_body_kits(payload: bytes, offset: int, end: int) -> int | None:
    if offset >= end: return None
    m = payload[offset]; offset += 1
    if m == 255: return offset
    if m != 10 or offset + 32 > end: return None
    offset += 32
    trims_start = offset
    offset = _read_memorypack_int_list(payload, offset, end) or _read_memorypack_string(payload, trims_start, end)
    if offset is None or offset + 4 > end: return None
    return offset + 4

def _read_memorypack_body_kit_colors(payload: bytes, offset: int, end: int) -> int | None:
    if offset >= end: return None
    m = payload[offset]; offset += 1
    if m == 255: return offset
    if m != 1 or offset + 4 > end: return None
    count = struct.unpack_from("<i", payload, offset)[0]
    offset += 4
    if count == -1: return offset
    if count < 0 or count > 128: return None
    for _ in range(count):
        if offset >= end: return None
        i_m = payload[offset]; offset += 1
        if i_m == 255: continue
        if i_m not in (2, 3) or offset + 12 > end: return None
        offset += 12
    return offset

def _read_memorypack_colors(payload: bytes, offset: int, end: int) -> int | None:
    if offset >= end: return None
    m = payload[offset]; offset += 1
    if m == 255: return offset
    if m != 8 or offset + 32 > end: return None
    offset += 32
    return _read_memorypack_body_kit_colors(payload, offset, end)

def _read_memorypack_bought_body_kits(payload: bytes, offset: int, end: int) -> int | None:
    if offset >= end: return None
    m = payload[offset]; offset += 1
    if m == 255: return offset
    if m != 10: return None
    for _ in range(10):
        offset = _read_memorypack_int_list(payload, offset, end)
        if offset is None: return None
    return offset

def _extract_memorypack_style_fields(payload: bytes, start: int, end: int, vinyl_offset: int, instance_raw: bytes) -> dict[int, bytes] | None:
    installed_start = start + 5
    installed_end = _read_memorypack_installed_body_kits(payload, installed_start, end)
    if installed_end is None: return None
    colors_start = installed_end
    colors_end = _read_memorypack_colors(payload, colors_start, end)
    if colors_end is None: return None
    instance_start = payload.find(instance_raw, colors_end, vinyl_offset)
    if instance_start < 0: return None
    instance_end = instance_start + len(instance_raw)
    bought_candidates = [o for o in range(instance_end, vinyl_offset) if _read_memorypack_bought_body_kits(payload, o, vinyl_offset) == vinyl_offset]
    if not bought_candidates: return None
    bought_start = max(bought_candidates)
    if not (colors_end < instance_start < instance_end < bought_start < vinyl_offset): return None
    return {2: payload[bought_start:vinyl_offset], 3: payload[colors_start:colors_end], 4: payload[instance_end:bought_start], 5: payload[colors_end:instance_start], 6: payload[installed_start:installed_end]}

def _find_memorypack_car_instance(payload: bytes, start: int, vinyl_offset: int) -> tuple[str, bytes] | None:
    strict = re.compile(r"^[A-Za-z]{2}\d{3,}_[A-Za-z]{2}\d{2,}_\d{2,}$")
    fallback = None
    for offset in range(start + 5, max(start + 5, vinyl_offset - 3)):
        decoded = _decode_memorypack_string_at(payload, offset, vinyl_offset)
        if decoded is None: continue
        end, text = decoded
        if not (8 <= len(text) <= 80 and text.count("_") >= 2 and any(c.isdigit() for c in text)): continue
        raw = payload[offset:end]
        if strict.fullmatch(text): return text, raw
        if fallback is None and re.fullmatch(r"[A-Za-z0-9_-]+", text): fallback = (text, raw)
    return fallback

def _parse_memorypack_cloud_vinyls(value: Any, local_id: str) -> list[dict[str, Any]] | None:
    payload = _decode_current_memorypack(value, local_id)
    if payload is None: return None
    records = _memorypack_car_offsets(payload)
    if records is None: return None
    result = []
    for index, (start, car_id) in enumerate(records):
        end = records[index + 1][0] if index + 1 < len(records) else len(payload)
        match = None
        for offset in range(start + 5, max(start + 5, end - 7)):
            first = _read_memorypack_vinyl_list(payload, offset, end)
            if first is None: continue
            second = _read_memorypack_vinyl_list(payload, first[0], end)
            if second is not None and second[0] == end:
                candidate = (first[1], second[1], offset, first[0])
                if match is None or (candidate[0] + candidate[1], candidate[2]) > (match[0] + match[1], match[2]): match = candidate
        car = {"index": index, "id": car_id, "vinyls": match[0] if match is not None else -1, "window": match[1] if match is not None else -1, "transferable": False, "fingerprint": hashlib.sha256(payload[start:end]).hexdigest()}
        search_limit = match[2] if match is not None else end
        instance = _find_memorypack_car_instance(payload, start, search_limit)
        if instance is None:
            result.append(car)
            continue
        instance_id, instance_raw = instance
        car_id_raw = payload[start + 1:start + 5]
        if match is not None:
            style_fields = _extract_memorypack_style_fields(payload, start, end, match[2], instance_raw)
            car.update({"instance_id": instance_id, "car_id_raw": car_id_raw, "instance_raw": instance_raw, "vinyls_raw": payload[match[2]:match[3]], "window_raw": payload[match[3]:end], "style_fields": style_fields, "style_transferable": style_fields is not None, "transferable": True})
        else:
            car.update({"instance_id": instance_id, "car_id_raw": car_id_raw, "instance_raw": instance_raw, "vinyls_raw": _serialize_vinyl_list([]), "window_raw": _serialize_vinyl_list([]), "style_fields": None, "style_transferable": False, "transferable": True})
        result.append(car)
    return result

def _parse_cpm1_memorypack_vinyls(payload: bytes) -> list[dict[str, Any]] | None:
    records = _memorypack_car_offsets(payload)
    if records is None: return None
    names = _load_car_names()
    result = []
    for index, (start, car_id) in enumerate(records):
        end = records[index + 1][0] if index + 1 < len(records) else len(payload)
        match = None
        for offset in range(start + 5, end - 10):
            first = _read_memorypack_vinyl_list(payload, offset, end)
            if first is None: continue
            second = _read_memorypack_vinyl_list(payload, first[0], end)
            if second is not None:
                candidate = (first[1], second[1], offset, first[0], second[0])
                if match is None or (candidate[0] + candidate[1]) > (match[0] + match[1]): match = candidate
        transferable = match is not None
        result.append({"id": car_id, "index": index, "name": names.get(str(car_id), f"Car {car_id}"), "transferable": transferable, "style_transferable": transferable, "vinyls": match[0] if match else -1, "window": match[1] if match else -1, "vinyls_raw": payload[match[2]:match[3]] if match else None, "window_raw": payload[match[3]:match[4]] if match else None})
    return result

async def _call_cpm1_function(function_name: str, id_token: str, local_id: str, session: aiohttp.ClientSession) -> tuple[Any, str]:
    headers = {"Authorization": f"Bearer {id_token}", "Content-Type": "application/json"}
    encrypted_payload = _encrypt_value(json.dumps({}), local_id)
    if not encrypted_payload: return None, "CPM1_ENCRYPT_PAYLOAD_FAILED"
    last_error = ""
    for base in _cpm1_function_bases():
        try:
            async with session.post(f"{base}/{function_name}", json={"data": encrypted_payload}, headers=headers, timeout=aiohttp.ClientTimeout(total=20)) as response:
                try: body = await response.json(content_type=None)
                except: body = await response.text()
                if response.status != 200:
                    last_error = f"{function_name}@{base}:HTTP_{response.status}"
                    continue
                if not isinstance(body, dict) or "result" not in body:
                    last_error = f"{function_name}@{base}:BAD_BODY"
                    continue
                return _json_unwrap(body.get("result")), ""
        except Exception as exc: last_error = f"{function_name}@{base}:{type(exc).__name__}"
    return None, last_error or f"{function_name}_FAILED"

async def _read_cpm1_current_cloud(id_token: str, local_id: str, session: aiohttp.ClientSession) -> tuple[list[dict[str, Any]] | None, str]:
    raw_cars, error = await _call_cpm1_function(CPM1_CARS_FUNCTION, id_token, local_id, session)
    if error: return None, error
    if not isinstance(raw_cars, list): return None, "GET_ALL_CARS_INVALID_RESPONSE"
    names = _load_car_names()
    cars = [n for i, car in enumerate(raw_cars) if (n := _normalize_cpm1_car(car, i, names)) is not None]
    if not cars: return None, "GET_ALL_CARS_EMPTY"
    if any(car.get("style_transferable") for car in cars): return cars, ""
    return None, "GET_ALL_CARS_NO_SUPPORTED_VINYLS"

async def _read_cpm1_rtdb(id_token: str, local_id: str, session: aiohttp.ClientSession) -> tuple[bytes | None, str]:
    headers = {"Authorization": f"Bearer {id_token}"}
    paths = [f"/users/{local_id}/OneCar.json", f"/OneCar/{local_id}.json", f"/users/{local_id}/cars.json", f"/users/{local_id}/garage.json", f"/cars/{local_id}.json"]
    last_status = 0
    for path in paths:
        try:
            async with session.get(f"{CPM1_DATABASE_URL}{path}", headers=headers, timeout=aiohttp.ClientTimeout(total=15)) as response:
                last_status = response.status
                text = await response.text()
                if response.status == 200 and text and text.strip() != "null":
                    try: value = json.loads(text)
                    except: value = text.strip().strip('"')
                    if isinstance(value, str) and len(value) > 10:
                        try: return base64.b64decode(value), ""
                        except Exception as exc: return None, f"BASE64_DECODE_ERROR:{exc}"
                    if value and value != "null": return None, f"UNEXPECTED_FORMAT:{type(value).__name__}"
                elif response.status == 401: return None, "AUTH_EXPIRED"
        except Exception as exc: logging.warning(f"CPM1 RTDB path {path} failed: {exc}")
    return None, f"CARS_NOT_FOUND_IN_RTDB:last_status={last_status}"

async def open_cpm1_cloud_session(email: str, password: str) -> dict[str, Any]:
    result: dict[str, Any] = {"cars": None, "error": "", "email": email, "password": password, "auth_ok": False}
    auth = await firebase_verify_cpm1_password(email, password)
    if "error" in auth:
        result["error"] = str(auth["error"].get("message", "AUTH_ERROR"))
        return result
    id_token, local_id = auth.get("idToken"), auth.get("localId")
    if not id_token or not local_id:
        result["error"] = "INVALID_AUTH_PAYLOAD"
        return result
    result.update({"auth_ok": True, "local_id": local_id, "id_token": id_token})
    proxy = await get_async_proxy()
    diagnostics: list[str] = []
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=25), proxy=proxy, connector=aiohttp.TCPConnector(ssl=False)) as session:
        cars, callable_error = await _read_cpm1_current_cloud(id_token, local_id, session)
        if cars is not None:
            result.update({"cars": cars, "supported_cars": sum(1 for car in cars if car.get("style_transferable")), "cloud_source": "callable"})
            return result
        if callable_error: diagnostics.append(f"callable:{callable_error}")
        raw_bytes, rtdb_error = await _read_cpm1_rtdb(id_token, local_id, session)
        if raw_bytes is not None:
            legacy_cars = _parse_cpm1_memorypack_vinyls(raw_bytes)
            if legacy_cars is not None:
                result.update({"cars": legacy_cars, "raw_bytes": raw_bytes, "supported_cars": sum(1 for car in legacy_cars if car.get("style_transferable")), "cloud_source": "rtdb"})
                return result
            diagnostics.append("rtdb:MEMORYPACK_PARSE_FAILED")
        elif rtdb_error: diagnostics.append(f"rtdb:{rtdb_error}")
    result["error"] = CPM1_UNSUPPORTED_CLOUD_ERROR
    result["error_details"] = "; ".join(diagnostics) or "NO_SUPPORTED_CPM1_DATA"
    return result

async def _call_function(function_name: str, id_token: str, local_id: str) -> tuple[bool, Any]:
    encrypted_payload = _encrypt_value(json.dumps({}), local_id)
    if not encrypted_payload: return False, None
    headers = {"Authorization": f"Bearer {id_token}", "Content-Type": "application/json"}
    async def request(session: aiohttp.ClientSession) -> tuple[bool, Any]:
        async with session.post(f"{CPM2_API_BASE}/{function_name}", json={"data": encrypted_payload}, headers=headers, timeout=aiohttp.ClientTimeout(total=15)) as response:
            try: body = await response.json(content_type=None)
            except: return False, None
            if response.status != 200 or not isinstance(body, dict) or "result" not in body: return False, None
        return True, body.get("result")

    shared_session = _balance_http_session.get()
    if shared_session is not None: ok, result = await request(shared_session)
    else:
        proxy = await get_async_proxy()
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15), proxy=proxy, connector=aiohttp.TCPConnector(ssl=False)) as own_session:
            ok, result = await request(own_session)
    if not ok: return False, None
    if isinstance(result, str):
        try: result = json.loads(result)
        except: pass
    return True, result

async def _call_function_payload(function_name: str, id_token: str, payload: Any, session: aiohttp.ClientSession) -> tuple[bool, Any]:
    headers = {"Authorization": f"Bearer {id_token}", "Content-Type": "application/json"}
    try:
        async with session.post(f"{CPM2_API_BASE}/{function_name}", json={"data": payload}, headers=headers, timeout=aiohttp.ClientTimeout(total=20)) as response:
            try: body = await response.json(content_type=None)
            except: return False, None
            if response.status != 200 or not isinstance(body, dict) or "result" not in body: return False, body
            result = body.get("result")
            if isinstance(result, str):
                try: parsed = json.loads(result)
                except: parsed = None
                if parsed is not None: result = parsed
            if _function_result_error_code(result) is not None: return False, result
            return True, result
    except: return False, None

def _function_result_error_code(result: Any) -> int | str | None:
    if isinstance(result, (int, float)) and not isinstance(result, bool): return None if result == 1 else int(result) if float(result).is_integer() else str(result)
    if isinstance(result, str) and result.strip().lstrip("-").isdigit():
        normalized = int(result.strip())
        return None if normalized == 1 else normalized
    if not isinstance(result, dict): return None
    code = result.get("code")
    if code is not None:
        try: normalized_code = int(code)
        except: normalized_code = str(code)
        if normalized_code != 1: return normalized_code
    if result.get("success") is False: return "success=false"
    if result.get("error"): return str(result["error"])
    return None

async def _read_raw_cars(id_token: str, local_id: str) -> Any:
    global _cars_function_name
    def _valid(value: Any) -> bool: return isinstance(value, dict) and value.get("code") == 1 and isinstance(value.get("data"), str) and bool(value.get("data"))
    async def _try(name: str) -> Any:
        ok, value = await _call_function(name, id_token, local_id)
        return value if ok and _valid(value) else None

    if _cars_function_name:
        try: value = await _try(_cars_function_name)
        except: value = None
        if value is not None: return value
        _cars_function_name = None
    async with _cars_function_lock:
        if _cars_function_name:
            try: value = await _try(_cars_function_name)
            except: value = None
            if value is not None: return value
            _cars_function_name = None
        checks = await asyncio.gather(*(_call_function(name, id_token, local_id) for name in CPM2_CARS_FUNCTION_CANDIDATES), return_exceptions=True)
        for function_name, response in zip(CPM2_CARS_FUNCTION_CANDIDATES, checks):
            if isinstance(response, Exception): continue
            ok, value = response
            if ok and _valid(value):
                _cars_function_name = function_name
                return value
    return None

async def _master_startup_cpm2(id_token: str, session: aiohttp.ClientSession) -> tuple[bool, str]:
    headers = {"Authorization": f"Bearer {id_token}", "Content-Type": "application/json", "X-Unity-Version": "2022.3.62f2"}
    try:
        async with session.post(f"{CPM2_API_BASE}/{CPM2_MASTER_STARTUP_FUNCTION}", json={"data": "1"}, headers=headers, timeout=aiohttp.ClientTimeout(total=20)) as response:
            if response.status != 200: return False, f"HTTP_{response.status}"
            try: body = await response.json(content_type=None)
            except: return False, "BAD_JSON"
            if not isinstance(body, dict): return False, "BAD_BODY"
            result = body.get("result")
            if isinstance(result, str):
                try: result = json.loads(result)
                except: pass
            if isinstance(result, dict):
                code = result.get("code")
                if code in (1, 296): return True, ""
                data = result.get("data")
                if isinstance(data, dict) and "connectionData" in data: return True, ""
                return False, f"code={code}"
            return False, f"unexpected_result={type(result).__name__}"
    except asyncio.TimeoutError: return False, "TIMEOUT"
    except Exception as exc: return False, f"{type(exc).__name__}"

async def _authenticate_vinyl_account(email: str, password: str, session: aiohttp.ClientSession) -> tuple[str, str, str]:
    auth: dict[str, Any] = {}
    for attempt in range(3):
        auth = await firebase_verify_cpm2_password(email, password, session=session)
        error = auth.get("error") or {}
        error_message = str(error.get("message") or "")
        transient = bool(error.get("transient")) or any(marker in error_message.upper() for marker in ("SERVICE_UNAVAILABLE", "CONNECTION_ERROR", "TOO_MANY_ATTEMPTS", "TIMEOUT"))
        if not transient: break
        if attempt < 2: await asyncio.sleep(0.35 * (2 ** attempt))
    id_token, local_id = str(auth.get("idToken") or ""), str(auth.get("localId") or "")
    error_code = str((auth.get("error") or {}).get("message") or "AUTH_FAILED")
    return id_token, local_id, "" if id_token and local_id else error_code

async def open_cloud_vinyl_session(email: str, password: str) -> dict[str, Any]:
    result: dict[str, Any] = {"cars": None, "error": "", "email": email, "password": password}
    try:
        proxy = await get_async_proxy()
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20), proxy=proxy, connector=aiohttp.TCPConnector(ssl=False)) as session:
            id_token, local_id, auth_error = await _authenticate_vinyl_account(email, password, session)
            if auth_error:
                result["error"] = auth_error
                return result
            init_ok, init_err = await _master_startup_cpm2(id_token, session)
            if not init_ok: logging.debug(f"CPM2 master startup soft-fail for {email}: {init_err}")
            token = set_balance_http_session(session)
            try: value = await _read_raw_cars(id_token, local_id)
            finally: reset_balance_http_session(token)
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
        logging.warning(f"Could not inspect CPM2 cloud vinyls for {email}: {exc}")
        result["error"] = "CONNECTION_ERROR"
    return result

def _encode_save_car_fields(target: dict[str, Any], donor: dict[str, Any], local_id: str, *, mode: str = "vinyl") -> str:
    values: dict[int, bytes] = {0: bytes(target["car_id_raw"]), 1: bytes(target["instance_raw"]), 7: bytes(donor["vinyls_raw"]), 8: bytes(donor["window_raw"])}
    if mode == "style":
        style_fields = donor.get("style_fields")
        if not isinstance(style_fields, dict) or any(key not in style_fields for key in range(2, 7)): raise ValueError("STYLE_SCHEMA_UNSUPPORTED")
        values.update({key: bytes(style_fields[key]) for key in range(2, 7)})
    elif mode != "vinyl": raise ValueError("TRANSFER_MODE_INVALID")
    fields = tuple(sorted(values.items()))
    serialized = bytearray(struct.pack("<i", len(fields)))
    for key, field in fields:
        serialized.extend(struct.pack("<Hi", key, len(field)))
        serialized.extend(field)
    xor_key = _memorypack_xor_key(local_id)
    if brotli is None or not xor_key: raise ValueError("MEMORYPACK_UNAVAILABLE")
    packed = brotli.compress(bytes(serialized))
    encrypted = bytes(byte ^ xor_key[index % len(xor_key)] for index, byte in enumerate(packed))
    return base64.b64encode(encrypted).decode("ascii")

def find_matching_cpm2_targets(donor_car: dict[str, Any], cpm2_cars: list[dict[str, Any]]) -> list[int]:
    donor_id = int(donor_car.get("id", 0))
    return [int(car["index"]) for car in cpm2_cars if int(car.get("id", 0)) == donor_id and bool(car.get("style_transferable"))]

async def _execute_transfer(*, donor_car: dict[str, Any], targets_original: list[dict[str, Any]], target_email: str, target_password: str, total_targets: int) -> dict[str, Any]:
    result: dict[str, Any] = {"sent": 0, "verified": 0, "total": total_targets, "error": ""}
    if not donor_car: 
        result["error"] = "DONOR_INVALID_OR_NOT_TRANSFERABLE"
        return result
    if not targets_original or any(not t.get("transferable") for t in targets_original):
        result["error"] = "TARGET_INVALID_OR_NOT_TRANSFERABLE"
        return result
    if any(int(t.get("id", 0)) != int(donor_car.get("id", 0)) for t in targets_original):
        result["error"] = "MODEL_MISMATCH"
        return result
    try:
        vinyls_raw = donor_car.get("vinyls_raw") or _serialize_vinyl_list([])
        window_raw = donor_car.get("window_raw") or _serialize_vinyl_list([])
        modified_donor = dict(donor_car)
        modified_donor["vinyls_raw"], modified_donor["window_raw"] = vinyls_raw, window_raw
        proxy = await get_async_proxy()
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30), proxy=proxy, connector=aiohttp.TCPConnector(ssl=False)) as session:
            id_token, local_id, auth_err = await _authenticate_vinyl_account(target_email, target_password, session)
            if auth_err:
                result["error"] = f"CPM2_UPLOAD_AUTH_FAILED: {auth_err}"
                return result
            init_ok, init_result = await _master_startup_cpm2(id_token, session)
            if not init_ok:
                result["error"] = f"CPM2_MASTER_STARTUP_FAILED: {init_result}"
                return result
            token = set_balance_http_session(session)
            try:
                for idx, target in enumerate(targets_original):
                    fresh_raw = await _read_raw_cars(id_token, local_id)
                    fresh_cars = _parse_memorypack_cloud_vinyls(fresh_raw, local_id)
                    if fresh_cars is None:
                        result.setdefault("per_target_errors", []).append({"index": int(target.get("index", -1)), "error": "TARGET_REFRESH_FAILED"})
                        continue
                    fresh_target = next((c for c in fresh_cars if str(c.get("instance_id")) == str(target.get("instance_id"))), None)
                    if fresh_target is None:
                        result.setdefault("per_target_errors", []).append({"index": int(target.get("index", -1)), "instance_id": str(target.get("instance_id", "")), "error": "TARGET_INSTANCE_MISSING"})
                        continue
                    payload = _encode_save_car_fields(fresh_target, modified_donor, local_id, mode="vinyl")
                    ok, save_response = await _call_function_payload(CPM2_SAVE_CAR_FUNCTION, id_token, payload, session)
                    if not ok:
                        server_code = _function_result_error_code(save_response)
                        result.setdefault("per_target_errors", []).append({"index": int(target.get("index", -1)), "instance_id": str(target.get("instance_id", "")), "server_code": server_code})
                        continue
                    result["sent"] += 1
                expected_instances = {str(car["instance_id"]) for car in targets_original if car.get("instance_id")}
                for attempt in range(7):
                    if attempt: await asyncio.sleep(float(attempt))
                    verified_value = await _read_raw_cars(id_token, local_id)
                    verified_cars = _parse_memorypack_cloud_vinyls(verified_value, local_id)
                    if verified_cars is None: continue
                    verified = {str(car.get("instance_id")) for car in verified_cars if str(car.get("instance_id")) in expected_instances and car.get("vinyls_raw") == modified_donor.get("vinyls_raw") and car.get("window_raw") == modified_donor.get("window_raw")}
                    result["verified"] = len(verified)
                    if len(verified) == len(expected_instances): break
                if result["sent"] == 0: result["error"] = "ALL_TARGETS_FAILED"
                elif result["sent"] < result["total"]: result["error"] = "PARTIAL_TRANSFER"
                elif result["verified"] < result["sent"]: result["error"] = "SAVE_VERIFY_PENDING"
                return result
            finally: reset_balance_http_session(token)
    except Exception as exc:
        result["error"] = f"TRANSFER_EXCEPTION: {exc}"
        return result

# ====================================
# CPM2 API HELPERS (Inject & Precheck)
# ====================================
async def _post_json(session, url, headers, body, timeout=30, proxy=None):
    try:
        async with session.post(url, headers=headers, json=body, proxy=proxy, timeout=aiohttp.ClientTimeout(total=timeout)) as r:
            return r.status, await r.text()
    except Exception as e: return None, str(e)[:120]

async def _post_form(session, url, headers, data, timeout=20, proxy=None):
    try:
        async with session.post(url, headers=headers, data=data, proxy=proxy, timeout=aiohttp.ClientTimeout(total=timeout)) as r:
            return r.status, await r.text()
    except Exception as e: return None, str(e)[:120]

async def login(email, password, proxy=None, max_attempts=4):
    last_err = "no response"
    for attempt in range(max_attempts):
        try:
            async with _game_session(proxy) as session:
                status, text = await _post_json(session, LOGIN_URL, {"Content-Type": "application/json", "X-Unity-Version": UNITY_VER}, {"email": email, "password": password, "returnSecureToken": True, "clientType": "CLIENT_TYPE_ANDROID"}, timeout=25, proxy=proxy)
                if status == 200:
                    j = json.loads(text)
                    if "idToken" in j: return j
                    last_err = j.get("error", "login failed")
                else: last_err = f"HTTP {status}"
            s = str(last_err).upper()
            if "TOO_MANY" in s or "BLOCK" in s or "QUOTA" in s or "429" in s:
                proxy = await get_async_proxy()
                await asyncio.sleep(3 * (attempt + 1))
                continue
            if "INVALID_PASSWORD" in s or "EMAIL_NOT_FOUND" in s or "INVALID_LOGIN" in s:
                return {"error": {"message": last_err}}
            await asyncio.sleep(1)
        except Exception as e:
            last_err = str(e)[:80]
            await asyncio.sleep(2 * (attempt + 1))
    return {"error": {"message": last_err}}

async def refresh_id_token(token_value, proxy=None):
    if not token_value: return None
    try:
        async with _game_session(proxy) as session:
            status, text = await _post_form(session, REFRESH_URL, {"Content-Type": "application/x-www-form-urlencoded", "X-Unity-Version": UNITY_VER}, f"grant_type=refresh_token&refresh_token={token_value}", timeout=20, proxy=proxy)
            if status == 200:
                j = json.loads(text)
                if j.get("id_token") and j.get("refresh_token"): return j.get("id_token"), j.get("refresh_token")
    except Exception: pass
    return None

async def get_config(proxy=None):
    try:
        async with _game_session(proxy) as session:
            async with session.get(CONFIG_URL, headers={"X-Unity-Version": UNITY_VER}, timeout=aiohttp.ClientTimeout(total=15)) as r: await r.read()
    except Exception: pass

async def session_start(id_token, device_id, proxy=None):
    headers = {"X-Firebase-Token": f"Bearer {id_token}", "X-Client-Platform": "ANDROID", "X-Client-Version": VERSION, "X-Client-DeviceId": device_id, "X-Unity-Version": UNITY_VER}
    try:
        async with _game_session(proxy) as session: await _post_json(session, SESSION_START_URL, headers, {}, timeout=20, proxy=proxy)
    except Exception: pass

async def session_extend(id_token, device_id, proxy=None):
    headers = {"X-Firebase-Token": f"Bearer {id_token}", "X-Client-Platform": "ANDROID", "X-Client-Version": VERSION, "X-Client-DeviceId": device_id, "X-Unity-Version": UNITY_VER}
    try:
        async with _game_session(proxy) as session: await _post_json(session, SESSION_EXTEND_URL, headers, {}, timeout=20, proxy=proxy)
    except Exception: pass

async def master_startup(id_token, proxy=None):
    headers = {"Authorization": f"Bearer {id_token}", "Content-Type": "application/json", "X-Unity-Version": UNITY_VER, "User-Agent": USER_AGENT, "Accept-Encoding": "gzip"}
    try:
        async with _game_session(proxy) as session:
            async with session.post(MASTER_STARTUP_URL, headers=headers, json={"data": "1"}, timeout=aiohttp.ClientTimeout(total=30)) as r: await r.read()
    except Exception: pass

async def send_rating_update(id_token, user_id, device_id=None, proxy=None):
    rating = {'cars': 19, 'run': 99999, 'time': 86400, 'car_fix': 99999, 'car_collided': 99999, 'car_exchange': 99999, 'car_trade': 99999, 'car_wash': 99999, 'slicer_cut': 99999, 'drift_max': 99999, 'drift': 99999, 'race_win': 3627, 'taxi': 99999, 'levels': 79, 'gifts': 99999, 'fuel': 99999, 'offroad': 99999, 'speed_banner': 99999, 'reactions': 99999, 'police': 99999, 'real_estate': 99999, 't_distance': 96350, 'treasure': 99999, 'block_post': 99999, 'push_ups': 99999, 'burnt_tire': 99999, 'passanger_distance': 99999, 'cargo': 0, 'delivery': 0, 'battlepass': {'daily': {'finished': [0, 1, 2]}}}
    enc = encrypt_data(rating, user_id)
    headers = {"X-Firebase-Token": id_token, "Content-Type": "application/json", "X-Unity-Version": UNITY_VER, "User-Agent": USER_AGENT, "Accept-Encoding": "gzip", "X-Client-Hash": CLIENT_HASH, "X-Client-Platform": "ANDROID", "X-Client-Version": VERSION, "X-Client-DeviceId": device_id or gen_device_id()}
    try:
        async with _game_session(proxy) as session:
            async with session.post(RATING_UPDATE_URL, headers=headers, json={"data": enc}, timeout=aiohttp.ClientTimeout(total=30)) as r: return r.status == 200
    except Exception: return False

async def get_coins(id_token, user_id, proxy=None):
    headers = {"Authorization": f"Bearer {id_token}", "Content-Type": "application/json; charset=utf-8", "X-Unity-Version": UNITY_VER, "User-Agent": USER_AGENT}
    try:
        async with _game_session(proxy) as session:
            async with session.post(GET_COINS_URL, headers=headers, json={"data": None}, timeout=aiohttp.ClientTimeout(total=20)) as r:
                if r.status != 200: return None
                result = await r.json(content_type=None)
                if not isinstance(result, dict): return None
                res = result.get("result", result)
                if isinstance(res, dict) and "data" in res: return int(decrypt_data(res["data"], user_id))
                if isinstance(res, str):
                    try:
                        arr = json.loads(res)
                        if isinstance(arr, list) and len(arr) >= 2: return int(decrypt_data(arr[1], user_id))
                    except: return None
                if isinstance(res, int): return res
    except Exception: pass
    return None

async def parallel_warmup(id_token, proxy=None):
    headers = {"Authorization": f"Bearer {id_token}", "X-Unity-Version": UNITY_VER, "User-Agent": USER_AGENT}
    async def _call(url, payload):
        try:
            async with _game_session(proxy) as session:
                async with session.post(url, headers=headers, json={"data": payload}, timeout=aiohttp.ClientTimeout(total=15)) as r: await r.read()
        except: pass
    await asyncio.gather(_call(GET_REWARDS_URL, ""), _call(GET_OFFERS_URL, '{"version":"1.3.3.6","platform":"android"}'), _call(GET_EVENTS_URL, '{"Dev":false,"Version":"1.3.3.6","Platform":"Android"}'), return_exceptions=True)

async def fire_drag(session, id_token, uid, c, cup, m):
    headers = {"Content-Type": "application/json; charset=utf-8", "Authorization": f"Bearer {id_token}", "X-Unity-Version": UNITY_VER}
    body = {"data": encode_drag(uid, c, cup, m)}
    t0 = time.time()
    try:
        async with session.post(DRAG_URL, headers=headers, json=body, timeout=aiohttp.ClientTimeout(total=15)) as r: text = await r.text()
    except Exception as e: return None, None, time.time() - t0, str(e)[:80]
    code = None
    try:
        j = json.loads(text)
        res = j.get("result", j)
        if isinstance(res, dict): code = res.get("code")
        elif isinstance(res, int): code = res
    except: pass
    return code, None, time.time() - t0, text[:100]

async def inject_one(email, password, drag_count=None):
    if drag_count is None: drag_count = DRAG_COUNT
    logger.info(f"[inject] start {email}")
    proxy = await get_async_proxy()
    try:
        lg = await login(email, password, proxy=proxy)
        if not lg or "idToken" not in lg:
            err = (lg.get("error", "login failed") if lg else "no response")
            if isinstance(err, dict): err = err.get("message", str(err))
            return {"success": False, "error": f"login: {err}"}
        id_token, refresh_token, local_id, device_id = lg["idToken"], lg.get("refreshToken"), lg["localId"], gen_device_id()
        await get_config(proxy=proxy)
        await session_start(id_token, device_id, proxy=proxy)
        await asyncio.sleep(2)
        await master_startup(id_token, proxy=proxy)
        await asyncio.sleep(5)
        await session_extend(id_token, device_id, proxy=proxy)
        await send_rating_update(id_token, local_id, device_id=device_id, proxy=proxy)
        await asyncio.sleep(2)
        await parallel_warmup(id_token, proxy=proxy)
        await asyncio.sleep(2)
        coins_before = await get_coins(id_token, local_id, proxy=proxy) or 0
        combos = [(c, cup, m) for cup in [1, 2, 3] for c in range(6) for m in range(2)]
        random.shuffle(combos)
        hit = already = fail = 0
        for i, (c, cup, m) in enumerate(combos[:drag_count], 1):
            current_proxy = await get_async_proxy()
            async with _game_session(current_proxy) as s: code, _, _, _ = await fire_drag(s, id_token, local_id, c, cup, m)
            if code is None and refresh_token:
                refreshed = await refresh_id_token(refresh_token, proxy=current_proxy)
                if refreshed:
                    id_token, refresh_token = refreshed
                    async with _game_session(await get_async_proxy()) as s: code, _, _, _ = await fire_drag(s, id_token, local_id, c, cup, m)
            if i % 20 == 0 and refresh_token and random.random() < 0.7:
                refreshed = await refresh_id_token(refresh_token, proxy=current_proxy)
                if refreshed: id_token, refresh_token = refreshed
            if code == 1: hit += 1
            elif code == 232: already += 1
            else: fail += 1
            if i < drag_count: await asyncio.sleep(DRAG_WAIT_SEC)
        await asyncio.sleep(2)
        coins_after = await get_coins(id_token, local_id, proxy=await get_async_proxy()) or coins_before
        gained = max(0, coins_after - coins_before)
        logger.info(f"[{email[:20]}] hit={hit} already={already} fail={fail} gained=+{gained}")
        return {"success": True, "coins_before": coins_before, "coins_after": coins_after, "gained": gained, "error": "", "hit": hit, "already": already, "fail": fail}
    except Exception as e:
        logger.error(f"[inject] {email}: {e}")
        return {"success": False, "error": str(e)[:120]}

# ====================================
# JOB REGISTRIES
# ====================================
_bulk_jobs: Dict[str, Dict] = {}
_create_jobs: Dict[str, Dict] = {}

# ====================================
# MODELS
# ====================================
class InjectRequest(BaseModel):
    email: str
    password: str
    drag_count: int = 36

class InjectResponse(BaseModel):
    success: bool
    message: str
    coins_before: int = 0
    coins_after: int = 0
    gained: int = 0
    error: str = ""
    hit: int = 0
    already: int = 0
    fail: int = 0

class BulkAccount(BaseModel):
    email: str
    password: str

class BulkInjectRequest(BaseModel):
    accounts: List[BulkAccount]

class BulkResultItem(BaseModel):
    email: str
    success: bool
    coins_before: int = 0
    coins_after: int = 0
    gained: int = 0
    error: str = ""

class BulkJobStartResponse(BaseModel):
    job_id: str
    total: int
    message: str

class BulkJobStatusResponse(BaseModel):
    job_id: str
    status: str
    total: int
    completed: int
    success_count: int
    fail_count: int
    total_gained: int
    results: List[BulkResultItem]

class CreateAccountRequest(BaseModel):
    count: int

class CreateAccountResponse(BaseModel):
    job_id: str
    total: int
    message: str

class CreateAccountStatus(BaseModel):
    job_id: str
    status: str
    total: int
    completed: int
    success_count: int
    fail_count: int
    accounts: List[Dict[str, str]]

class TransferCPM1Request(BaseModel):
    cpm1_email: str
    cpm1_password: str
    cpm2_email: str
    cpm2_password: str
    cpm1_car_index: int
    cpm2_car_indices: List[int]

class TransferCPM2Request(BaseModel):
    source_email: str
    source_password: str
    target_email: str
    target_password: str
    source_car_index: int
    target_car_indices: List[int]

class TransferResponse(BaseModel):
    sent: int = 0
    verified: int = 0
    total: int = 0
    error: str = ""
    warning: str = ""
    per_target_errors: Optional[List[Dict[str, Any]]] = None

class PreCheckRequest(BaseModel):
    email: str
    password: str

class PreCheckResponse(BaseModel):
    status: str
    message: str

class RallyFarmRequest(BaseModel):
    email: str
    password: str
    auto_all: bool = True
    campaign: Optional[int] = None

class RallyFarmResponse(BaseModel):
    success: bool
    message: str
    added: int = 0
    claimed: int = 0
    total_stages: int = 0
    campaign: int = 0
    data: Optional[Dict[str, Any]] = None

api_key_header = APIKeyHeader(name="X-API-Key")

def verify_api_key(api_key: str = Depends(api_key_header)):
    if api_key not in API_KEYS.values(): raise HTTPException(status_code=401, detail="Invalid API key")
    return api_key

# ====================================
# ENDPOINTS
# ====================================
@app.get("/")
async def root():
    return {
        "name": "AADI Branding",
        "version": "5.0",
        "endpoints": {
            "single_inject":   "POST /inject",
            "bulk_inject":     "POST /inject/bulk",
            "bulk_status":     "GET  /inject/bulk/status/{job_id}",
            "create_accounts": "POST /create/bulk",
            "create_status":   "GET  /create/bulk/status/{job_id}",
            "precheck":        "POST /precheck",
            "transfer_cpm1":   "POST /transfer/cpm1-to-cpm2",
            "transfer_cpm2":   "POST /transfer/cpm2-to-cpm2"
        }
    }

@app.post("/inject", response_model=InjectResponse)
async def inject_single(request: InjectRequest, api_key: str = Depends(verify_api_key)):
    r = await inject_one(request.email, request.password, request.drag_count)
    if r.get("success"):
        return InjectResponse(success=True, message="Coins injected successfully", coins_before=r.get("coins_before", 0), coins_after=r.get("coins_after", 0), gained=r.get("gained", 0), hit=r.get("hit", 0), already=r.get("already", 0), fail=r.get("fail", 0))
    return InjectResponse(success=False, message="Injection failed", error=r.get("error", "unknown"))

@app.post("/inject/bulk", response_model=BulkJobStartResponse)
async def inject_bulk_start(request: BulkInjectRequest, api_key: str = Depends(verify_api_key)):
    accounts = request.accounts
    if not accounts: raise HTTPException(status_code=400, detail="No accounts provided")
    if len(accounts) > BULK_MAX: raise HTTPException(status_code=400, detail=f"Max {BULK_MAX} accounts per bulk request")
    job_id = f"bulk_{int(time.time())}_{random.randint(1000, 9999)}"
    _bulk_jobs[job_id] = {"status": "running", "total": len(accounts), "completed": 0, "success_count": 0, "fail_count": 0, "total_gained": 0, "results": []}
    async def _run_bulk():
        sem = asyncio.Semaphore(BULK_CONCURRENT)
        async def _one(acc):
            async with sem:
                r = await inject_one(acc.email, acc.password)
                item = BulkResultItem(email=acc.email, success=bool(r.get("success")), coins_before=r.get("coins_before", 0), coins_after=r.get("coins_after", 0), gained=r.get("gained", 0), error=r.get("error", ""))
                job = _bulk_jobs[job_id]
                job["completed"] += 1
                if item.success:
                    job["success_count"] += 1
                    job["total_gained"] += item.gained
                else: job["fail_count"] += 1
                job["results"].append(item)
        await asyncio.gather(*[_one(a) for a in accounts])
        _bulk_jobs[job_id]["status"] = "completed"
    asyncio.create_task(_run_bulk())
    return BulkJobStartResponse(job_id=job_id, total=len(accounts), message=f"Bulk job started for {len(accounts)} accounts")

@app.get("/inject/bulk/status/{job_id}", response_model=BulkJobStatusResponse)
async def inject_bulk_status(job_id: str, api_key: str = Depends(verify_api_key)):
    if job_id not in _bulk_jobs: raise HTTPException(status_code=404, detail="Job not found")
    j = _bulk_jobs[job_id]
    return BulkJobStatusResponse(job_id=job_id, status=j["status"], total=j["total"], completed=j["completed"], success_count=j["success_count"], fail_count=j["fail_count"], total_gained=j["total_gained"], results=j["results"])

@app.post("/create/bulk", response_model=CreateAccountResponse)
async def create_accounts_start(request: CreateAccountRequest, api_key: str = Depends(verify_api_key)):
    count = request.count
    if count < 1 or count > BULK_MAX: raise HTTPException(status_code=400, detail=f"Max {BULK_MAX} accounts allowed.")
    job_id = f"create_{int(time.time())}_{random.randint(1000, 9999)}"
    _create_jobs[job_id] = {"status": "running", "total": count, "completed": 0, "success_count": 0, "fail_count": 0, "accounts": []}
    async def _run_create():
        loop = asyncio.get_running_loop()
        sem = asyncio.Semaphore(BULK_CONCURRENT)
        emails_pws = [(_rand_gmail(), _rand_password()) for _ in range(count)]
        async def _one(email, pw):
            async with sem:
                await asyncio.sleep(random.uniform(0.5, 1.5))
                res = await loop.run_in_executor(None, c2_worker_sync, email, pw)
                job = _create_jobs[job_id]
                job["completed"] += 1
                if res.get("ok"):
                    job["success_count"] += 1
                    job["accounts"].append({"email": email, "password": pw})
                else: job["fail_count"] += 1
        await asyncio.gather(*[_one(email, pw) for email, pw in emails_pws])
        _create_jobs[job_id]["status"] = "completed"
    asyncio.create_task(_run_create())
    return CreateAccountResponse(job_id=job_id, total=count, message="Account creation started")

@app.get("/create/bulk/status/{job_id}", response_model=CreateAccountStatus)
async def create_accounts_status(job_id: str, api_key: str = Depends(verify_api_key)):
    if job_id not in _create_jobs: raise HTTPException(status_code=404, detail="Job not found")
    j = _create_jobs[job_id]
    return CreateAccountStatus(job_id=job_id, status=j["status"], total=j["total"], completed=j["completed"], success_count=j["success_count"], fail_count=j["fail_count"], accounts=j["accounts"])

@app.post("/precheck", response_model=PreCheckResponse)
async def precheck_races(request: PreCheckRequest, api_key: str = Depends(verify_api_key)):
    proxy = await get_async_proxy()
    lg = await login(request.email, request.password, proxy=proxy)
    if not lg or "idToken" not in lg: return PreCheckResponse(status="error", message="Login failed")
    id_token, local_id, device_id = lg["idToken"], lg["localId"], gen_device_id()
    try:
        await get_config(proxy=proxy)
        await session_start(id_token, device_id, proxy=proxy)
        await asyncio.sleep(1)
        await master_startup(id_token, proxy=proxy)
        await asyncio.sleep(2)
        await session_extend(id_token, device_id, proxy=proxy)
        async with _game_session(proxy) as session:
            code, _, _, _ = await fire_drag(session, id_token, local_id, 0, 1, 0)
            if code == 1: return PreCheckResponse(status="fresh", message="Drags available.")
            elif code == 232: return PreCheckResponse(status="done", message="Already done today.")
            else: return PreCheckResponse(status="unknown", message=f"Code: {code}")
    except Exception as e: return PreCheckResponse(status="error", message=str(e)[:50])

@app.post("/rally/farm", response_model=RallyFarmResponse)
async def rally_farm(request: RallyFarmRequest, api_key: str = Depends(verify_api_key)):
    r = await _farm_rally_coins_api(
        request.email, request.password,
        auto_all=request.auto_all,
        campaign=request.campaign,
        get_proxy=get_async_proxy,
    )
    data = r.get("data", {}) or {}
    return RallyFarmResponse(
        success=bool(r.get("success")),
        message=str(r.get("message", "")),
        added=int(data.get("added", 0)),
        claimed=int(data.get("claimedCount", 0)),
        total_stages=int(data.get("totalStages", 0)),
        campaign=int(data.get("campaign", 0)),
        data=data,
    )

@app.post("/transfer/cpm1-to-cpm2", response_model=TransferResponse)
async def transfer_cpm1_to_cpm2(request: TransferCPM1Request, api_key: str = Depends(verify_api_key)):
    if not request.cpm2_car_indices: return TransferResponse(error="NO_TARGETS_SELECTED")
    donor_snap = await open_cpm1_cloud_session(request.cpm1_email, request.cpm1_password)
    if donor_snap.get("error"): return TransferResponse(total=len(request.cpm2_car_indices), error=f"CPM1_ERROR: {donor_snap['error']}")
    target_snap = await open_cloud_vinyl_session(request.cpm2_email, request.cpm2_password)
    if target_snap.get("error"): return TransferResponse(total=len(request.cpm2_car_indices), error=f"CPM2_ERROR: {target_snap['error']}")
    donor_cars = {int(c["index"]): c for c in (donor_snap.get("cars") or [])}
    target_cars = {int(c["index"]): c for c in (target_snap.get("cars") or [])}
    donor_car = donor_cars.get(request.cpm1_car_index)
    targets_original = [target_cars.get(idx) for idx in request.cpm2_car_indices if target_cars.get(idx)]
    res = await _execute_transfer(donor_car=donor_car, targets_original=targets_original, target_email=request.cpm2_email, target_password=request.cpm2_password, total_targets=len(request.cpm2_car_indices))
    return TransferResponse(**res)

@app.post("/transfer/cpm2-to-cpm2", response_model=TransferResponse)
async def transfer_cpm2_to_cpm2(request: TransferCPM2Request, api_key: str = Depends(verify_api_key)):
    if not request.target_car_indices: return TransferResponse(error="NO_TARGETS_SELECTED")
    source_snap = await open_cloud_vinyl_session(request.source_email, request.source_password)
    if source_snap.get("error"): return TransferResponse(total=len(request.target_car_indices), error=f"SOURCE_ERROR: {source_snap['error']}")
    target_snap = await open_cloud_vinyl_session(request.target_email, request.target_password)
    if target_snap.get("error"): return TransferResponse(total=len(request.target_car_indices), error=f"TARGET_ERROR: {target_snap['error']}")
    source_cars = {int(c["index"]): c for c in (source_snap.get("cars") or [])}
    target_cars = {int(c["index"]): c for c in (target_snap.get("cars") or [])}
    donor_car = source_cars.get(request.source_car_index)
    targets_original = [target_cars.get(idx) for idx in request.target_car_indices if target_cars.get(idx)]
    res = await _execute_transfer(donor_car=donor_car, targets_original=targets_original, target_email=request.target_email, target_password=request.target_password, total_targets=len(request.target_car_indices))
    return TransferResponse(**res)

# ====================================
# MAIN
# ====================================
if __name__ == "__main__":
    logger.info("Starting AADI Branding API (All-in-One) on :8000")
    uvicorn.run(app, host="0.0.0.0", port=8000)