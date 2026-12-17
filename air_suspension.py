"""
air_suspension.py — Air Suspension unlock for CPM2 (ported from the working reference bot).

Method (per car):
  1. Read garage (GetAllCars25_1 ...), parse MemoryPack records -> style fields 2..6
  2. Field 5: find marker 0x04 ?? ?? 0x05, air-suspension block is at marker+29:
        0x02 -> set next two bytes to 0x01 0x01
        0x00 / 0xFF -> replace with 0x02 0x01 0x01
  3. SaveCar25_1 with fields 0..6 (car id, instance, style 2..6), XOR(key from localId) + brotli
  4. Force-sync garage (AreCarsDesynchronized25_1, SaveSlotsCollection25_1, GetAllCars25_1)

Usage:
    from air_suspension import unlock_air_suspension
    res = await unlock_air_suspension(id_token, local_id, progress_cb=cb)
"""
from __future__ import annotations

import asyncio, base64, hashlib, json, logging, math, os, re, struct
from pathlib import Path

import aiohttp
try:
    import brotli
except ImportError:  # pragma: no cover
    brotli = None
from Crypto.Cipher import AES

log = logging.getLogger("air_suspension")

CPM2_API_BASE = os.getenv("CPM2_API_BASE", "https://europe-west1-cpm-2-7cea1.cloudfunctions.net").rstrip("/")
CARS_FUNCTION_CANDIDATES = ("GetAllCars26_2", "GetAllCars26_1", "GetAllCars25_1", "GetAllCars23_1", "GetAllCars22_1", "GetAllCars21_1", "GetAllCars20_2")
SAVE_CAR_FUNCTION_CANDIDATES = ("SaveCar26_1", "SaveCar25_1", "SaveCar24_1", "SaveCar23_1", "SaveCar22_1", "SaveCar21_1", "SaveCar20_2")

_cars_function_name = None
_save_car_function_name = None
_B64_TEXT = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/=\r\n"


def _load_car_names():
    """Optional: only used to help the parser recognise valid car ids."""
    for path in (Path(os.getenv("CPM2_CAR_NAMES_JSON", "")) if os.getenv("CPM2_CAR_NAMES_JSON") else None,
                 Path(__file__).with_name("cpm2_car_names.json")):
        if not path:
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return {str(k): " ".join(str(v).split()) for k, v in data.items()}
        except Exception:
            continue
    return {}


def _encrypt_value(value, local_id):
    raw_key = ((local_id or "")[:8] + "12345678").encode()[:16]
    if not local_id:
        return None
    raw = value.encode()
    pad = 16 - len(raw) % 16
    raw += bytes([pad]) * pad
    return base64.b64encode(AES.new(raw_key, AES.MODE_CBC, raw_key).encrypt(raw)).decode()


def _function_error_code(res):
    if isinstance(res, (int, float)) and not isinstance(res, bool):
        if res == 1: return None
        return int(res) if float(res).is_integer() else str(res)
    if isinstance(res, str) and res.strip().lstrip("-").isdigit():
        n = int(res.strip()); return None if n == 1 else n
    if not isinstance(res, dict): return None
    c = res.get("code")
    if c is not None:
        try: nc = int(c)
        except Exception: nc = str(c)
        if nc != 1: return nc
    if res.get("success") is False: return "success=false"
    if res.get("error"): return "server_error"
    return None


# ───────────────── MemoryPack parsing (from reference) ─────────────────
def _memorypack_xor_key(local_id):
    c = list(local_id or "")
    if len(c) >= 7: c[6], c[4] = c[4], c[6]
    if len(c) >= 9: c.pop(8)
    if c: c.append(c[0])
    return "".join(c).encode()
def _decode_current_memorypack(v, local_id):
    if not isinstance(v, dict) or v.get("code") != 1 or not isinstance(v.get("data"), str): return None
    if brotli is None: return None
    try:
        enc = base64.b64decode("".join(v["data"].split()), validate=True)
        for _ in range(2):
            if not enc or any(chr(b) not in _B64_TEXT for b in enc[:256]): break
            try: enc = base64.b64decode(enc.translate(None, b"\r\n"), validate=True)
            except: break
        xk = _memorypack_xor_key(local_id)
        if not xk: return None
        packed = bytes(b ^ xk[i % len(xk)] for i, b in enumerate(enc))
        return brotli.decompress(packed)
    except: return None
