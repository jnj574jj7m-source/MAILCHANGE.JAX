#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
cpm2_rally.py — CPM2 Rally Coins Farmer (Python port of cpm2Rally.ts)
Self-contained: uses only aiohttp + PyCryptodome + brotli.
Drop-in module — does not modify any existing bot code.
"""

import asyncio
import base64
import json
import random
import time
from typing import Any, Callable, Optional

import aiohttp
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad
import brotli

# ─────────────────────────────────────────────────────────
#  Endpoints / constants (match aadi.py's prod config)
# ─────────────────────────────────────────────────────────
API_KEY    = "AIzaSyCQDz9rgjgmvmFkvVfmvr2-7fT4tfrzRRQ"
LOGIN_URL  = f"https://www.googleapis.com/identitytoolkit/v3/relyingparty/verifyPassword?key={API_KEY}"
VERSION    = "1.3.3.6"
UNITY_VER  = "2022.3.62f2"
USER_AGENT = "UnityPlayer/2022.3.62f2 (UnityWebRequest/1.0, libcurl/8.10.1-DEV)"
CLIENT_HASH = "F05A72840B40DC4FAADF539C5E38062527AE6422"

CF_BASE = "https://europe-west1-cpm-2-7cea1.cloudfunctions.net"
OG_BASE = "https://cpm-2.ogames.kz/api"

GET_COINS_URL              = f"{CF_BASE}/GetCoins26_1"
MASTER_STARTUP_URL         = f"{CF_BASE}/MasterMainStartup26_2"
OG_RALLY_TIMES_URL         = f"{OG_BASE}/progress-service/fb/v1/racing/rally/times-client"
OG_RALLY_UPDATE_URL        = f"{OG_BASE}/progress-service/fb/v1/racing/rally/update-client"
OG_RALLY_NEW_GAME_URL      = f"{OG_BASE}/progress-service/fb/v1/racing/rally/new-game"
CLOUD_RALLY_PROGRESS_URL   = f"{CF_BASE}/GetRallyTimes23_3"
CLOUD_RALLY_UPDATE_URL     = f"{CF_BASE}/SetRallyRacing23_3"

RALLY_MIN_GAP_SECONDS       = 91.0
RALLY_ENDPOINT_COOLDOWN_SEC = 300.0   # 5 min on code 297

# ─────────────────────────────────────────────────────────
#  Stage plans (verbatim from rally.js)
# ─────────────────────────────────────────────────────────
RALLY_PLAN_BEFORE = [
    {"LocationId":3,"TrajectoryId":0,"Time":150.227142},
    {"LocationId":3,"TrajectoryId":1,"Time":150.227142},
    {"LocationId":3,"TrajectoryId":2,"Time":150.227142},
    {"LocationId":0,"TrajectoryId":0,"Time":130.0045},
    {"LocationId":0,"TrajectoryId":1,"Time":130.0045},
    {"LocationId":0,"TrajectoryId":2,"Time":130.0045},
    {"LocationId":0,"TrajectoryId":3,"Time":130.0025},
    {"LocationId":0,"TrajectoryId":4,"Time":120.0025},
    {"LocationId":0,"TrajectoryId":5,"Time":111.0023},
    {"LocationId":0,"TrajectoryId":6,"Time":108.0033},
    {"LocationId":1,"TrajectoryId":0,"Time":126.262451},
    {"LocationId":1,"TrajectoryId":1,"Time":103.262451},
    {"LocationId":1,"TrajectoryId":2,"Time":153.473755},
    {"LocationId":1,"TrajectoryId":3,"Time":153.473755},
    {"LocationId":1,"TrajectoryId":4,"Time":113.473755},
    {"LocationId":1,"TrajectoryId":5,"Time":130.473755},
    {"LocationId":2,"TrajectoryId":0,"Time":120.8426},
    {"LocationId":2,"TrajectoryId":1,"Time":100.8426},
    {"LocationId":2,"TrajectoryId":2,"Time":90.8426},
    {"LocationId":2,"TrajectoryId":3,"Time":75.8426},
    {"LocationId":2,"TrajectoryId":4,"Time":75.8426},
    {"LocationId":2,"TrajectoryId":5,"Time":99.8426},
    {"LocationId":2,"TrajectoryId":6,"Time":99.8426},
    {"LocationId":4,"TrajectoryId":0,"Time":159.3728},
    {"LocationId":4,"TrajectoryId":1,"Time":120.3728},
    {"LocationId":4,"TrajectoryId":2,"Time":119.3728},
    {"LocationId":4,"TrajectoryId":3,"Time":119.3728},
    {"LocationId":5,"TrajectoryId":0,"Time":89.2005},
    {"LocationId":5,"TrajectoryId":1,"Time":89.0009},
    {"LocationId":5,"TrajectoryId":2,"Time":90.0135},
    {"LocationId":6,"TrajectoryId":0,"Time":134.0129},
    {"LocationId":6,"TrajectoryId":1,"Time":154.0129},
    {"LocationId":6,"TrajectoryId":2,"Time":124.0190},
    {"LocationId":6,"TrajectoryId":3,"Time":154.0290},
    {"LocationId":6,"TrajectoryId":4,"Time":134.0120},
]

RALLY_PLAN_AFTER = [
    {"LocationId":3,"TrajectoryId":0,"Time":150.227142},
    {"LocationId":3,"TrajectoryId":1,"Time":150.227142},
    {"LocationId":3,"TrajectoryId":2,"Time":130.227142},
    {"LocationId":0,"TrajectoryId":0,"Time":130.0045},
    {"LocationId":0,"TrajectoryId":1,"Time":136.0045},
    {"LocationId":0,"TrajectoryId":2,"Time":141.0325},
    {"LocationId":0,"TrajectoryId":3,"Time":111.0325},
    {"LocationId":0,"TrajectoryId":4,"Time":111.0815},
    {"LocationId":0,"TrajectoryId":5,"Time":118.0815},
    {"LocationId":0,"TrajectoryId":6,"Time":118.0815},
    {"LocationId":1,"TrajectoryId":0,"Time":126.262451},
    {"LocationId":1,"TrajectoryId":1,"Time":156.262451},
    {"LocationId":1,"TrajectoryId":2,"Time":149.26451},
    {"LocationId":1,"TrajectoryId":3,"Time":135.2651},
    {"LocationId":1,"TrajectoryId":4,"Time":193.2651},
    {"LocationId":1,"TrajectoryId":5,"Time":174.399},
    {"LocationId":2,"TrajectoryId":0,"Time":234.039},
    {"LocationId":2,"TrajectoryId":1,"Time":164.039},
    {"LocationId":2,"TrajectoryId":2,"Time":153.039},
    {"LocationId":2,"TrajectoryId":3,"Time":234.039},
    {"LocationId":2,"TrajectoryId":4,"Time":164.039},
    {"LocationId":2,"TrajectoryId":5,"Time":232.0319},
    {"LocationId":2,"TrajectoryId":6,"Time":287.011129},
    {"LocationId":4,"TrajectoryId":0,"Time":159.3728},
    {"LocationId":4,"TrajectoryId":1,"Time":174.728},
    {"LocationId":4,"TrajectoryId":2,"Time":153.728},
    {"LocationId":4,"TrajectoryId":3,"Time":192.728},
    {"LocationId":5,"TrajectoryId":0,"Time":90.728},
    {"LocationId":5,"TrajectoryId":1,"Time":91.728},
    {"LocationId":5,"TrajectoryId":2,"Time":88.328},
    {"LocationId":6,"TrajectoryId":0,"Time":132.328},
    {"LocationId":6,"TrajectoryId":1,"Time":148.328},
    {"LocationId":6,"TrajectoryId":2,"Time":132.328},
    {"LocationId":6,"TrajectoryId":3,"Time":150.1028},
    {"LocationId":6,"TrajectoryId":4,"Time":132.1028},
]

RALLY_PLANS = [RALLY_PLAN_BEFORE, RALLY_PLAN_AFTER]

# ─────────────────────────────────────────────────────────
#  Per-uid runtime state
# ─────────────────────────────────────────────────────────
_rally_locks: dict = {}
_rally_cooldowns: dict = {}
_rally_last_accepted: dict = {}
_rally_active_runs: set = set()

# ─────────────────────────────────────────────────────────
#  Crypto helpers (mirrors aadi.py's _ki/encrypt/decrypt)
# ─────────────────────────────────────────────────────────
def _ki(uid: str):
    first8 = uid[:8] if len(uid) >= 8 else uid.ljust(8, "0")
    return (first8 + "12345678").encode()[:16], (first8 + "01234567").encode()[:16]

def encrypt_payload(data, uid: str) -> str:
    key, iv = _ki(uid)
    s = json.dumps(data, separators=(",", ":")) if isinstance(data, (dict, list)) else str(data)
    return base64.b64encode(AES.new(key, AES.MODE_CBC, iv).encrypt(pad(s.encode(), 16))).decode()

def decrypt_payload(b64: str, uid: str) -> str:
    try:
        key, iv = _ki(uid)
        raw = AES.new(key, AES.MODE_CBC, iv).decrypt(base64.b64decode(b64))
        try:
            return unpad(raw, 16).decode()
        except Exception:
            p = raw[-1]
            return raw[:-p].decode() if p < 16 else raw.decode()
    except Exception:
        return ""

def _gen_device() -> str:
    return "".join(random.choices("0123456789abcdef", k=32))

def _game_session(proxy: Optional[str] = None, timeout: int = 90):
    return aiohttp.ClientSession(
        connector=aiohttp.TCPConnector(ssl=False, force_close=True, limit=500),
        proxy=proxy,
        timeout=aiohttp.ClientTimeout(total=timeout),
    )

def _rally_headers(token: str) -> dict:
    return {
        "Accept": "*/*", "Accept-Encoding": "gzip",
        "Content-Type": "application/json; charset=utf-8",
        "X-Firebase-Token": f"Bearer {token}",
        "X-Client-DeviceId": _gen_device(),
        "X-Client-Platform": "ANDROID",
        "X-Client-Version": VERSION,
        "User-Agent": USER_AGENT,
        "X-Unity-Version": UNITY_VER,
    }

def _cloud_headers(token: str) -> dict:
    return {
        "Accept": "*/*", "Accept-Encoding": "gzip",
        "Content-Type": "application/json; charset=utf-8",
        "Authorization": f"Bearer {token}",
        "X-Unity-Version": UNITY_VER,
        "User-Agent": USER_AGENT,
    }

# ─────────────────────────────────────────────────────────
#  Plan helpers
# ─────────────────────────────────────────────────────────
def get_rally_stage_plan(campaign: int = 0):
    base = RALLY_PLANS[0]
    plan = RALLY_PLANS[1 if campaign == 1 else 0]
    out = []
    for i, s in enumerate(plan):
        base_t = base[i]["Time"] if i < len(base) else s["Time"]
        out.append({
            "locationId": s["LocationId"],
            "trajectoryId": s["TrajectoryId"],
            "time": min(s["Time"], base_t),
        })
    return out

def vary_rally_time(time_val: float, attempt: int = 1) -> float:
    ranges = [
        (1.05, 1.85), (1.85, 2.85), (2.85, 4.00), (4.00, 5.30), (5.30, 6.80),
        (6.80, 8.50), (8.50, 10.50), (10.50, 13.00), (13.00, 16.00), (16.00, 20.00),
    ]
    idx = min(max(1, attempt) - 1, len(ranges) - 1)
    lo, hi = ranges[idx]
    delta = lo + random.random() * (hi - lo)
    return round(max(10.0, time_val - delta), 5)

def vary_rally_time_near_base(time_val: float, attempt: int = 1) -> float:
    offsets = [0, -2, -4, -1, 1, 0, -2, -4, -1, 1]
    off = offsets[min(max(attempt, 1), len(offsets)) - 1]
    return round(time_val + off, 6)

# ─────────────────────────────────────────────────────────
#  Wait / clock
# ─────────────────────────────────────────────────────────
async def wait_for_rally_race(
    seconds: float,
    on_wait: Optional[Callable[[int], Any]] = None,
    is_cancelled: Optional[Callable[[], bool]] = None,
):
    if not isinstance(seconds, (int, float)) or seconds <= 0:
        raise ValueError("Invalid rally race duration")
    deadline = time.monotonic() + float(seconds)
    while time.monotonic() < deadline:
        if is_cancelled and is_cancelled():
            return
        remaining = deadline - time.monotonic()
        if on_wait:
            try:
                on_wait(int(remaining + 0.999))
            except Exception:
                pass
        await asyncio.sleep(min(1.0, max(0.0, remaining)))

# ─────────────────────────────────────────────────────────
#  Auth + coins
# ─────────────────────────────────────────────────────────
async def login(email: str, password: str, proxy: Optional[str] = None) -> dict:
    try:
        async with _game_session(proxy, 25) as s:
            async with s.post(LOGIN_URL, headers={"Content-Type": "application/json"},
                              json={"email": email, "password": password, "returnSecureToken": True}) as r:
                if r.status == 200:
                    return await r.json()
                return {"error": f"HTTP {r.status}"}
    except Exception as e:
        return {"error": str(e)[:80]}

async def get_coins(session, token: str, uid: str, proxy: Optional[str] = None) -> Optional[int]:
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json; charset=utf-8",
        "X-Unity-Version": UNITY_VER,
        "User-Agent": USER_AGENT,
    }
    try:
        async with session.post(GET_COINS_URL, headers=headers, json={"data": None},
                                proxy=proxy, timeout=aiohttp.ClientTimeout(total=20)) as r:
            if r.status != 200:
                return None
            result = await r.json(content_type=None)
            if not isinstance(result, dict):
                return None
            res = result.get("result", result)
            if isinstance(res, dict) and "data" in res:
                dec = decrypt_payload(res["data"], uid)
                if dec:
                    try:
                        return int(dec)
                    except Exception:
                        pass
    except Exception:
        pass
    return None

# ─────────────────────────────────────────────────────────
#  Rally API
# ─────────────────────────────────────────────────────────
def _extract_result(body: Any) -> dict:
    if isinstance(body, dict):
        if isinstance(body.get("result"), dict):
            return body["result"]
        return body
    return {}

def _normalize_trajectories(data: Any) -> dict:
    if not isinstance(data, dict):
        return {}
    trajs = data.get("trajectories", {})
    if isinstance(trajs, list):
        normalized = {}
        for entry in trajs:
            if not isinstance(entry, dict):
                continue
            loc = entry.get("LocationId")
            traj = entry.get("TrajectoryId")
            if loc is None or traj is None:
                continue
            try:
                normalized[f"{int(loc)};{int(traj)}"] = entry
            except Exception:
                continue
        trajs = normalized
    if not isinstance(trajs, dict):
        return {}
    return trajs

async def get_rally_progress(session, token: str, uid: str, proxy: Optional[str] = None) -> Optional[dict]:
    """Try ogames times-client first, fall back to cloud GetRallyTimes23_3."""
    for url, headers, label in (
        (OG_RALLY_TIMES_URL, _rally_headers(token), "og"),
        (CLOUD_RALLY_PROGRESS_URL, _cloud_headers(token), "cloud"),
    ):
        try:
            async with session.post(url, headers=headers, json={"data": None},
                                    proxy=proxy, timeout=aiohttp.ClientTimeout(total=15)) as r:
                if r.status != 200:
                    continue
                body = await r.json(content_type=None)
                result = _extract_result(body)
                code = result.get("code")
                if code != 1:
                    continue
                data = result.get("data", result)
                if isinstance(data, str):
                    try:
                        data = json.loads(data)
                    except Exception:
                        continue
                if isinstance(data, dict) and isinstance(data.get("data"), dict) and "trajectories" not in data:
                    data = data["data"]
                if not isinstance(data, dict):
                    continue
                trajs = _normalize_trajectories(data)
                if not trajs:
                    continue
                return {**data, "trajectories": trajs, "_source": label}
        except Exception:
            continue
    return None

async def start_new_rally_campaign(session, token: str, proxy: Optional[str] = None) -> dict:
    try:
        async with session.post(OG_RALLY_NEW_GAME_URL, headers=_rally_headers(token),
                                json={"data": None}, proxy=proxy,
                                timeout=aiohttp.ClientTimeout(total=15)) as r:
            if r.status == 200:
                return await r.json(content_type=None)
    except Exception:
        pass
    return {"code": -1, "error": "new-game failed"}

async def claim_rally_stage(session, token: str, uid: str, loc: int, traj: int,
                            time_val: float, proxy: Optional[str] = None) -> dict:
    """Try ogames update-client; fall back to cloud SetRallyRacing23_3."""
    payload_str = json.dumps({
        "LocationId": int(loc),
        "TrajectoryId": int(traj),
        "Time": float(time_val),
    }, separators=(",", ":"))
    body = {"data": payload_str}

    # Attempt 1: ogames update-client
    try:
        async with session.post(OG_RALLY_UPDATE_URL, headers=_rally_headers(token),
                                json=body, proxy=proxy,
                                timeout=aiohttp.ClientTimeout(total=15)) as r:
            if r.status == 200:
                j = await r.json(content_type=None)
                res = _extract_result(j)
                if res.get("code") is not None:
                    return res
    except Exception:
        pass

    # Attempt 2: cloud SetRallyRacing23_3
    try:
        async with session.post(CLOUD_RALLY_UPDATE_URL, headers=_cloud_headers(token),
                                json=body, proxy=proxy,
                                timeout=aiohttp.ClientTimeout(total=15)) as r:
            if r.status == 200:
                j = await r.json(content_type=None)
                return _extract_result(j)
    except Exception:
        pass

    return {"code": -1, "error": "claim failed"}

# ─────────────────────────────────────────────────────────
#  Main farmer
# ─────────────────────────────────────────────────────────
async def farm_rally_coins(
    email: str,
    password: str,
    *,
    location_id: Optional[int] = None,
    trajectory_id: Optional[int] = None,
    time_val: Optional[float] = None,
    campaign: Optional[int] = None,
    auto_all: bool = True,
    vary_time: bool = True,
    progress_cb: Optional[Callable[[str, int], Any]] = None,
    is_cancelled: Optional[Callable[[], bool]] = None,
    proxy: Optional[str] = None,
    get_proxy: Optional[Callable[[], Any]] = None,
) -> dict:
    """
    Farm rally coins. Returns dict:
      { success, message, data: { added, claimedCount, alreadyClaimedCount,
                                   totalStages, campaign, newCampaignStarted } }
    """
    if get_proxy is None and proxy is None:
        async def _default_proxy():
            return None
        get_proxy = _default_proxy

    async def _px():
        if get_proxy is not None:
            return await get_proxy()
        return proxy

    async def _cb(status: str, pct: int):
        if progress_cb:
            try:
                await progress_cb(status, pct)
            except Exception:
                pass

    # ── Auth
    await _cb("Logging in...", 5)
    lg = await login(email, password, proxy=await _px())
    if not lg or "idToken" not in lg:
        return {"success": False, "message": "Login failed.",
                "data": {"added": 0, "claimedCount": 0, "totalStages": 0}}

    token, uid = lg["idToken"], lg["localId"]

    if uid in _rally_active_runs:
        return {"success": False, "message": "A rally run is already in progress for this account.",
                "data": {"added": 0, "claimedCount": 0, "totalStages": 0}}
    _rally_active_runs.add(uid)

    try:
        cd = _rally_cooldowns.get(uid, 0) - time.time()
        if cd > 0:
            return {"success": False,
                    "message": f"Rally endpoint pause active. Retry in {int(cd // 60) + 1} min.",
                    "data": {"added": 0, "claimedCount": 0, "totalStages": 0, "code": 297}}

        async with _game_session(await _px()) as session:
            before = await get_coins(session, token, uid, proxy=await _px())
            if before is None:
                return {"success": False, "message": "Could not read coin balance before farming.",
                        "data": {"added": 0, "claimedCount": 0, "totalStages": 0}}

            # ── Single-stage mode
            if location_id is not None and trajectory_id is not None:
                loc, traj = int(location_id), int(trajectory_id)
                progress = await get_rally_progress(session, token, uid, proxy=await _px())
                trajs = (progress or {}).get("trajectories", {}) if progress else {}
                tinfo = trajs.get(f"{loc};{traj}", {})
                pb = tinfo.get("PersonalBest")
                pb_val = float(pb) if pb and float(pb) > 0 else None
                base = min(time_val, pb_val) if (time_val and pb_val) else (time_val or pb_val or 120.0)
                req_time = vary_rally_time(base, 1) if vary_time else base
                if pb_val and req_time >= pb_val:
                    req_time = round(pb_val - (1.05 + random.random() * 1.5), 5)

                last_acc = _rally_last_accepted.get(uid, 0)
                if last_acc:
                    gap = (RALLY_MIN_GAP_SECONDS + random.random() * 2.5) - (time.time() - last_acc)
                    if gap > 0:
                        await _cb(f"[{loc},{traj}] waiting {int(gap)}s", 30)
                        await wait_for_rally_race(gap, lambda rem: _schedule_cb(_cb, f"[{loc},{traj}] waiting ({rem}s)", 30), is_cancelled)
                        if is_cancelled and is_cancelled():
                            return {"success": False, "cancelled": True,
                                    "message": "Cancelled.", "data": {"added": 0}}

                res = await claim_rally_stage(session, token, uid, loc, traj, req_time, proxy=await _px())
                code = res.get("code")
                if code == 1:
                    _rally_last_accepted[uid] = time.time()
                    after = await get_coins(session, token, uid, proxy=await _px())
                    added = max(0, (after or before) - before)
                    return {"success": added > 0,
                            "message": f"Stage {loc};{traj} completed (+{added} coins)." if added > 0
                                       else "Stage accepted, but coin balance unchanged.",
                            "data": {"added": added, "claimedCount": 1, "totalStages": 1,
                                     "code": 1, "locationId": loc, "trajectoryId": traj}}
                if code == 297:
                    _rally_cooldowns[uid] = time.time() + RALLY_ENDPOINT_COOLDOWN_SEC
                    return {"success": False, "message": "Rally endpoint paused (297). Retry in 5 min.",
                            "data": {"added": 0, "code": 297}}
                return {"success": False, "message": f"Stage {loc};{traj} rejected (code {code}).",
                        "data": {"added": 0, "code": code}}

            # ── Campaign mode
            await _cb("Reading progress...", 8)
            progress = await get_rally_progress(session, token, uid, proxy=await _px())
            if not progress or not progress.get("trajectories"):
                return {"success": False,
                        "message": "Could not read rally progress from server.",
                        "data": {"added": 0, "claimedCount": 0, "totalStages": 0}}

            trajectories = progress["trajectories"]
            if campaign is None:
                ng = progress.get("ngCountAllTime", progress.get("ngCount", 0)) or 0
                try:
                    ng = int(ng)
                except Exception:
                    ng = 0
                campaign = 1 if ng > 0 else 0

            stages = get_rally_stage_plan(int(campaign))
            total_stages = len(stages)

            added = 0
            claimed = 0
            already = 0
            failures = []
            balance_before_stage = before
            consecutive_fails = 0
            MAX_CONSEC_FAILS = 3
            hit_rate_limit = False
            rate_pauses = 0
            MAX_RATE_PAUSES = 2

            for idx, stage in enumerate(stages, 1):
                if is_cancelled and is_cancelled():
                    break
                loc = stage["locationId"]; traj = stage["trajectoryId"]; tbase = stage["time"]
                key = f"{loc};{traj}"
                tinfo = trajectories.get(key, {}) or {}
                if int(tinfo.get("RallyTier", 0) or 0) == 3:
                    already += 1
                    await _cb(f"[{loc},{traj}] already complete", min(95, idx * 100 // total_stages))
                    continue

                pb = tinfo.get("PersonalBest")
                pb_val = float(pb) if pb and float(pb) > 0 else None
                target = min(tbase, pb_val) if pb_val else tbase
                req_time = vary_rally_time(target, 1)
                if pb_val and req_time >= pb_val:
                    req_time = round(pb_val - (0.5 + random.random() * 0.8), 5)

                pct = min(95, idx * 100 // total_stages)

                # 91s gap since last accepted
                last_acc = _rally_last_accepted.get(uid, 0)
                if last_acc:
                    gap = (RALLY_MIN_GAP_SECONDS + random.random() * 2.5) - (time.time() - last_acc)
                    if gap > 0:
                        await _cb(f"[{loc},{traj}] waiting {int(gap)}s", pct)
                        await wait_for_rally_race(gap, None, is_cancelled)
                        if is_cancelled and is_cancelled():
                            break

                await _cb(f"[{loc},{traj}] submitting ({req_time}s)", pct)
                res = await claim_rally_stage(session, token, uid, loc, traj, req_time, proxy=await _px())
                code = res.get("code")

                if code == 1:
                    _rally_last_accepted[uid] = time.time()
                    claimed += 1
                    consecutive_fails = 0
                    stage_bal = await get_coins(session, token, uid, proxy=await _px())
                    if stage_bal is not None and stage_bal > balance_before_stage:
                        added += stage_bal - balance_before_stage
                        balance_before_stage = stage_bal
                elif code == 297 and rate_pauses < MAX_RATE_PAUSES:
                    rate_pauses += 1
                    hit_rate_limit = True
                    retry = RALLY_ENDPOINT_COOLDOWN_SEC
                    await _cb(f"[{loc},{traj}] 297 pause, waiting {int(retry)}s", pct)
                    await wait_for_rally_race(retry, None, is_cancelled)
                    if is_cancelled and is_cancelled():
                        break
                    _rally_cooldowns[uid] = time.time() + RALLY_ENDPOINT_COOLDOWN_SEC
                    continue
                elif code == 298:
                    failures.append({"locationId": loc, "trajectoryId": traj, "code": 298})
                    await _cb(f"[{loc},{traj}] 298 locked", pct)
                    break
                elif code == 335:
                    failures.append({"locationId": loc, "trajectoryId": traj, "code": 335})
                    await _cb(f"[{loc},{traj}] 335 too early", pct)
                    consecutive_fails += 1
                    if not auto_all or consecutive_fails >= MAX_CONSEC_FAILS:
                        break
                else:
                    failures.append({"locationId": loc, "trajectoryId": traj, "code": code})
                    await _cb(f"[{loc},{traj}] code {code}", pct)
                    consecutive_fails += 1
                    if not auto_all or consecutive_fails >= MAX_CONSEC_FAILS:
                        break

            # ── New campaign detection
            new_campaign_started = False
            if not is_cancelled or not is_cancelled():
                if claimed + already == total_stages and not failures:
                    cur = await get_rally_progress(session, token, uid, proxy=await _px())
                    if cur and cur.get("ngAvailable") in (1, True):
                        started = await start_new_rally_campaign(session, token, proxy=await _px())
                        new_campaign_started = started.get("code") == 1

            # ── Chain second campaign (New Game+) if started and auto_all ──
            if new_campaign_started and auto_all and not (is_cancelled and is_cancelled()):
                await _cb("New Game+ started — farming 35 more stages...", 50)
                _lg2 = await login(email, password, proxy=await _px())
                if _lg2 and "idToken" in _lg2:
                    token = _lg2["idToken"]
                    uid = _lg2["localId"]
                _prog2 = await get_rally_progress(session, token, uid, proxy=await _px())
                if _prog2 and _prog2.get("trajectories"):
                    _trajs2 = _prog2["trajectories"]
                    _stages2 = get_rally_stage_plan(1)
                    _cf2 = 0
                    _rp2 = 0
                    for _i, _st in enumerate(_stages2, 1):
                        if is_cancelled and is_cancelled():
                            break
                        _loc = _st["locationId"]; _traj = _st["trajectoryId"]; _tb = _st["time"]
                        _key = f"{_loc};{_traj}"
                        _ti = _trajs2.get(_key, {}) or {}
                        if int(_ti.get("RallyTier", 0) or 0) == 3:
                            already += 1
                            continue
                        _pb = _ti.get("PersonalBest")
                        _pbv = float(_pb) if _pb and float(_pb) > 0 else None
                        _tgt = min(_tb, _pbv) if _pbv else _tb
                        _rt = vary_rally_time(_tgt, 1)
                        if _pbv and _rt >= _pbv:
                            _rt = round(_pbv - (0.5 + random.random() * 0.8), 5)
                        _pct = min(95, 50 + _i * 45 // max(1, len(_stages2)))
                        _la = _rally_last_accepted.get(uid, 0)
                        if _la:
                            _gap = (RALLY_MIN_GAP_SECONDS + random.random() * 2.5) - (time.time() - _la)
                            if _gap > 0:
                                await _cb(f"[NG+ {_loc},{_traj}] waiting {int(_gap)}s", _pct)
                                await wait_for_rally_race(_gap, None, is_cancelled)
                                if is_cancelled and is_cancelled():
                                    break
                        await _cb(f"[NG+ {_loc},{_traj}] submitting", _pct)
                        _r = await claim_rally_stage(session, token, uid, _loc, _traj, _rt, proxy=await _px())
                        _c = _r.get("code")
                        if _c == 1:
                            _rally_last_accepted[uid] = time.time()
                            claimed += 1
                            _cf2 = 0
                            _sb = await get_coins(session, token, uid, proxy=await _px())
                            if _sb is not None and _sb > balance_before_stage:
                                added += _sb - balance_before_stage
                                balance_before_stage = _sb
                        elif _c == 297 and _rp2 < 2:
                            _rp2 += 1
                            hit_rate_limit = True
                            await wait_for_rally_race(RALLY_ENDPOINT_COOLDOWN_SEC, None, is_cancelled)
                            _rally_cooldowns[uid] = time.time() + RALLY_ENDPOINT_COOLDOWN_SEC
                            continue
                        elif _c == 298:
                            failures.append({"locationId": _loc, "trajectoryId": _traj, "code": 298})
                            break
                        elif _c == 335:
                            failures.append({"locationId": _loc, "trajectoryId": _traj, "code": 335})
                            _cf2 += 1
                            if _cf2 >= 3:
                                break
                        else:
                            failures.append({"locationId": _loc, "trajectoryId": _traj, "code": _c})
                            _cf2 += 1
                            if _cf2 >= 3:
                                break

            after = await get_coins(session, token, uid, proxy=await _px())
            final_added = max(0, (after if after is not None else before) - before)

            if final_added > 0:
                msg = f"<b>Rally Coins Farmed!</b>\n\nEarned: <b>+{final_added:,} coins</b>\nStages: <b>{claimed}</b>"
                if failures:
                    msg += f"\nFailed stages: {len(failures)} (first {failures[0]['locationId']};{failures[0]['trajectoryId']})"
                return {"success": True, "message": msg,
                        "data": {"added": final_added, "claimedCount": claimed,
                                 "alreadyClaimedCount": already, "totalStages": total_stages,
                                 "campaign": int(campaign), "newCampaignStarted": new_campaign_started,
                                 "rateLimited": hit_rate_limit, "stageFailures": failures}}
            if new_campaign_started:
                return {"success": True,
                        "message": "🏁 New rally campaign started. Run again to farm it.",
                        "data": {"added": 0, "claimedCount": claimed, "totalStages": total_stages,
                                 "campaign": int(campaign), "newCampaignStarted": True}}
            if already >= total_stages:
                return {"success": True,
                        "message": f"All {total_stages} rally stages already completed (Tier 3).",
                        "data": {"added": 0, "claimedCount": 0, "alreadyClaimedCount": already,
                                 "totalStages": total_stages, "campaign": int(campaign)}}
            if hit_rate_limit:
                return {"success": False, "message": "Rally endpoint rate-limited (297). Retry later.",
                        "data": {"added": 0, "claimedCount": claimed, "totalStages": total_stages, "code": 297}}
            return {"success": False,
                    "message": f"No rally coins claimed. Accepted: {claimed}/{total_stages}. Failures: {len(failures)}.",
                    "data": {"added": 0, "claimedCount": claimed, "alreadyClaimedCount": already,
                             "totalStages": total_stages, "campaign": int(campaign),
                             "stageFailures": failures}}
    finally:
        _rally_active_runs.discard(uid)

# Tiny helper to schedule async callback from sync context
def _schedule_cb(cb, *args):
    try:
        asyncio.create_task(cb(*args))
    except Exception:
        pass