def _read_memorypack_string(p, o, e):
    if o + 4 > e: return None
    m = struct.unpack_from("<i", p, o)[0]; o += 4
    if m in (-1,0): return o
    if m > 0: bc = m * 2
    else:
        bc = ~m
        if o + 4 > e: return None
        o += 4
    if bc < 0 or o + bc > e: return None
    return o + bc
def _decode_memorypack_string_at(p, o, e):
    if o + 4 > e: return None
    m = struct.unpack_from("<i", p, o)[0]; c = o + 4
    if m in (-1,0): return c, ""
    if m > 0:
        bc = m * 2
        if c + bc > e: return None
        try: return c + bc, p[c:c+bc].decode("utf-16-le")
        except: return None
    bc = ~m
    if c + 4 + bc > e: return None
    cc = struct.unpack_from("<i", p, c)[0]; c += 4
    try: v = p[c:c+bc].decode("utf-8")
    except: return None
    if cc >= 0 and len(v) != cc: return None
    return c + bc, v
def _read_memorypack_vinyl(p, o, e):
    if o >= e: return None
    mc = p[o]; o += 1
    if mc == 255: return o
    if mc != 6 or o + 36 > e: return None
    vals = struct.unpack_from("<9f", p, o)
    if not all(math.isfinite(v) and abs(v) < 1e6 for v in vals): return None
    o += 36
    o = _read_memorypack_string(p, o, e)
    if o is None or o + 12 > e: return None
    return o + 12
def _read_memorypack_vinyl_list(p, o, e):
    if o + 4 > e: return None
    c = struct.unpack_from("<i", p, o)[0]; o += 4
    if c == -1: return o, 0
    if c < 0 or c > 2000: return None
    for _ in range(c):
        o = _read_memorypack_vinyl(p, o, e)
        if o is None: return None
    return o, c
def _read_memorypack_int_list(p, o, e):
    if o + 4 > e: return None
    c = struct.unpack_from("<i", p, o)[0]; o += 4
    if c == -1: return o
    if c < 0 or c > 1000 or o + c*4 > e: return None
    return o + c*4
def _read_memorypack_installed_body_kits(p, o, e):
    if o >= e: return None
    mc = p[o]; o += 1
    if mc == 255: return o
    if mc != 10 or o + 32 > e: return None
    o += 32; ts = o
    o = _read_memorypack_int_list(p, o, e)
    if o is None: o = _read_memorypack_string(p, ts, e)
    if o is None or o + 4 > e: return None
    return o + 4
def _read_memorypack_body_kit_colors(p, o, e):
    if o >= e: return None
    mc = p[o]; o += 1
    if mc == 255: return o
    if mc != 1 or o + 4 > e: return None
    c = struct.unpack_from("<i", p, o)[0]; o += 4
    if c == -1: return o
    if c < 0 or c > 128: return None
    for _ in range(c):
        if o >= e: return None
        im = p[o]; o += 1
        if im == 255: continue
        if im not in (2,3) or o + 12 > e: return None
        o += 12
    return o
def _read_memorypack_colors(p, o, e):
    if o >= e: return None
    mc = p[o]; o += 1
    if mc == 255: return o
    if mc != 8 or o + 32 > e: return None
    o += 32
    return _read_memorypack_body_kit_colors(p, o, e)
def _read_memorypack_bought_body_kits(p, o, e):
    if o >= e: return None
    mc = p[o]; o += 1
    if mc == 255: return o
    if mc != 10: return None
    for _ in range(10):
        o = _read_memorypack_int_list(p, o, e)
        if o is None: return None
    return o
def _extract_memorypack_style_fields(p, s, e, vo, ir):
    ist = s + 5
    ie = _read_memorypack_installed_body_kits(p, ist, e)
    if ie is None: return None
    cs = ie
    ce = _read_memorypack_colors(p, cs, e)
    if ce is None: return None
    ii = p.find(ir, ce, vo)
    if ii < 0: return None
    ien = ii + len(ir)
    bc = [o for o in range(ien, vo) if _read_memorypack_bought_body_kits(p, o, vo) == vo]
    if not bc: return None
    bs = max(bc)
    if not (ce < ii < ien < bs < vo): return None
    return {2: p[bs:vo], 3: p[cs:ce], 4: p[ien:bs], 5: p[ce:ii], 6: p[ist:ie]}
def _find_memorypack_car_instance(p, s, vo):
    strict = re.compile(r"^[A-Za-z]{2}\d{3,}_[A-Za-z]{2}\d{2,}_\d{2,}$")
    fb = None
    for o in range(s + 5, max(s + 5, vo - 3)):
        d = _decode_memorypack_string_at(p, o, vo)
        if d is None: continue
        e, t = d
        if not (8 <= len(t) <= 80 and t.count("_") >= 2 and any(c.isdigit() for c in t)): continue
        raw = p[o:e]
        if strict.fullmatch(t): return t, raw
        if fb is None and re.fullmatch(r"[A-Za-z0-9_-]+", t): fb = (t, raw)
    return fb
def _memorypack_car_offsets(p):
    if len(p) < 4: return None
    n = struct.unpack_from("<i", p, 0)[0]
    if n == 0: return []
    if n < 0 or n > 5000: return None
    ki = {int(c) for c in _load_car_names() if str(c).isdigit()}
    kn, bd = [], []
    for o in range(4, len(p) - 5):
        if p[o] != 9 or p[o+5] not in (10, 255): continue
        cid = struct.unpack_from("<i", p, o+1)[0]
        if 0 < cid <= 5000:
            bd.append((o, cid))
            if cid in ki: kn.append((o, cid))
    
    if len(kn) == n: return kn
    if len(bd) == n: return bd
    
    cf = []
    for o, cid in bd:
        ie = _read_memorypack_installed_body_kits(p, o+5, len(p))
        if ie is None: continue
        if _read_memorypack_colors(p, ie, len(p)) is None: continue
        cf.append((o, cid))
    
    if len(cf) == n: return cf
    
    # FALLBACKS
    if cf: return cf
    if kn: return kn
    if bd: return bd
    return None
def _parse_memorypack_cloud_vinyls(v, local_id):
    p = _decode_current_memorypack(v, local_id)
    if p is None: return None
    recs = _memorypack_car_offsets(p)
    if recs is None: return None
    out = []
    for i, (s, cid) in enumerate(recs):
        e = recs[i+1][0] if i+1 < len(recs) else len(p)
        m = None
        for o in range(s+5, max(s+5, e-7)):
            f = _read_memorypack_vinyl_list(p, o, e)
            if f is None: continue
            s2 = _read_memorypack_vinyl_list(p, f[0], e)
            if s2 is not None and s2[0] == e:
                c = (f[1], s2[1], o, f[0])
                if m is None or (c[0]+c[1], c[2]) > (m[0]+m[1], m[2]): m = c
        car = {"index": i, "id": cid, "vinyls": m[0] if m else -1, "window": m[1] if m else -1,
               "transferable": False, "fingerprint": hashlib.sha256(p[s:e]).hexdigest()}
        if m:
            inst = _find_memorypack_car_instance(p, s, m[2])
            if inst:
                iid, iraw = inst
                sf = _extract_memorypack_style_fields(p, s, e, m[2], iraw)
                car.update({"instance_id": iid, "car_id_raw": p[s+1:s+5], "instance_raw": iraw,
                            "vinyls_raw": p[m[2]:m[3]], "window_raw": p[m[3]:e],
                            "style_fields": sf, "style_transferable": sf is not None, "transferable": True})
        out.append(car)
    return out


# ───────────────── Air suspension patch ─────────────────
def _find_marker(f5):
    for i in range(len(f5) - 3):
        if f5[i] == 0x04 and f5[i + 3] == 0x05 and f5[i + 1] in (0, 1) and f5[i + 2] in (0, 1):
            return i
    return None


def _apply_air_fields(car):
    style = car.get("style_fields")
    if not isinstance(style, dict): raise ValueError("STYLE_UNAVAIL")
    if 5 not in style: raise ValueError("FIELD5_MISSING")
    f5 = bytearray(style[5])
    po = _find_marker(f5)
    if po is None: raise ValueError("POLICE_MARKER_MISSING")
    ao = po + 29
    if ao >= len(f5): raise ValueError(f"AIRSUS_OOB({ao}>={len(f5)})")
    if f5[ao] == 0x02:
        f5[ao + 1] = 0x01; f5[ao + 2] = 0x01
    elif f5[ao] in (0x00, 0xFF):
        f5 = bytearray(f5[:ao]) + bytearray([0x02, 0x01, 0x01]) + bytearray(f5[ao + 1:])
    else:
        raise ValueError(f"AIRSUS_BYTE_{f5[ao]:02x}")
    return bytes(f5)


def _encode_air_payload(car, local_id):
    if "car_id_raw" not in car or "instance_raw" not in car:
        raise ValueError("MISSING_CAR_ID_OR_INSTANCE")
    style = car.get("style_fields")
    if not isinstance(style, dict) or any(k not in style for k in range(2, 7)):
        raise ValueError("STYLE_SCHEMA_UNSUPPORTED")
    values = {0: bytes(car["car_id_raw"]), 1: bytes(car["instance_raw"]),
              2: bytes(style[2]), 3: bytes(style[3]), 4: bytes(style[4]),
              5: _apply_air_fields(car), 6: bytes(style[6])}
    fields = tuple(sorted(values.items()))
    ser = bytearray(struct.pack("<i", len(fields)))
    for k, f in fields:
        ser.extend(struct.pack("<Hi", k, len(f))); ser.extend(f)
    xk = _memorypack_xor_key(local_id)
    if brotli is None or not xk: raise ValueError("MEMORYPACK_UNAVAILABLE")
    packed = brotli.compress(bytes(ser))
    return base64.b64encode(bytes(b ^ xk[i % len(xk)] for i, b in enumerate(packed))).decode("ascii")


def air_is_unlocked(car):
    st = car.get("style_fields")
    if not isinstance(st, dict) or 5 not in st: return False
    f5 = st[5]; po = _find_marker(f5)
    if po is None: return False
    ao = po + 29
    return ao + 2 < len(f5) and f5[ao] == 0x02 and f5[ao + 1] == 1 and f5[ao + 2] == 1


# ───────────────── Network ─────────────────
async def _call_encrypted(session, fn, tok, lid, timeout=15):
    ep = _encrypt_value("{}", lid)
    if not ep: return False, None
    h = {"Authorization": f"Bearer {tok}", "Content-Type": "application/json"}
    try:
        async with session.post(f"{CPM2_API_BASE}/{fn}", json={"data": ep}, headers=h,
                                timeout=aiohttp.ClientTimeout(total=timeout), ssl=False) as r:
            try: b = await r.json(content_type=None)
            except Exception: return False, None
            if r.status != 200 or not isinstance(b, dict) or "result" not in b: return False, None
        res = b.get("result")
        if isinstance(res, str):
            try: res = json.loads(res)
            except Exception: pass
        return True, res
    except Exception:
        return False, None


async def _read_raw_cars(session, tok, lid):
    global _cars_function_name
    def _valid(v): return isinstance(v, dict) and v.get("code") == 1 and isinstance(v.get("data"), str) and bool(v.get("data"))
    names = ([_cars_function_name] if _cars_function_name else []) + [n for n in CARS_FUNCTION_CANDIDATES if n != _cars_function_name]
    for n in names:
        ok, v = await _call_encrypted(session, n, tok, lid)
        if ok and _valid(v):
            _cars_function_name = n
            return v
    return None


async def _save_car(session, tok, payload):
    global _save_car_function_name
    h = {"Authorization": f"Bearer {tok}", "Content-Type": "application/json"}
    names = ([_save_car_function_name] if _save_car_function_name else []) + [n for n in SAVE_CAR_FUNCTION_CANDIDATES if n != _save_car_function_name]
    last = None
    for fn in names:
        try:
            async with session.post(f"{CPM2_API_BASE}/{fn}", json={"data": payload}, headers=h,
                                    timeout=aiohttp.ClientTimeout(total=22), ssl=False) as r:
                text = await r.text()
                if r.status == 404: continue
                try: body = json.loads(text)
                except Exception: last = {"_raw": text[:200], "_status": r.status}; continue
                if r.status != 200 or not isinstance(body, dict) or "result" not in body:
                    last = {"_raw": text[:200], "_status": r.status}; continue
                res = body.get("result")
                if isinstance(res, str):
                    try:
                        p = json.loads(res)
                        if p is not None: res = p
                    except Exception: pass
                if _function_error_code(res) is not None:
                    last = res; continue
                _save_car_function_name = fn
                return True, res
        except Exception as ex:
            last = {"_exception": str(ex)}
    return False, last


async def _force_sync_garage(session, tok, lid):
    try:
        await _call_encrypted(session, "AreCarsDesynchronized26_1", tok, lid)
        await _call_encrypted(session, "SaveSlotsCollection26_1", tok, lid)
        await _call_encrypted(session, "GetAllCars26_2", tok, lid)
    except Exception as e:
        log.warning("force_sync_garage failed: %s", e)


async def _load_cars(session, tok, lid):
    raw = await _read_raw_cars(session, tok, lid)
    if raw is None: return None, "CARS_UNAVAILABLE"
    cars = _parse_memorypack_cloud_vinyls(raw, lid)
    if cars is None: return None, "VINYL_SCHEMA_UNSUPPORTED"
    return cars, ""


async def unlock_air_suspension(id_token, local_id, car_indices=None, progress_cb=None, session=None, verify=True):
    """
    Unlock air suspension on all cars (or only car_indices).
    Returns {"sent","verified","total","skipped","error","errors":[...]}.
    """
    out = {"sent": 0, "verified": 0, "total": 0, "skipped": 0, "error": "", "errors": []}
    own = session is None
    if own:
        session = aiohttp.ClientSession(connector=aiohttp.TCPConnector(ssl=False), timeout=aiohttp.ClientTimeout(total=60))
    try:
        async def _p(msg):
            if progress_cb:
                try: await progress_cb(msg)
                except Exception: pass

        await _p("Reading garage...")
        cars, err = await _load_cars(session, id_token, local_id)
        if err: out["error"] = err; return out
        eligible = [c for c in cars if c.get("transferable") and isinstance(c.get("style_fields"), dict)
                    and (car_indices is None or c.get("index") in car_indices)]
        out["total"] = len(eligible)
        if not eligible:
            out["error"] = "NO_ELIGIBLE_CARS"; return out

        sent_instances = []
        for n, car in enumerate(eligible, 1):
            try:
                payload = _encode_air_payload(car, local_id)
            except Exception as e:
                out["skipped"] += 1; out["errors"].append(f"{car.get('instance_id')}: {e}"); continue
            ok, res = await _save_car(session, id_token, payload)
            if ok:
                out["sent"] += 1; sent_instances.append(str(car.get("instance_id")))
            else:
                out["errors"].append(f"{car.get('instance_id')}: save rejected ({_function_error_code(res) or res})")
            await _p(f"Processed {n}/{len(eligible)}")
            await asyncio.sleep(0.08)

        if out["sent"] == 0:
            out["error"] = "NO_CARS_ACCEPTED"; return out

        await _p("Syncing garage...")
        await _force_sync_garage(session, id_token, local_id)

        if verify:
            for attempt in range(4):
                if attempt: await asyncio.sleep(attempt)
                after, err = await _load_cars(session, id_token, local_id)
                if err: continue
                ok_ids = {str(c.get("instance_id")) for c in after if air_is_unlocked(c)}
                out["verified"] = len([i for i in sent_instances if i in ok_ids])
                if out["verified"] == out["sent"]: break
        else:
            out["verified"] = out["sent"]
        return out
    except Exception as e:
        out["error"] = f"EXCEPTION: {e}"; return out
    finally:
        if own:
            await session.close()
