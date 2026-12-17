#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os, sys, json, base64, random, time, asyncio, logging, datetime, struct, string, warnings, math, hashlib, re
from pathlib import Path
from functools import lru_cache
from contextvars import ContextVar, Token
from typing import Dict, List, Optional, Any
from concurrent.futures import ThreadPoolExecutor

import aiohttp, requests, urllib3
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, filters, ContextTypes
from telegram import error as telegram_error
from telegram.error import RetryAfter
try:
    from Crypto.Cipher import AES
except ModuleNotFoundError:
    import subprocess
    subprocess.check_call([sys.executable, "-m", "pip", "install", "--quiet", "pycryptodome==3.21.0"])
    from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad
try:
    import libsql_experimental as libsql
except ModuleNotFoundError:
    try:
        import subprocess
        subprocess.check_call([sys.executable, "-m", "pip", "install", "--quiet", "libsql-experimental"])
        import libsql_experimental as libsql
    except Exception:
        libsql = None
import brotli

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
warnings.filterwarnings("ignore")

# ─────────────────────────────────────────────────────────
#  CONFIG (AADI BRAND)
# ─────────────────────────────────────────────────────────
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

BOT_TOKEN = os.getenv("BOT_TOKEN", "8609276795:AAGRIVqx-kHmnCbFY0XTNj3clKK3DtHe9Mc").strip()

_env_admins = os.getenv("7212602902", "")
if _env_admins:
    ADMIN_IDS = [int(x.strip()) for x in _env_admins.split(",") if x.strip().isdigit()]
else:
    ADMIN_IDS = [7212602902]

# Turso Cloud DB (optional: leave empty to use Mock DB)
TURSO_URL   = os.getenv("TURSO_URL", "libsql://jaxooocpm-mmmmmmhgghh.aws-ap-south-1.turso.io").strip()
TURSO_TOKEN = os.getenv("TURSO_TOKEN", "eyJhbGciOiJFZERTQSIsInR5cCI6IkpXVCJ9.eyJhIjoicnciLCJleHAiOjE3OTc2NTA2NTAsImlhdCI6MTc5NzA0NTg1MCwiaWQiOiIwMWEyNjg0Ni1mZDAxLTdmNjMtYTFlMi1hMjZkZGU1OGUxNTIiLCJraWQiOiJrVDU3eUVSNkxDTnhVVE9oTC1zSF93Q3JrOE9FcF9sLV94Q1IwZHhLbHJvIiwicmlkIjoiODUyM2ZkZWUtOTZlOC00ZTQ1LWI3MGQtMDY1MzQwOTY3OWJiIn0.s1eIufIWDInNBLH2b85eSEUdM6UOvA4TtiWu2r3o9bicMagbNq4iwOACzrTRX0Xgq_nGLXNVzT9Y_R-xIRpUBA").strip()

# PROXY CONFIG (Webshare Frankfurt HTTP Proxy)
PROXY_TYPE  = os.getenv("PROXY_TYPE", "http").strip().lower()
PROXY_USER  = os.getenv("PROXY_USER", "gjdwiuwq").strip()
PROXY_PASS  = os.getenv("PROXY_PASS", "6kptj4d07mkf").strip()
PROXY_HOST  = os.getenv("PROXY_HOST", "64.137.10.153:5803").strip()

# ═══ Sub-admin permission system ═══
ADMIN_PERMISSIONS = {
    "add_user":        "👤 Add User",
    "remove_user":     "🗑 Del User",
    "give_trial":      "💊 Trial",
    "extend_sub":      "📅 Ext Sub",
    "stats":           "📊 Stats",
    "users":           "👥 Users",
    "track_users":     "🎯 Track",
    "usage":           "📈 Usage",
    "reset_usage":     "💰 Reset Use",
    "broadcast":       "📢 Broadcast",
    "maintenance":     "🔧 Maint",
    "set_welcome":     "👋 Welcome",
    "upload_donors":   "📂 Up Donors",
    "upload_car_db":   "📤 Up Car DB",
    "car_stock":       "🚗 Car Stock",
    "check_donors":    "🔍 Chk Donors",
    "max_donor":       "💉 Max Donor",
    "farm_all":        "🌾 Farm All",
    "view_logs":       "📋 Logs",
    "add_admin":       "➕ Add Admin",
    "view_admins":     "👁 Sub-Admins",
    "manage_features": "🎛 User Perms",
    "menu_control":    "⚙️ Menu Ctrl",
}

FEATURE_CATEGORIES = {
    "account": ("🏠 Main Menu", ["create_account", "bulk_inject"]),
    "shop":    ("🛒 Shop",    ["shop", "drag_racing", "daily_coins", "inject_money", "king_rank", "13k_king"]),
    "cars":    ("🚗 Cars",    ["car_transfer", "vynils_transfer", "unlock_slots", "car_config"]),
    "vip":     ("💎 VIP",     ["vip_unlock", "vip_police", "vip_air", "vip_bodykits"]),
    "farming": ("🌾 Farming", ["auto_farm", "rally_farm", "farm_all_parallel"]),
}

LIFETIME_EXPIRY = 4102444800  # 2100-01-01 (no expiry)
FEAT_PAGE_SIZE = 8

ALL_FEATURES = [
    "shop", "create_account", "bulk_inject", "car_config",
    "drag_racing", "daily_coins", "inject_money", "king_rank",
    "13k_king", "auto_farm", "vynils_transfer", "car_transfer",
    "vip_unlock", "vip_police", "vip_air", "vip_bodykits",
    "rally_farm", "farm_all_parallel", "unlock_slots"
]
FEATURE_CATEGORIES["shop"] = (FEATURE_CATEGORIES["shop"][0], [f for f in FEATURE_CATEGORIES["shop"][1] if f != "shop"])
ALL_FEATURES = list(dict.fromkeys(ALL_FEATURES))
_seen_feat = set()
for _k, (_lbl, _fl) in list(FEATURE_CATEGORIES.items()):
    FEATURE_CATEGORIES[_k] = (_lbl, [f for f in dict.fromkeys(_fl) if not (f in _seen_feat or _seen_feat.add(f))])
_cat_used = {f for _, fl in FEATURE_CATEGORIES.values() for f in fl} | {"shop"}
_cat_left = [f for f in ALL_FEATURES if f not in _cat_used]
if _cat_left:
    FEATURE_CATEGORIES["other"] = ("📦 Other", _cat_left)

HIDDEN_FEATURES = {"shop"}   # master flag no longer toggled manually; Shop shows if any shop item is enabled
SHOP_MENU_FEATURES = ["drag_racing", "daily_coins", "inject_money", "king_rank", "13k_king", "auto_farm",
                      "vynils_transfer", "car_transfer", "vip_unlock", "vip_police", "vip_air", "vip_bodykits",
                      "rally_farm", "farm_all_parallel", "unlock_slots", "car_config"]

def _feature_category(feat):
    for key, (_, fl) in FEATURE_CATEGORIES.items():
        if feat in fl: return key
    return None
# Turso Cloud DB (optional: leave empty to use Mock DB)
TURSO_URL   = os.getenv("TURSO_URL", "libsql://jaxooocpm-mmmmmmhgghh.aws-ap-south-1.turso.io").strip()
TURSO_TOKEN = os.getenv("TURSO_TOKEN", "eyJhbGciOiJFZERTQSIsInR5cCI6IkpXVCJ9.eyJhIjoicnciLCJleHAiOjE3OTc2NTA2NTAsImlhdCI6MTc5NzA0NTg1MCwiaWQiOiIwMWEyNjg0Ni1mZDAxLTdmNjMtYTFlMi1hMjZkZGU1OGUxNTIiLCJraWQiOiJrVDU3eUVSNkxDTnhVVE9oTC1zSF93Q3JrOE9FcF9sLV94Q1IwZHhLbHJvIiwicmlkIjoiODUyM2ZkZWUtOTZlOC00ZTQ1LWI3MGQtMDY1MzQwOTY3OWJiIn0.s1eIufIWDInNBLH2b85eSEUdM6UOvA4TtiWu2r3o9bicMagbNq4iwOACzrTRX0Xgq_nGLXNVzT9Y_R-xIRpUBA").strip()

# PROXY CONFIG (Webshare Frankfurt HTTP Proxy)
PROXY_TYPE  = os.getenv("PROXY_TYPE", "http").strip().lower()
PROXY_USER  = os.getenv("PROXY_USER", "gjdwiuwq").strip()
PROXY_PASS  = os.getenv("PROXY_PASS", "6kptj4d07mkf").strip()
PROXY_HOST  = os.getenv("PROXY_HOST", "64.137.10.153:5803").strip()
# PROXY CONFIG (HTTP or SOCKS5 proxy)
PROXY_TYPE  = os.getenv("http", "http").strip().lower()
PROXY_USER  = os.getenv("fcymibtc", "").strip()
PROXY_PASS  = os.getenv("usq6xcjhmnhb", "").strip()
PROXY_HOST  = os.getenv("45.38.107.97", "198.46.161.42:5092").strip()

# CPM2 CONFIG
API_KEY        = "AIzaSyCQDz9rgjgmvmFkvVfmvr2-7fT4tfrzRRQ"
LOGIN_URL      = f"https://www.googleapis.com/identitytoolkit/v3/relyingparty/verifyPassword?key={API_KEY}"
REFRESH_URL    = f"https://securetoken.googleapis.com/v1/token?key={API_KEY}"
VERSION        = "1.3.3.6"
UNITY_VER      = "2022.3.62f2"
USER_AGENT     = "UnityPlayer/2022.3.62f2 (UnityWebRequest/1.0, libcurl/8.10.1-DEV)"
CLIENT_HASH    = "F05A72840B40DC4FAADF539C5E38062527AE6422"
CF_BASE = "https://europe-west1-cpm-2-7cea1.cloudfunctions.net"
CPM2_API_BASE = CF_BASE  # alias used by car transfer functions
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
DRAG_URL = f"{OG_BASE}/progress-service/fb/v1/racing/drag/update-client"
SLOT_PURCHASE_URL  = f"{CF_BASE}/PurchaseInAppItem26_2"
CIRCUIT_TOKEN_URL  = f"{OG_BASE}/progress-service/fb/v1/racing/circuit/token-client"
CIRCUIT_UPDATE_URL = f"{OG_BASE}/progress-service/fb/v1/racing/circuit/update-client"

# TRANSFER CONFIGS
CPM1_API_KEY = "AIzaSyBW1ZbMiUeDZHYUO2bY8Bfnf5rRgrQGPTM"
CPM1_DATABASE_URL = "https://carparkingmultiplayer-dc1d2.firebaseio.com"
CPM1_API_BASE = "https://us-central1-carparkingmultiplayer-dc1d2.cloudfunctions.net"
CPM1_CARS_FUNCTION = "GetAllCars2"
CPM1_FALLBACK_BASES = ("https://europe-west1-cp-multiplayer.cloudfunctions.net", "https://us-central1-cp-multiplayer.cloudfunctions.net")
CPM2_CARS_FUNCTION_CANDIDATES = ("GetAllCars26_2", "GetAllCars26_1", "GetAllCars25_1", "GetAllCars23_1", "GetAllCars22_1", "GetAllCars21_1", "GetAllCars20_2")
CPM2_SAVE_CAR_FUNCTION_CANDIDATES = ("SaveCar26_1", "SaveCar25_1", "SaveCar24_1", "SaveCar23_1", "SaveCar22_1")
CPM2_MASTER_STARTUP_CANDIDATES = ("MasterMainStartup26_2", "MasterMainStartup25_1", "MasterMainStartup23_1")
CPM2_SAVE_CAR_FUNCTION = CPM2_SAVE_CAR_FUNCTION_CANDIDATES[0]
CPM2_MASTER_STARTUP_FUNCTION = CPM2_MASTER_STARTUP_CANDIDATES[0]

# Live endpoint names (auto-detected at startup by resolve_cpm2_endpoints(); defaults = newest available)
EP_GET_ALL_CARS = "GetAllCars26_2"
EP_SAVE_CAR = "SaveCar26_1"
EP_MASTER_STARTUP = "MasterMainStartup26_2"

# CREATOR CONFIG
C2_API_KEY     = API_KEY
C2_FB_SIGNUP   = f'https://identitytoolkit.googleapis.com/v1/accounts:signUp?key={C2_API_KEY}'
C2_CF_BASE     = CF_BASE
C2_VERSION     = '1.3.2.3'
C2_OG_BASE     = OG_BASE
C2_OG_KEY      = '320b93f3e7f4410aa52ce24da363ad04'
C2_BUNDLE      = 'com.olzhas.carparking.multyplayer2'

DRAG_WAIT_SEC       = 120  
DRAG_COUNT          = 36
MAX_BATCH_LIMIT     = 50
MAX_SLOTS           = 22
CREATE_COOLDOWN_SEC = 3600

GLOBAL_EXECUTOR = ThreadPoolExecutor(max_workers=200)
TIERS = [("⚡ 1.6K · 12m", 6), ("🎯 2.8K · 20m", 10), ("💎 4.2K · 30m", 15), ("💠 5.6K · 40m", 20), ("👑 8.4K · 60m", 30), ("🏆 10K+ · 72m", 36)]

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
logger = logging.getLogger("aadi_bot")
try:
    import car_transfer as _ct_mod
    _CT_OK = True
except Exception as _e:
    _ct_mod = None
    _CT_OK = False
    logger.warning(f"car_transfer not loaded: {_e}")

# ── Rally module (new) ──
try:
    from cpm2_rally import farm_rally_coins as _farm_rally_coins
    _RALLY_OK = True
except Exception as _e:
    _farm_rally_coins = None
    _RALLY_OK = False
    logger.warning(f"cpm2_rally not loaded: {_e}")


# ── Air Suspension module (ported from working reference) ──
try:
    from air_suspension import unlock_air_suspension as _unlock_air_suspension
    _AIR_OK = True
except Exception as _e:
    _unlock_air_suspension = None
    _AIR_OK = False
    logger.warning(f"air_suspension not loaded: {_e}")


# GLOBAL VARS FOR TRANSFER
_cars_function_name: str | None = None
_cars_function_lock = asyncio.Lock()
_balance_http_session: ContextVar[aiohttp.ClientSession | None] = ContextVar("balance_http_session", default=None)

# ─────────────────────────────────────────────────────────
#  DATABASE (MOCK IF TURSO EMPTY)
# ─────────────────────────────────────────────────────────
MOCK_DB = {}

def get_db_connection():
    if not TURSO_URL or not TURSO_TOKEN: return None
    try: return libsql.connect(database=TURSO_URL, auth_token=TURSO_TOKEN)
    except: return None

def init_db():
    if not TURSO_URL: 
        logger.info("[DB] Turso empty. Using Mock DB (All users get VIP for now).")
        return
    try:
        conn = get_db_connection()
        if conn:
            conn.execute("CREATE TABLE IF NOT EXISTS users (user_id TEXT PRIMARY KEY, plan TEXT, expiry INTEGER, daily_used INTEGER, create_used INTEGER, last_reset TEXT, last_create_time INTEGER)")
            try:
                conn.execute("CREATE TABLE IF NOT EXISTS sub_admins (user_id TEXT PRIMARY KEY, permissions TEXT, added_by TEXT, added_at INTEGER)")
            except Exception as _e:
                logger.warning(f"[DB] sub_admins table: {_e}")
            try:
                conn.execute("CREATE TABLE IF NOT EXISTS user_features (user_id TEXT PRIMARY KEY, features TEXT)")
            except Exception as _e:
                logger.warning(f"[DB] user_features table: {_e}")
            conn.commit()
    except Exception as e: logger.error(f"[DB] Init failed: {e}")

def _sync_get_user_data(uid: int) -> dict:
    uid_str, today = str(uid), datetime.date.today().isoformat()
    if not TURSO_URL: return MOCK_DB.get(uid_str, {"plan": "1m", "expiry": int(time.time()) + 999999, "daily_used": 0, "create_used": 0, "last_reset": today, "last_create_time": 0})
    conn = get_db_connection()
    if not conn: return {"plan": "none", "expiry": 0, "daily_used": 0, "create_used": 0, "last_reset": today, "last_create_time": 0}
    try:
        row = conn.execute("SELECT * FROM users WHERE user_id = ?", (uid_str,)).fetchone()
        if not row:
            conn.execute("INSERT INTO users VALUES (?, 'none', 0, 0, 0, ?, 0)", (uid_str, today))
            conn.commit()
            return {"plan": "none", "expiry": 0, "daily_used": 0, "create_used": 0, "last_reset": today, "last_create_time": 0}
        _lct = row[6] if len(row) > 6 else 0
        if not isinstance(_lct, (int, float)):
            try: _lct = int(_lct)
            except (TypeError, ValueError): _lct = 0
        _cu = row[4] if isinstance(row[4], int) else 0
        _lr = row[5] if isinstance(row[5], str) else today
        data = {"plan": row[1], "expiry": row[2], "daily_used": row[3], "create_used": _cu, "last_reset": _lr, "last_create_time": int(_lct)}
        if data["last_reset"] != today:
            conn.execute("UPDATE users SET daily_used = 0, create_used = 0, last_reset = ? WHERE user_id = ?", (today, uid_str))
            conn.commit()
            data.update({"daily_used": 0, "create_used": 0, "last_reset": today})
        return data
    except: return {"plan": "none", "expiry": 0, "daily_used": 0, "create_used": 0, "last_reset": today, "last_create_time": 0}

def _sync_check_subscription(uid: int) -> dict:
    if uid in ADMIN_IDS or not TURSO_URL:
        return {"active": True, "plan": "ADMIN", "limit": 99999, "used": 0, "left": 99999, "create_left": 99999}
    try:
        conn = get_db_connection()
        if conn and conn.execute("SELECT 1 FROM sub_admins WHERE user_id = ?", (str(uid),)).fetchone():
            return {"active": True, "plan": "ADMIN", "limit": 99999, "used": 0, "left": 99999, "create_left": 99999}
    except Exception: pass
    data = _sync_get_user_data(uid)
    plan, expiry = data.get("plan", "none"), data.get("expiry", 0)
    if plan == "none" or time.time() > expiry: return {"active": False, "plan": "none", "limit": 0, "used": 0, "left": 0, "create_left": 0, "expiry": 0, "features": []}
    limit = {"1w": 200, "1m": 500, "3m": 1000}.get(plan, 0)
    feats = _sync_get_user_features(uid)
    return {"active": True, "plan": plan, "limit": limit, "used": data["daily_used"], "left": max(0, limit - data["daily_used"]), "create_left": max(0, limit - data["create_used"]), "expiry": expiry, "features": feats}

def _sync_add_limit_usage(uid: int, count: int = 1):
    if uid in ADMIN_IDS or not TURSO_URL: return
    conn = get_db_connection()
    if conn:
        try: conn.execute("UPDATE users SET daily_used = daily_used + ? WHERE user_id = ?", (count, str(uid))); conn.commit()
        except: pass

def _sync_add_create_usage(uid: int, count: int = 1):
    if uid in ADMIN_IDS or not TURSO_URL: return
    conn = get_db_connection()
    if conn:
        try: conn.execute("UPDATE users SET create_used = create_used + ? WHERE user_id = ?", (count, str(uid))); conn.commit()
        except: pass

def _sync_get_user_features(uid: int) -> list:
    global_hidden = _load_global_hidden()
    if uid in ADMIN_IDS: 
        return ALL_FEATURES
    conn = get_db_connection()
    user_feats = ALL_FEATURES
    if conn:
        try:
            row = conn.execute("SELECT features FROM user_features WHERE user_id = ?", (str(uid),)).fetchone()
            if row and row[0]:
                user_feats = json.loads(row[0])
        except: pass
    
    return [f for f in user_feats if f not in global_hidden]

async def get_user_data(uid: int) -> dict: return await asyncio.to_thread(_sync_get_user_data, uid)
async def check_subscription(uid: int) -> dict: return await asyncio.to_thread(_sync_check_subscription, uid)
async def add_limit_usage(uid: int, count: int = 1): await asyncio.to_thread(_sync_add_limit_usage, uid, count)
async def add_create_usage(uid: int, count: int = 1): await asyncio.to_thread(_sync_add_create_usage, uid, count)

async def user_has_feature(uid: int, feat: str) -> bool:
    sub = await check_subscription(uid)
    return bool(sub.get("active")) and feat in sub.get("features", ALL_FEATURES)

_DENIED_TXT = "❌ <b>Access Denied</b>\n\nYou don't have permission to use this feature."

def _sync_get_user_features_raw(uid: int) -> list:
    conn = get_db_connection()
    feats = list(ALL_FEATURES)
    if conn:
        try:
            row = conn.execute("SELECT features FROM user_features WHERE user_id = ?", (str(uid),)).fetchone()
            if row and row[0]:
                feats = json.loads(row[0])
        except Exception: pass
    return feats

def _sync_set_user_features(uid: int, feats: list):
    conn = get_db_connection()
    if not conn: return
    try:
        conn.execute("INSERT OR REPLACE INTO user_features (user_id, features) VALUES (?, ?)", (str(uid), json.dumps(feats)))
        conn.commit()
    except Exception as e:
        logger.error(f"set_user_features: {e}")

async def get_user_features(uid: int) -> list: return await asyncio.to_thread(_sync_get_user_features_raw, uid)
async def set_user_features(uid: int, feats: list): await asyncio.to_thread(_sync_set_user_features, uid, feats)

async def update_create_time(uid: int):
    if not TURSO_URL: return
    def _update():
        conn = get_db_connection()
        if conn:
            try: conn.execute("UPDATE users SET last_create_time = ? WHERE user_id = ?", (int(time.time()), str(uid))); conn.commit()
            except: pass
    await asyncio.to_thread(_update)

# ═══════════════════════════════════════════════════════════
#  SUB-ADMIN MANAGEMENT
# ═══════════════════════════════════════════════════════════
def _sync_load_sub_admins() -> dict:
    conn = get_db_connection()
    if not conn: return {}
    try:
        rows = conn.execute("SELECT user_id, permissions, added_by, added_at FROM sub_admins").fetchall()
        result = {}
        for r in rows:
            try: perms = json.loads(r[1]) if r[1] else []
            except: perms = []
            result[str(r[0])] = {"permissions": perms, "added_by": r[2], "added_at": r[3]}
        return result
    except: return {}

def _sync_save_sub_admin(target_uid, permissions, added_by) -> bool:
    conn = get_db_connection()
    if not conn: return False
    try:
        existing = conn.execute("SELECT user_id FROM sub_admins WHERE user_id = ?", (str(target_uid),)).fetchone()
        if existing:
            conn.execute("UPDATE sub_admins SET permissions = ? WHERE user_id = ?", (json.dumps(permissions), str(target_uid)))
        else:
            conn.execute("INSERT INTO sub_admins (user_id, permissions, added_by, added_at) VALUES (?, ?, ?, ?)", (str(target_uid), json.dumps(permissions), str(added_by), int(time.time())))
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"save_sub_admin: {e}"); return False

def _sync_remove_sub_admin(target_uid) -> bool:
    conn = get_db_connection()
    if not conn: return False
    try:
        conn.execute("DELETE FROM sub_admins WHERE user_id = ?", (str(target_uid),))
        conn.commit(); return True
    except: return False

def _sync_get_admin_perms(uid):
    if uid in ADMIN_IDS:
        return list(ADMIN_PERMISSIONS.keys())
    conn = get_db_connection()
    if not conn: return None
    try:
        row = conn.execute("SELECT permissions FROM sub_admins WHERE user_id = ?", (str(uid),)).fetchone()
        if not row: return None
        try: return json.loads(row[0]) if row[0] else []
        except: return []
    except: return None

async def load_sub_admins(): return await asyncio.to_thread(_sync_load_sub_admins)
async def save_sub_admin(target_uid, perms, added_by): return await asyncio.to_thread(_sync_save_sub_admin, target_uid, perms, added_by)
async def remove_sub_admin(target_uid): return await asyncio.to_thread(_sync_remove_sub_admin, target_uid)
async def get_admin_perms(uid): return await asyncio.to_thread(_sync_get_admin_perms, uid)

async def is_admin_with_perm(uid, perm):
    if uid in ADMIN_IDS: return True
    perms = await get_admin_perms(uid)
    return bool(perms and perm in perms)

async def is_any_admin(uid):
    if uid in ADMIN_IDS: return True
    perms = await get_admin_perms(uid)
    return bool(perms)

async def _build_menu_control_kb(uid):
    global_hidden = _load_global_hidden()
    items = ALL_FEATURES
    btns = []
    for f in items:
        icon = "❌" if f in global_hidden else "✅"
        label = f.replace("_", " ").title()[:12]
        btns.append(InlineKeyboardButton(f"{icon} {label}", callback_data=f"admin_toggle_menu_{f}"))
    if len(btns) % 2 != 0:
        btns.append(InlineKeyboardButton("🔙 Back", callback_data="admin_panel"))
        kb = [btns[i:i+2] for i in range(0, len(btns), 2)]
    else:
        kb = [btns[i:i+2] for i in range(0, len(btns), 2)]
        kb.append([InlineKeyboardButton("🔙 Back", callback_data="admin_panel"), InlineKeyboardButton("🔄 Refresh", callback_data="admin_menu_control")])
    return InlineKeyboardMarkup(kb)

async def _build_user_editor_kb(target_uid, open_cat=None, feats=None, dirty=False):
    if feats is None:
        feats = await get_user_features(target_uid)
    user = await get_user_data(target_uid)
    plan = str(user.get("plan", "none")).upper()
    expiry = user.get("expiry", 0)
    now = int(time.time())
    days_left = max(0, (expiry - now) // 86400) if expiry > now else 0
    left_txt = "♾ Lifetime" if _is_lifetime(expiry) else f"{days_left} days left"
    inactive = (str(user.get("plan", "none")).lower() == "none") or expiry <= now

    kb = []
    status = f"👤 User: {target_uid}\n📦 Plan: {plan} ({left_txt})\n"
    if inactive:
        status += "\n⚠️ No active subscription - user will see nothing until a plan is added (➕ Add Time).\n"
    if dirty:
        status += "\n📝 Unsaved changes - press 💾 Save to apply.\n"
    status += "\n▶️ tap name = expand features\n✅/❌ button = whole category ON/OFF"
    kb.append([InlineKeyboardButton(f"📦 Plan: {plan} | {left_txt}", callback_data="admin_ignore")])

    for key, (label, flist) in FEATURE_CATEGORIES.items():
        on = sum(1 for f in flist if f in feats)
        is_open = (key == open_cat)
        arrow = "🔽" if is_open else "▶️"
        state = "✅" if on == len(flist) else ("❌" if on == 0 else "🟡")
        flag = "0" if on == len(flist) else "1"      # full -> turn whole category OFF, else turn ON
        kb.append([
            InlineKeyboardButton(f"{arrow} {label} ({on}/{len(flist)})", callback_data=f"admin_cat_{target_uid}|{'-' if is_open else key}"),
            InlineKeyboardButton(f"{state} {'ON' if on == len(flist) else ('OFF' if on == 0 else 'PART')}", callback_data=f"admin_catall_{target_uid}|{key}|{flag}"),
        ])
        if is_open:
            row = []
            for f in flist:
                icon = "✅" if f in feats else "❌"
                row.append(InlineKeyboardButton(f"{icon} {f.replace('_', ' ').title()}", callback_data=f"admin_toggle_feat_{target_uid}|{f}"))
                if len(row) == 2:
                    kb.append(row); row = []
            if row: kb.append(row)

    save_label = "💾 Save ●" if dirty else "💾 Save"
    kb.append([InlineKeyboardButton(save_label, callback_data=f"admin_feat_save_{target_uid}"),
               InlineKeyboardButton("↩️ Discard", callback_data=f"admin_feat_discard_{target_uid}")])
    kb.append([
        InlineKeyboardButton("🎁 Give Sub", callback_data=f"admin_fsub_{target_uid}"),
        InlineKeyboardButton("➕ Add Time", callback_data=f"admin_add_time_{target_uid}")
    ])
    kb.append([
        InlineKeyboardButton("🔄 Reset Use", callback_data=f"admin_reset_usage_{target_uid}"),
        InlineKeyboardButton("🔙 Back", callback_data="admin_manage_features")
    ])
    return InlineKeyboardMarkup(kb), status

async def _feat_draft_get(context, target_id, reset=False):
    target_id = int(target_id)
    d = context.user_data.get('feat_draft') if context is not None else None
    if reset or not d or d.get('uid') != target_id:
        orig = await get_user_features(target_id)
        d = {'uid': target_id, 'feats': list(orig), 'orig': list(orig)}
        if context is not None: context.user_data['feat_draft'] = d
    return d

async def _fsub_apply(context, target, unit, amount=None):
    """Create/replace subscription for target with the CURRENT DRAFT features. Returns (ok, msg)."""
    d = await _feat_draft_get(context, target)
    feats = [f for f in d['feats'] if f in ALL_FEATURES]
    if not feats:
        return False, "❌ No feature selected. Turn on at least one feature first."
    if unit == "life":
        days, expiry_ts, label = 36500, LIFETIME_EXPIRY, "Lifetime ♾"
    else:
        days = amount * {"d": 1, "mo": 30, "y": 365}[unit]
        expiry_ts = int(time.time()) + days * 86400
        nm = {"d": "day", "mo": "month", "y": "year"}[unit]
        label = f"{amount} {nm}{'s' if amount != 1 else ''}"
    plan = "3m" if unit == "life" else _plan_for_days(days)
    ok = _admin_db_add_user(int(target), plan, days, expiry_ts)
    if not ok:
        return False, "❌ Failed to create subscription (DB error)."
    await set_user_features(int(target), feats)
    saved = await get_user_features(int(target))
    d['orig'] = list(feats)
    d['feats'] = list(feats)
    if set(saved) != set(feats):
        return False, "⚠️ Subscription created but feature save could not be verified."
    exp_txt = "Never" if unit == "life" else datetime.datetime.fromtimestamp(expiry_ts).strftime('%d %b %Y')
    cats = [lbl for k, (lbl, fl) in FEATURE_CATEGORIES.items() if any(f in feats for f in fl)]
    return True, f"✅ Subscription given\n⏳ {label}  (expires {exp_txt})\n📦 Features: {len(feats)} ({', '.join(cats)})"

async def _show_user_editor(query, target_uid, open_cat="__keep__", context=None, reset=False, note=""):
    d = await _feat_draft_get(context, target_uid, reset=reset)
    if open_cat == "__keep__": open_cat = d.get("open")
    else: d["open"] = open_cat
    dirty = set(d['feats']) != set(d['orig'])
    kb, status = await _build_user_editor_kb(int(target_uid), open_cat, d['feats'], dirty)
    if note: status = note + "\n\n" + status
    await safe_edit(query, f"🎛 <b>Edit Permissions</b>\n\n<code>{status}</code>", reply_markup=kb, parse_mode="HTML")


async def _build_admin_panel_kb(uid):
    # Admin Panel Grid (2-Column)
    perms = await get_admin_perms(uid) or []
    hidden = _load_admin_menu_config().get("hidden", [])
    
    def has(p):
        if p == "menu_control": return p in perms
        return p in perms and p not in hidden

    all_buttons = [
        ("add_user", "👤 Add User", "admin_add_user"),
        ("remove_user", "🗑 Del User", "admin_remove_user"),
        ("give_trial", "💊 Trial", "admin_give_trial"),
        ("extend_sub", "📅 Ext Sub", "admin_extend_sub"),
        ("stats", "📊 Stats", "admin_stats"),
        ("users", "👥 Users", "admin_users"),
        ("track_users", "🎯 Track", "admin_track"),
        ("usage", "📈 Usage", "admin_usage"),
        ("reset_usage", "💰 Reset Use", "admin_topup"),
        ("broadcast", "📢 Broadcast", "admin_broadcast"),
        ("maintenance", "🔧 Maint", "admin_maintenance"),
        ("set_welcome", "👋 Welcome", "admin_set_welcome"),
        ("upload_donors", "📂 Up Donors", "admin_upload_donors"),
        ("upload_car_db", "📤 Up Car DB", "admin_upload_car_db"),
        ("car_stock", "🚗 Car Stock", "admin_car_stock"),
        ("check_donors", "🔍 Chk Donors", "admin_check_donors"),
        ("max_donor", "💉 Max Donor", "admin_max_donor"),
        ("add_admin", "➕ Add Admin", "admin_add_admin"),
        ("view_admins", "👁 Sub-Admins", "admin_view_admins"),
        ("manage_features", "🎛 User Perms", "admin_manage_features"),
        ("menu_control", "⚙️ Menu Ctrl", "admin_menu_control")
    ]

    valid_buttons = []
    for perm_key, label, callback in all_buttons:
        if has(perm_key):
            valid_buttons.append(InlineKeyboardButton(label, callback_data=callback))

    # Strict 2-column grid
    if len(valid_buttons) % 2 != 0:
        valid_buttons.append(InlineKeyboardButton("🔙 Back", callback_data="main_menu"))
        rows = [valid_buttons[i:i+2] for i in range(0, len(valid_buttons), 2)]
    else:
        rows = [valid_buttons[i:i+2] for i in range(0, len(valid_buttons), 2)]
        rows.append([InlineKeyboardButton("🔙 Back", callback_data="main_menu"), InlineKeyboardButton("🔄 Refresh", callback_data="admin_panel")])

    return InlineKeyboardMarkup(rows)

async def _build_perm_kb(target_uid):
    admins = await load_sub_admins()
    perms = admins.get(str(target_uid), {}).get("permissions", [])
    kb = []
    items = list(ADMIN_PERMISSIONS.items())
    for i in range(0, len(items), 2):
        row = []
        for key, label in items[i:i+2]:
            icon = "✅" if key in perms else "⬜"
            row.append(InlineKeyboardButton(f"{icon} {label}", callback_data=f"admin_perm_tg_{target_uid}|{key}"))
        kb.append(row)
    kb.append([
        InlineKeyboardButton("🗑 Del Admin", callback_data=f"admin_del_admin_{target_uid}"),
        InlineKeyboardButton("🔙 Back", callback_data="admin_view_admins")
    ])
    return InlineKeyboardMarkup(kb)

async def _show_perm_manager(query, target_uid):
    if int(target_uid) in ADMIN_IDS:
        return await safe_edit(query, f"⚠️ <code>{target_uid}</code> is a permanent admin.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="admin_view_admins")]]), parse_mode="HTML")
    admins = await load_sub_admins()
    if str(target_uid) not in admins:
        return await safe_edit(query, f"❌ Sub-admin <code>{target_uid}</code> not found.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="admin_view_admins")]]), parse_mode="HTML")
    perms = admins[str(target_uid)].get("permissions", [])
    kb = await _build_perm_kb(target_uid)
    text = (f"🔐 <b>Permission Manager</b>\n"
            f"👤 Sub-Admin: <code>{target_uid}</code>\n"
            f"✅ Enabled: {len(perms)}/{len(ADMIN_PERMISSIONS)}\n\n"
            f"Tap any button to toggle:")
    await safe_edit(query, text, reply_markup=kb, parse_mode="HTML")

async def _show_admin_list(query, admin_uid, msg=None):
    can_edit = await is_admin_with_perm(admin_uid, "add_admin")
    admins = await load_sub_admins()
    if not admins:
        text = "👁 <b>Sub-Admins</b>\n\nNo sub-admins yet.\nUse ➕ Add Admin to create one."
        return await safe_edit(query, text, reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="admin_panel")]]), parse_mode="HTML")
    lines = []
    if msg: lines.append(f"{msg}\n")
    lines.append(f"👁 <b>Sub-Admins</b> ({len(admins)})\n")
    for uid_str, info in admins.items():
        p = info.get("permissions", [])
        lines.append(f"👤 <code>{uid_str}</code> — {len(p)}/{len(ADMIN_PERMISSIONS)} perms")
    kb_rows = []
    if can_edit:
        for uid_str in admins:
            kb_rows.append([
                InlineKeyboardButton(f"⚙️ {uid_str}", callback_data=f"admin_manage_{uid_str}"),
                InlineKeyboardButton("🗑 Del", callback_data=f"admin_del_admin_{uid_str}"),
            ])
        kb_rows.append([InlineKeyboardButton("➕ Add Admin", callback_data="admin_add_admin"), InlineKeyboardButton("🔙 Back", callback_data="admin_panel")])
    else:
        kb_rows.append([InlineKeyboardButton("🔙 Back", callback_data="admin_panel"), InlineKeyboardButton("🔄 Refresh", callback_data="admin_view_admins")])
    text = "\n".join(lines)
    if len(text) > 4000: text = text[:3990] + "..."
    await safe_edit(query, text, reply_markup=InlineKeyboardMarkup(kb_rows), parse_mode="HTML")

# ─────────────────────────────────────────────────────────
#  UTILS & PROXY
# ─────────────────────────────────────────────────────────
def _build_proxy_url() -> str:
    host = (PROXY_HOST or "").strip()
    if not host:
        return ""
    scheme = "socks5" if PROXY_TYPE in ("socks5", "socks5h") else "http"
    if PROXY_USER or PROXY_PASS:
        return f"{scheme}://{PROXY_USER}:{PROXY_PASS}@{host}"
    return f"{scheme}://{host}"

def get_new_proxy_session():
    proxy_url = _build_proxy_url()
    local_session = requests.Session()
    if proxy_url:
        local_session.proxies = {"http": proxy_url, "https": proxy_url}
    local_session.headers.update({"Connection": "close"})
    return local_session, proxy_url

async def get_async_proxy():
    url = _build_proxy_url()
    return url if url else None

def _ki(uid: str):
    first8 = uid[:8] if len(uid) >= 8 else uid.ljust(8, "0")
    return (first8 + "12345678").encode()[:16], (first8 + "01234567").encode()[:16]

def encrypt_data(data, user_id: str) -> str:
    key, iv = _ki(user_id)
    s = json.dumps(data, separators=(",", ":")) if isinstance(data, (dict, list)) else str(data)
    return base64.b64encode(AES.new(key, AES.MODE_CBC, iv).encrypt(pad(s.encode(), 16))).decode()

def decrypt_data(b64: str, user_id: str) -> str:
    try:
        key, iv = _ki(user_id)
        raw = AES.new(key, AES.MODE_CBC, iv).decrypt(base64.b64decode(b64))
        try: return unpad(raw, 16).decode()
        except Exception:
            p = raw[-1]
            return raw[:-p].decode() if p < 16 else raw.decode()
    except: return ""

def encode_drag(uid: str, c: int, cup: int, m: int) -> str:
    key, iv = _ki(uid)
    return base64.b64encode(AES.new(key, AES.MODE_CBC, iv).encrypt(pad(f"{c},{cup},{m}".encode(), 16))).decode()

def gen_device_id() -> str: return "".join(random.choices("0123456789abcdef", k=32))

def _game_session(proxy_url: Optional[str] = None, timeout: int = 90):
    client_timeout = aiohttp.ClientTimeout(total=timeout)
    if proxy_url and proxy_url.startswith("socks5"):
        from aiohttp_socks import ProxyConnector
        connector = ProxyConnector.from_url(proxy_url, ssl=False)
        return aiohttp.ClientSession(connector=connector, timeout=client_timeout)
    return aiohttp.ClientSession(connector=aiohttp.TCPConnector(ssl=False, force_close=True, limit=1000), proxy=proxy_url, timeout=client_timeout)

# ─────────────────────────────────────────────────────────
#  INJECT & WARMUP (SINGLE ACCOUNT)
# ─────────────────────────────────────────────────────────
async def login(email, password, proxy=None):
    try:
        async with _game_session(proxy, 25) as s:
            async with s.post(LOGIN_URL, headers={"Content-Type": "application/json"}, json={"email": email, "password": password, "returnSecureToken": True}) as r:
                if r.status == 200: return await r.json()
                return {"error": f"HTTP {r.status}"}
    except Exception as e: return {"error": str(e)[:80]}

async def refresh_id_token(refresh_token, proxy=None):
    if not refresh_token: return None
    try:
        async with _game_session(proxy, 20) as s:
            async with s.post(REFRESH_URL, headers={"Content-Type": "application/x-www-form-urlencoded"}, data=f"grant_type=refresh_token&refresh_token={refresh_token}") as r:
                if r.status == 200:
                    j = await r.json(content_type=None)
                    return j.get("id_token"), j.get("refresh_token")
    except: pass
    return None

async def get_coins(id_token, uid, proxy=None):
    try:
        async with _game_session(proxy, 20) as s:
            async with s.post(GET_COINS_URL, headers={"Authorization": f"Bearer {id_token}", "Content-Type": "application/json"}, json={"data": None}) as r:
                if r.status == 200:
                    res = (await r.json(content_type=None)).get("result", {})
                    if isinstance(res, dict) and "data" in res: return int(decrypt_data(res["data"], uid))
    except: pass
    return None

async def fire_drag(session, id_token, uid, c, cup, m):
    h = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {id_token}",
        "X-Firebase-Token": f"Bearer {id_token}",
        "X-Client-Platform": "ANDROID",
        "X-Client-Version": VERSION,
        "X-Client-DeviceId": gen_device_id(),
        "Accept": "application/json",
        "User-Agent": USER_AGENT
    }
    payload = encode_drag(uid, c, cup, m)
    try:
        async with session.post(DRAG_URL, headers=h, json={"data": payload}, timeout=15) as r:
            if r.status == 200:
                j = await r.json(content_type=None)
                code = j.get("code") if isinstance(j, dict) else None
                reward = 0
                # Decrypt reward if code is 1 and data exists
                if code == 1 and isinstance(j, dict) and j.get("data"):
                    try:
                        dec = decrypt_data(j["data"], uid)
                        reward = int(dec.strip())
                    except: pass
                return code, reward
            return r.status, 0
    except Exception as e:
        return None, 0

async def get_config(proxy=None):
    try:
        async with _game_session(proxy, 15) as s:
            async with s.get(CONFIG_URL, headers={"X-Unity-Version": UNITY_VER}) as r: await r.read()
    except: pass

async def session_start(id_token, device_id, proxy=None):
    h = {"X-Firebase-Token": f"Bearer {id_token}", "X-Client-Platform": "ANDROID", "X-Client-Version": VERSION, "X-Client-DeviceId": device_id, "X-Unity-Version": UNITY_VER}
    try:
        async with _game_session(proxy, 20) as s:
            async with s.post(SESSION_START_URL, headers=h, json={}) as r: await r.read()
    except: pass

async def session_extend(id_token, device_id, proxy=None):
    h = {"X-Firebase-Token": f"Bearer {id_token}", "X-Client-Platform": "ANDROID", "X-Client-Version": VERSION, "X-Client-DeviceId": device_id, "X-Unity-Version": UNITY_VER}
    try:
        async with _game_session(proxy, 20) as s:
            async with s.post(SESSION_EXTEND_URL, headers=h, json={}) as r: await r.read()
    except: pass

async def master_startup(id_token, proxy=None):
    h = {"Authorization": f"Bearer {id_token}", "Content-Type": "application/json", "X-Unity-Version": UNITY_VER, "User-Agent": USER_AGENT}
    try:
        async with _game_session(proxy, 30) as s:
            async with s.post(MASTER_STARTUP_URL, headers=h, json={"data": "1"}) as r: await r.read()
    except: pass

async def send_rating_update(id_token, uid, proxy=None):
    rating = {"cars": 19, "run": 99999, "time": 86400, "car_fix": 99999, "car_collided": 99999, "car_exchange": 99999, "car_trade": 99999, "car_wash": 99999, "slicer_cut": 99999, "drift_max": 99999, "drift": 99999, "race_win": 3627, "taxi": 99999, "levels": 79, "gifts": 99999, "fuel": 99999, "offroad": 99999, "speed_banner": 99999, "reactions": 99999, "police": 99999, "real_estate": 99999, "t_distance": 96350, "treasure": 99999, "block_post": 99999, "push_ups": 99999, "burnt_tire": 99999, "passanger_distance": 99999, "cargo": 0, "delivery": 0, "battlepass": {"daily": {"finished": [0, 1, 2]}}}
    h = {"X-Firebase-Token": id_token, "Content-Type": "application/json", "X-Unity-Version": UNITY_VER, "User-Agent": USER_AGENT, "X-Client-Hash": CLIENT_HASH, "X-Client-Platform": "ANDROID", "X-Client-Version": VERSION, "X-Client-DeviceId": gen_device_id()}
    try:
        async with _game_session(proxy, 30) as s:
            async with s.post(RATING_UPDATE_URL, headers=h, json={"data": encrypt_data(rating, uid)}) as r: await r.read()
    except: pass

async def parallel_warmup(id_token, proxy=None):
    h = {"Authorization": f"Bearer {id_token}", "X-Unity-Version": UNITY_VER, "User-Agent": USER_AGENT}
    async def _call(url, payload):
        try:
            async with _game_session(proxy, 15) as s:
                async with s.post(url, headers=h, json={"data": payload}) as r: await r.read()
        except: pass
    await asyncio.gather(_call(GET_REWARDS_URL, ""), _call(GET_OFFERS_URL, '{"version":"1.3.3.6","platform":"android"}'), _call(GET_EVENTS_URL, '{"Dev":false,"Version":"1.3.3.6","Platform":"Android"}'), return_exceptions=True)

async def claim_daily_coins(id_token: str, uid: str, proxy: Optional[str] = None) -> dict:
    """
    Fast Daily Coins claim (matches reference bot GetRewards direct claim).
    Claims daily rewards instantly without running the 1.5-hour drag race.
    """
    headers = {
        "Authorization": f"Bearer {id_token}",
        "Content-Type": "application/json",
        "X-Unity-Version": UNITY_VER,
        "User-Agent": USER_AGENT,
    }
    # Step 1: Update daily battlepass rating
    try:
        rating = {"battlepass": {"daily": {"finished": [0, 1, 2]}}}
        rh = {
            "X-Firebase-Token": id_token,
            "Content-Type": "application/json",
            "X-Unity-Version": UNITY_VER,
            "User-Agent": USER_AGENT,
            "X-Client-Platform": "ANDROID",
            "X-Client-Version": VERSION,
            "X-Client-DeviceId": gen_device_id(),
            "X-Client-Hash": CLIENT_HASH,
        }
        async with _game_session(proxy, 15) as s:
            await s.post(RATING_UPDATE_URL, headers=rh, json={"data": encrypt_data(rating, uid)}, timeout=15)
    except Exception:
        pass

    # Step 2: Call GetRewards
    try:
        async with _game_session(proxy, 20) as s:
            await s.post(GET_REWARDS_URL, headers=headers, json={"data": encrypt_data("", uid)}, timeout=20)
    except Exception as e:
        logger.warning(f"claim_daily_coins GetRewards: {e}")

    await asyncio.sleep(1.0)
    coins = await get_coins(id_token, uid, proxy=proxy)
    return {"success": True, "coins": coins}

async def inject_one(email, password, drag_count=36, progress_cb=None, uid=None):
    await asyncio.sleep(random.uniform(0.5, 1.5))
    proxy = await get_async_proxy()
    lg = await login(email, password, proxy=proxy)
    if not lg or "idToken" not in lg: return {"success": False, "error": "login failed"}
    id_token, local_id, refresh_token, device_id = lg["idToken"], lg["localId"], lg.get("refreshToken"), gen_device_id()

    await get_config(proxy); await session_start(id_token, device_id, proxy)
    await asyncio.sleep(2); await master_startup(id_token, proxy); await asyncio.sleep(5)
    await session_extend(id_token, device_id, proxy); await send_rating_update(id_token, local_id, proxy)
    await asyncio.sleep(2); await parallel_warmup(id_token, proxy); await asyncio.sleep(2)

    coins_before = await get_coins(id_token, local_id, proxy) or 0
    combos = [(c, cup, m) for cup in (1, 2, 3) for c in range(6) for m in range(2)]
    random.shuffle(combos)
    hit = already = fail = 0
    
    for i, (c, cup, m) in enumerate(combos[:drag_count], 1):
        if uid and JOB_CANCEL_FLAGS.get(uid):
            return {"success": False, "error": "cancelled"}
        if i > 1 and i % 15 == 0 and refresh_token:
            if refreshed := await refresh_id_token(refresh_token, proxy): id_token, refresh_token = refreshed
        current_proxy = await get_async_proxy()
        async with _game_session(current_proxy) as s: code, drag_reward = await fire_drag(s, id_token, local_id, c, cup, m)
        if code == 1: hit += 1
        elif code == 232: already += 1
        else: fail += 1
        if progress_cb: 
            try: await progress_cb(i, drag_count, hit, already, fail)
            except: pass
        if i < drag_count:
            for _ in range(DRAG_WAIT_SEC):
                if uid and JOB_CANCEL_FLAGS.get(uid): break
                await asyncio.sleep(1)
            if uid and JOB_CANCEL_FLAGS.get(uid):
                return {"success": False, "error": "cancelled"}

    coins_after = await get_coins(id_token, local_id, proxy) or coins_before
    return {"success": True, "gained": max(0, coins_after - coins_before), "total": coins_after, "hit": hit, "already": already, "fail": fail}

# ─────────────────────────────────────────────────────────
#  CREATOR ENGINE (50M + KING RANK)
# ─────────────────────────────────────────────────────────
def mp_i32(v): return struct.pack('<i', v)
def mp_u16(v): return struct.pack('<H', v)
def mp_i64(v): return struct.pack('<q', v)
def mp_str(s):
    if s is None: return b'\xff\xff\xff\xff'
    if s == "": return mp_i32(0)
    u = s.encode('utf-8'); return mp_i32(~len(u)) + mp_i32(len(s)) + u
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
# ── Unified CPM2 MemoryPack & XOR Primitives ──
def get_xor_key(account_id: str | bytes) -> bytes:
    raw = account_id.encode('utf-8') if isinstance(account_id, str) else bytes(account_id)
    key = list(raw)
    if len(key) > 6:
        key[4], key[6] = key[6], key[4]
    if len(key) > 8:
        key.pop(8)
    if key:
        key.append(raw[0])
    return bytes(key)

def xor_bytes(data: bytes, xor_key: bytes) -> bytes:
    klen = len(xor_key)
    return bytes(b ^ xor_key[i % klen] for i, b in enumerate(data))

# Backward-compatible aliases for legacy function names
_xor_key = get_xor_key
_memorypack_xor_key = get_xor_key
_year_xkey = get_xor_key
_vip_xor_key = get_xor_key
_year_xor = xor_bytes
_vip_xor = xor_bytes

def mp_encode(data: bytes, uid: str) -> str:
    k = get_xor_key(uid)
    return base64.b64encode(xor_bytes(brotli.compress(data, quality=5), k)).decode()

KING_RATING = {"cars": 100000, "car_fix": 100000, "car_collided": 100000, "car_exchange": 100000, "car_trade": 100000, "car_wash": 100000, "slicer_cut": 100000, "drift_max": 100000, "drift": 100000, "cargo": 100000, "delivery": 100000, "taxi": 100000, "levels": 100000, "gifts": 100000, "fuel": 100000, "offroad": 100000, "speed_banner": 100000, "reactions": 100000, "police": 100000, "run": 100000, "real_estate": 100000, "t_distance": 100000, "treasure": 100000, "block_post": 100000, "push_ups": 100000, "burnt_tire": 100000, "passanger_distance": 100000, "time": 9999999999, "race_win": 5000}

def c2_worker_sync(email, password):
    for attempt in range(3):
        session, _ = get_new_proxy_session()
        device_id = gen_device_id()
        try:
            r = session.post(C2_FB_SIGNUP, json={"email": email, "password": password, "returnSecureToken": True}, timeout=20, verify=False)
            if "idToken" not in r.text:
                session.close(); time.sleep(1.5); continue
            data = r.json(); token = data["idToken"]; uid = data["localId"]

            def cf(fn, payload, timeout=25):
                body = json.dumps({"data": payload})
                headers = {"User-Agent": USER_AGENT, "Content-Type": "application/json; charset=utf-8", "X-Unity-Version": UNITY_VER, "Authorization": f"Bearer {token}", "X-Client-Hash": CLIENT_HASH, "X-Client-Platform": "ANDROID", "X-Client-Version": C2_VERSION, "X-Client-DeviceId": device_id, "X-Api-Key": C2_OG_KEY, "X-Client-Env": "prod", "X-Bundle-Id": C2_BUNDLE}
                for _ in range(2):
                    try: return session.post(f"{C2_CF_BASE}/{fn}", headers=headers, data=body, timeout=timeout, verify=False).json().get("result")
                    except: time.sleep(1)
                return None

            oh = {"X-Firebase-Token": token, "X-Client-Platform": "ANDROID", "X-Client-Version": C2_VERSION, "X-Client-DeviceId": device_id, "X-Api-Key": C2_OG_KEY, "X-Client-Env": "prod", "X-Bundle-Id": C2_BUNDLE, "Content-Type": "application/json", "User-Agent": USER_AGENT, "X-Client-Hash": CLIENT_HASH}
            try: session.get(f"{C2_OG_BASE}/check-service/v1/hash/check", headers=oh, timeout=10, verify=False)
            except: pass
            try: session.post(f"{C2_OG_BASE}/check-service/v1/session/start", headers=oh, json={}, timeout=10, verify=False)
            except: pass
            time.sleep(0.3)
            cf("MasterMainStartup26_2", "0")
            cf("SaveAppVersionOnAccountCreated22_1", encrypt_data(json.dumps({"version": C2_VERSION}), uid))
            time.sleep(0.3)
            cf("GetRewards26_1", encrypt_data("", uid))
            time.sleep(0.3)
            cf("SavePlayerRecords22_1", encrypt_data("{}", uid))
            time.sleep(0.3)

            wallet = mp_encode(mp_i32(1) + mp_u16(0) + mp_i32(8) + mp_i64(50_000_000), uid)
            money_success = False
            for ep in ("SaveWalletData26_1", "SaveWalletData25_1", "SaveWalletData23_1"):
                res = cf(ep, wallet)
                if isinstance(res, dict) and res.get("code") == 1: money_success = True; break
                time.sleep(0.3)
            if not money_success: session.close(); continue

            entries = {0: mp_str(""), 1: mp_str("PREMIUM"), 2: mp_int_array(list(range(225))), 3: mp_i32(255), 4: mp_i64(127), 5: mp_i64(127), 6: mp_i32(0)}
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
                v = entries[k]; full += mp_u16(k) + mp_i32(len(v)) + v

            for ep in ("SavePlayerRecords26_1", "SavePlayerRecords25_1", "SavePlayerRecords23_1"):
                if isinstance(cf(ep, mp_encode(full, uid)), dict): break
                time.sleep(0.3)

            all_data = {"general": KING_RATING, "achievements": {k: 5 for k in KING_RATING}, "race_win": 5000, "level": 120, "score": 999.0, "batches": [5, 15, 25, 45, 60, 120]}
            cf("SetUserRating22_1", encrypt_data(json.dumps(all_data), uid))
            return {"ok": True, "email": email, "pw": password}
        except: time.sleep(1)
        finally:
            try: session.close()
            except: pass
    return {"ok": False, "error": "Signup Failed"}

def _rand_gmail():
    n = random.randint(8, 12); name = "".join(random.choice(string.ascii_letters) for _ in range(n))
    name = "".join(c.upper() if random.random() < 0.35 else c.lower() for c in name)
    return name + str(random.randint(10, 9999)) + "@gmail.com"

def _rand_password(): return "".join(random.choice(string.ascii_letters + string.digits) for _ in range(random.randint(10, 14)))

# ─────────────────────────────────────────────────────────
#  TELEGRAM BOT UI & ACTIONS
# ─────────────────────────────────────────────────────────
def _encode_wallet_memorypack(local_id, amount):
    raw = mp_i32(1) + mp_u16(0) + mp_i32(8) + mp_i64(amount)
    return mp_encode(raw, local_id)

async def inject_king_rank(id_token, uid, proxy=None):
    h = {"X-Firebase-Token": id_token, "Content-Type": "application/json", "X-Unity-Version": UNITY_VER, "User-Agent": USER_AGENT, "X-Client-Hash": CLIENT_HASH, "X-Client-Platform": "ANDROID", "X-Client-Version": VERSION, "X-Client-DeviceId": gen_device_id()}
    all_data = {"general": KING_RATING, "achievements": {k: 5 for k in KING_RATING}, "race_win": 5000, "level": 120, "score": 999.0, "batches": [5, 15, 25, 45, 60, 120]}
    try:
        async with _game_session(proxy, 30) as s:
            async with s.post(RATING_UPDATE_URL, headers=h, json={"data": encrypt_data(all_data, uid)}) as r:
                return r.status == 200
    except:
        return False

async def inject_money(id_token, user_id, proxy=None, progress_cb=None):
    WALLET_AMOUNT = 50000000
    device_id = gen_device_id()
    async def _p(pct, label=""):
        if progress_cb:
            try: await progress_cb(pct, label)
            except: pass
    def _gh():
        return {"Authorization": f"Bearer {id_token}", "Content-Type": "application/json; charset=utf-8", "User-Agent": USER_AGENT, "Accept": "*/*", "Accept-Encoding": "gzip", "X-Unity-Version": UNITY_VER, "X-Client-Platform": "ANDROID", "X-Client-Version": VERSION, "X-Client-DeviceId": device_id, "X-Client-Hash": CLIENT_HASH, "X-Client-Env": "prod"}
    async def _cf(session, endpoint, payload):
        try:
            async with session.post(f"{CF_BASE}/{endpoint}", headers=_gh(), json={"data": payload}, timeout=aiohttp.ClientTimeout(total=30)) as r:
                try: return await r.json(content_type=None)
                except: return {}
        except: return {}
    try:
        async with _game_session(proxy, 90) as session:
            await _p(10, "Starting session...")
            try:
                async with session.post(SESSION_START_URL, headers=_gh(), json={}, timeout=15) as r: await r.read()
            except: pass
            await asyncio.sleep(0.4)
            await _p(25, "Master startup...")
            await _cf(session, EP_MASTER_STARTUP, "1")
            await asyncio.sleep(0.5)
            await _p(40, "Fetching rewards...")
            await _cf(session, "GetRewards26_1", encrypt_data("", user_id))
            await asyncio.sleep(0.3)
            await _p(60, "Injecting 50M wallet...")
            wallet_mp = _encode_wallet_memorypack(user_id, WALLET_AMOUNT)
            ok = False
            for ep in ("SaveWalletData26_1", "SaveWalletData25_1", "SaveWalletData23_1"):
                res = await _cf(session, ep, wallet_mp)
                r_data = res.get("result", res) if isinstance(res, dict) else res
                if isinstance(r_data, dict) and r_data.get("code") == 1:
                    ok = True
                    break
                elif isinstance(r_data, int) and r_data == 1:
                    ok = True
                    break
                await asyncio.sleep(0.3)
            await _p(85, "Extending session...")
            try:
                async with session.post(SESSION_EXTEND_URL, headers=_gh(), json={}, timeout=15) as r: await r.read()
            except: pass
            await _p(98, "Verifying...")
            return ok
    except Exception as e:
        logger.error(f"inject_money: {e}")
        return False


CAR_NAMES = {1: 'BMW 135I', 2: 'VW Scirocco', 3: 'BMW M5 2015', 4: 'OLD GWAGON', 5: 'Chevy Camaro', 6: 'Subaru BRZ', 7: 'Lexus LFA', 8: 'Infinity G36', 9: 'Subie Stinkeye', 10: 'Ferrari F12', 11: 'R34 Skyline', 12: 'Evo 10', 13: 'EK9', 14: 'GTR R35', 15: 'Audi RS4', 17: 'Merc C63', 18: 'Lambo Huracan', 19: 'Merc AMG GTR', 20: 'Audi TT', 21: 'Jeep Wrangler', 22: 'BMW M6', 23: 'Hyundai Veloster', 24: 'Porsche Panamera', 25: 'Bugatti Veyron', 28: 'Porsche Cayenne', 29: 'Honda Fn2', 30: "BMW M5 99's", 31: "BMW M5 05's", 32: 'Koenigsegg Agera', 35: 'Ford Mustang Shelby GT500', 37: 'Ford Transit', 39: "Dodge Charger 70's", 40: 'Corvette C7', 41: 'McLaren P1', 42: 'Lambo Aventador', 43: 'Lexus IS300', 44: 'Lambo Veneno', 45: "BMW M5 97's", 47: 'S2000', 48: 'RX8', 49: 'Mk4 Supra', 51: 'Old Ferrari', 53: 'Hakosuka GTR R31', 54: "BMW M5 80'S", 55: 'Hummer H1', 56: 'BMW M3 E93', 57: 'Cadillac CTS V', 58: 'Ferrari 458', 59: 'Smart Fortwo', 60: 'Cadillac Escalade', 61: 'Mercedes E Class', 62: 'Dodge Charger', 65: 'Lambo Gallardo', 66: 'Chrysler 300C', 70: 'Scania Truck', 74: 'Peugeot 308', 76: 'BMW Z4', 77: 'Mini Cooper', 81: 'Subaru Hawkeye', 82: 'Evo 8', 85: 'Ford Ranger', 86: 'BMW X5', 87: 'Mercedes C Class', 88: 'Iconic BMW M3', 89: 'Hudson Hornet', 99: 'LADA', 100: 'Russian Car', 101: 'Ford Trailer', 102: 'Another Russian Car', 103: 'BMW M4 F82', 104: 'BMW M5 F90', 105: 'Dodge Challenger', 106: 'Old Mercedes E Class', 107: 'Audi R8 V10 Old', 108: 'Audi Quattro', 109: 'Porsche 911 991', 110: 'Range Rover SVR', 111: 'New NSX', 112: 'Mercedes E/C Class', 113: 'Golf R MK7', 114: 'Mercedes E/S Class', 115: 'Audi R8 V10 Plus New', 116: 'Mustang 5.0', 117: 'Audi S7', 118: 'BMW X6', 119: 'Hummer Military', 120: 'Toyota Camry', 121: 'Toyota LC200', 123: 'Mercedes GLE', 124: 'Rolls Royce Wraith', 125: 'Lambo Urus', 126: 'GMC Sierra', 127: 'BMW M2 f90', 128: 'Nissan S15', 129: 'RX7', 130: 'Ford GT', 131: 'Nissan 240SX', 132: 'Another Russian Car', 133: 'Myvi Perodua M600', 134: 'Toyota Chaser', 135: 'Audi RS6', 136: 'Mercedes E/C/S Class', 137: 'Honda FD2', 138: 'BMW i8', 139: 'Ford Crown Victoria', 140: 'Toyota AE86', 141: 'Dodge Viper', 142: 'Mercedes C63', 143: 'Mercedes G63 New', 145: 'Nissan 350Z', 146: 'Another Russian Car', 147: 'Honda FK8', 148: 'Fastback Mustang', 149: 'Oldies Car', 150: 'Supra MK5', 151: 'Toyota Velfire', 152: 'Another Russian Car', 153: 'BMW M4 G82', 154: 'Toyota Hilux', 155: 'Old F1', 156: 'R32 GTR', 157: 'Golf R MK5/4', 158: 'Mazda MX5', 159: 'Lambo SVJ', 160: 'Old Dodge Challenger', 161: 'Jeep Cherokee', 162: 'McLaren 720S', 163: 'Mercedes Convertible', 164: 'Dune Buggy', 165: 'New F1', 166: 'Corvette C8', 167: 'Dodge Ram', 168: 'Bentley Continental', 169: 'Ford Explorer', 170: 'Peterbilt Truck', 171: 'Another Scania Truck', 172: 'Rolls Royce Cullinan', 176: 'Chevy Pickup', 177: 'Nissan S13', 178: 'Bugatti Chiron SS', 181: 'Ford Mustang Old', 182: 'Drift Truck Hoonicorn', 183: 'Drift Mustang', 184: 'Mitsubishi Eclipse', 185: 'Chevy Impala', 186: 'Astro Van', 187: 'Mazda Miata', 188: 'Porsche GT3RS', 189: 'Ford Raptor', 192: 'Ram TRX', 193: 'M3 Touring', 194: 'Mercedes SLR', 196: 'Dodge Old Charger', 197: 'VW Microbus', 198: 'Koenigsegg Jesko', 199: 'Corvette C6', 200: 'Dodge Durango', 201: 'Mercedes CLK GTR', 202: 'Pagani Zonda', 205: 'Porsche RWB', 206: 'Alfa Romeo Giulia', 207: 'Porsche Le Mans', 208: 'Ford Bronco', 209: 'Lexus IS300 2009', 210: 'Corvette C5', 211: 'Audi RS7', 212: '6x6 Mercedes G63', 213: 'Nissan R33', 214: 'Toyota Chaser MK2', 215: 'Chevy Tahoe', 216: 'McLaren Senna', 217: 'BMW X7', 218: 'Toyota Crown', 219: 'VW Passat', 220: 'Fairlady Z', 221: 'Old NSX', 222: 'Porsche 918', 223: 'DMC Delorean', 224: 'Subaru Raptor Eye', 225: 'Honda Delsol', 226: 'Fiat Van', 227: 'AMG One', 228: 'Audi RS2', 229: 'Ferrari F40', 230: 'Land Rover Defender', 231: 'Toyota LC250 Old', 232: 'Kia Stinger', 233: 'BMW i7', 234: 'Newer Austin Martin', 235: 'Newer Mustang', 236: 'RV', 237: 'Semi Truck', 238: 'Newer BMW G90', 239: 'New Escalade', 240: 'Ford Focus', 241: 'La Ferrari', 242: 'Newer Camaro', 243: 'Jeep Gladiator', 244: 'Newer Land Rover', 245: 'Toyota GR Yaris', 249: 'New Maybach', 250: 'Porsche Carrera GT', 257: 'BMW M2', 259: 'New Fortuner'}


async def _fetch_garage_cars(email, password, progress_cb=None):
    async def _p(pct, label=""):
        if progress_cb:
            try: await progress_cb(pct, label)
            except: pass
    await _p(5, "Logging in...")
    proxy = await get_async_proxy()
    lg = await login(email, password, proxy=proxy)
    if not lg or 'idToken' not in lg:
        return (None, 'login_failed')
    uid = lg['localId']
    tok = lg['idToken']
    await _p(30, "Fetching garage...")
    h = {'Authorization': f'Bearer {tok}', 'Content-Type': 'application/json', 'X-Client-Platform': 'ANDROID', 'X-Client-Version': VERSION, 'X-Client-DeviceId': gen_device_id(), 'User-Agent': USER_AGENT}
    try:
        async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(ssl=False), timeout=aiohttp.ClientTimeout(total=30), proxy=proxy) as s:
            async with s.post(f'{CF_BASE}/{EP_GET_ALL_CARS}', json={'data': None}, headers=h, timeout=30) as r:
                if r.status != 200:
                    return (None, f'http_{r.status}')
                d = await r.json(content_type=None)
    except Exception as e:
        return (None, f'net:{str(e)[:50]}')
    await _p(70, "Parsing cars...")
    result = d.get('result', {})
    enc = result.get('data', '') if isinstance(result, dict) else result
    if not enc or not isinstance(enc, str):
        return ([], None)
    try:
        raw = base64.b64decode(enc + '==')
        blob = brotli.decompress(xor_bytes(raw, get_xor_key(uid)))
        text = blob.decode('utf-8', errors='ignore')
    except Exception as e:
        return (None, f'decode:{str(e)[:50]}')
    instances = re.findall(r'car\\d+_[A-Za-z0-9]+_[A-Za-z0-9]+(?:_[A-Za-z0-9]+)?', text)
    out = []
    for inst in instances:
        mm = re.match(r'car(\\d+)_', inst)
        if not mm:
            continue
        cid = int(mm.group(1))
        out.append({'instance': inst, 'car_id': cid, 'name': CAR_NAMES.get(cid, f'Car {cid}')})
    await _p(100, f"Found {len(out)} cars")
    return (out, None)

async def _delete_car(id_token, car_instance):
    headers = {'Authorization': f'Bearer {id_token}', 'Content-Type': 'application/json; charset=utf-8', 'X-Client-Platform': 'ANDROID', 'X-Client-Version': VERSION, 'X-Client-DeviceId': gen_device_id(), 'X-Client-Hash': CLIENT_HASH, 'X-Client-Env': 'prod', 'X-Unity-Version': UNITY_VER, 'User-Agent': USER_AGENT, 'Accept': '*/*'}
    url = f'{CF_BASE}/RemoveCarFromDatabase26_1'
    body = {'data': [1, car_instance]}
    for attempt in range(3):
        proxy = await get_async_proxy()
        try:
            async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(ssl=False), timeout=aiohttp.ClientTimeout(total=30), proxy=proxy) as session:
                async with session.post(url, headers=headers, json=body, timeout=30) as r:
                    d = await r.json(content_type=None)
                    res = d.get('result') if isinstance(d, dict) else None
                    code = res.get('code') if isinstance(res, dict) else res
                    if code == 1:
                        return (True, code)
                    if code in (297, 296):
                        await asyncio.sleep(2 * (attempt + 1))
                        continue
                    return (False, code)
        except Exception:
            await asyncio.sleep(1)
    return (False, 'max_retries')

async def change_cpm2_account(old_email, old_password, new_email, new_password):
    headers = {'Content-Type': 'application/json'}
    r = await asyncio.to_thread(requests.post, LOGIN_URL, json={'email': old_email, 'password': old_password, 'returnSecureToken': True}, headers=headers, timeout=30)
    data = r.json()
    if 'idToken' not in data:
        err = data.get('error', {})
        err_msg = err.get('message', 'Unknown') if isinstance(err, dict) else str(err)
        return (False, f"Login failed: {err_msg}")
    token = data['idToken']
    r2 = await asyncio.to_thread(requests.post, f'https://identitytoolkit.googleapis.com/v1/accounts:update?key={API_KEY}', json={'idToken': token, 'email': new_email, 'returnSecureToken': True}, headers=headers, timeout=30)
    data2 = r2.json()
    if 'error' in data2:
        return (False, f"Email change failed: {data2['error']['message']}")
    if 'idToken' in data2:
        token = data2['idToken']
    r3 = await asyncio.to_thread(requests.post, f'https://identitytoolkit.googleapis.com/v1/accounts:update?key={API_KEY}', json={'idToken': token, 'password': new_password, 'returnSecureToken': True}, headers=headers, timeout=30)
    data3 = r3.json()
    if 'error' in data3:
        return (False, f"Password change failed: {data3['error']['message']}")
    return (True, 'success')

def _build_delete_car_keyboard(cars, page):
    PAGE = 8
    total = len(cars)
    total_pages = max(1, (total + PAGE - 1) // PAGE)
    page = max(0, min(page, total_pages - 1))
    start = page * PAGE
    end = min(start + PAGE, total)
    kb = []
    car_btns = []
    for i, c in enumerate(cars[start:end], start=start):
        c_name = str(c.get('name', ''))[:10]
        car_btns.append(InlineKeyboardButton(f"🗑 {c['car_id']} {c_name}", callback_data=f'delete_car_pick_{i}'))
    for j in range(0, len(car_btns), 2):
        kb.append(car_btns[j:j+2])
    if total_pages > 1:
        row = []
        if page > 0:
            row.append(InlineKeyboardButton('◀️ Prev', callback_data=f'delete_car_page_{page - 1}'))
        row.append(InlineKeyboardButton(f'{page + 1}/{total_pages}', callback_data='delete_car_noop'))
        if page < total_pages - 1:
            row.append(InlineKeyboardButton('Next ▶️', callback_data=f'delete_car_page_{page + 1}'))
        kb.append(row)
    kb.append([InlineKeyboardButton('🔙 Back', callback_data='delete_car_menu'), InlineKeyboardButton('❌ Cancel', callback_data='account_services')])
    return (InlineKeyboardMarkup(kb), page)

# ═══ Phase 3: Car Config helpers ═══

def _mp_str(s):
    if s is None:
        return struct.pack('<i', -1)
    b = s.encode()
    return struct.pack('<i', ~len(b)) + struct.pack('<i', len(s)) + b

class _YearTool:
    def __init__(self):
        self.m = AES.MODE_CBC
        self.ak = b'0000000012345678'
        self.ai = b'0000000001234567'
        self.did = ''.join(random.choices('0123456789abcdef', k=32))
    def set(self, uid):
        p = uid[:8].encode()
        self.ak = p + b'12345678'
        self.ai = p + b'01234567'
    def enc(self, s):
        c = AES.new(self.ak, self.m, self.ai)
        s = s.strip()
        raw = (json.dumps(json.loads(s), separators=(',', ':')) if s[:1] in '{[' else s).encode()
        return base64.b64encode(c.encrypt(pad(raw, 16))).decode()
    def dec(self, s):
        c = AES.new(self.ak, self.m, self.ai)
        return unpad(c.decrypt(base64.b64decode(s)), 16).decode()

def _year_hdrs(tok, did):
    return {'Authorization': f'Bearer {tok}', 'Content-Type': 'application/json', 'User-Agent': 'UnityPlayer/2022.3.10f1', 'X-Client-Platform': 'ANDROID', 'X-Client-Version': '1.3.2.3', 'X-Client-DeviceId': did, 'X-Client-Hash': 'E78211053EA9717AD3D3D11C37269B5C2298F03A', 'X-Client-Env': 'prod'}

def _year_login(e, p):
    try:
        r = requests.post(LOGIN_URL, json={'email': e, 'password': p, 'returnSecureToken': True}, verify=False, timeout=15).json()
    except Exception:
        return (None, None)
    return (r.get('idToken'), r.get('localId'))

def _year_fetch(tool, tok, uid):
    h = _year_hdrs(tok, tool.did)
    for ep in (EP_GET_ALL_CARS, 'GetAllCars26_2', 'GetAllCars26_1', 'GetAllCars25_1', 'CheckGarage26_1', 'CheckGarage25_1'):
        url = f'{CF_BASE}/{ep}'
        for p in (f'"{uid}"', json.dumps({'accountId': uid}), uid, '{}'):
            try:
                r = requests.post(url, headers=h, json={'data': tool.enc(p)}, verify=False, timeout=20)
                if r.status_code != 200:
                    continue
                d = r.json()
                res = d.get('result') or d.get('data')
                if isinstance(res, dict):
                    res = res.get('data') or res.get('result')
                if not res:
                    continue
                for enc in res if isinstance(res, list) else [res]:
                    if not isinstance(enc, str) or len(enc) < 50:
                        continue
                    try:
                        return brotli.decompress(_year_xor(base64.b64decode(enc), _year_xkey(uid)))
                    except Exception:
                        pass
                    try:
                        dec = tool.dec(enc)
                        if dec[:1] in '{[':
                            return dec.encode()
                    except Exception:
                        pass
            except Exception:
                pass
    return None

def _year_find_mileage(blob, start, end):
    for i in range(start, end - 20):
        try:
            oil = struct.unpack('<i', blob[i:i + 4])[0]
            if not 0 <= oil <= 100:
                continue
            cap = struct.unpack('<f', blob[i + 4:i + 8])[0]
            if cap != cap or not 2.0 <= cap <= 20.0:
                continue
            fuel = struct.unpack('<i', blob[i + 8:i + 12])[0]
            if not 0 <= fuel <= 200:
                continue
            t1, t2, t3, t4 = (blob[i + 12], blob[i + 13], blob[i + 14], blob[i + 15])
            if not all((0 <= b <= 100 for b in (t1, t2, t3, t4))):
                continue
            if max(t1, t2, t3, t4) - min(t1, t2, t3, t4) > 60:
                continue
            mv = struct.unpack('<f', blob[i + 16:i + 20])[0]
            if mv != mv or not 0 <= mv < 10000000000.0:
                continue
            return (i + 16, mv)
        except Exception:
            continue
    return (None, None)

def _year_scan(blob):
    cars = sorted([(m.start(), m.group().decode()) for m in re.finditer(rb'car[0-9]+_[A-Za-z0-9_]+', blob)])
    out = {}
    for i, (start, cid) in enumerate(cars):
        end = cars[i + 1][0] if i + 1 < len(cars) else len(blob)
        off, mv = _year_find_mileage(blob, start, end)
        out[cid] = {'offset': off, 'mileage': mv} if off is not None else None
    return out

def _year_get_post_ci(blob, cid):
    ci = struct.pack('<i', len(cid)) + cid.encode()
    idx = blob.find(ci)
    if idx == -1:
        return None
    end = idx + len(ci)
    m = re.search(rb'car[0-9]+_[A-Za-z0-9_]+', blob[end:])
    if m:
        return bytes(blob[end:end + m.start()])
    return bytes(blob[end:])

def _year_build_payload(cid, post_ci, uid):
    if not post_ci:
        return None
    try:
        car_id = int(cid.split('_')[0].replace('car', ''))
    except Exception:
        car_id = 0
    buf = struct.pack('<i', 3)
    cs = _mp_str(cid)
    buf += struct.pack('<H', 1) + struct.pack('<i', len(cs)) + cs
    buf += struct.pack('<H', 4) + struct.pack('<i', len(post_ci)) + post_ci
    buf += struct.pack('<H', 0) + struct.pack('<i', 4) + struct.pack('<i', car_id)
    return base64.b64encode(_year_xor(brotli.compress(buf), _year_xkey(uid))).decode()

def _year_send_payload(h, payload):
    for u in (f'{CF_BASE}/{EP_SAVE_CAR}', f'{CF_BASE}/SaveCar26_1', f'{CF_BASE}/SaveCar25_1', f'{CF_BASE}/SaveCar22_1'):
        try:
            r = requests.post(u, headers=h, json={'data': payload}, verify=False, timeout=20)
            if r.status_code == 200:
                return (200, u.split('/')[-1])
        except Exception:
            pass
    return (0, 'none')

_RIM_INSTANCE_RE = re.compile(rb'car([0-9]+)_[A-Za-z0-9]{2,}_[A-Za-z0-9]{2,}(?:_[A-Za-z0-9]{2,})?')

def _rim_split_sections(blob):
    seen, anchors = (set(), [])
    for m in _RIM_INSTANCE_RE.finditer(blob):
        text = m.group(0)
        if text in seen:
            continue
        seen.add(text)
        anchors.append((m.start(), int(m.group(1)), text))
    hits = []
    for inst_start, cid, text in anchors:
        hdr = None
        lo = max(0, inst_start - 4096)
        for j in range(inst_start, lo, -1):
            if blob[j] != 9:
                continue
            if j + 5 > len(blob):
                continue
            if struct.unpack_from('<i', blob, j + 1)[0] == cid:
                hdr = j
                break
        if hdr is not None:
            hits.append((hdr, cid, text))
    hits.sort()
    deduped = []
    for h in hits:
        if deduped and h[0] == deduped[-1][0]:
            continue
        deduped.append(h)
    out = []
    for i, (hdr, cid, text) in enumerate(deduped):
        end = deduped[i + 1][0] if i + 1 < len(deduped) else len(blob)
        out.append((hdr, end, cid, text))
    return out

def _rim_find_rims(section):
    hits = []
    n = len(section)
    for i in range(0, n - 28):
        try:
            p = struct.unpack('<f', section[i:i + 4])[0]
            if p != p or not 1.0 <= p <= 6.0:
                continue
            tt = struct.unpack('<i', section[i + 4:i + 8])[0]
            if not 0 <= tt <= 30:
                continue
            rim = struct.unpack('<i', section[i + 8:i + 12])[0]
            if not 1 <= rim <= 5000:
                continue
            ws = struct.unpack('<i', section[i + 12:i + 16])[0]
            if not 8 <= ws <= 40:
                continue
            tw = struct.unpack('<i', section[i + 16:i + 20])[0]
            if not 80 <= tw <= 500:
                continue
            tp = struct.unpack('<i', section[i + 20:i + 24])[0]
            if not 10 <= tp <= 120:
                continue
            rw = struct.unpack('<i', section[i + 24:i + 28])[0]
            if not 30 <= rw <= 400:
                continue
            hits.append((i + 8, rim, p, tt))
        except Exception:
            continue
    return hits

def _rim_build_payload(cid, section, uid):
    ci_bytes = struct.pack('<i', len(cid)) + cid.encode()
    inst_idx = section.find(ci_bytes)
    if inst_idx == -1:
        return None
    ci_end = inst_idx + len(ci_bytes)
    post_ci = bytes(section[ci_end:])
    if not post_ci:
        return None
    try:
        car_id = int(cid.split('_')[0].replace('car', ''))
    except Exception:
        car_id = 0
    buf = struct.pack('<i', 3)
    cs = _mp_str(cid)
    buf += struct.pack('<H', 1) + struct.pack('<i', len(cs)) + cs
    buf += struct.pack('<H', 4) + struct.pack('<i', len(post_ci)) + post_ci
    buf += struct.pack('<H', 0) + struct.pack('<i', 4) + struct.pack('<i', car_id)
    return base64.b64encode(_year_xor(brotli.compress(buf), _year_xkey(uid))).decode()

def _rim_send_one(h, payload, attempts=3):
    for a in range(attempts):
        try:
            r = requests.post(f'{CF_BASE}/{EP_SAVE_CAR}', headers=h, json={'data': payload}, verify=False, timeout=20)
            if r.status_code == 200:
                return (True, 'ok')
        except Exception:
            pass
        time.sleep(0.5)
    return (False, 'fail')

async def _do_reset_mileage(email, password, wait_msg):
    try:
        await wait_msg.edit_text("🔄 Logging in...")
        tok, uid = await asyncio.to_thread(_year_login, email, password)
        if not tok:
            await wait_msg.edit_text("❌ Login failed.")
            return
        tool = _YearTool()
        tool.set(uid)
        await wait_msg.edit_text("🔄 Fetching garage...")
        server_blob = await asyncio.to_thread(_year_fetch, tool, tok, uid)
        if not server_blob:
            await wait_msg.edit_text("❌ Could not fetch garage.")
            return
        server_scan = _year_scan(server_blob)
        targets = [cid for cid, info in server_scan.items() if info and abs(info['mileage']) > 0.001]
        if not targets:
            await wait_msg.edit_text("✅ All cars already at 0 km.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="car_config")]]))
            return
        h = _year_hdrs(tok, tool.did)
        payloads = []
        for cid in targets:
            post_ci = _year_get_post_ci(server_blob, cid)
            if post_ci is None:
                continue
            tb = bytearray(post_ci)
            info = server_scan[cid]
            base = server_blob.find(struct.pack('<i', len(cid)) + cid.encode())
            rel = info['offset'] - base - (4 + len(cid))
            if 0 <= rel <= len(tb) - 4:
                tb[rel:rel + 4] = b'\x00\x00\x00\x00'
            p = _year_build_payload(cid, bytes(tb), uid)
            if p:
                payloads.append((cid, p))
        total_cars = len(payloads)
        await wait_msg.edit_text(f"🔄 Resetting {total_cars} cars...")
        n_ok = 0
        start_t = time.time()
        for i, (cid, p) in enumerate(payloads, 1):
            code, ep = await asyncio.to_thread(_year_send_payload, h, p)
            if code == 200:
                n_ok += 1
            if i % 3 == 0 or i == total_cars:
                try:
                    pct = int(i / total_cars * 100)
                    bar = _progress_bar(pct, 20)
                    elapsed = int(time.time() - start_t)
                    avg = elapsed / i if i > 0 else 0
                    eta = int(avg * (total_cars - i))
                    await wait_msg.edit_text(
                        "🔄 <b>Reset Mileage</b>" + NL + NL +
                        f"[{bar}] {pct}% ({i}/{total_cars})" + NL + NL +
                        f"✅ Reset: {n_ok}" + NL +
                        f"⏱ {elapsed}s  ⏳ ETA {eta}s",
                        parse_mode="HTML"
                    )
                except: pass
            await asyncio.sleep(0.6)
        await asyncio.sleep(5)
        await wait_msg.edit_text(f"✅ Mileage Reset Complete!\n\n🚗 Cars reset: {n_ok}/{len(payloads)}", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="car_config")]]))
    except Exception as e:
        try:
            await wait_msg.edit_text(f"❌ Error: {str(e)[:150]}")
        except Exception:
            pass

async def _do_apply_rims(email, password, new_id, wait_msg):
    try:
        await wait_msg.edit_text("🔩 Logging in...")
        tok, uid = await asyncio.to_thread(_year_login, email, password)
        if not tok:
            await wait_msg.edit_text("❌ Login failed.")
            return
        tool = _YearTool()
        tool.set(uid)
        await wait_msg.edit_text("🔩 Fetching garage...")
        blob = await asyncio.to_thread(_year_fetch, tool, tok, uid)
        if not blob:
            await wait_msg.edit_text("❌ Could not fetch garage.")
            return
        sections = _rim_split_sections(blob)
        cars = []
        for start, end, cid_num, text in sections:
            sec = blob[start:end]
            cid = text.decode(errors='ignore')
            rims = _rim_find_rims(sec)
            if rims:
                cars.append((cid, sec, rims))
        if not cars:
            await wait_msg.edit_text("❌ No cars with rims found.")
            return
        h = _year_hdrs(tok, tool.did)
        n_ok = 0
        total_cars = len(cars)
        await wait_msg.edit_text(f"🔩 Applying rim {new_id} to {total_cars} cars...")
        start_t = time.time()
        for i, (cid, sec, rims) in enumerate(cars, 1):
            sb = bytearray(sec)
            for off, _, _, _ in rims:
                sb[off:off + 4] = struct.pack('<i', new_id)
            p = _rim_build_payload(cid, bytes(sb), uid)
            if not p:
                continue
            ok, info = await asyncio.to_thread(_rim_send_one, h, p)
            if ok:
                n_ok += 1
            if i % 3 == 0 or i == total_cars:
                try:
                    pct = int(i / total_cars * 100)
                    bar = _progress_bar(pct, 20)
                    elapsed = int(time.time() - start_t)
                    avg = elapsed / i if i > 0 else 0
                    eta = int(avg * (total_cars - i))
                    await wait_msg.edit_text(
                        "🔩 <b>Applying Rims</b>" + NL + NL +
                        f"[{bar}] {pct}% ({i}/{total_cars})" + NL + NL +
                        f"✅ Done: {n_ok}" + NL +
                        f"⏱ {elapsed}s  ⏳ ETA {eta}s",
                        parse_mode="HTML"
                    )
                except: pass
            await asyncio.sleep(0.5)
        await wait_msg.edit_text(f"✅ Rim {new_id} applied!\n\n🚗 Processed: {n_ok}/{len(cars)}", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="car_config")]]))
    except Exception as e:
        try:
            await wait_msg.edit_text(f"❌ Error: {str(e)[:150]}")
        except Exception:
            pass

async def _do_remove_bodykits(email, password, wait_msg):
    try:
        await wait_msg.edit_text("🔧 Logging in...")
        proxy = await get_async_proxy()
        lg = await login(email, password, proxy=proxy)
        if not lg or 'idToken' not in lg:
            await wait_msg.edit_text("❌ Login failed.")
            return
        uid = lg['localId']
        tok = lg['idToken']
        h = {'Authorization': f'Bearer {tok}', 'Content-Type': 'application/json; charset=utf-8', 'X-Client-Platform': 'ANDROID', 'X-Client-Version': VERSION, 'X-Client-DeviceId': gen_device_id(), 'X-Client-Hash': CLIENT_HASH, 'X-Client-Env': 'prod', 'X-Unity-Version': UNITY_VER, 'User-Agent': USER_AGENT, 'Accept': '*/*'}
        await wait_msg.edit_text("🔧 Fetching garage...")
        blob = None
        async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(ssl=False), timeout=aiohttp.ClientTimeout(total=30), proxy=proxy) as s:
            try:
                async with s.post(f'{CF_BASE}/{EP_GET_ALL_CARS}', headers=h, json={'data': encrypt_data('{}', uid)}, timeout=30) as r:
                    d = await r.json(content_type=None)
                res = d.get('result') or d.get('data')
                if isinstance(res, dict):
                    res = res.get('data') or res.get('result')
                if isinstance(res, str) and len(res) > 50:
                    blob = brotli.decompress(xor_bytes(base64.b64decode(res), get_xor_key(uid)))
            except Exception as e:
                logger.error(f'bodykits fetch: {e}')
        if not blob:
            await wait_msg.edit_text("❌ Could not fetch garage.")
            return
        pattern = rb'\t.{4}\n(?:.{3}(?:\x00|\xff)){8}'
        starts = [m.start() + 4 for m in re.finditer(pattern, blob[4:], re.DOTALL)]
        starts.append(len(blob))
        sections = [blob[starts[i]:starts[i + 1]] for i in range(len(starts) - 1)]

        def _read_int_list(buf, off, end):
            if off + 4 > end:
                return None
            cnt = struct.unpack_from('<i', buf, off)[0]
            off += 4
            if cnt == -1:
                return off
            if cnt < 0 or cnt > 1000 or off + cnt * 4 > end:
                return None
            return off + cnt * 4

        def _read_str(buf, off, end):
            if off + 4 > end:
                return None
            m = struct.unpack_from('<i', buf, off)[0]
            off += 4
            if m == -1 or m == 0:
                return off
            if m > 0:
                bc = m * 2
            else:
                bc = ~m
                if off + 4 > end:
                    return None
                off += 4
            if bc < 0 or off + bc > end:
                return None
            return off + bc

        def _installed_end(buf, off, end):
            if off >= end:
                return None
            mc = buf[off]
            off += 1
            if mc == 255:
                return off
            if mc != 10 or off + 32 > end:
                return None
            off += 32
            trims_start = off
            e = _read_int_list(buf, off, end)
            if e is None:
                e = _read_str(buf, trims_start, end)
            if e is None or e + 4 > end:
                return None
            return e + 4

        results = []
        for sec in sections:
            m = re.search(rb'car[0-9]+_[A-Za-z0-9_]+', sec)
            if not m:
                continue
            cid = m.group().decode()
            ie = _installed_end(sec, 5, len(sec))
            if ie is None:
                continue
            installed = bytearray(sec[5:ie])
            if len(installed) < 25:
                continue
            for i in range(6):
                s = 1 + i * 4
                installed[s:s + 4] = struct.pack('<i', -1)
            car_id_bytes = bytes(sec[1:5])
            inst_mp = struct.pack('<i', ~len(cid.encode())) + struct.pack('<i', len(cid)) + cid.encode()
            fields = [(0, car_id_bytes), (1, inst_mp), (6, bytes(installed))]
            buf = struct.pack('<i', len(fields))
            for tag, val in fields:
                buf += struct.pack('<H', tag) + struct.pack('<i', len(val)) + val
            packed = base64.b64encode(xor_bytes(brotli.compress(buf), get_xor_key(uid))).decode()
            results.append((cid, packed))

        if not results:
            await wait_msg.edit_text("❌ No cars found.")
            return
        ok_count = 0
        total_res = len(results)
        start_t = time.time()
        for i, (cid, packed) in enumerate(results, 1):
            p = await get_async_proxy()
            try:
                async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(ssl=False), timeout=aiohttp.ClientTimeout(total=30), proxy=p) as s:
                    async with s.post(f'{CF_BASE}/{EP_SAVE_CAR}', headers=h, json={'data': packed}, timeout=30) as r:
                        d = await r.json(content_type=None)
                        res = d.get('result') if isinstance(d, dict) else None
                        code = res.get('code') if isinstance(res, dict) else res
                        if code == 1:
                            ok_count += 1
            except Exception:
                pass
            if i % 3 == 0 or i == total_res:
                try:
                    pct = int(i / total_res * 100)
                    bar = _progress_bar(pct, 20)
                    elapsed = int(time.time() - start_t)
                    avg = elapsed / i if i > 0 else 0
                    eta = int(avg * (total_res - i))
                    await wait_msg.edit_text(
                        "🔧 <b>Removing Bodykits</b>" + NL + NL +
                        f"[{bar}] {pct}% ({i}/{total_res})" + NL + NL +
                        f"✅ Done: {ok_count}" + NL +
                        f"⏱ {elapsed}s  ⏳ ETA {eta}s",
                        parse_mode="HTML"
                    )
                except: pass
            await asyncio.sleep(0.5)
        await wait_msg.edit_text(f"✅ Body Kits Removed!\n\n🚗 Processed: {ok_count}/{len(results)}\n\n↻ Reopen garage in-game", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="car_config")]]))
    except Exception as e:
        try:
            await wait_msg.edit_text(f"❌ Error: {str(e)[:150]}")
        except Exception:
            pass

# ═══ Phase 4: Admin helpers ═══
def _load_global_hidden():
    try:
        if os.path.exists('king/global_hidden_features.json'):
            with open('king/global_hidden_features.json', 'r') as f:
                return json.load(f).get("hidden", [])
    except: pass
    return []

def _save_global_hidden(hidden_list):
    os.makedirs('king', exist_ok=True)
    try:
        with open('king/global_hidden_features.json', 'w') as f:
            json.dump({"hidden": hidden_list}, f, indent=2)
        return True
    except: return False

def _load_admin_menu_config():
    try:
        if os.path.exists('king/admin_menu_config.json'):
            with open('king/admin_menu_config.json', 'r') as f:
                return json.load(f)
    except: pass
    return {"hidden": []}

def _save_admin_menu_config(data):
    os.makedirs('king', exist_ok=True)
    try:
        with open('king/admin_menu_config.json', 'w') as f:
            json.dump(data, f, indent=2)
        return True
    except: return False

def _admin_load_maintenance():
    try:
        if os.path.exists('king/maintenance.json'):
            with open('king/maintenance.json', 'r') as f:
                return json.load(f)
    except: pass
    return {'enabled': False}

def _admin_save_maintenance(data):
    os.makedirs('king', exist_ok=True)
    try:
        with open('king/maintenance.json', 'w') as f:
            json.dump(data, f, indent=2)
        return True
    except: return False

def _admin_db_add_user(target_uid, plan, days, expiry_ts=None):
    conn = get_db_connection()
    if not conn: return False
    try:
        expiry = int(expiry_ts) if expiry_ts else int(time.time()) + days * 86400
        today = datetime.date.today().isoformat()
        row = conn.execute("SELECT user_id FROM users WHERE user_id = ?", (str(target_uid),)).fetchone()
        if row:
            conn.execute("UPDATE users SET plan = ?, expiry = ?, daily_used = 0, create_used = 0, last_reset = ? WHERE user_id = ?", (plan, expiry, today, str(target_uid)))
        else:
            conn.execute("INSERT INTO users (user_id, plan, expiry, daily_used, create_used, last_reset, last_create_time) VALUES (?, ?, ?, 0, 0, ?, 0)", (str(target_uid), plan, expiry, today))
        conn.commit()
        return True
    except Exception as e:
        logger.error(f"add_user: {e}")
        return False

def _sync_reset_user_features(uid):
    """Full-feature subscription: remove any restricted feature row (default = all features)."""
    conn = get_db_connection()
    if not conn: return
    try:
        conn.execute("DELETE FROM user_features WHERE user_id = ?", (str(uid),))
        conn.commit()
    except Exception as e:
        logger.error(f"reset_user_features: {e}")

def _plan_for_days(days):
    return "1w" if days <= 7 else "1m" if days <= 31 else "3m"

def _is_lifetime(expiry):
    return expiry and expiry > time.time() + 20 * 365 * 86400

def _sync_feat_users(page=0, search=None):
    conn = get_db_connection()
    if not conn: return [], 0
    if search:
        rows = conn.execute("SELECT user_id, plan, expiry FROM users WHERE user_id LIKE ? ORDER BY expiry DESC LIMIT ?", (f"%{search}%", FEAT_PAGE_SIZE)).fetchall()
        return rows, len(rows)
    total = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    rows = conn.execute("SELECT user_id, plan, expiry FROM users ORDER BY expiry DESC LIMIT ? OFFSET ?", (FEAT_PAGE_SIZE, page * FEAT_PAGE_SIZE)).fetchall()
    return rows, total

async def _build_feature_users_kb(page=0, search=None):
    rows, total = await asyncio.to_thread(_sync_feat_users, page, search)
    pages = max(1, (total + FEAT_PAGE_SIZE - 1) // FEAT_PAGE_SIZE) if not search else 1
    page = max(0, min(page, pages - 1))
    now = time.time()
    kb, row = [], []
    for r in rows:
        dot = "🟢" if (r[2] or 0) > now else "🔴"
        row.append(InlineKeyboardButton(f"{dot} {r[0]} {r[1]}", callback_data=f"admin_edit_user_{r[0]}"))
        if len(row) == 2:
            kb.append(row); row = []
    if row: kb.append(row)
    if not search and pages > 1:
        nav = []
        if page > 0: nav.append(InlineKeyboardButton("◀ Prev", callback_data=f"admin_feat_page_{page-1}"))
        nav.append(InlineKeyboardButton(f"📄 {page+1}/{pages}", callback_data="admin_ignore"))
        if page < pages - 1: nav.append(InlineKeyboardButton("Next ▶", callback_data=f"admin_feat_page_{page+1}"))
        kb.append(nav)
    kb.append([InlineKeyboardButton("🔍 Search", callback_data="admin_feat_search"),
               InlineKeyboardButton("✍️ Enter ID", callback_data="admin_enter_features_id")])
    if search:
        kb.append([InlineKeyboardButton("❌ Clear", callback_data="admin_manage_features"),
                   InlineKeyboardButton("🔙 Back", callback_data="admin_panel")])
    else:
        kb.append([InlineKeyboardButton("🔙 Back", callback_data="admin_panel"),
                   InlineKeyboardButton("🔄 Refresh", callback_data=f"admin_feat_page_{page}")])
    if search:
        head = f"🔍 Search: <code>{search}</code> ({total} found)" if rows else f"🔍 No user found for <code>{search}</code>"
    else:
        head = f"👥 Users: {total}"
    text = f"🎛 <b>Edit Permissions</b>\n\n{head}\n🟢 active  🔴 expired\n\nSelect a user, search, or enter ID manually:"
    return text, InlineKeyboardMarkup(kb)

def _admin_db_remove_user(target_uid):
    conn = get_db_connection()
    if not conn: return False
    try:
        conn.execute("DELETE FROM users WHERE user_id = ?", (str(target_uid),))
        conn.commit()
        return True
    except: return False

def _admin_db_extend(target_uid, seconds):
    conn = get_db_connection()
    if not conn: return False
    try:
        row = conn.execute("SELECT expiry FROM users WHERE user_id = ?", (str(target_uid),)).fetchone()
        if not row: return False
        current = row[0] if row[0] else 0
        base = max(current, int(time.time()))
        new_expiry = base + int(seconds)
        conn.execute("UPDATE users SET expiry = ? WHERE user_id = ?", (new_expiry, str(target_uid)))
        conn.commit()
        return True
    except Exception as e: 
        logger.error(f"extend err: {e}")
        return False

def _admin_db_reset_usage(target_uid):
    conn = get_db_connection()
    if not conn: return False
    try:
        today = datetime.date.today().isoformat()
        conn.execute("UPDATE users SET daily_used = 0, create_used = 0, last_reset = ? WHERE user_id = ?", (today, str(target_uid)))
        conn.commit()
        return True
    except: return False

async def _admin_broadcast_send(context, text):
    conn = get_db_connection()
    if not conn: return 0, 0
    try:
        rows = conn.execute("SELECT user_id FROM users WHERE plan != 'none' AND expiry > ?", (int(time.time()),)).fetchall()
    except:
        return 0, 0
    sent = failed = 0
    for r in rows:
        try:
            await context.bot.send_message(chat_id=int(r[0]), text=text, parse_mode="HTML")
            sent += 1
        except:
            failed += 1
        await asyncio.sleep(0.05)
    return sent, failed

async def _admin_show_track(query):
    conn = get_db_connection()
    if not conn:
        return await safe_edit(query, "❌ DB not available", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="admin_panel")]]))
    try:
        rows = conn.execute("SELECT user_id, plan, expiry FROM users ORDER BY expiry DESC").fetchall()
    except:
        rows = []
    now = int(time.time())
    active = [r for r in rows if r[2] and r[2] > now]
    expired = [r for r in rows if not r[2] or r[2] <= now]
    lines = ["👥 <b>User Tracker</b>", "", f"✅ Active: {len(active)} | ❌ Expired: {len(expired)}", ""]
    if active:
        lines.append("<b>🟢 ACTIVE</b>")
        for r in active[:20]:
            days_left = (r[2] - now) // 86400
            lines.append(f"• <code>{r[0]}</code> {r[1]} — {days_left}d")
    if expired:
        lines.append("")
        lines.append("<b>🔴 EXPIRED</b>")
        for r in expired[:10]:
            lines.append(f"• <code>{r[0]}</code> {r[1]}")
    text = "\n".join(lines)
    if len(text) > 4000:
        text = text[:3990] + "..."
    await safe_edit(query, text, reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="admin_panel")]]), parse_mode="HTML")

async def _admin_show_usage(query):
    conn = get_db_connection()
    if not conn:
        return await safe_edit(query, "❌ DB not available", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="admin_panel")]]))
    try:
        rows = conn.execute("SELECT user_id, plan, daily_used, create_used, expiry FROM users ORDER BY daily_used DESC LIMIT 20").fetchall()
    except:
        rows = []
    if not rows:
        return await safe_edit(query, "📈 No usage data", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="admin_panel")]]))
    now = int(time.time())
    lines = ["📈 <b>Usage Report</b>", ""]
    for r in rows:
        status = "🟢" if r[4] and r[4] > now else "🔴"
        lines.append(f"{status} <code>{r[0]}</code> {r[1]}")
        lines.append(f"   💰 Daily: {r[2]} | 📦 Create: {r[3]}")
    text = "\n".join(lines)
    if len(text) > 4000:
        text = text[:3990] + "..."
    await safe_edit(query, text, reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="admin_panel")]]), parse_mode="HTML")

def _admin_save_welcome_config(data):
    os.makedirs('king', exist_ok=True)
    try:
        with open('king/welcome_config.json', 'w') as f:
            json.dump(data, f, indent=2)
        return True
    except: return False

# Phase 5: Donor helpers
def _donor_read():
    path = 'donors/donors.txt'
    if not os.path.exists(path): return []
    out = []
    try:
        with open(path, 'r') as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith('#') or ':' not in line: continue
                parts = line.split(':', 1)
                if parts[0] and parts[1]:
                    out.append({'email': parts[0].strip(), 'password': parts[1].strip()})
    except: pass
    return out

def _car_db_parse():
    path = 'donors/car_donors_db.txt'
    if not os.path.exists(path): return {}
    stock = {}
    try:
        with open(path, 'r') as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith('#'): continue
                if line.startswith('CAR:'):
                    rest = line[4:].lstrip()
                    cp = rest.split(':', 2)
                    if len(cp) >= 2:
                        try:
                            cid = int(cp[1])
                            stock[cid] = stock.get(cid, 0) + 1
                        except: pass
                    continue
                if line.startswith('ACCOUNT:'): continue
                parts = line.split(':')
                if len(parts) >= 4:
                    try:
                        cid = int(parts[3])
                        stock[cid] = stock.get(cid, 0) + 1
                    except: pass
    except: pass
    return stock

async def _donor_inject_all(status_msg):
    donors = _donor_read()
    if not donors:
        try: await status_msg.edit_text("No donors found")
        except: pass
        return (0, 0)
    proxy = await get_async_proxy()
    total = len(donors)
    injected = failed = 0
    start_t = time.time()
    last_edit = [0]
    current = [""]

    async def _update(force=False):
        now = time.time()
        if not force and (now - last_edit[0]) < 2.5: return
        last_edit[0] = now
        done = injected + failed
        pct = int(done / total * 100) if total > 0 else 0
        bar = _progress_bar(pct, 20)
        elapsed = int(now - start_t)
        lines = [
            "💉 <b>Max Donor Injection</b>",
            "",
            f"[{bar}] {pct}% ({done}/{total})",
            "",
        ]
        if current[0]:
            lines.append(f"📍 Current: <code>{current[0]}</code>")
            lines.append("")
        lines.append(f"✅ Injected: <b>{injected}</b>")
        lines.append(f"❌ Failed:   <b>{failed}</b>")
        if done > 0:
            avg = elapsed / done
            eta = int(avg * (total - done))
            lines.append("")
            lines.append(f"⏱ {elapsed}s  ⏳ ETA {eta}s")
            lines.append(f"🚀 Speed: 1 per {avg:.0f}s")
        try:
            await status_msg.edit_text(NL.join(lines), parse_mode="HTML")
        except: pass

    await _update(force=True)
    for i, d in enumerate(donors, 1):
        current[0] = d['email']
        try:
            lg = await login(d['email'], d['password'], proxy=proxy)
            if not lg or 'idToken' not in lg:
                failed += 1
            else:
                ok = await inject_money(lg['idToken'], lg['localId'], proxy=proxy)
                if ok: injected += 1
                else: failed += 1
        except:
            failed += 1
        await _update()
        await asyncio.sleep(10)
    await _update(force=True)
    return (injected, failed)


async def _donor_check_all(status_msg):
    donors = _donor_read()
    if not donors:
        try: await status_msg.edit_text("No donors")
        except: pass
        return []
    proxy = await get_async_proxy()
    total = len(donors)
    results = []
    ok_cnt = low_cnt = dead_cnt = 0
    start_t = time.time()
    last_edit = [0]
    current = [""]

    async def _update(force=False):
        now = time.time()
        if not force and (now - last_edit[0]) < 2.5: return
        last_edit[0] = now
        done = len(results)
        pct = int(done / total * 100) if total > 0 else 0
        bar = _progress_bar(pct, 20)
        elapsed = int(now - start_t)
        lines = [
            "🔍 <b>Checking Donors</b>",
            "",
            f"[{bar}] {pct}% ({done}/{total})",
            "",
        ]
        if current[0]:
            last_r = results[-1] if results else None
            if last_r and last_r['coins'] is not None:
                status_icon = "✅" if last_r['coins'] >= 2000 else "⚠️"
                lines.append(f"📍 Current: <code>{current[0][:28]}</code>")
                lines.append(f"   {status_icon} {last_r['coins']:,} coins")
            else:
                lines.append(f"📍 Current: <code>{current[0][:28]}</code>")
                lines.append(f"   ❌ login fail")
            lines.append("")
        lines.append(f"✅ OK (>2000):   {ok_cnt}")
        lines.append(f"⚠️ Low (<2000):  {low_cnt}")
        lines.append(f"❌ Dead:         {dead_cnt}")
        if done > 0:
            avg = elapsed / done
            eta = int(avg * (total - done))
            lines.append("")
            lines.append(f"⏱ {elapsed}s  ⏳ ETA {eta}s")
        try:
            await status_msg.edit_text(NL.join(lines), parse_mode="HTML")
        except: pass

    await _update(force=True)
    for i, d in enumerate(donors, 1):
        current[0] = d['email']
        coins = None
        try:
            lg = await login(d['email'], d['password'], proxy=proxy)
            if lg and 'idToken' in lg:
                coins = await get_coins(lg['idToken'], lg['localId'], proxy=proxy)
        except: pass
        results.append({'email': d['email'], 'coins': coins})
        if coins is None:
            dead_cnt += 1
        elif coins < 2000:
            low_cnt += 1
        else:
            ok_cnt += 1
        await _update()
        await asyncio.sleep(3)
    await _update(force=True)
    return results


# Phase 6: Car Transfer helpers
def _car_db_load():
    path = 'donors/car_donors_db.txt'
    if not os.path.exists(path): return {}
    out = {}
    current_acc = None
    try:
        with open(path, 'r') as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith('#'): continue
                if line.startswith('ACCOUNT:'):
                    rest = line[8:].lstrip()
                    ap = rest.split(':')
                    if len(ap) >= 2:
                        current_acc = {'email': ap[0], 'password': ap[1]}
                    continue
                if line.startswith('CAR:'):
                    if not current_acc: continue
                    rest = line[4:].lstrip()
                    cp = rest.split(':', 2)
                    if len(cp) >= 2:
                        try:
                            cid = int(cp[1])
                            out.setdefault(cid, []).append({'instance': cp[0], 'email': current_acc['email'], 'password': current_acc['password']})
                        except: pass
                    continue
                parts = line.split(':')
                if len(parts) >= 4:
                    try:
                        cid = int(parts[3])
                        out.setdefault(cid, []).append({'instance': parts[2], 'email': parts[0], 'password': parts[1]})
                    except: pass
    except: pass
    return out

def _p2p_headers(token, device, room, with_ct=False):
    h = {'X-Firebase-Token': f'Bearer {token}', 'X-Client-Platform': 'ANDROID', 'X-Client-Version': VERSION, 'X-Client-DeviceId': device, 'X-Photon-Room': room, 'X-Unity-Version': UNITY_VER, 'Accept': '*/*', 'User-Agent': USER_AGENT}
    if with_ct: h['Content-Type'] = 'application/json; charset=utf-8'
    return h

async def _warmup_session(id_token, device_id, proxy):
    try:
        async with _game_session(proxy, 20) as s:
            async with s.get(CONFIG_URL, headers={"X-Unity-Version": UNITY_VER}) as r: await r.read()
    except: pass
    h1 = {"X-Firebase-Token": f"Bearer {id_token}", "X-Client-Platform": "ANDROID", "X-Client-Version": VERSION, "X-Client-DeviceId": device_id, "X-Unity-Version": UNITY_VER}
    try:
        async with _game_session(proxy, 20) as s:
            async with s.post(SESSION_START_URL, headers=h1, json={}) as r: await r.read()
    except: pass
    await asyncio.sleep(1.5)
    h2 = {"Authorization": f"Bearer {id_token}", "Content-Type": "application/json", "X-Unity-Version": UNITY_VER, "User-Agent": USER_AGENT}
    try:
        async with _game_session(proxy, 30) as s:
            async with s.post(MASTER_STARTUP_URL, headers=h2, json={"data": "1"}) as r: await r.read()
    except: pass
    await asyncio.sleep(2)
    try:
        async with _game_session(proxy, 20) as s:
            async with s.post(SESSION_EXTEND_URL, headers=h1, json={}) as r: await r.read()
    except: pass

async def _unlock_slots_ft(id_token, uid, email, pw, count, proxy, progress_cb=None):
    bought = 0
    token = id_token
    if progress_cb:
        try: await progress_cb(0, count)
        except: pass
    for attempt in range(count + 5):
        if bought >= count: break
        h = {"Authorization": f"Bearer {token}", "Content-Type": "application/json", "X-Unity-Version": UNITY_VER}
        payload = {"ProductId": "garageSlot", "PayLoad": {"GarageId": 0}}
        enc = encrypt_data(payload, uid)
        try:
            async with _game_session(proxy, 30) as s:
                async with s.post(SLOT_PURCHASE_URL, headers=h, json={"data": enc}) as r:
                    if r.status == 200:
                        d = await r.json(content_type=None)
                        res = d.get('result', {})
                        code = res.get('code') if isinstance(res, dict) else res
                        if code == 1:
                            bought += 1
                            if progress_cb:
                                try: await progress_cb(bought, count)
                                except: pass
                        elif code in (296, 297, 2):
                            lg = await login(email, pw, proxy=proxy)
                            if lg and 'idToken' in lg: token = lg['idToken']
                            await asyncio.sleep(1)
                            continue
                        else:
                            break
        except:
            break
        await asyncio.sleep(3)
    return bought


async def _count_target_cars_ft(id_token, uid, proxy):
    h = {"Authorization": f"Bearer {id_token}", "Content-Type": "application/json", "X-Client-Platform": "ANDROID", "X-Client-Version": VERSION, "X-Client-DeviceId": gen_device_id(), "X-Unity-Version": UNITY_VER, "User-Agent": USER_AGENT}
    try:
        async with _game_session(proxy, 30) as s:
            async with s.post(f"{CF_BASE}/{EP_GET_ALL_CARS}", json={"data": {}}, headers=h) as r:
                if r.status != 200: return (None, f"HTTP {r.status}")
                d = await r.json()
    except Exception as e: return (None, str(e)[:60])
    result = d.get('result', {})
    enc = result.get('data', '') if isinstance(result, dict) else ''
    if not enc: return (0, None)
    try:
        raw = base64.b64decode(enc + '==')
        xk = get_xor_key(uid)
        blob = brotli.decompress(xor_bytes(raw, xk))
        cars = re.findall(rb'car\d+(?:_[A-Za-z0-9]+)+', blob)
        return (len(cars), None)
    except Exception as e: return (None, str(e)[:60])

async def _transfer_one_car_ft(donor_email, donor_pw, donor_instance, car_id, target_uid, target_token, target_game_id, proxy):
    dl = await login(donor_email, donor_pw, proxy=proxy)
    if not dl or 'idToken' not in dl: return (False, 'donor login fail')
    d_token = dl['idToken']
    d_uid = dl['localId']
    d_dev = gen_device_id()
    t_dev = gen_device_id()
    room = f'{target_game_id}_-1' if target_game_id else f'{d_uid[:8]}_-1'
    await _warmup_session(d_token, d_dev, proxy)
    try:
        url = f'{OG_BASE}/progress-service/v1/cars/validate?carUid={donor_instance}&carId={car_id}'
        async with _game_session(proxy, 30) as s:
            async with s.get(url, headers=_p2p_headers(d_token, d_dev, room)) as r:
                vt = (await r.text()).strip().lower()
                if vt != 'true':
                    return (False, f'validate: {vt[:30]}')
    except Exception as e:
        return (False, f'validate err: {str(e)[:30]}')
    try:
        url = f'{OG_BASE}/check-service/v1/p2p/create'
        body = {'type': 'TRADE', 'acceptorUid': d_uid, 'acceptorCarUid': donor_instance, 'money': 1}
        async with _game_session(proxy, 30) as s:
            async with s.post(url, data=json.dumps(body), headers=_p2p_headers(target_token, t_dev, room, True)) as r:
                ct = await r.text()
                try: txid = json.loads(ct).get('transactionId')
                except: txid = None
                if not txid: return (False, f'create: {ct[:30]}')
    except Exception as e:
        return (False, f'create err: {str(e)[:30]}')
    try:
        url = f'{OG_BASE}/check-service/v1/p2p/accept'
        body = {'type': 'TRADE', 'transactionId': txid, 'creatorUid': target_uid, 'acceptorCarUid': donor_instance, 'money': 1}
        async with _game_session(proxy, 30) as s:
            async with s.post(url, data=json.dumps(body), headers=_p2p_headers(d_token, d_dev, room, True)) as r:
                at = await r.text()
                if r.status == 200 and 'COMPLETE' in at:
                    return (True, 'P2P ok')
                return (False, f'accept: {at[:30]}')
    except Exception as e:
        return (False, f'accept err: {str(e)[:30]}')

async def _run_car_transfer_ft(target_email, target_pw, configs, wait_msg):
    try:
        await wait_msg.edit_text("🚗 Logging into target...")
        tl = await login(target_email, target_pw)
        if not tl or 'idToken' not in tl:
            await wait_msg.edit_text("❌ Target login failed.")
            return
        target_token = tl['idToken']
        target_uid = tl['localId']
        proxy = await get_async_proxy()
        await wait_msg.edit_text("🔥 Warming up target...")
        await _warmup_session(target_token, gen_device_id(), proxy)
        await wait_msg.edit_text("🔍 Checking garage capacity...")
        count, err = await _count_target_cars_ft(target_token, target_uid, proxy)
        total_needed = sum(c['quantity'] for c in configs)
        if count is None:
            await wait_msg.edit_text(f"❌ Could not read garage: {err}")
            return
        MAX_CARS = 20
        if count + total_needed > MAX_CARS:
            await wait_msg.edit_text(f"🚫 Not enough slots.\n\nHave: {count}/{MAX_CARS}\nNeed: {total_needed} more\n\nReduce quantity or clear garage.")
            return
        target_game_id = None
        cars, _ = await _fetch_garage_cars(target_email, target_pw)
        if cars:
            parts = cars[0]['instance'].split('_')
            target_game_id = parts[1] if len(parts) > 1 else None
        donor_map = _car_db_load()
        if not donor_map:
            await wait_msg.edit_text("❌ Car DB empty. Upload first (Admin → Upload Car DB).")
            return
        transferred = failed = 0
        skipped = 0
        # NL uses module-level value (no local shadow)
        for cfg in configs:
            car_id = cfg['car_id']
            qty = cfg['quantity']
            pool = donor_map.get(car_id, [])
            if not pool:
                skipped += qty
                failed += qty
                continue
            done = 0
            for donor in pool:
                if done >= qty: break
                overall_done = transferred + failed
                pct = int(overall_done / total_needed * 100) if total_needed > 0 else 0
                bar = _progress_bar(pct, 20)
                cur_name = CAR_NAMES.get(car_id, "Car " + str(car_id))
                await wait_msg.edit_text(
                    "🚗 <b>Car Transfer</b>" + NL + NL +
                    f"[{bar}] {pct}% ({overall_done}/{total_needed})" + NL + NL +
                    f"📍 Current: {cur_name} (ID {car_id})" + NL +
                    f"   Batch: {done+1}/{qty}" + NL + NL +
                    f"✅ Transferred: {transferred}" + NL +
                    f"❌ Failed: {failed}",
                    parse_mode="HTML"
                )
                ok, msg = await _transfer_one_car_ft(donor['email'], donor['password'], donor['instance'], car_id, target_uid, target_token, target_game_id, proxy)
                if ok:
                    done += 1
                    transferred += 1
                else:
                    failed += 1
                await asyncio.sleep(1)
            if done < qty:
                failed += (qty - done)
        await wait_msg.edit_text(f"✅ Car Transfer Done{NL}{NL}📦 Requested: {total_needed}{NL}✅ Transferred: {transferred}{NL}❌ Failed: {failed}{NL}{NL}↻ Reopen garage in-game", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="shop_menu")]]))
    except Exception as e:
        try: await wait_msg.edit_text(f"❌ Error: {str(e)[:120]}")
        except: pass

# Phase 8a: Progress bar helpers
def _progress_bar(percent, width=10):
    percent = max(0, min(100, int(percent)))
    filled = int(percent / 100 * width)
    return "█" * filled + "░" * (width - filled)

async def _prog_edit(m, title, pct, label="", extra=""):
    try:
        bar = _progress_bar(pct)
        text = f"{title}\n\n[{bar}] {pct}%"
        if label:
            text += f"\n⚡ {label}"
        if extra:
            text += f"\n\n{extra}"
        if hasattr(m, "edit_text"):
            await m.edit_text(text, parse_mode="HTML")
        elif hasattr(m, "message") and hasattr(m.message, "edit_text"):
            await m.message.edit_text(text, parse_mode="HTML")
    except:
        pass


def pop_account(file_path):
    if not os.path.exists(file_path): return None
    with open(file_path, 'r', encoding='utf-8') as f:
        lines = [x.strip() for x in f if x.strip()]
    if not lines: return None
    account = lines[0]
    with open(file_path, 'w', encoding='utf-8') as f:
        f.write(chr(10).join(lines[1:]))
    return account


def _wi(v): return struct.pack('<i', int(v))
def _wq(v): return struct.pack('<q', int(v))
def _wH(v): return struct.pack('<H', int(v))
def _wstr(s):
    if s is None: return _wi(-1)
    u = s.encode('utf-8')
    return _wi(~len(u)) + _wi(len(s)) + u
def _wlist_int(vals):
    if vals is None: return _wi(-1)
    return _wi(len(vals)) + b''.join((_wi(v) for v in vals))
def _wdict_int_int(d):
    if d is None: return _wi(-1)
    return _wi(len(d)) + b''.join((_wi(k) + _wi(v) for k, v in d.items()))
def _wdict_int_str(d):
    if d is None: return _wi(-1)
    buf = _wi(len(d))
    for k, v in d.items():
        buf += _wi(k)
        if v is None: buf += _wi(-1)
        else:
            u = v.encode('utf-8')
            buf += _wi(~len(u)) + _wi(len(v)) + u
    return buf

_VIP_KEY_IDX = {'LocalID': 0, 'Name': 1, 'Wheels': 2, 'MatTypes': 3, 'Calipers': 4, 'Brakes': 5, 'Gender': 6, 'EquipmentsMale.bag': 19, 'EquipmentsMale.beard': 20, 'EquipmentsMale.cap': 21, 'EquipmentsMale.face': 22, 'EquipmentsMale.glasses': 23, 'EquipmentsMale.gloves': 24, 'EquipmentsMale.hair': 25, 'EquipmentsMale.mask': 26, 'EquipmentsMale.pants': 27, 'EquipmentsMale.shoes': 28, 'EquipmentsMale.top': 29, 'EquipmentsMale.SelectedEquipments': 30, 'EquipmentsFemale.bag': 31, 'EquipmentsFemale.beard': 32, 'EquipmentsFemale.cap': 33, 'EquipmentsFemale.face': 34, 'EquipmentsFemale.glasses': 35, 'EquipmentsFemale.gloves': 36, 'EquipmentsFemale.hair': 37, 'EquipmentsFemale.mask': 38, 'EquipmentsFemale.pants': 39, 'EquipmentsFemale.shoes': 40, 'EquipmentsFemale.top': 41, 'EquipmentsFemale.SelectedEquipments': 42, 'Other.Flags': 43, 'Other.Animations': 44, 'Other.SelectedAnimations': 45, 'Other.Eggs': 46, 'Other.Homes': 48, 'Other.PoliceBodyKits': 49, 'Other.PoliceSounds': 50}

def _vip_serialize_player_records(data_dict, uid):
    _LONG64 = {'Calipers', 'Brakes', 'Other.Animations', 'Other.Homes'}
    entries = [(k, v) for k, v in data_dict.items() if k in _VIP_KEY_IDX]
    buf = _wi(len(entries))
    for key, value in entries:
        kidx = _VIP_KEY_IDX[key]
        if key in ('LocalID', 'Name'):
            vb = _wstr(value)
        elif key in _LONG64:
            vb = _wq(int(value))
        elif key == 'Other.Flags':
            vb = _wdict_int_int(value)
        elif key == 'Other.PoliceBodyKits':
            vb = _wdict_int_str(value)
        elif isinstance(value, list):
            vb = _wlist_int(value)
        else:
            vb = _wi(int(value) if value is not None else 0)
        buf += _wH(kidx) + _wi(len(vb)) + vb
    return base64.b64encode(_vip_xor(brotli.compress(buf), _vip_xor_key(uid))).decode('utf-8')

async def vip_unlock_all(id_token, uid, proxy=None, update_cb=None):
    h = {'Content-Type': 'application/json', 'Authorization': f'Bearer {id_token}', 'X-Unity-Version': UNITY_VER, 'User-Agent': USER_AGENT}
    cloth = list(range(200))
    sel = [2, 2, -2, -2, -2, 0, -2, -2, 1, 0, -2]
    data = {'LocalID': uid, 'Name': 'Player', 'Gender': 0, 'Wheels': list(range(1, 219)) + [220], 'MatTypes': 255, 'Calipers': 125, 'Brakes': 125, 'EquipmentsMale.hair': cloth, 'EquipmentsMale.beard': cloth, 'EquipmentsMale.cap': cloth, 'EquipmentsMale.face': cloth, 'EquipmentsMale.mask': cloth, 'EquipmentsMale.top': cloth, 'EquipmentsMale.gloves': cloth, 'EquipmentsMale.bag': cloth, 'EquipmentsMale.pants': cloth, 'EquipmentsMale.shoes': cloth, 'EquipmentsMale.glasses': cloth, 'EquipmentsMale.SelectedEquipments': sel, 'EquipmentsFemale.hair': cloth, 'EquipmentsFemale.beard': cloth, 'EquipmentsFemale.cap': cloth, 'EquipmentsFemale.face': cloth, 'EquipmentsFemale.mask': cloth, 'EquipmentsFemale.top': cloth, 'EquipmentsFemale.gloves': cloth, 'EquipmentsFemale.bag': cloth, 'EquipmentsFemale.pants': cloth, 'EquipmentsFemale.shoes': cloth, 'EquipmentsFemale.glasses': cloth, 'EquipmentsFemale.SelectedEquipments': sel, 'Other.Animations': 549755813887, 'Other.Homes': 15, 'Other.SelectedAnimations': [1, 2, 3, 4, 5, 6, 7, 8], 'Other.Flags': {**{0: 3}, **{i: 1 for i in range(1, 250)}}}
    try:
        if update_cb: await update_cb('Packing records...')
        p = _vip_serialize_player_records(data, uid)
        await asyncio.sleep(2)
        if update_cb: await update_cb('Uploading to server...')
        async with _game_session(proxy, 30) as s:
            async with s.post(f'{CF_BASE}/SavePlayerRecords26_1', json={'data': p}, headers=h) as r:
                return r.status == 200
    except Exception as e:
        logger.error(f'vip_unlock_all:{e}')
        return False

async def vip_unlock_cars(id_token: str, uid: str, police=False, air=False, bodykits=False, update_callback=None, proxy=None):
    import re as _re2, struct as _s2
    h = {'Content-Type': 'application/json', 'Authorization': f'Bearer {id_token}', 'X-Unity-Version': UNITY_VER, 'User-Agent': USER_AGENT}
    if police:
        if update_callback: await update_callback('Setting global police records...')
        _all = '#'.join((str(i) for i in range(30)))
        g = {'LocalID': uid, 'Other.PoliceBodyKits': {k: _all for k in range(5)}, 'Other.PoliceSounds': list(range(30)), 'Other.Flags': {i: 3 if i == 0 else 1 for i in range(250)}, 'Other.Homes': 15, 'Other.Animations': 549755813887, 'Other.SelectedAnimations': [1, 2, 3, 4, 5, 6, 7, 8]}
        try:
            async with _game_session(proxy, 30) as _s:
                async with _s.post(f'{CF_BASE}/SavePlayerRecords26_1', json={'data': _vip_serialize_player_records(g, uid)}, headers=h) as _r:
                    pass
        except Exception as _e:
            logger.error(f'vip global police:{_e}')
    if update_callback: await update_callback('Getting car list...')
    try:
        async with _game_session(proxy, 30) as _s:
            async with _s.post(f'{CF_BASE}/{EP_GET_ALL_CARS}', json={'data': {}}, headers=h) as _r:
                _d = await _r.json(content_type=None)
        _b64 = _d.get('result', {}).get('data', '')
        if not _b64: return 0
        xkk = _vip_xor_key(uid)
        BLOB = brotli.decompress(_vip_xor(base64.b64decode(_b64 + '=='), xkk))
    except Exception as _e:
        logger.error(f'vip GetAllCars:{_e}')
        return 0
    cars = [m.decode() for m in _re2.findall(rb'car\d+(?:_[A-Za-z0-9]+)+', BLOB)]
    if not cars:
        if update_callback: await update_callback('No cars found!')
        return 0
    _p = bytes([9]) + b'.{4}' + bytes([10]) + b'(?:.{3}(?:' + _re2.escape(bytes([0])) + b'|' + _re2.escape(bytes([255])) + b')){8}'
    _st = [m.start() + 4 for m in _re2.finditer(_p, BLOB[4:], _re2.DOTALL)]
    _st.append(len(BLOB))
    _bl = [BLOB[_st[i]:_st[i + 1]] for i in range(len(_st) - 1)]
    cblobs = {cars[i]: _bl[i] for i in range(min(len(cars), len(_bl)))}
    if update_callback: await update_callback(f'Found {len(cars)} cars. Processing...')
    success = 0
    sem = asyncio.Semaphore(1)
    _POL = bytes.fromhex('040100050000000000000000ffffffffffffffffffffffffffffffff010000000000000000'[:58])
    sticky_session = _game_session(proxy)

    async def _save(ci, idx=0):
        nonlocal success
        async with sem:
            try:
                if ci not in cblobs: return
                b = bytearray(cblobs[ci])
                srch = _s2.pack('<i', len(ci)) + ci.encode()
                pos = bytes(b).find(srch)
                if pos < 0:
                    slot_bytes2 = _s2.pack('<i', idx)
                    ci_bytes2 = _wstr(ci)
                    buf2 = _wi(2) + _wH(0) + _wi(len(slot_bytes2)) + slot_bytes2 + _wH(1) + _wi(len(ci_bytes2)) + ci_bytes2
                    pl2 = base64.b64encode(_vip_xor(brotli.compress(buf2), xkk)).decode()
                    async with sticky_session.post(f'{CF_BASE}/{EP_SAVE_CAR}', json={'data': pl2}, headers=h) as _r:
                        res2 = await _r.json(content_type=None)
                    if (res2.get('result', {}).get('code') if isinstance(res2.get('result'), dict) else res2.get('result')) == 1:
                        success += 1
                    await asyncio.sleep(1)
                    return
                if police:
                    _poff = next((o for o in range(5, 65) if pos > o and b[pos - o] == 4), None)
                    if _poff: b[pos - _poff:pos - _poff + 29] = _POL
                if air:
                    _aoff = next((o for o in range(1, 20) if pos > o and b[pos - o] == 2), None)
                    if _aoff: b[pos - _aoff:pos - _aoff + 3] = bytes([2, 1, 1])
                pos = bytes(b).find(srch)
                if pos < 0: return
                _ap = bytes([10, 0, 0, 0, 0, 0, 0, 0, 0])
                aidx = bytes(b).rfind(_ap, 0, pos)
                if police and aidx >= 0: b[aidx + 9:aidx + 10] = bytes([1])
                _sl = _s2.pack('<i', idx)
                _ci = _wstr(ci)
                if (police or air) and aidx >= 0 and (pos > 4):
                    ad = bytes(b)[aidx:pos - 4]
                    if len(ad) >= 50:
                        buf = _wi(3) + _wH(0) + _wi(len(_sl)) + _sl + _wH(1) + _wi(len(_ci)) + _ci + _wH(5) + _wi(len(ad)) + ad
                    else:
                        buf = _wi(2) + _wH(0) + _wi(len(_sl)) + _sl + _wH(1) + _wi(len(_ci)) + _ci
                elif bodykits:
                    bbk = _s2.pack('B', 10) + b''.join((_wlist_int(list(range(200))) for _ in range(10)))
                    buf = _wi(3) + _wH(0) + _wi(len(_sl)) + _sl + _wH(1) + _wi(len(_ci)) + _ci + _wH(2) + _wi(len(bbk)) + bbk
                else:
                    buf = _wi(2) + _wH(0) + _wi(len(_sl)) + _sl + _wH(1) + _wi(len(_ci)) + _ci
                pl = base64.b64encode(_vip_xor(brotli.compress(buf), xkk)).decode()
                async with sticky_session.post(f'{CF_BASE}/{EP_SAVE_CAR}', json={'data': pl}, headers=h) as _r:
                    res = await _r.json(content_type=None)
                code = res.get('result', {}).get('code') if isinstance(res.get('result'), dict) else res.get('result')
                if code == 1: success += 1
                await asyncio.sleep(1)
                if update_callback:
                    try: await update_callback(f'Processed {success} cars...')
                    except: pass
            except Exception as _e:
                logger.error(f'vip_save {ci}:{_e}')
    await asyncio.gather(*[_save(c, i) for i, c in enumerate(cars)])
    await sticky_session.close()
    try:
        async with _game_session(proxy, 10) as _sc2:
            async with _sc2.post(f'{CF_BASE}/SavePlayerRecords26_1', json={'data': _vip_serialize_player_records({'LocalID': uid}, uid)}, headers=h) as _r:
                pass
    except: pass
    return success

# Phase 10: Farm System
FARM_DIR = 'farms'
os.makedirs(FARM_DIR, exist_ok=True)

def get_farm_path(uid): return os.path.join(FARM_DIR, f'{uid}.txt')

def load_farm(uid):
    path = get_farm_path(uid)
    if not os.path.exists(path): return []
    with open(path, 'r', encoding='utf-8') as f:
        return [x.strip() for x in f if x.strip()]

def save_farm(uid, lines):
    with open(get_farm_path(uid), 'w', encoding='utf-8') as f:
        f.write(NL.join(lines))

def get_all_farm_users():
    if not os.path.exists(FARM_DIR): return []
    return [f.replace('.txt', '') for f in os.listdir(FARM_DIR) if f.endswith('.txt')]

async def farm_scheduler(app):
    last_run_date = ""
    while True:
        await asyncio.sleep(60)
        now = datetime.datetime.now()
        today_key = now.strftime('%Y-%m-%d')
        if now.hour == 3 and now.minute >= 0 and last_run_date != today_key:
            last_run_date = today_key
            logger.info("[FARM] Starting daily 3 AM auto-farm (Rally)...")
            for uid_str in get_all_farm_users():
                try:
                    if not await user_has_feature(int(uid_str), "auto_farm"): continue
                except Exception: continue
                accounts = load_farm(uid_str)
                if not accounts: continue
                parsed = []
                for acc in accounts:
                    if ':' in acc:
                        e, p = acc.split(':', 1)
                        parsed.append((e.strip(), p.strip()))
                if parsed:
                    try:
                        m = await app.bot.send_message(chat_id=int(uid_str), text=f"⏰ <b>Rally Auto-Farm Started</b>{NL}{NL}Running {len(parsed)} accounts...", parse_mode="HTML")
                        await run_farm_job(int(uid_str), parsed, m)
                    except Exception as e:
                        logger.error(f"Farm sched error for {uid_str}: {e}")



ACTIVITY_LOG_FILE = 'king/account_activity.log'

def log_activity(uid, username, email, action):
    try:
        os.makedirs('king', exist_ok=True)
        now = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        with open(ACTIVITY_LOG_FILE, 'a', encoding='utf-8') as f:
            f.write(f"[{now}] UID: {uid} | User: @{username} | Email: {email} | Action: {action}" + chr(10))
    except Exception as e:
        logger.error(f"Log error: {e}")

sessions: Dict[int, Dict] = {}
pending_injections: set = set()
JOB_CANCEL_FLAGS = {}

# ═══ Stale-job safety net ═══
PENDING_STARTED_AT: Dict[int, float] = {}
STALE_JOB_TIMEOUT_SEC = 1800  # 30 min — auto-clear if stuck longer

def _pending_add(uid):
    pending_injections.add(uid)
    PENDING_STARTED_AT[uid] = time.time()

def _pending_discard(uid):
    pending_injections.discard(uid)
    PENDING_STARTED_AT.pop(uid, None)

def _pending_cleanup_stale():
    now = time.time()
    stale = [u for u, t in list(PENDING_STARTED_AT.items()) if now - t > STALE_JOB_TIMEOUT_SEC]
    for u in stale:
        logger.warning(f"[PENDING] Auto-clearing stale job for {u} (>{STALE_JOB_TIMEOUT_SEC}s)")
        _pending_discard(u)
    return len(stale)

async def _pending_cleanup_loop():
    while True:
        await asyncio.sleep(300)  # every 5 min
        try: _pending_cleanup_stale()
        except Exception as e: logger.error(f"[PENDING] cleanup error: {e}")
BOT_PHOTO_BYTES = None
NL = chr(10)

async def safe_edit(query, text: str, **kw):
    try:
        if query.message.photo: return await query.edit_message_caption(caption=text, **kw)
        return await query.edit_message_text(text=text, **kw)
    except RetryAfter as e:
        await asyncio.sleep(e.retry_after); return await safe_edit(query, text, **kw)
    except: return None

async def ui_edit(update, context, text, reply_markup=None, parse_mode=None):
    """Single-message UI: edit tracked main_msg_id, fallback to send once.
    Deletes user's input messages (except files) for clean chat."""
    chat_id = update.effective_chat.id if update.effective_chat else None
    if chat_id is None:
        return None

    # Track msg from callback query
    if hasattr(update, "callback_query") and update.callback_query and update.callback_query.message:
        try:
            context.user_data["main_msg_id"] = update.callback_query.message.message_id
        except Exception:
            pass

    # Delete user's input message (except documents/photos — file ops need context)
    if update.message:
        try:
            skip_delete = bool(getattr(update.message, "document", None))
            if not skip_delete:
                await update.message.delete()
        except Exception:
            pass

    msg_id = None
    try:
        msg_id = context.user_data.get("main_msg_id") if context else None
    except Exception:
        pass

    if msg_id:
        try:
            msg = await context.bot.edit_message_text(
                chat_id=chat_id, message_id=msg_id,
                text=text, reply_markup=reply_markup, parse_mode=parse_mode,
            )
            return msg
        except telegram_error.BadRequest as e:
            err = str(e).lower()
            if "not modified" in err or "message is not modified" in err:
                return
        except Exception:
            pass

    try:
        sent = await context.bot.send_message(
            chat_id=chat_id, text=text,
            reply_markup=reply_markup, parse_mode=parse_mode,
        )
        if context:
            try:
                context.user_data["main_msg_id"] = sent.message_id
            except Exception:
                pass
        return sent
    except Exception as e:
        logger.error(f"ui_edit send failed: {e}")
        return None

async def send_main_menu(update: Update, context: ContextTypes.DEFAULT_TYPE, is_edit=False, message_id=None, chat_id=None):
    if update.callback_query and update.callback_query.message:
        try:
            context.user_data["main_msg_id"] = update.callback_query.message.message_id
        except Exception:
            pass
    if update.message and not getattr(update.message, "document", None):
        try:
            await update.message.delete()
        except Exception:
            pass
    uid = update.message.from_user.id if update.message else update.callback_query.from_user.id
    sub = await check_subscription(uid)
    sess = sessions.get(uid)
    
    if not sess:
        text = (
            "⚡ <b> 𝗝𝗔𝗫𝗢𝗢  𝗧𝗢𝗢𝗟 𝗖𝗣𝗠 </b> ⚡\n"
            "▰▰▰▰▰▰▰▰▰▰▰▰▰▰▰\n\n"
            "👋 <b>Welcome to Premium Bot</b>\n\n"
            "🎯 <b>What you get:</b>\n"
            "✅ 50M Cash Injection\n"
            "✅ King Rank Unlock\n"
            "✅ Coins Auto-Farm (36 drags)\n"
            "✅ Car Transfer (CPM2 → CPM2)\n"
            "✅ Unlock Garage Slots\n"
            "✅ Vynils Transfer\n\n"
            "👇 <b>Get Started:</b>"
        )
        row = [InlineKeyboardButton("🔐 Login", callback_data="start_login")]
        if await is_any_admin(uid):
            row.append(InlineKeyboardButton("👑 Admin Panel", callback_data="admin_panel"))
        kb = InlineKeyboardMarkup([row])
        if is_edit and update.callback_query:
            await safe_edit(update.callback_query, text, reply_markup=kb, parse_mode="HTML")
        elif message_id and chat_id:
            try:
                await context.bot.edit_message_text(chat_id=chat_id, message_id=message_id, text=text, reply_markup=kb, parse_mode="HTML")
            except:
                await ui_edit(update, context, text, reply_markup=kb, parse_mode="HTML")
        else:
            await ui_edit(update, context, text, reply_markup=kb, parse_mode="HTML")
        return

    text = (
        f"⚡ <b>Welcome to jaxoo Brand</b> ⚡\n\n"
        f"✅ Logged in: <code>{sess['email']}</code>\n"
        f"📊 Plan: <b>{sub['plan'].upper()}</b>\n"
        f"🔋 Left: <b>{sub['left']}</b> (Inj) | <b>{sub.get('create_left', 0)}</b> (Create)\n\n"
        f"👇 Select an option:"
    )
    
    feats = sub.get("features", ALL_FEATURES)
    all_btns = []
    if "create_account" in feats:
        all_btns.append(InlineKeyboardButton("🚀 Create Acc", callback_data="create_only"))
    all_btns.append(InlineKeyboardButton("👤 Account", callback_data="account_services"))
    
    cat_names = {
        "shop": "🛒 Services",
        "cars": "🚗 Garage",
        "vip": "💎 VIP Pass",
        "farming": "🌾 Auto Farm"
    }
    for _ckey, (_clabel, _cfeats) in FEATURE_CATEGORIES.items():
        if _ckey == "account": continue
        if any(f in feats and f in SHOP_MENU_FEATURES for f in _cfeats):
            btn_lbl = cat_names.get(_ckey, _clabel)
            all_btns.append(InlineKeyboardButton(btn_lbl, callback_data=f"shop_cat_{_ckey}"))
            
    all_btns.append(InlineKeyboardButton("💳 Balance", callback_data="refresh_balance"))
    if "bulk_inject" in feats:
        all_btns.append(InlineKeyboardButton("📁 Bulk TXT", callback_data="bulk_help"))
    if await is_any_admin(uid):
        all_btns.append(InlineKeyboardButton("👑 Admin Panel", callback_data="admin_panel"))
    all_btns.append(InlineKeyboardButton("🚪 Logout", callback_data="logout"))
    
    buttons = []
    for i in range(0, len(all_btns), 2):
        chunk = all_btns[i:i+2]
        if len(chunk) == 1:
            chunk.append(InlineKeyboardButton("🔄 Refresh", callback_data="main_menu"))
        buttons.append(chunk)
    kb = InlineKeyboardMarkup(buttons)

    if BOT_PHOTO_BYTES and not message_id:
        try:
            await context.bot.send_photo(chat_id=uid, photo=BOT_PHOTO_BYTES, caption=text, reply_markup=kb, parse_mode="HTML")
            return
        except: pass
    if message_id and chat_id:
        try:
            await context.bot.edit_message_text(chat_id=chat_id, message_id=message_id, text=text, reply_markup=kb, parse_mode="HTML")
            return
        except: pass
    if is_edit and update.callback_query:
        await safe_edit(update.callback_query, text, reply_markup=kb, parse_mode="HTML")
    elif update.message:
        await ui_edit(update, context, text, reply_markup=kb, parse_mode="HTML")

async def cmd_addfarm(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await user_has_feature(update.message.from_user.id, "auto_farm"):
        return await ui_edit(update, context, _DENIED_TXT, parse_mode="HTML")
    uid = update.message.from_user.id
    if not update.message.text or len(update.message.text.split()) < 2:
        return await ui_edit(update, context, "❌ Format: <code>/addfarm email:password</code>", parse_mode="HTML")
    accs = update.message.text.split(maxsplit=1)[1].split(NL)
    existing = load_farm(uid)
    combined = list(dict.fromkeys(existing + [a.strip() for a in accs if a.strip()]))
    if len(combined) > 30:
        combined = combined[:30]
        await ui_edit(update, context, "⚠️ Max 30 accounts. Capped to 30.")
    save_farm(uid, combined)
    await ui_edit(update, context, f"✅ Added. Total farm accounts: {len(combined)}/30")

async def cmd_removefarm(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await user_has_feature(update.message.from_user.id, "auto_farm"):
        return await ui_edit(update, context, _DENIED_TXT, parse_mode="HTML")
    uid = update.message.from_user.id
    if not update.message.text or len(update.message.text.split()) < 2:
        return await ui_edit(update, context, "❌ Format: <code>/removefarm email</code>", parse_mode="HTML")
    email_to_remove = update.message.text.split(maxsplit=1)[1].strip()
    accs = load_farm(uid)
    before = len(accs)
    accs = [a for a in accs if not a.startswith(email_to_remove)]
    save_farm(uid, accs)
    await ui_edit(update, context, f"🗑 Removed {before - len(accs)} accounts. Remaining: {len(accs)}")

async def cmd_clearfarm(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await user_has_feature(update.message.from_user.id, "auto_farm"):
        return await ui_edit(update, context, _DENIED_TXT, parse_mode="HTML")
    uid = update.message.from_user.id
    save_farm(uid, [])
    await ui_edit(update, context, "🧹 Farm cleared completely.")

async def cmd_farmstatus(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await user_has_feature(update.message.from_user.id, "auto_farm"):
        return await ui_edit(update, context, _DENIED_TXT, parse_mode="HTML")
    uid = update.message.from_user.id
    accs = load_farm(uid)
    await ui_edit(update, context, f"🌾 <b>Farm Status</b>{NL}{NL}Saved Accounts: {len(accs)}/30{NL}Auto-Run: Daily at 3 AM", parse_mode="HTML")

async def cmd_farmall(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_admin_with_perm(update.message.from_user.id, "farm_all"): return
    users = get_all_farm_users()
    if not users: return await ui_edit(update, context, "❌ No farm users found.")
    msg = await ui_edit(update, context, f"🚀 Triggering Rally farm for {len(users)} users...")
    started = 0
    for u in users:
        accs = load_farm(u)
        parsed = []
        for acc in accs:
            if ':' in acc:
                e, p = acc.split(':', 1)
                parsed.append((e.strip(), p.strip()))
        if parsed:
            try:
                m = await context.bot.send_message(chat_id=int(u), text=f"🚀 <b>Manual Rally Farm Started</b>{NL}{NL}Farming {len(parsed)} accounts...", parse_mode="HTML")
                asyncio.create_task(run_farm_job(int(u), parsed, m))
                started += 1
            except: pass
    await msg.edit_text(f"✅ Rally Farm triggered for {started}/{len(users)} users.")


async def cmd_getlog(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_admin_with_perm(update.message.from_user.id, "view_logs"): return
    if not os.path.exists(ACTIVITY_LOG_FILE):
        return await ui_edit(update, context, "📭 No activity yet.")
    try:
        with open(ACTIVITY_LOG_FILE, 'rb') as f:
            await update.message.reply_document(document=f, filename='activity_log.txt', caption="📋 <b>User Activity Log</b>", parse_mode="HTML")
    except Exception as e:
        await ui_edit(update, context, f"❌ Error: {e}")

async def cmd_clearlog(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_admin_with_perm(update.message.from_user.id, "view_logs"): return
    if os.path.exists(ACTIVITY_LOG_FILE):
        os.remove(ACTIVITY_LOG_FILE)
    await ui_edit(update, context, "🧹 Log cleared successfully.")

async def cmd_diag(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.message.from_user.id
    if uid not in ADMIN_IDS: return
    msg = "🩺 <b>System Diagnostic</b>\n\n"
    
    conn = get_db_connection()
    if conn:
        try:
            count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            msg += f"✅ <b>Database:</b> Connected ({count} users)\n"
        except Exception as e:
            msg += f"❌ <b>Database Error:</b> {e}\n"
    else:
        msg += "❌ <b>Database:</b> Not connected (Turso URL empty or libsql missing)\n"
        
    try:
        os.makedirs('king', exist_ok=True)
        with open('king/test.json', 'w') as f: f.write("{}")
        os.remove('king/test.json')
        msg += "✅ <b>File System:</b> Read/Write OK (king/ folder)\n"
    except Exception as e:
        msg += f"❌ <b>File System Error:</b> {e}\n"
        
    gh = _load_global_hidden()
    msg += f"⚙️ <b>Globally Hidden Features:</b> {len(gh)} ({', '.join(gh[:3])}...)\n"
    msg += f"🎛 <b>Total Features Configured:</b> {len(ALL_FEATURES)}\n"
    
    await update.message.reply_text(msg, parse_mode="HTML")

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.message.from_user.id
    m = _admin_load_maintenance()
    if m.get('enabled') and uid not in ADMIN_IDS:
        return await ui_edit(update, context, "🔧 Bot is under maintenance. Please try again later.")
    if uid in sessions:
        await send_main_menu(update, context, is_edit=False)
        return
    text = (
        "⚡ <b>JAXOO BRAND CPM2</b> ⚡\n"
        "▰▰▰▰▰▰▰▰▰▰▰▰▰▰▰\n\n"
        "👋 <b>Welcome to Premium Bot</b>\n\n"
        "🎯 <b>What you get:</b>\n"
        "✅ 50M Cash Injection\n"
        "✅ King Rank Unlock\n"
        "✅ Coins Auto-Farm (36 drags)\n"
        "✅ Car Transfer (CPM2 → CPM2)\n"
        "✅ Unlock Garage Slots\n"
        "✅ Vynils Transfer\n\n"
        "👇 <b>Get Started:</b>"
    )
    row = [InlineKeyboardButton("🔐 Login", callback_data="start_login")]
    if await is_any_admin(uid):
        row.append(InlineKeyboardButton("👑 Admin Panel", callback_data="admin_panel"))
    kb = InlineKeyboardMarkup([row])
    try:
        if BOT_PHOTO_BYTES:
            await update.message.reply_photo(photo=BOT_PHOTO_BYTES, caption=text, reply_markup=kb, parse_mode="HTML")
        else:
            await ui_edit(update, context, text, reply_markup=kb, parse_mode="HTML")
    except Exception:
        await ui_edit(update, context, text, reply_markup=kb, parse_mode="HTML")

async def cmd_addsub(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await is_admin_with_perm(update.message.from_user.id, "add_user"): return
    if not TURSO_URL: return await ui_edit(update, context, "❌ Turso configured nahi hai, plan add nahi ho sakta.")
    try:
        target, days = int(context.args[0]), int(context.args[1])
        conn = get_db_connection()
        if conn:
            conn.execute("UPDATE users SET plan = ?, expiry = ? WHERE user_id = ?", ("1w" if days<=7 else "1m" if days<=30 else "3m", int(time.time()) + (days*86400), str(target)))
            conn.commit()
        await ui_edit(update, context, "✅ Granted VIP Plan!")
    except: await ui_edit(update, context, "❌ Format: `/addsub <id> <days>`", parse_mode="Markdown")

async def _handle_text_inner(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid, text = update.message.from_user.id, update.message.text.strip()

    # ── Permission gate for admin text-modes ──
    _ADMIN_MODE_PERMS = {
        'await_admin_add_user': 'add_user',
        'await_admin_remove_user': 'remove_user',
        'await_admin_trial': 'give_trial',
        'await_admin_extend_sub': 'extend_sub',
        'await_admin_reset_usage': 'reset_usage',
        'await_broadcast': 'broadcast',
        'await_broadcast_confirm': 'broadcast',
        'await_welcome_text': 'set_welcome',
        'await_admin_new_id': 'add_admin',
        'await_admin_fsub': 'manage_features',
    }
    _m = context.user_data.get('mode')
    if _m in _ADMIN_MODE_PERMS and not await is_admin_with_perm(uid, _ADMIN_MODE_PERMS[_m]):
        context.user_data.pop('mode', None)
        return await ui_edit(update, context, "❌ Permission denied.")
    
    # ─── CREATE ACCOUNT CHECK (Top Priority) ───
    if context.user_data.get("waiting_create_amount"):
        context.user_data["waiting_create_amount"] = False
        if uid not in ADMIN_IDS:
            try:
                user = await get_user_data(uid)
                _lc = user.get("last_create_time", 0)
                if not isinstance(_lc, (int, float)):
                    _lc = 0
                if time.time() - _lc < CREATE_COOLDOWN_SEC:
                    remain = int(CREATE_COOLDOWN_SEC - (time.time() - _lc))
                    return await ui_edit(update, context, f"⏳ Wait {remain//60}m {remain%60}s.")
            except Exception as _e:
                logger.error(f"[CREATE] cooldown check failed for {uid}: {_e}")
        try: count = int(text)
        except: return await ui_edit(update, context, "❌ Invalid number.")
        
        if count < 1 or count > MAX_BATCH_LIMIT: return await ui_edit(update, context, f"❌ Max {MAX_BATCH_LIMIT} allowed.")
        if uid in pending_injections: return await ui_edit(update, context, "⏳ Job already running!")
        
        prompt_id = context.user_data.pop("prompt_msg_id", None)
        if prompt_id:
            try:
                m = await context.bot.edit_message_text(chat_id=update.message.chat_id, message_id=prompt_id, text=f"⏳ <b>Creating {count} accounts...</b>", parse_mode="HTML")
            except:
                m = await ui_edit(update, context, f"⏳ <b>Creating {count} accounts...</b>", parse_mode="HTML")
        else:
            m = await ui_edit(update, context, f"⏳ <b>Creating {count} accounts...</b>", parse_mode="HTML")
        await add_create_usage(uid, count); await update_create_time(uid)
        _pending_add(uid)
        asyncio.create_task(run_create_only_job(uid, count, m))
        return

    mode = context.user_data.get('mode')
    _MODE_FEATURE = {
        "await_rim_id": "car_config", "await_inject_car_creds": "car_transfer", "await_inject_car_config": "car_transfer",
        "await_farm_file": "auto_farm", "await_vynils_src": "vynils_transfer", "await_vynils_tgt": "vynils_transfer",
        "await_vynils_pick": "vynils_transfer", "await_unlock_creds": "unlock_slots", "await_unlock_count": "unlock_slots",
        "await_13k_king": "13k_king",
    }
    _need = _MODE_FEATURE.get(mode)
    if _need and not await user_has_feature(update.message.from_user.id, _need):
        context.user_data.pop('mode', None)
        return await ui_edit(update, context, _DENIED_TXT, parse_mode="HTML")
    
    # ─── BULK INJECT CHECK (Top Priority) ───
    if mode == 'await_bulk_inject' or (not mode and "\n" in text and "@" in text):
        context.user_data.pop('mode', None)
        if not await user_has_feature(uid, 'bulk_inject'):
            return await ui_edit(update, context, _DENIED_TXT, parse_mode="HTML")
        lines = text.split(NL)
        accounts = []
        for line in lines:
            line = line.strip()
            if not line: continue
            if ":" in line: accounts.append(line.split(":", 1))
            elif " " in line: accounts.append(line.split(maxsplit=1))
        
        if not accounts:
            return await ui_edit(update, context, "❌ No valid accounts found. Format: <code>email:password</code>", parse_mode="HTML")
        
        sub = await check_subscription(uid)
        if not sub["active"]: return await ui_edit(update, context, "❌ No active subscription.")
        if uid in pending_injections: return await ui_edit(update, context, "⏳ Injection already running!")
        
        accounts = accounts[:MAX_BATCH_LIMIT]
        if len(accounts) > sub["left"]: 
            return await ui_edit(update, context, f"⚠️ You have {sub['left']} injections left, but sent {len(accounts)}.")
        
        m = await ui_edit(update, context, f"🚀 Found <b>{len(accounts)}</b> accounts. Starting parallel injection...", parse_mode="HTML")
        await add_limit_usage(uid, len(accounts))
        _pending_add(uid)
        asyncio.create_task(run_bulk_job(uid, accounts, m))
        return
    if mode == 'await_change_email':
        context.user_data.pop('mode', None)
        parts = text.split()
        if len(parts) != 3:
            return await ui_edit(update, context, "❌ Format: <code>old_email old_password new_email</code>", parse_mode="HTML")
        old_email, old_pw, new_email = parts
        m = await ui_edit(update, context, "✉️ Changing email...")
        try:
            ok, result = await change_cpm2_account(old_email, old_pw, new_email, old_pw)
            if ok:
                await ui_edit(update, context, f"✅ Email Changed!\n\nOld: {old_email}\nNew: {new_email}")
            else:
                await ui_edit(update, context, f"❌ {result}")
        except Exception as e:
            await ui_edit(update, context, f"❌ Error: {str(e)[:100]}")
        return
    if mode == 'await_change_pass':
        context.user_data.pop('mode', None)
        parts = text.split()
        if len(parts) != 3:
            return await ui_edit(update, context, "❌ Format: <code>email old_password new_password</code>", parse_mode="HTML")
        email, old_pw, new_pw = parts
        m = await ui_edit(update, context, "🔑 Changing password...")
        try:
            ok, result = await change_cpm2_account(email, old_pw, email, new_pw)
            if ok:
                await ui_edit(update, context, f"✅ Password Changed!\n\nAccount: {email}")
            else:
                await ui_edit(update, context, f"❌ {result}")
        except Exception as e:
            await ui_edit(update, context, f"❌ Error: {str(e)[:100]}")
        return

    if mode == 'await_rim_id':
        context.user_data.pop('mode', None)
        try:
            new_id = int(text.strip())
            if new_id < 1 or new_id > 5000:
                raise ValueError
        except ValueError:
            return await ui_edit(update, context, "❌ Enter valid Rim ID (1-5000)")
        sess = sessions.get(uid)
        if not sess:
            return await ui_edit(update, context, "❌ Login first.")
        if uid in pending_injections:
            return await ui_edit(update, context, "⏳ Job running.")
        wait = await ui_edit(update, context, f"🔩 Applying rim {new_id}...")
        _pending_add(uid)
        try:
            await _do_apply_rims(sess['email'], sess['password'], new_id, wait)
        finally:
            _pending_discard(uid)
        return

    mode = context.user_data.get('mode')
    if mode == 'await_admin_features_id':
        context.user_data.pop('mode', None)
        try: target = int(text.strip())
        except: return await ui_edit(update, context, "❌ Invalid ID")
        d_ = await _feat_draft_get(context, target, reset=True)
        kb, status = await _build_user_editor_kb(target, None, d_['feats'], False)
        await ui_edit(update, context, f"🎛 <b>Edit Permissions</b>\n\n<code>{status}</code>", reply_markup=kb, parse_mode="HTML")
        return



    if mode == 'await_admin_feat_search':
        context.user_data.pop('mode', None)
        q_ = "".join(ch for ch in text.strip() if ch.isdigit())
        if not q_: return await ui_edit(update, context, "❌ Send digits of USER_ID")
        t_, kb_ = await _build_feature_users_kb(0, q_)
        return await ui_edit(update, context, t_, reply_markup=kb_, parse_mode="HTML")

    if mode == 'await_admin_fsub':
        f_ = context.user_data.get('fsub') or {}
        try:
            amount = int(text.strip().split()[0])
            if amount <= 0 or amount * {"d": 1, "mo": 30, "y": 365}[f_['unit']] > 36500: raise ValueError
        except Exception:
            return await ui_edit(update, context, "❌ Send a positive number (try again)")
        context.user_data.pop('mode', None)
        ok_, msg_ = await _fsub_apply(context, f_['uid'], f_['unit'], amount)
        context.user_data.pop('fsub', None)
        kb_ = InlineKeyboardMarkup([[InlineKeyboardButton("🎛 Back to editor", callback_data=f"admin_edit_user_{f_['uid']}")]])
        return await ui_edit(update, context, f"👤 <code>{f_['uid']}</code>\n\n{msg_}", reply_markup=kb_, parse_mode="HTML")

    if mode == 'await_admin_add_user' and context.user_data.get('add_unit'):
        unit = context.user_data['add_unit']
        parts = text.split()
        try:
            target = int(parts[0])
            if unit == "life":
                if len(parts) != 1: raise ValueError
                expiry_ts, days, label = LIFETIME_EXPIRY, 36500, "Lifetime ♾"
            else:
                if len(parts) != 2: raise ValueError
                amount = int(parts[1])
                if amount <= 0: raise ValueError
                days = amount * {"d": 1, "mo": 30, "y": 365}[unit]
                if days > 36500: raise ValueError
                expiry_ts = int(time.time()) + days * 86400
                label = f"{amount} {({'d': 'day', 'mo': 'month', 'y': 'year'}[unit])}{'s' if amount != 1 else ''}"
        except Exception:
            ex = "123456789" if unit == "life" else "123456789 30"
            return await ui_edit(update, context, f"❌ Format: <code>{ex}</code>  (try again)", parse_mode="HTML")
        context.user_data.pop('mode', None); context.user_data.pop('add_unit', None)
        plan = "3m" if unit == "life" else _plan_for_days(days)
        ok = _admin_db_add_user(target, plan, days, expiry_ts)
        if ok: _sync_reset_user_features(target)
        exp_txt = "Never" if unit == "life" else datetime.datetime.fromtimestamp(expiry_ts).strftime('%d %b %Y')
        return await ui_edit(update, context, f"{'✅ <b>User Added</b>' if ok else '❌ <b>Failed</b>'}\n\n👤 <code>{target}</code>\n⏳ {label}\n📦 Limit tier: {plan}\n📅 Expires: {exp_txt}", parse_mode="HTML")

    if mode == 'await_admin_add_user':
        context.user_data.pop('mode', None)
        parts = text.split()
        if len(parts) != 3:
            return await ui_edit(update, context, "❌ Format: <code>USER_ID PLAN DAYS</code>", parse_mode="HTML")
        try:
            target = int(parts[0]); plan = parts[1].lower(); days = int(parts[2])
        except:
            return await ui_edit(update, context, "❌ Example: <code>123456789 1m 30</code>", parse_mode="HTML")
        if plan not in ('1w', '1m', '3m'):
            return await ui_edit(update, context, "❌ Plan must be 1w, 1m, or 3m")
        ok = _admin_db_add_user(target, plan, days)
        if ok: _sync_reset_user_features(target)
        await ui_edit(update, context, f"{'✅ User Added' if ok else '❌ Failed'}\n\n👤 {target}\n📦 {plan} ({days}d)")
        return
    if mode == 'await_admin_remove_user':
        context.user_data.pop('mode', None)
        try: target = int(text.strip())
        except: return await ui_edit(update, context, "❌ Invalid ID")
        ok = _admin_db_remove_user(target)
        await ui_edit(update, context, f"{'✅ Removed' if ok else '❌ Failed'}: {target}")
        return
    if mode == 'await_admin_trial':
        context.user_data.pop('mode', None)
        try: target = int(text.strip())
        except: return await ui_edit(update, context, "❌ Invalid ID")
        ok = _admin_db_add_user(target, '1w', 1)
        await ui_edit(update, context, f"{'✅ Trial granted' if ok else '❌ Failed'}: {target} (1 day)")
        return
    if mode == 'await_admin_extend_sub':
        context.user_data.pop('mode', None)
        parts = text.split()
        if len(parts) != 2:
            return await ui_edit(update, context, "❌ Format: <code>USER_ID DAYS</code>", parse_mode="HTML")
        try: target = int(parts[0]); days = int(parts[1])
        except: return await ui_edit(update, context, "❌ Invalid")
        ok = _admin_db_extend(target, days)
        await ui_edit(update, context, f"{'✅ Extended by ' + str(days) + 'd' if ok else '❌ User not found'}: {target}")
        return
    if mode == 'await_admin_reset_usage':
        context.user_data.pop('mode', None)
        try: target = int(text.strip())
        except: return await ui_edit(update, context, "❌ Invalid ID")
        ok = _admin_db_reset_usage(target)
        await ui_edit(update, context, f"{'✅ Reset' if ok else '❌ Failed'}: {target}")
        return
    if mode == 'await_broadcast':
        context.user_data['mode'] = 'await_broadcast_confirm'
        context.user_data['broadcast_msg'] = text
        await ui_edit(update, context, f"📢 Preview:\n\n{text}\n\nSend <b>yes</b> to confirm or <b>no</b> to cancel.", parse_mode="HTML")
        return
    if mode == 'await_broadcast_confirm':
        context.user_data.pop('mode', None)
        msg = context.user_data.pop('broadcast_msg', '')
        if text.lower() not in ('yes', 'y'):
            return await ui_edit(update, context, "❌ Broadcast cancelled")
        m = await ui_edit(update, context, "📢 Broadcasting...")
        sent, failed = await _admin_broadcast_send(context, msg)
        await ui_edit(update, context, f"✅ Broadcast Complete\n\n✅ Sent: {sent}\n❌ Failed: {failed}")
        return
    if mode == 'await_welcome_text':
        context.user_data['mode'] = 'await_welcome_image'
        context.user_data['welcome_text'] = text
        await ui_edit(update, context, "✅ Text saved!\n\nAb photo bhejo ya click Skip.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⏭ Skip Image", callback_data="admin_skip_welcome_image")]]), parse_mode="HTML")
        return

    mode = context.user_data.get('mode')
    if mode == 'await_inject_car_creds':
        parts = text.split(maxsplit=1)
        if len(parts) != 2:
            return await ui_edit(update, context, "❌ Format: <code>email password</code>", parse_mode="HTML")
        email, pw = parts[0].strip(), parts[1].strip()
        m = await ui_edit(update, context, "🔐 Logging in...")
        lg = await login(email, pw)
        if not lg or 'idToken' not in lg:
            context.user_data.pop('mode', None)
            return await ui_edit(update, context, "❌ Login failed. Try again via Shop → Inject Car.")
        context.user_data['car_transfer'] = {'email': email, 'password': pw, 'configs': []}
        context.user_data['mode'] = 'await_inject_car_config'
        await ui_edit(update, context, "✅ Login OK\n\nSend: <code>car_id quantity</code>\n\nExample: <code>104 3</code>", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("❌ Cancel", callback_data="inject_car_cancel")]]), parse_mode="HTML")
        return
    if mode == 'await_inject_car_config':
        parts = text.split()
        if len(parts) != 2:
            return await ui_edit(update, context, "❌ Format: <code>car_id quantity</code>", parse_mode="HTML")
        try:
            cid = int(parts[0]); qty = int(parts[1])
            if cid < 1 or qty < 1 or qty > 20: raise ValueError
        except ValueError:
            return await ui_edit(update, context, "❌ Invalid. Car ID > 0, quantity 1-20")
        ct = context.user_data.get('car_transfer', {})
        ct.setdefault('configs', []).append({'car_id': cid, 'quantity': qty})
        context.user_data['car_transfer'] = ct
        context.user_data['mode'] = 'await_inject_car_more_or_start'
        # NL uses module-level value (no local shadow)
        cfg_lines = NL.join(f"  {c['quantity']}x Car {c['car_id']}" for c in ct['configs'])
        total = sum(c['quantity'] for c in ct['configs'])
        name = CAR_NAMES.get(cid, f'Car {cid}')
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("➕ Add More", callback_data="inject_car_add_more"), InlineKeyboardButton("🚀 Start Transfer", callback_data="inject_car_start")],
            [InlineKeyboardButton("❌ Cancel", callback_data="inject_car_cancel")]
        ])
        await ui_edit(update, context, f"✅ Added {qty}x {name}{NL}{NL}📦 Order:{NL}{cfg_lines}{NL}{NL}Total: {total} cars", reply_markup=kb)
        return

    mode = context.user_data.get("mode")
    if mode == "await_unlock_creds":
        parts = text.split(maxsplit=1)
        if len(parts) != 2: return await ui_edit(update, context, "Format: <code>email password</code>", parse_mode="HTML")
        email, pw = parts[0].strip(), parts[1].strip()
        prompt_id = context.user_data.pop("prompt_msg_id", None)
        if prompt_id:
            try:
                m = await context.bot.edit_message_text(chat_id=update.message.chat_id, message_id=prompt_id, text="Logging in...")
            except:
                m = await ui_edit(update, context, "Logging in...")
        else:
            m = await ui_edit(update, context, "Logging in...")
        lg = await login(email, pw)
        if not lg or "idToken" not in lg:
            context.user_data.pop("mode", None)
            return await ui_edit(update, context, "Login failed.")
        context.user_data["unlock_state"] = {"email": email, "password": pw, "idToken": lg["idToken"], "uid": lg["localId"]}
        context.user_data["mode"] = "await_unlock_count"
        context.user_data["prompt_msg_id"] = m.message_id
        await ui_edit(update, context, "How many slots? (1-22)")
        return
    if mode == "await_unlock_count":
        try:
            n = int(text.strip())
            if n < 1 or n > 22: raise ValueError
        except ValueError:
            return await ui_edit(update, context, "Enter 1-22")
        st = context.user_data.get("unlock_state", {})
        context.user_data.pop("mode", None)
        log_activity(uid, update.message.from_user.username or 'unknown', st.get('email', '?'), f"UNLOCK_SLOTS_{n}")
        if not st.get("idToken"):
            return await ui_edit(update, context, "Session expired.")
        bar0 = _progress_bar(0, 20)
        m = await ui_edit(update, context, "Unlocking Slots" + chr(10) + chr(10) + "[" + bar0 + "] 0% (0/" + str(n) + ")" + chr(10) + "Starting...", parse_mode="HTML")
        start_t = time.time()
        last_edit = [0]
        async def _slot_prog(current, total):
            now = time.time()
            if (now - last_edit[0]) < 1.5 and current < total and current > 0: return
            last_edit[0] = now
            try:
                pct = int(current / total * 100) if total > 0 else 0
                bar = _progress_bar(pct, 20)
                elapsed = int(now - start_t)
                lines2 = ["Unlocking Slots", "", "[" + bar + "] " + str(pct) + "% (" + str(current) + "/" + str(total) + ")"]
                if current > 0:
                    avg = elapsed / current
                    eta = int(avg * (total - current))
                    lines2.append("")
                    lines2.append("Elapsed: " + str(elapsed) + "s  ETA: " + str(eta) + "s")
                await ui_edit(update, context, chr(10).join(lines2), parse_mode="HTML")
            except: pass
        try:
            proxy = await get_async_proxy()
            got = await _unlock_slots_ft(st["idToken"], st["uid"], st["email"], st["password"], n, proxy, progress_cb=_slot_prog)
            bar = _progress_bar(100, 20)
            await ui_edit(update, context, "Slots Unlocked" + chr(10) + chr(10) + "[" + bar + "] 100%" + chr(10) + chr(10) + "Unlocked: " + str(got) + "/" + str(n) + chr(10) + "User: " + st["email"], reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("Menu", callback_data="shop_menu")]]), parse_mode="HTML")
        except Exception as e:
            await ui_edit(update, context, "Error: " + str(e)[:100])
        context.user_data.pop("unlock_state", None)
        return

    if mode == "await_vynils_src":
        parts = text.split(maxsplit=1)
        if len(parts) != 2: return await ui_edit(update, context, "Format: email password", parse_mode="HTML")
        v = context.user_data.get("vynils", {})
        v["src_email"] = parts[0].strip()
        v["src_pass"] = parts[1].strip()
        context.user_data["vynils"] = v
        context.user_data["mode"] = "await_vynils_tgt"
        await ui_edit(update, context, "Now TARGET (CPM2): <code>email password</code>", parse_mode="HTML")
        return
    if mode == "await_vynils_tgt":
        parts = text.split(maxsplit=1)
        if len(parts) != 2: return await ui_edit(update, context, "Format: email password", parse_mode="HTML")
        v = context.user_data.get("vynils", {})
        v["tgt_email"] = parts[0].strip()
        v["tgt_pass"] = parts[1].strip()
        kind = v.get("kind", "c2")
        context.user_data["vynils"] = v
        context.user_data.pop("mode", None)
        m = await ui_edit(update, context, "Fetching source cars...")
        try:
            if kind == "c1":
                snap = await _ct_mod.open_cpm1_cloud_session(v["src_email"], v["src_pass"])
            else:
                snap = await _ct_mod.open_cloud_vinyl_session(v["src_email"], v["src_pass"])
            if snap.get("error"):
                det = snap.get("error_details")
                return await ui_edit(update, context, "Source: " + str(snap["error"])[:80] + ((" (" + str(det)[:80] + ")") if det else ""))
            cars = [c for c in (snap.get("cars") or []) if (max(c.get("vinyls", 0), 0) + max(c.get("window", 0), 0)) > 0]
            if not cars: return await ui_edit(update, context, "No cars with vynils in source.")
            v["src_cars"] = cars
            context.user_data["vynils"] = v
            context.user_data["mode"] = "await_vynils_pick"
            lines = [str(len(cars)) + " cars with vynils:", ""]
            for i, c in enumerate(cars[:15]):
                tot = max(c.get("vinyls", 0), 0) + max(c.get("window", 0), 0)
                lines.append(str(i + 1) + ". " + str(c.get("name") or ("ID " + str(c["id"]))) + " (ID " + str(c["id"]) + ", " + str(tot) + " vynils)")
            lines.append(chr(10) + "Send 1-" + str(min(15, len(cars))))
            await ui_edit(update, context, chr(10).join(lines))
        except Exception as e: await ui_edit(update, context, "Err: " + str(e)[:100])
        return
    if mode == "await_vynils_pick":
        try:
            idx = int(text.strip()) - 1
            v = context.user_data.get("vynils", {})
            src_cars = v.get("src_cars", [])
            if idx < 0 or idx >= min(15, len(src_cars)): raise ValueError
        except ValueError: return await ui_edit(update, context, "Invalid")
        picked = src_cars[idx]
        kind = v.get("kind", "c2")
        context.user_data.pop("mode", None)
        m = await ui_edit(update, context, "Fetching target cars...")
        try:
            tgt = await _ct_mod.open_cloud_vinyl_session(v["tgt_email"], v["tgt_pass"])
            if tgt.get("error"): return await ui_edit(update, context, "Target: " + str(tgt["error"])[:80])
            matching = [c for c in (tgt.get("cars") or []) if int(c.get("id", 0)) == int(picked.get("id", 0)) and c.get("transferable")]
            if not matching: return await ui_edit(update, context, "No matching car in target for ID " + str(picked.get("id")))
            tidx = [int(c["index"]) for c in matching]
            m2 = await ui_edit(update, context, "Transferring to " + str(len(matching)) + " car(s)...")
            if kind == "c1":
                r = await _ct_mod.cpm1_to_cpm2_cloud_transfer(cpm1_email=v["src_email"], cpm1_password=v["src_pass"], cpm2_email=v["tgt_email"], cpm2_password=v["tgt_pass"], cpm1_car_index=int(picked.get("index", 0)), cpm2_car_indices=tidx)
            else:
                r = await _ct_mod.cpm2_to_cpm2_cloud_transfer(source_email=v["src_email"], source_password=v["src_pass"], target_email=v["tgt_email"], target_password=v["tgt_pass"], source_car_index=int(picked.get("index", 0)), target_car_indices=tidx)
            err = r.get("error", ""); sent = r.get("sent", 0); ver = r.get("verified", 0)
            if err and sent == 0:
                pe = r.get("per_target_errors")
                await m2.edit_text("Failed: " + str(err)[:100] + ((chr(10) + str(pe)[:150]) if pe else ""))
            else:
                msg = "Done! Sent: " + str(sent) + ", Verified: " + str(ver)
                if err: msg += chr(10) + "Warn: " + str(err)[:60]
                await m2.edit_text(msg, reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("Back", callback_data="main_menu")]]))
        except Exception as e: await ui_edit(update, context, "Err: " + str(e)[:100])
        context.user_data.pop("vynils", None)
        return

    if context.user_data.get("waiting_create_amount"):
        context.user_data["waiting_create_amount"] = False
        if uid not in ADMIN_IDS:
            try:
                user = await get_user_data(uid)
                _lc = user.get("last_create_time", 0)
                if not isinstance(_lc, (int, float)):
                    _lc = 0
                if time.time() - _lc < CREATE_COOLDOWN_SEC:
                    remain = int(CREATE_COOLDOWN_SEC - (time.time() - _lc))
                    return await ui_edit(update, context, f"⏳ Wait {remain//60}m {remain%60}s.")
            except Exception as _e:
                logger.error(f"[CREATE] cooldown check failed for {uid}: {_e}")
        try: count = int(text)
        except: return await ui_edit(update, context, "❌ Invalid number.")
        
        if count < 1 or count > MAX_BATCH_LIMIT: return await ui_edit(update, context, f"❌ Max {MAX_BATCH_LIMIT} allowed.")
        if uid in pending_injections: return await ui_edit(update, context, "⏳ Job already running!")
        
        prompt_id = context.user_data.pop("prompt_msg_id", None)
        if prompt_id:
            try:
                m = await context.bot.edit_message_text(chat_id=update.message.chat_id, message_id=prompt_id, text=f"⏳ <b>Creating {count} accounts...</b>", parse_mode="HTML")
            except:
                m = await ui_edit(update, context, f"⏳ <b>Creating {count} accounts...</b>", parse_mode="HTML")
        else:
            m = await ui_edit(update, context, f"⏳ <b>Creating {count} accounts...</b>", parse_mode="HTML")
        await add_create_usage(uid, count); await update_create_time(uid)
        _pending_add(uid)
        asyncio.create_task(run_create_only_job(uid, count, m))
        return

    mode = context.user_data.get('mode')
    _MODE_FEATURE = {
        "await_rim_id": "car_config", "await_inject_car_creds": "car_transfer", "await_inject_car_config": "car_transfer",
        "await_farm_file": "auto_farm", "await_vynils_src": "vynils_transfer", "await_vynils_tgt": "vynils_transfer",
        "await_vynils_pick": "vynils_transfer", "await_unlock_creds": "unlock_slots", "await_unlock_count": "unlock_slots",
        "await_13k_king": "13k_king",
    }
    _need = _MODE_FEATURE.get(mode)
    if _need and not await user_has_feature(update.message.from_user.id, _need):
        context.user_data.pop('mode', None)
        return await ui_edit(update, context, _DENIED_TXT, parse_mode="HTML")
    
    # ─── BULK INJECT CHECK (Top Priority) ───
    if mode == 'await_bulk_inject' or (not mode and "\n" in text and "@" in text):
        context.user_data.pop('mode', None)
        if not await user_has_feature(uid, 'bulk_inject'):
            return await ui_edit(update, context, _DENIED_TXT, parse_mode="HTML")
        lines = text.split(NL)
        accounts = []
        for line in lines:
            line = line.strip()
            if not line: continue
            if ":" in line: accounts.append(line.split(":", 1))
            elif " " in line: accounts.append(line.split(maxsplit=1))
        
        if not accounts:
            return await ui_edit(update, context, "❌ No valid accounts found. Format: <code>email:password</code>", parse_mode="HTML")
        
        sub = await check_subscription(uid)
        if not sub["active"]: return await ui_edit(update, context, "❌ No active subscription.")
        if uid in pending_injections: return await ui_edit(update, context, "⏳ Injection already running!")
        
        accounts = accounts[:MAX_BATCH_LIMIT]
        if len(accounts) > sub["left"]: 
            return await ui_edit(update, context, f"⚠️ You have {sub['left']} injections left, but sent {len(accounts)}.")
        
        m = await ui_edit(update, context, f"🚀 Found <b>{len(accounts)}</b> accounts. Starting parallel injection...", parse_mode="HTML")
        await add_limit_usage(uid, len(accounts))
        _pending_add(uid)
        asyncio.create_task(run_bulk_job(uid, accounts, m))
        return
    if mode == 'await_change_email':
        context.user_data.pop('mode', None)
        parts = text.split()
        if len(parts) != 3:
            return await ui_edit(update, context, "❌ Format: <code>old_email old_password new_email</code>", parse_mode="HTML")
        old_email, old_pw, new_email = parts
        m = await ui_edit(update, context, "✉️ Changing email...")
        try:
            ok, result = await change_cpm2_account(old_email, old_pw, new_email, old_pw)
            if ok:
                await ui_edit(update, context, f"✅ Email Changed!\n\nOld: {old_email}\nNew: {new_email}")
            else:
                await ui_edit(update, context, f"❌ {result}")
        except Exception as e:
            await ui_edit(update, context, f"❌ Error: {str(e)[:100]}")
        return
    if mode == 'await_change_pass':
        context.user_data.pop('mode', None)
        parts = text.split()
        if len(parts) != 3:
            return await ui_edit(update, context, "❌ Format: <code>email old_password new_password</code>", parse_mode="HTML")
        email, old_pw, new_pw = parts
        m = await ui_edit(update, context, "🔑 Changing password...")
        try:
            ok, result = await change_cpm2_account(email, old_pw, email, new_pw)
            if ok:
                await ui_edit(update, context, f"✅ Password Changed!\n\nAccount: {email}")
            else:
                await ui_edit(update, context, f"❌ {result}")
        except Exception as e:
            await ui_edit(update, context, f"❌ Error: {str(e)[:100]}")
        return

    if mode == 'await_rim_id':
        context.user_data.pop('mode', None)
        try:
            new_id = int(text.strip())
            if new_id < 1 or new_id > 5000:
                raise ValueError
        except ValueError:
            return await ui_edit(update, context, "❌ Enter valid Rim ID (1-5000)")
        sess = sessions.get(uid)
        if not sess:
            return await ui_edit(update, context, "❌ Login first.")
        if uid in pending_injections:
            return await ui_edit(update, context, "⏳ Job running.")
        wait = await ui_edit(update, context, f"🔩 Applying rim {new_id}...")
        _pending_add(uid)
        try:
            await _do_apply_rims(sess['email'], sess['password'], new_id, wait)
        finally:
            _pending_discard(uid)
        return

    mode = context.user_data.get('mode')
    if mode == 'await_admin_features_id':
        context.user_data.pop('mode', None)
        try: target = int(text.strip())
        except: return await ui_edit(update, context, "❌ Invalid ID")
        d_ = await _feat_draft_get(context, target, reset=True)
        kb, status = await _build_user_editor_kb(target, None, d_['feats'], False)
        await ui_edit(update, context, f"🎛 <b>Edit Permissions</b>\n\n<code>{status}</code>", reply_markup=kb, parse_mode="HTML")
        return



    if mode == 'await_admin_feat_search':
        context.user_data.pop('mode', None)
        q_ = "".join(ch for ch in text.strip() if ch.isdigit())
        if not q_: return await ui_edit(update, context, "❌ Send digits of USER_ID")
        t_, kb_ = await _build_feature_users_kb(0, q_)
        return await ui_edit(update, context, t_, reply_markup=kb_, parse_mode="HTML")

    if mode == 'await_admin_fsub':
        f_ = context.user_data.get('fsub') or {}
        try:
            amount = int(text.strip().split()[0])
            if amount <= 0 or amount * {"d": 1, "mo": 30, "y": 365}[f_['unit']] > 36500: raise ValueError
        except Exception:
            return await ui_edit(update, context, "❌ Send a positive number (try again)")
        context.user_data.pop('mode', None)
        ok_, msg_ = await _fsub_apply(context, f_['uid'], f_['unit'], amount)
        context.user_data.pop('fsub', None)
        kb_ = InlineKeyboardMarkup([[InlineKeyboardButton("🎛 Back to editor", callback_data=f"admin_edit_user_{f_['uid']}")]])
        return await ui_edit(update, context, f"👤 <code>{f_['uid']}</code>\n\n{msg_}", reply_markup=kb_, parse_mode="HTML")

    if mode == 'await_admin_add_user' and context.user_data.get('add_unit'):
        unit = context.user_data['add_unit']
        parts = text.split()
        try:
            target = int(parts[0])
            if unit == "life":
                if len(parts) != 1: raise ValueError
                expiry_ts, days, label = LIFETIME_EXPIRY, 36500, "Lifetime ♾"
            else:
                if len(parts) != 2: raise ValueError
                amount = int(parts[1])
                if amount <= 0: raise ValueError
                days = amount * {"d": 1, "mo": 30, "y": 365}[unit]
                if days > 36500: raise ValueError
                expiry_ts = int(time.time()) + days * 86400
                label = f"{amount} {({'d': 'day', 'mo': 'month', 'y': 'year'}[unit])}{'s' if amount != 1 else ''}"
        except Exception:
            ex = "123456789" if unit == "life" else "123456789 30"
            return await ui_edit(update, context, f"❌ Format: <code>{ex}</code>  (try again)", parse_mode="HTML")
        context.user_data.pop('mode', None); context.user_data.pop('add_unit', None)
        plan = "3m" if unit == "life" else _plan_for_days(days)
        ok = _admin_db_add_user(target, plan, days, expiry_ts)
        if ok: _sync_reset_user_features(target)
        exp_txt = "Never" if unit == "life" else datetime.datetime.fromtimestamp(expiry_ts).strftime('%d %b %Y')
        return await ui_edit(update, context, f"{'✅ <b>User Added</b>' if ok else '❌ <b>Failed</b>'}\n\n👤 <code>{target}</code>\n⏳ {label}\n📦 Limit tier: {plan}\n📅 Expires: {exp_txt}", parse_mode="HTML")

    if mode == 'await_admin_add_user':
        context.user_data.pop('mode', None)
        parts = text.split()
        if len(parts) != 3:
            return await ui_edit(update, context, "❌ Format: <code>USER_ID PLAN DAYS</code>", parse_mode="HTML")
        try:
            target = int(parts[0]); plan = parts[1].lower(); days = int(parts[2])
        except:
            return await ui_edit(update, context, "❌ Example: <code>123456789 1m 30</code>", parse_mode="HTML")
        if plan not in ('1w', '1m', '3m'):
            return await ui_edit(update, context, "❌ Plan must be 1w, 1m, or 3m")
        ok = _admin_db_add_user(target, plan, days)
        if ok: _sync_reset_user_features(target)
        await ui_edit(update, context, f"{'✅ User Added' if ok else '❌ Failed'}\n\n👤 {target}\n📦 {plan} ({days}d)")
        return
    if mode == 'await_admin_remove_user':
        context.user_data.pop('mode', None)
        try: target = int(text.strip())
        except: return await ui_edit(update, context, "❌ Invalid ID")
        ok = _admin_db_remove_user(target)
        await ui_edit(update, context, f"{'✅ Removed' if ok else '❌ Failed'}: {target}")
        return
    if mode == 'await_admin_trial':
        context.user_data.pop('mode', None)
        try: target = int(text.strip())
        except: return await ui_edit(update, context, "❌ Invalid ID")
        ok = _admin_db_add_user(target, '1w', 1)
        await ui_edit(update, context, f"{'✅ Trial granted' if ok else '❌ Failed'}: {target} (1 day)")
        return
    if mode == 'await_admin_extend_sub':
        context.user_data.pop('mode', None)
        parts = text.split()
        if len(parts) != 2:
            return await ui_edit(update, context, "❌ Format: <code>USER_ID DAYS</code>", parse_mode="HTML")
        try: target = int(parts[0]); days = int(parts[1])
        except: return await ui_edit(update, context, "❌ Invalid")
        ok = _admin_db_extend(target, days)
        await ui_edit(update, context, f"{'✅ Extended by ' + str(days) + 'd' if ok else '❌ User not found'}: {target}")
        return
    if mode == 'await_admin_reset_usage':
        context.user_data.pop('mode', None)
        try: target = int(text.strip())
        except: return await ui_edit(update, context, "❌ Invalid ID")
        ok = _admin_db_reset_usage(target)
        await ui_edit(update, context, f"{'✅ Reset' if ok else '❌ Failed'}: {target}")
        return
    if mode == 'await_broadcast':
        context.user_data['mode'] = 'await_broadcast_confirm'
        context.user_data['broadcast_msg'] = text
        await ui_edit(update, context, f"📢 Preview:\n\n{text}\n\nSend <b>yes</b> to confirm or <b>no</b> to cancel.", parse_mode="HTML")
        return
    if mode == 'await_broadcast_confirm':
        context.user_data.pop('mode', None)
        msg = context.user_data.pop('broadcast_msg', '')
        if text.lower() not in ('yes', 'y'):
            return await ui_edit(update, context, "❌ Broadcast cancelled")
        m = await ui_edit(update, context, "📢 Broadcasting...")
        sent, failed = await _admin_broadcast_send(context, msg)
        await ui_edit(update, context, f"✅ Broadcast Complete\n\n✅ Sent: {sent}\n❌ Failed: {failed}")
        return
    if mode == 'await_welcome_text':
        context.user_data['mode'] = 'await_welcome_image'
        context.user_data['welcome_text'] = text
        await ui_edit(update, context, "✅ Text saved!\n\nAb photo bhejo ya click Skip.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⏭ Skip Image", callback_data="admin_skip_welcome_image")]]), parse_mode="HTML")
        return

    mode = context.user_data.get('mode')
    if mode == 'await_inject_car_creds':
        parts = text.split(maxsplit=1)
        if len(parts) != 2:
            return await ui_edit(update, context, "❌ Format: <code>email password</code>", parse_mode="HTML")
        email, pw = parts[0].strip(), parts[1].strip()
        m = await ui_edit(update, context, "🔐 Logging in...")
        lg = await login(email, pw)
        if not lg or 'idToken' not in lg:
            context.user_data.pop('mode', None)
            return await ui_edit(update, context, "❌ Login failed. Try again via Shop → Inject Car.")
        context.user_data['car_transfer'] = {'email': email, 'password': pw, 'configs': []}
        context.user_data['mode'] = 'await_inject_car_config'
        await ui_edit(update, context, "✅ Login OK\n\nSend: <code>car_id quantity</code>\n\nExample: <code>104 3</code>", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("❌ Cancel", callback_data="inject_car_cancel")]]), parse_mode="HTML")
        return
    if mode == 'await_inject_car_config':
        parts = text.split()
        if len(parts) != 2:
            return await ui_edit(update, context, "❌ Format: <code>car_id quantity</code>", parse_mode="HTML")
        try:
            cid = int(parts[0]); qty = int(parts[1])
            if cid < 1 or qty < 1 or qty > 20: raise ValueError
        except ValueError:
            return await ui_edit(update, context, "❌ Invalid. Car ID > 0, quantity 1-20")
        ct = context.user_data.get('car_transfer', {})
        ct.setdefault('configs', []).append({'car_id': cid, 'quantity': qty})
        context.user_data['car_transfer'] = ct
        context.user_data['mode'] = 'await_inject_car_more_or_start'
        # NL uses module-level value (no local shadow)
        cfg_lines = NL.join(f"  {c['quantity']}x Car {c['car_id']}" for c in ct['configs'])
        total = sum(c['quantity'] for c in ct['configs'])
        name = CAR_NAMES.get(cid, f'Car {cid}')
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("➕ Add More", callback_data="inject_car_add_more"), InlineKeyboardButton("🚀 Start Transfer", callback_data="inject_car_start")],
            [InlineKeyboardButton("❌ Cancel", callback_data="inject_car_cancel")]
        ])
        await ui_edit(update, context, f"✅ Added {qty}x {name}{NL}{NL}📦 Order:{NL}{cfg_lines}{NL}{NL}Total: {total} cars", reply_markup=kb)
        return

    mode = context.user_data.get("mode")
    if mode == "await_unlock_creds":
        parts = text.split(maxsplit=1)
        if len(parts) != 2: return await ui_edit(update, context, "Format: <code>email password</code>", parse_mode="HTML")
        email, pw = parts[0].strip(), parts[1].strip()
        prompt_id = context.user_data.pop("prompt_msg_id", None)
        if prompt_id:
            try:
                m = await context.bot.edit_message_text(chat_id=update.message.chat_id, message_id=prompt_id, text="Logging in...")
            except:
                m = await ui_edit(update, context, "Logging in...")
        else:
            m = await ui_edit(update, context, "Logging in...")
        lg = await login(email, pw)
        if not lg or "idToken" not in lg:
            context.user_data.pop("mode", None)
            return await ui_edit(update, context, "Login failed.")
        context.user_data["unlock_state"] = {"email": email, "password": pw, "idToken": lg["idToken"], "uid": lg["localId"]}
        context.user_data["mode"] = "await_unlock_count"
        context.user_data["prompt_msg_id"] = m.message_id
        await ui_edit(update, context, "How many slots? (1-22)")
        return
    if mode == "await_unlock_count":
        try:
            n = int(text.strip())
            if n < 1 or n > 22: raise ValueError
        except ValueError:
            return await ui_edit(update, context, "Enter 1-22")
        st = context.user_data.get("unlock_state", {})
        context.user_data.pop("mode", None)
        log_activity(uid, update.message.from_user.username or 'unknown', st.get('email', '?'), f"UNLOCK_SLOTS_{n}")
        if not st.get("idToken"):
            return await ui_edit(update, context, "Session expired.")
        bar0 = _progress_bar(0, 20)
        m = await ui_edit(update, context, "Unlocking Slots" + chr(10) + chr(10) + "[" + bar0 + "] 0% (0/" + str(n) + ")" + chr(10) + "Starting...", parse_mode="HTML")
        start_t = time.time()
        last_edit = [0]
        async def _slot_prog(current, total):
            now = time.time()
            if (now - last_edit[0]) < 1.5 and current < total and current > 0: return
            last_edit[0] = now
            try:
                pct = int(current / total * 100) if total > 0 else 0
                bar = _progress_bar(pct, 20)
                elapsed = int(now - start_t)
                lines2 = ["Unlocking Slots", "", "[" + bar + "] " + str(pct) + "% (" + str(current) + "/" + str(total) + ")"]
                if current > 0:
                    avg = elapsed / current
                    eta = int(avg * (total - current))
                    lines2.append("")
                    lines2.append("Elapsed: " + str(elapsed) + "s  ETA: " + str(eta) + "s")
                await ui_edit(update, context, chr(10).join(lines2), parse_mode="HTML")
            except: pass
        try:
            proxy = await get_async_proxy()
            got = await _unlock_slots_ft(st["idToken"], st["uid"], st["email"], st["password"], n, proxy, progress_cb=_slot_prog)
            bar = _progress_bar(100, 20)
            await ui_edit(update, context, "Slots Unlocked" + chr(10) + chr(10) + "[" + bar + "] 100%" + chr(10) + chr(10) + "Unlocked: " + str(got) + "/" + str(n) + chr(10) + "User: " + st["email"], reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("Menu", callback_data="shop_menu")]]), parse_mode="HTML")
        except Exception as e:
            await ui_edit(update, context, "Error: " + str(e)[:100])
        context.user_data.pop("unlock_state", None)
        return

    if mode == "await_vynils_src":
        parts = text.split(maxsplit=1)
        if len(parts) != 2: return await ui_edit(update, context, "Format: email password", parse_mode="HTML")
        v = context.user_data.get("vynils", {})
        v["src_email"] = parts[0].strip()
        v["src_pass"] = parts[1].strip()
        context.user_data["vynils"] = v
        context.user_data["mode"] = "await_vynils_tgt"
        await ui_edit(update, context, "Now TARGET: <code>email password</code>", parse_mode="HTML")
        return
    if mode == "await_vynils_tgt":
        parts = text.split(maxsplit=1)
        if len(parts) != 2: return await ui_edit(update, context, "Format: email password", parse_mode="HTML")
        v = context.user_data.get("vynils", {})
        v["tgt_email"] = parts[0].strip()
        v["tgt_pass"] = parts[1].strip()
        context.user_data["vynils"] = v
        context.user_data.pop("mode", None)
        m = await ui_edit(update, context, "Fetching source cars...")
        try:
            snap = await _ct_mod.open_cloud_vinyl_session(v["src_email"], v["src_pass"])
            if snap.get("error"): return await ui_edit(update, context, "Source: " + str(snap["error"])[:80])
            cars = [c for c in (snap.get("cars") or []) if (c.get("vinyls",0)+c.get("window",0))>0]
            if not cars: return await ui_edit(update, context, "No cars with vynils in source.")
            v["src_cars"] = cars
            context.user_data["vynils"] = v
            context.user_data["mode"] = "await_vynils_pick"
            lines = [str(len(cars)) + " cars with vynils:", ""]
            for i,c in enumerate(cars[:10]):
                lines.append(str(i+1) + ". ID " + str(c["id"]) + " (" + str(c.get("vinyls",0)+c.get("window",0)) + " vynils)")
            lines.append(chr(10) + "Send 1-" + str(min(10,len(cars))))
            await ui_edit(update, context, chr(10).join(lines))
        except Exception as e: await ui_edit(update, context, "Err: " + str(e)[:100])
        return
    if mode == "await_vynils_pick":
        try:
            idx = int(text.strip()) - 1
            v = context.user_data.get("vynils", {})
            src_cars = v.get("src_cars", [])
            if idx < 0 or idx >= min(10, len(src_cars)): raise ValueError
        except ValueError: return await ui_edit(update, context, "Invalid")
        picked = src_cars[idx]
        context.user_data.pop("mode", None)
        m = await ui_edit(update, context, "Fetching target cars...")
        try:
            tgt = await _ct_mod.open_cloud_vinyl_session(v["tgt_email"], v["tgt_pass"])
            if tgt.get("error"): return await ui_edit(update, context, "Target: " + str(tgt["error"])[:80])
            matching = [c for c in (tgt.get("cars") or []) if int(c.get("id",0))==int(picked.get("id",0)) and c.get("style_transferable")]
            if not matching: return await ui_edit(update, context, "No matching cars for ID " + str(picked.get("id")))
            m2 = await ui_edit(update, context, "Transferring to " + str(len(matching)) + " car(s)...")
            r = await _ct_mod.cpm2_to_cpm2_cloud_transfer(source_email=v["src_email"], source_password=v["src_pass"], target_email=v["tgt_email"], target_password=v["tgt_pass"], source_car_index=int(picked.get("index",0)), target_car_indices=[int(c["index"]) for c in matching])
            err = r.get("error",""); sent=r.get("sent",0); ver=r.get("verified",0)
            if err and sent==0: await m2.edit_text("Failed: " + str(err)[:100])
            else:
                msg = "Done! Sent: " + str(sent) + ", Verified: " + str(ver)
                if err: msg += chr(10) + "Warn: " + str(err)[:60]
                await m2.edit_text(msg, reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("Back", callback_data="shop_menu")]]))
        except Exception as e: await ui_edit(update, context, "Err: " + str(e)[:100])
        context.user_data.pop("vynils", None)
        return

    if context.user_data.get("waiting_create_amount"):
        context.user_data["waiting_create_amount"] = False
        if uid not in ADMIN_IDS:
            try:
                user = await get_user_data(uid)
                _lc = user.get("last_create_time", 0)
                if not isinstance(_lc, (int, float)):
                    _lc = 0
                if time.time() - _lc < CREATE_COOLDOWN_SEC:
                    remain = int(CREATE_COOLDOWN_SEC - (time.time() - _lc))
                    return await ui_edit(update, context, f"⏳ Wait {remain//60}m {remain%60}s.")
            except Exception as _e:
                logger.error(f"[CREATE] cooldown check failed for {uid}: {_e}")
        try: count = int(text)
        except: return await ui_edit(update, context, "❌ Invalid number.")
        
        if count < 1 or count > MAX_BATCH_LIMIT: return await ui_edit(update, context, f"❌ Max {MAX_BATCH_LIMIT} allowed.")
        if uid in pending_injections: return await ui_edit(update, context, "⏳ Job already running!")
        
        prompt_id = context.user_data.pop("prompt_msg_id", None)
        if prompt_id:
            try:
                m = await context.bot.edit_message_text(chat_id=update.message.chat_id, message_id=prompt_id, text=f"⏳ <b>Creating {count} accounts...</b>", parse_mode="HTML")
            except:
                m = await ui_edit(update, context, f"⏳ <b>Creating {count} accounts...</b>", parse_mode="HTML")
        else:
            m = await ui_edit(update, context, f"⏳ <b>Creating {count} accounts...</b>", parse_mode="HTML")
        await add_create_usage(uid, count); await update_create_time(uid)
        _pending_add(uid)
        asyncio.create_task(run_create_only_job(uid, count, m))
        return

    if mode == "await_13k_king":
        context.user_data.pop('mode', None)
        parts = text.split(maxsplit=1)
        if len(parts) != 2: return await ui_edit(update, context, "❌ Format: email password")
        new_email, new_password = parts
        account = pop_account("king/13kaccounts.txt")
        if not account: return await ui_edit(update, context, "❌ No 13k accounts available in stock.")
        old_email, old_password = account.split(':', 1)
        m = await ui_edit(update, context, "🔥 Renaming 13K account...")
        ok, msg = await change_cpm2_account(old_email, old_password, new_email, new_password)
        if ok:
            await ui_edit(update, context, f"✅ <b>13K King Generated!</b>\n\n📧 {new_email}\n🔑 {new_password}", parse_mode="HTML")
        else:
            await ui_edit(update, context, f"❌ Failed: {msg}")
        return

    if mode == 'await_admin_new_id':
        context.user_data.pop('mode', None)
        try: target = int(text.strip())
        except ValueError:
            return await ui_edit(update, context, "❌ Invalid ID. Send numeric Telegram User ID.")
        if target in ADMIN_IDS:
            return await ui_edit(update, context, "⚠️ This ID is already a permanent admin.")
        ok = await save_sub_admin(target, [], uid)
        if ok:
            kb = await _build_perm_kb(target)
            await ui_edit(update, context, 
                f"✅ <b>Sub-Admin Added</b>\n\n👤 <code>{target}</code>\n\nTap any button to grant permissions:",
                reply_markup=kb, parse_mode="HTML")
        else:
            await ui_edit(update, context, "❌ Failed to save sub-admin. DB issue?")
        return

    if len(text.split()) != 2: return await ui_edit(update, context, "❌ Format: <code>email password</code>", parse_mode="HTML")
    email, password = text.split(maxsplit=1)
    email = email.strip()
    password = password.strip()

    prompt_id = context.user_data.pop("prompt_msg_id", None)
    if prompt_id:
        try:
            m = await context.bot.edit_message_text(chat_id=update.message.chat_id, message_id=prompt_id, text="🔐 <b>Logging in...</b>\n\n[░░░░░░░░░░] 0%\n⚡ Connecting...", parse_mode="HTML")
        except:
            m = await ui_edit(update, context, "🔐 <b>Logging in...</b>\n\n[░░░░░░░░░░] 0%\n⚡ Connecting...", parse_mode="HTML")
    else:
        m = await ui_edit(update, context, "🔐 <b>Logging in...</b>\n\n[░░░░░░░░░░] 0%\n⚡ Connecting...", parse_mode="HTML")

    await _prog_edit(m, "🔐 <b>Logging in...</b>", 20, "Verifying credentials...", f"📧 <code>{email}</code>")
    proxy = await get_async_proxy()
    lg = await login(email, password, proxy=proxy)

    if not lg or "idToken" not in lg:
        err = lg.get("error", "failed") if isinstance(lg, dict) else "failed"
        if isinstance(err, dict): err = err.get("message", "failed")
        try: await ui_edit(update, context, f"❌ <b>Login failed</b>\n\n{err}", parse_mode="HTML")
        except: pass
        return

    await _prog_edit(m, "🔐 <b>Logging in...</b>", 55, "Session established...", f"📧 <code>{email}</code>\n🆔 <code>{lg['localId'][:8]}...</code>")
    sessions[uid] = {"email": email, "password": password, "idToken": lg["idToken"], "uid": lg["localId"], "localId": lg["localId"]}
    log_activity(uid, update.message.from_user.username or 'unknown', email, "LOGIN")

    await _prog_edit(m, "🔐 <b>Logging in...</b>", 80, "Loading subscription...")
    sub = await check_subscription(uid)

    await _prog_edit(m, "🔐 <b>Logging in...</b>", 100, "Ready!", f"📧 <code>{email}</code>\n📊 Plan: <b>{sub['plan'].upper()}</b>")
    await asyncio.sleep(1.2)

    await send_main_menu(update, context, is_edit=False, message_id=m.message_id, chat_id=m.chat_id)


# ─────────────────────────────────────────────────────────
#  JOBS
# ─────────────────────────────────────────────────────────
async def run_farm_job(uid, accounts, status_msg=None, context=None):
    """
    Rally Coins Farm runner for Farm accounts (.txt upload, 3 AM scheduler, /farmall).
    Replaces the slow 1.5-hour Drag Race injection with Rally Coins farming.
    """
    if not accounts: return
    _pending_add(uid)
    lock = asyncio.Lock()
    total = len(accounts)
    completed = 0
    success = 0
    failed = 0
    total_gained = 0
    results_log = []
    start_time = time.time()
    current = [{"email": "", "status": "Starting...", "gained": 0}]
    last_edit = [0]

    JOB_CANCEL_FLAGS[uid] = False
    stop_btn = InlineKeyboardMarkup([[InlineKeyboardButton("⏹ Stop", callback_data="stop_job")]])

    async def _update(force=False):
        now = time.time()
        if not force and (now - last_edit[0]) < 2.5: return
        last_edit[0] = now
        pct = int(completed / total * 100) if total > 0 else 0
        elapsed = int(now - start_time)
        bar = _progress_bar(pct, 20)
        lines = [
            "🌾 <b>Rally Auto-Farm</b>",
            "",
            f"[{bar}] {pct}% ({completed}/{total})",
            "",
        ]
        if current[0]["email"]:
            lines.append(f"📍 Current: <code>{current[0]['email']}</code>")
            if current[0].get("status"):
                lines.append(f"   ⚡ {current[0]['status']}")
            if current[0].get("gained"):
                lines.append(f"   💰 +{current[0]['gained']:,} coins")
            lines.append("")
        lines.append(f"✅ Success: <b>{success}</b>")
        lines.append(f"❌ Failed:  <b>{failed}</b>")
        lines.append(f"💰 Total Gained: <b>+{total_gained:,}</b>")
        if completed > 0:
            avg = elapsed / completed
            eta = int(avg * (total - completed))
            lines.append("")
            lines.append(f"⏱ Elapsed: {elapsed}s  ⏳ ETA: {eta}s")
            lines.append(f"🚀 Speed: 1 per {avg:.0f}s")

        text = NL.join(lines)
        try:
            if status_msg:
                await status_msg.edit_text(text, reply_markup=stop_btn, parse_mode="HTML")
            elif context and context.user_data.get("main_msg_id"):
                await context.bot.edit_message_text(chat_id=uid, message_id=context.user_data.get("main_msg_id"), text=text, reply_markup=stop_btn, parse_mode="HTML")
        except:
            pass

    sem = asyncio.Semaphore(2)

    async def process_account(email, password):
        nonlocal success, failed, total_gained, completed
        if JOB_CANCEL_FLAGS.get(uid):
            async with lock:
                completed += 1
                failed += 1
            await _update()
            return

        async with sem:
            async with lock:
                current[0] = {"email": email, "gained": 0, "status": "Starting Rally..."}
            await _update(force=True)

            async def _rally_prog(status, pct):
                async with lock:
                    current[0]["status"] = f"[{pct}%] {status[:45]}"
                await _update()

            try:
                if not _RALLY_OK or _farm_rally_coins is None:
                    raise RuntimeError("cpm2_rally module not loaded")

                res = await _farm_rally_coins(
                    email, password,
                    auto_all=True, vary_time=True,
                    progress_cb=_rally_prog,
                    get_proxy=get_async_proxy
                )
                gained = (res.get("data") or {}).get("added", 0) if res.get("success") else 0
                async with lock:
                    completed += 1
                    current[0]["gained"] = gained
                    if res.get("success") and gained > 0:
                        success += 1
                        total_gained += gained
                        results_log.append(f"✅ <code>{email}</code> ➔ +{gained:,} coins")
                    elif res.get("success"):
                        success += 1
                        results_log.append(f"⏭ <code>{email}</code> ➔ Completed (0 added)")
                    else:
                        failed += 1
                        err_msg = res.get('message', 'Failed')
                        results_log.append(f"❌ <code>{email}</code> ➔ {err_msg[:30]}")
            except Exception as e:
                async with lock:
                    completed += 1
                    failed += 1
                    results_log.append(f"❌ <code>{email}</code> ➔ {str(e)[:30]}")
            await _update()

    try:
        await _update(force=True)
        await asyncio.gather(*[process_account(email, pw) for email, pw in accounts])
    finally:
        _pending_discard(uid)
        bar = _progress_bar(100, 20)
        dur = int(time.time() - start_time)
        final_lines = [
            "🌾 <b>Rally Auto-Farm Finished!</b>",
            "",
            f"[{bar}] 100%",
            "",
            f"👥 Total: <b>{total}</b>",
            f"✅ Success: <b>{success}</b>",
            f"❌ Failed:  <b>{failed}</b>",
            f"💰 Total Gained: <b>+{total_gained:,} coins</b>",
            f"⏱ Duration: {dur}s",
            "",
            "<b>Account Breakdown:</b>",
        ] + results_log[:15]
        if len(results_log) > 15:
            final_lines.append(f"<i>...and {len(results_log) - 15} more</i>")
        try:
            kb = InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Menu", callback_data="main_menu")]])
            if status_msg:
                await status_msg.edit_text(NL.join(final_lines), reply_markup=kb, parse_mode="HTML")
            elif context and context.user_data.get("main_msg_id"):
                await context.bot.edit_message_text(chat_id=uid, message_id=context.user_data.get("main_msg_id"), text=NL.join(final_lines), reply_markup=kb, parse_mode="HTML")
        except:
            pass

async def run_bulk_job(uid, accounts, status_msg=None, context=None):
    success = failed = total_gained = completed = 0
    results_log = []
    lock = asyncio.Lock()
    start_time = time.time()
    current = [{"email": "", "gained": 0}]
    last_edit = [0]

    JOB_CANCEL_FLAGS[uid] = False
    stop_btn = InlineKeyboardMarkup([[InlineKeyboardButton("⏹ Stop", callback_data="stop_job")]])
    
    async def _update(force=False):
        now = time.time()
        if not force and (now - last_edit[0]) < 2.5: return
        last_edit[0] = now
        total = len(accounts)
        pct = int(completed / total * 100) if total > 0 else 0
        elapsed = int(now - start_time)
        bar = _progress_bar(pct, 20)
        lines = [
            "⚡ <b>Bulk Injection</b>",
            "",
            f"[{bar}] {pct}% ({completed}/{total})",
            "",
        ]
        if current[0]["email"]:
            lines.append(f"📍 Current: <code>{current[0]['email']}</code>")
            if current[0].get("status"):
                lines.append(f"   ⚡ {current[0]['status']}")
            if current[0].get("gained"):
                lines.append(f"   💰 +{current[0]['gained']:,} coins")
            lines.append("")
        lines.append(f"✅ Success: <b>{success}</b>")
        lines.append(f"❌ Failed:  <b>{failed}</b>")
        lines.append(f"💰 Total Gained: <b>+{total_gained:,}</b>")
        if completed > 0:
            avg = elapsed / completed
            eta = int(avg * (total - completed))
            lines.append("")
            lines.append(f"⏱ Elapsed: {elapsed}s")
            lines.append(f"⏳ ETA: {eta}s")
            lines.append(f"🚀 Speed: 1 per {avg:.0f}s")
        
        text = NL.join(lines)
        try:
            if status_msg:
                await status_msg.edit_text(text, reply_markup=stop_btn, parse_mode="HTML")
            elif context:
                await context.bot.edit_message_text(chat_id=uid, message_id=context.user_data.get("main_msg_id"), text=text, reply_markup=stop_btn, parse_mode="HTML")
        except:
            pass

    async def process_account(email, password):
        nonlocal success, failed, total_gained, completed
        if JOB_CANCEL_FLAGS.get(uid):
            async with lock:
                completed += 1
                failed += 1
            await _update()
            return
        
        async with lock:
            current[0] = {"email": email, "gained": 0, "status": "Starting..."}
        await _update(force=True)

        acct_start = time.time()
        
        async def _acct_prog(i, total, hit, already, fail):
            async with lock:
                acct_elapsed = int(time.time() - acct_start)
                current[0]["status"] = f"Drag {i}/{total} | ✅ Hit: {hit} | ⏭ Alr: {already} | ❌ Fail: {fail} | ⏱ {acct_elapsed}s"
            await _update()

        result = await inject_one(email, password, drag_count=36, progress_cb=_acct_prog, uid=uid)
        async with lock:
            completed += 1
            gained = result.get("gained", 0) if result.get("success") else 0
            current[0]["gained"] = gained
            if result.get("success"):
                success += 1
                total_gained += gained
                results_log.append(f"✅ <code>{email}</code> ➔ +{gained:,}")
            else:
                failed += 1
                results_log.append(f"❌ <code>{email}</code> ➔ Failed")
        await _update()

    try:
        await _update(force=True)
        await asyncio.gather(*[process_account(email, pw) for email, pw in accounts])
        await _update(force=True)
        total_time = int(time.time() - start_time)
        if JOB_CANCEL_FLAGS.get(uid):
            msg = f"⏹ <b>Bulk Injection Cancelled</b>" + NL + NL + f"📦 Processed: <b>{completed}/{len(accounts)}</b>" + NL + f"✅ Success: <b>{success}</b>" + NL + f"❌ Failed: <b>{failed}</b>" + NL + f"💰 Gained: <b>+{total_gained:,}</b>" + NL + f"⏱ Time: <b>{total_time}s</b>"
        else:
            msg = f"✅ <b>Bulk Injection Complete</b>" + NL + NL + f"📦 Total: <b>{len(accounts)}</b>" + NL + f"✅ Success: <b>{success}</b>" + NL + f"❌ Failed: <b>{failed}</b>" + NL + f"💰 Gained: <b>+{total_gained:,}</b>" + NL + f"⏱ Time: <b>{total_time}s</b>"
        
        reply_mk = InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Main Menu", callback_data="main_menu")]])
        try:
            if status_msg:
                await status_msg.edit_text(msg, reply_markup=reply_mk, parse_mode="HTML")
            elif context:
                await context.bot.edit_message_text(chat_id=uid, message_id=context.user_data.get("main_msg_id"), text=msg, reply_markup=reply_mk, parse_mode="HTML")
        except:
            pass
    except Exception as e:
        try:
            if status_msg: await status_msg.edit_text(f"❌ Error: {str(e)[:100]}")
            elif context: await context.bot.edit_message_text(chat_id=uid, message_id=context.user_data.get("main_msg_id"), text=f"❌ Error: {str(e)[:100]}")
        except:
            pass
    finally:
        _pending_discard(uid)

async def run_create_only_job(uid, count, status_msg=None, context=None):
    loop = asyncio.get_running_loop()
    created_accounts = []
    failed = 0
    created_count = 0
    lock = asyncio.Lock()
    start_time = time.time()
    current = [""]
    last_edit = [0]
    emails_pws = [(_rand_gmail(), _rand_password()) for _ in range(count)]

    JOB_CANCEL_FLAGS[uid] = False
    stop_btn = InlineKeyboardMarkup([[InlineKeyboardButton("⏹ Stop", callback_data="stop_job")]])
    
    async def _update(force=False):
        now = time.time()
        if not force and (now - last_edit[0]) < 2.5: return
        last_edit[0] = now
        pct = int(created_count / count * 100) if count > 0 else 0
        elapsed = int(now - start_time)
        bar = _progress_bar(pct, 20)
        lines = [
            "⚡ <b>Creating Accounts</b>",
            "",
            f"[{bar}] {pct}% ({created_count}/{count})",
            "",
        ]
        if current[0]:
            lines.append(f"📍 Current: <code>{current[0]}</code>")
            lines.append("")
        lines.append(f"✅ Success: <b>{len(created_accounts)}</b>")
        lines.append(f"❌ Failed:  <b>{failed}</b>")
        if created_count > 0:
            avg = elapsed / created_count
            eta = int(avg * (count - created_count))
            lines.append("")
            lines.append(f"⏱ Elapsed: {elapsed}s")
            lines.append(f"⏳ ETA: {eta}s")
            lines.append(f"🚀 Speed: 1 per {avg:.0f}s")
        
        text = NL.join(lines)
        try:
            if status_msg:
                await status_msg.edit_text(text, reply_markup=stop_btn, parse_mode="HTML")
            elif context:
                await context.bot.edit_message_text(chat_id=uid, message_id=context.user_data.get("main_msg_id"), text=text, reply_markup=stop_btn, parse_mode="HTML")
        except:
            pass

    async def create_only(email, pw):
        nonlocal failed, created_count
        if JOB_CANCEL_FLAGS.get(uid):
            async with lock:
                created_count += 1
                failed += 1
            await _update()
            return
        await asyncio.sleep(random.uniform(0.5, 1.5))
        async with lock:
            current[0] = email
        res = await loop.run_in_executor(GLOBAL_EXECUTOR, c2_worker_sync, email, pw)
        async with lock:
            created_count += 1
            if res.get("ok"):
                created_accounts.append({"email": email, "pw": pw})
            else:
                failed += 1
        await _update()

    try:
        await _update(force=True)
        await asyncio.gather(*[create_only(email, pw) for email, pw in emails_pws])
        await _update(force=True)
        is_cancelled = JOB_CANCEL_FLAGS.get(uid)
        
        if created_accounts:
            filename = f"aadi_created_{int(time.time())}.txt"
            with open(filename, "w") as f:
                for a in created_accounts:
                    f.write(f"{a['email']}:{a['pw']}" + NL)
            with open(filename, "rb") as f:
                title = "⏹ <b>Creation Cancelled</b>" if is_cancelled else "✅ <b>Creation Complete</b>"
                caption = f"{title}" + NL + NL + f"✅ Success: {len(created_accounts)}" + NL + f"❌ Failed: {failed}" + NL + "<i>Each account has 50M + King Rank.</i>"
                reply_mk = InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Main Menu", callback_data="main_menu")]])
                
                if status_msg:
                    await status_msg.reply_document(f, caption=caption, parse_mode="HTML", reply_markup=reply_mk)
                elif context:
                    await context.bot.send_document(chat_id=uid, document=f, caption=caption, parse_mode="HTML", reply_markup=reply_mk)
                    
            os.remove(filename)
            try:
                if status_msg: await status_msg.delete()
            except:
                pass
        else:
            title = "⏹ <b>Creation Cancelled</b>" if is_cancelled else "❌ <b>All accounts failed.</b>"
            msg = title + NL + NL + f"✅ Success: 0" + NL + f"❌ Failed: {failed}"
            if status_msg: await status_msg.edit_text(msg)
            elif context: await context.bot.edit_message_text(chat_id=uid, message_id=context.user_data.get("main_msg_id"), text=msg)
    except Exception as e:
        try:
            msg = f"❌ Error: {str(e)[:100]}"
            if status_msg: await status_msg.edit_text(msg)
            elif context: await context.bot.edit_message_text(chat_id=uid, message_id=context.user_data.get("main_msg_id"), text=msg)
        except:
            pass
    finally:
        _pending_discard(uid)

# ─────────────────────────────────────────────────────────
#  CALLBACKS
# ─────────────────────────────────────────────────────────
async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    try:
        await query.answer()
    except Exception:
        pass
    if query.message:
        try:
            context.user_data["main_msg_id"] = query.message.message_id
        except Exception:
            pass
    uid = query.from_user.id; data = query.data; sub = await check_subscription(uid)

    feature_map = {
        "open_tiers": "drag_racing", "daily_coins": "daily_coins",
        "inject_money_50m": "inject_money", "inject_king_btn": "king_rank",
        "13k_king": "13k_king", "auto_farm": "auto_farm",
        "vynils_transfer": "vynils_transfer", "inject_car": "car_transfer",
        "vip_unlock": "vip_unlock", "vip_police": "vip_police",
        "vip_air": "vip_air", "vip_bodykits": "vip_bodykits",
        "rally_farm": "rally_farm", "farm_all_parallel": "farm_all_parallel",
        "unlock_slots": "unlock_slots", "car_config": "car_config",
        "create_only": "create_account", "bulk_help": "bulk_inject", "bulk_txt": "bulk_inject",
    }
    req_feature = feature_map.get(data)
    if req_feature is None:
        if data.startswith("tier_"): req_feature = "drag_racing"
        elif data.startswith("car_config_"): req_feature = "car_config"
        elif data in ("inject_car_add_more", "inject_car_start"): req_feature = "car_transfer"
        elif data.startswith("vynils_kind_"): req_feature = "vynils_transfer"
    if req_feature and req_feature not in sub.get("features", ALL_FEATURES):
        return await safe_edit(query, "❌ <b>Access Denied</b>\n\nYou don't have permission to use this feature.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Menu", callback_data="main_menu")]]), parse_mode="HTML")

    if data == "stop_job":
        JOB_CANCEL_FLAGS[uid] = True
        await safe_edit(query, "⏹ <b>Stopping job...</b>" + NL + NL + "Please wait for current operations to finish.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Main Menu", callback_data="main_menu")]]), parse_mode="HTML")
    elif data == "main_menu": context.user_data.clear(); context.user_data.pop("mode", None); await send_main_menu(update, context, is_edit=True)
    elif data == "start_login":
        context.user_data["prompt_msg_id"] = query.message.message_id
        await safe_edit(query, "🔐 <b>Login</b>\n\nSend your CPM2 credentials:\n<code>email password</code>\n\n⚠️ Use game account (not Telegram)", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back to Welcome", callback_data="back_to_welcome")]]), parse_mode="HTML")
    elif data == "back_to_welcome":
        context.user_data.pop("mode", None)
        text = (
            "⚡ <b>AADI BRAND CPM2</b> ⚡\n"
            "▰▰▰▰▰▰▰▰▰▰▰▰▰▰▰\n\n"
            "👋 <b>Welcome to Premium Bot</b>\n\n"
            "🎯 <b>What you get:</b>\n"
            "✅ 50M Cash Injection\n"
            "✅ King Rank Unlock\n"
            "✅ Coins Auto-Farm (36 drags)\n"
            "✅ Car Transfer (CPM2 → CPM2)\n"
            "✅ Unlock Garage Slots\n"
            "✅ Vynils Transfer\n\n"
            "👇 <b>Get Started:</b>"
        )
        row = [InlineKeyboardButton("🔐 Login", callback_data="start_login")]
        if uid in ADMIN_IDS:
            row.append(InlineKeyboardButton("👑 Admin Panel", callback_data="admin_panel"))
        await safe_edit(query, text, reply_markup=InlineKeyboardMarkup([row]), parse_mode="HTML")

    elif data == "logout":
        sessions.pop(uid, None)
        context.user_data.clear()
        await send_main_menu(update, context, is_edit=True)
    
    elif data == "create_only":
        if sub.get("create_left", 0) <= 0: return await safe_edit(query, "⚠️ Daily create limit reached!")
        context.user_data["waiting_create_amount"] = True
        context.user_data["prompt_msg_id"] = query.message.message_id
        await safe_edit(query, f"🚀 <b>Create Account</b>\n\nHow many accounts? (1 to {MAX_BATCH_LIMIT})\n\n<i>Cooldown: 1 hour.</i>", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("❌ Cancel", callback_data="main_menu")]]), parse_mode="HTML")

    elif data == "daily_coins":
        sess = sessions.get(uid)
        if not sess: return await safe_edit(query, "❌ Login first.")
        if uid in pending_injections: return await safe_edit(query, "⏳ Injection running!")
        await add_limit_usage(uid, 1); _pending_add(uid)
        log_activity(uid, query.from_user.username or 'unknown', sess['email'], "DAILY_COINS")

        await safe_edit(query, "🪙 <b>Daily Coins</b>\n\n⚡ Claiming daily rewards from server...", parse_mode="HTML")

        async def _do_daily():
            try:
                proxy = await get_async_proxy()
                cpm_uid = sess.get('uid') or sess.get('localId')
                id_token = sess.get('idToken')
                if not id_token or not cpm_uid:
                    lg = await login(sess.get('email', ''), sess.get('password', ''), proxy=proxy)
                    if not lg or "idToken" not in lg:
                        await query.message.edit_text(
                            "❌ <b>Session expired</b>. Please login again using /login.",
                            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Menu", callback_data="shop_menu")]]),
                            parse_mode="HTML"
                        )
                        return
                    id_token = lg["idToken"]
                    cpm_uid = lg["localId"]
                    sess['idToken'] = id_token
                    sess['uid'] = cpm_uid
                    sess['localId'] = cpm_uid

                res = await claim_daily_coins(id_token, cpm_uid, proxy=proxy)
                coins = res.get("coins")
                bal_str = f"{coins:,}" if coins is not None else "Updated"
                await query.message.edit_text(
                    f"✅ <b>Daily Coins Claimed!</b>{NL}{NL}"
                    f"💰 Current Balance: <b>{bal_str}</b> coins{NL}{NL}"
                    f"👤 <code>{sess['email']}</code>{NL}{NL}"
                    f"<i>(Rewards are synced from server)</i>",
                    reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Menu", callback_data="shop_menu")]]),
                    parse_mode="HTML"
                )
            except Exception as e:
                try:
                    await query.message.edit_text(
                        f"❌ Error claiming daily coins: {str(e)[:120]}",
                        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Menu", callback_data="shop_menu")]]),
                        parse_mode="HTML"
                    )
                except Exception:
                    pass
            finally:
                _pending_discard(uid)

        asyncio.create_task(_do_daily())

    elif data == "bulk_help":
        kb = InlineKeyboardMarkup([[InlineKeyboardButton("📄 Upload TXT", callback_data="bulk_txt"), InlineKeyboardButton("🔙 Back", callback_data="main_menu")]])
        await safe_edit(query, "📁 <b>Bulk Injection</b>\n\nYou can upload a <b>.txt file</b> OR directly paste accounts as text.", reply_markup=kb, parse_mode="HTML")
    elif data == "bulk_txt":
        context.user_data['mode'] = 'await_bulk_inject'
        await safe_edit(query, "📄 <b>Send Accounts</b>\n\nUpload .txt file OR paste them here:\n<code>email:password</code>\n(email:password one per line)", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="bulk_help")]]), parse_mode="HTML")

    elif data == "open_tiers":
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("⚡ 1.6K Coins", callback_data="tier_0"), InlineKeyboardButton("🎯 2.8K Coins", callback_data="tier_1")],
            [InlineKeyboardButton("💎 4.2K Coins", callback_data="tier_2"), InlineKeyboardButton("💠 5.6K Coins", callback_data="tier_3")],
            [InlineKeyboardButton("👑 8.4K Coins", callback_data="tier_4"), InlineKeyboardButton("🏆 10K+ Coins", callback_data="tier_5")],
            [InlineKeyboardButton("🔙 Back", callback_data="shop_menu"), InlineKeyboardButton("🏠 Menu", callback_data="main_menu")]
        ])
        await safe_edit(query, "⚡ <b>Select amount:</b>", reply_markup=kb, parse_mode="HTML")
    elif data.startswith("tier_"):
        if sub["left"] <= 0: return await safe_edit(query, "⚠️ Daily limit reached!")
        sess = sessions.get(uid)
        if not sess: return await safe_edit(query, "❌ Login first.")
        if uid in pending_injections: return await safe_edit(query, "⏳ Injection running!")
        drag_count = TIERS[int(data.split("_")[1])][1]
        await add_limit_usage(uid, 1); _pending_add(uid)
        JOB_CANCEL_FLAGS[uid] = False
        stop_btn = InlineKeyboardMarkup([[InlineKeyboardButton("⏹ Stop", callback_data="stop_job")]])
        bar0 = _progress_bar(0, 20)
        await safe_edit(query, f"🪙 <b>Buying Coins</b>" + NL + NL + f"[{bar0}] 0% (0/{drag_count})" + NL + "⚡ Starting...", reply_markup=stop_btn, parse_mode="HTML")
        async def single_run():
            try:
                async def prog(i, total, hit, already, fail):
                    pct = int(i / total * 100)
                    bar = _progress_bar(pct, 20)
                    text = f"?? <b>Buying Coins</b>" + NL + NL + f"[{bar}] {pct}% ({i}/{total})" + NL + NL + f"✅ Hit: {hit} | ⏭ Alr: {already} | ❌ Fail: {fail}"
                    try: await query.message.edit_text(text, reply_markup=stop_btn, parse_mode="HTML")
                    except: pass
                res = await inject_one(sess["email"], sess["password"], drag_count, prog, uid=uid)
                bar = _progress_bar(100, 20)
                if res.get("error") == "cancelled":
                    await query.message.edit_text("⏹ <b>Job Cancelled.</b>", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Menu", callback_data="main_menu")]]), parse_mode="HTML")
                else:
                    await query.message.edit_text(f"✅ <b>Done!</b>" + NL + NL + f"[{bar}] 100%" + NL + NL + f"💰 Gained: +{res.get('gained', 0):,} coins", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Menu", callback_data="main_menu")]]), parse_mode="HTML")
            finally: _pending_discard(uid)
        asyncio.create_task(single_run())

    elif data == "refresh_balance":
        sess = sessions.get(uid)
        if not sess: return await safe_edit(query, "❌ Login first.")
        coins = await get_coins(sess["idToken"], sess["uid"])
        await safe_edit(query, f"💳 Balance: <b>{coins:,}</b> coins" if coins else "❌ Error.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="main_menu")]]), parse_mode="HTML")


    elif data == "shop_menu":
        context.user_data.pop("mode", None)
        await send_main_menu(update, context, is_edit=True)

    elif data.startswith("shop_cat_"):
        feats = sub.get("features", ALL_FEATURES)
        ckey = data[len("shop_cat_"):]
        if ckey not in FEATURE_CATEGORIES: return
        clabel, cfeats = FEATURE_CATEGORIES[ckey]
        shop_buttons_map = {
            "drag_racing": ("🪙 Buy Coins", "open_tiers"),
            "daily_coins": ("📅 Daily Coins", "daily_coins"),
            "inject_money": ("💵 50M Cash", "inject_money_50m"),
            "king_rank": ("⚡ King Rank", "inject_king_btn"),
            "13k_king": ("🔥 13K King", "13k_king"),
            "auto_farm": ("🤖 Auto Farm", "auto_farm"),
            "vynils_transfer": ("🎨 Vynils", "vynils_transfer"),
            "car_transfer": ("🚗 Inject Car", "inject_car"),
            "vip_unlock": ("🔓 Unlock All", "vip_unlock"),
            "vip_police": ("🚔 Police+Kit", "vip_police"),
            "vip_air": ("🌬️ Air Susp", "vip_air"),
            "vip_bodykits": ("🏎️ Bodykits", "vip_bodykits"),
            "rally_farm": ("🏁 Rally Farm", "rally_farm"),
            "farm_all_parallel": ("🌾 Farm All", "farm_all_parallel"),
            "unlock_slots": ("🔓 Open Slots", "unlock_slots"),
            "car_config": ("🚗 Car Config", "car_config"),
        }
        items = [InlineKeyboardButton(shop_buttons_map[f][0], callback_data=shop_buttons_map[f][1])
                 for f in cfeats if f in shop_buttons_map and f in feats]
        if not items:
            return await safe_edit(query, "❌ <b>Access Denied</b>\n\nYou don't have permission to use this category.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="main_menu"), InlineKeyboardButton("🏠 Menu", callback_data="main_menu")]]), parse_mode="HTML")
        if len(items) % 2 != 0:
            items.append(InlineKeyboardButton("🔙 Back", callback_data="main_menu"))
            rows = [items[i:i+2] for i in range(0, len(items), 2)]
        else:
            rows = [items[i:i+2] for i in range(0, len(items), 2)]
            rows.append([InlineKeyboardButton("🔙 Back", callback_data="main_menu"), InlineKeyboardButton("🏠 Menu", callback_data="main_menu")])
        await safe_edit(query, f"<b>{clabel}</b>\n\n⚡ Select a service:", reply_markup=InlineKeyboardMarkup(rows), parse_mode="HTML")

    elif data == "inject_money_50m":
        if sub["left"] <= 0: return await safe_edit(query, "⚠️ Daily limit reached!")
        sess = sessions.get(uid)
        if not sess: return await safe_edit(query, "❌ Login first.")
        if uid in pending_injections: return await safe_edit(query, "⏳ Injection running!")
        await add_limit_usage(uid, 1); _pending_add(uid)
        log_activity(uid, query.from_user.username or 'unknown', sess['email'], "INJECT_MONEY_50M")
        bar0 = _progress_bar(0)
        await safe_edit(query, f"💵 <b>Injecting 50M Cash...</b>\n\n[{bar0}] 0%\n⚡ Starting...", parse_mode="HTML")
        async def _do_money():
            try:
                async def _progress(pct, label=""):
                    try:
                        bar = _progress_bar(pct)
                        text = f"💵 <b>Injecting 50M Cash...</b>\n\n[{bar}] {pct}%"
                        if label: text += f"\n⚡ {label}"
                        await query.message.edit_text(text, parse_mode="HTML")
                    except: pass
                proxy = await get_async_proxy()
                await _progress(5, "Logging in...")
                lg = await login(sess["email"], sess["password"], proxy=proxy)
                if not lg or "idToken" not in lg:
                    await query.message.edit_text("❌ Login failed.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Menu", callback_data="main_menu")]]))
                    return
                ok = await inject_money(lg["idToken"], lg["localId"], proxy=proxy, progress_cb=_progress)
                if ok:
                    bar = _progress_bar(100)
                    await query.message.edit_text(f"✅ <b>50M Cash Injected!</b>\n\n[{bar}] 100%\n\n💰 Check in-game.\n👤 <code>{sess['email']}</code>", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Menu", callback_data="main_menu")]]), parse_mode="HTML")
                else:
                    await query.message.edit_text("❌ <b>Rejected by server</b>\n\nDaily cap or session issue. Try again later.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Menu", callback_data="main_menu")]]), parse_mode="HTML")
            except Exception as e:
                try: await query.message.edit_text(f"❌ Error: {str(e)[:80]}")
                except: pass
            finally:
                _pending_discard(uid)
        asyncio.create_task(_do_money())
    elif data == "inject_king_btn":
        if sub["left"] <= 0: return await safe_edit(query, "⚠️ Daily limit reached!")
        sess = sessions.get(uid)
        if not sess: return await safe_edit(query, "❌ Login first.")
        if uid in pending_injections: return await safe_edit(query, "⏳ Injection running!")
        await add_limit_usage(uid, 1); _pending_add(uid)
        bar0 = _progress_bar(0)
        await safe_edit(query, f"👑 <b>Injecting King Rank...</b>" + NL + NL + f"[{bar0}] 0%" + NL + "⚡ Starting...", parse_mode="HTML")
        async def _do_king():
            try:
                await _prog_edit(query.message, "👑 <b>Injecting King Rank...</b>", 20, "Logging in...")
                proxy = await get_async_proxy()
                lg = await login(sess["email"], sess["password"], proxy=proxy)
                if not lg or "idToken" not in lg:
                    await query.message.edit_text("❌ Login failed.")
                    return
                await _prog_edit(query.message, "👑 <b>Injecting King Rank...</b>", 50, "Pushing rating...")
                ok = await inject_king_rank(lg["idToken"], lg["localId"], proxy=proxy)
                if ok:
                    bar = _progress_bar(100)
                    await query.message.edit_text(f"👑 <b>King Rank Injected!</b>" + NL + NL + f"[{bar}] 100%" + NL + NL + "🏆 Check in-game.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Menu", callback_data="main_menu")]]), parse_mode="HTML")
                else:
                    await query.message.edit_text("❌ <b>Failed</b>" + NL + NL + "Try again later.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Menu", callback_data="main_menu")]]), parse_mode="HTML")
            except Exception as e:
                try: await query.message.edit_text(f"❌ Error: {str(e)[:80]}")
                except: pass
            finally:
                _pending_discard(uid)
        asyncio.create_task(_do_king())

    elif data == "vip_unlock":
        sess = sessions.get(uid)
        if not sess: return await safe_edit(query, "❌ Login first.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="shop_menu")]]))
        if uid in pending_injections: return await safe_edit(query, "⏳ Job running.")
        _pending_add(uid)
        log_activity(uid, query.from_user.username or 'unknown', sess['email'], "VIP_UNLOCK_ALL")
        async def _do_vip_all():
            try:
                lg = await login(sess['email'], sess['password'])
                if not lg or 'idToken' not in lg:
                    await query.message.edit_text("❌ Login failed.")
                    return
                stop_btn = InlineKeyboardMarkup([[InlineKeyboardButton("⏹ Stop", callback_data="stop_job")]])
                await query.message.edit_text("🔓 <b>Unlocking All VIP...</b>" + NL + NL + f"[{_progress_bar(10, 20)}] 10%" + NL + "⚡ Packing records...", reply_markup=stop_btn, parse_mode="HTML")
                async def _cb(txt): 
                    pct = 50
                    if "Upload" in txt: pct = 60
                    if "Sav" in txt: pct = 80
                    try: await query.message.edit_text("🔓 <b>Unlocking All VIP...</b>" + NL + NL + f"[{_progress_bar(pct, 20)}] {pct}%" + NL + f"⚡ {txt}", reply_markup=stop_btn, parse_mode="HTML")
                    except: pass
                ok = await vip_unlock_all(lg['idToken'], lg['localId'], update_cb=_cb)
                air_line = ""
                if _AIR_OK:
                    async def _acb(txt):
                        pct = 85
                        if txt.startswith("Processed"):
                            try:
                                n_, t_ = txt.split()[1].split("/")
                                pct = 85 + int(14 * int(n_) / max(1, int(t_)))
                            except Exception: pass
                        try: await query.message.edit_text("🔓 <b>Unlocking All VIP...</b>" + NL + NL + f"[{_progress_bar(min(pct, 99), 20)}] {min(pct, 99)}%" + NL + f"🌬️ Air Suspension: {txt}", reply_markup=stop_btn, parse_mode="HTML")
                        except Exception: pass
                    try: await master_startup(lg['idToken'])
                    except Exception: pass
                    ar = await _unlock_air_suspension(lg['idToken'], lg['localId'], progress_cb=_acb)
                    if ar.get("error"):
                        air_line = NL + f"🌬️ Air Suspension: ❌ <code>{ar['error']}</code>"
                    else:
                        air_line = NL + f"🌬️ Air Suspension: ✅ {ar.get('sent', 0)}/{ar.get('total', 0)} cars (verified {ar.get('verified', 0)})"
                else:
                    air_line = NL + "🌬️ Air Suspension: ❌ air_suspension.py missing"
                menu_kb = InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Menu", callback_data="shop_menu")]])
                if ok:
                    bar = _progress_bar(100)
                    await query.message.edit_text("✅ <b>All VIP Unlocked!</b>" + NL + NL + f"[{bar}] 100%" + air_line + NL + NL + "Log out and log back in-game to see changes.", reply_markup=menu_kb, parse_mode="HTML")
                else:
                    await query.message.edit_text("❌ <b>Player unlock failed.</b>" + air_line, reply_markup=menu_kb, parse_mode="HTML")
            finally: _pending_discard(uid)
        asyncio.create_task(_do_vip_all())

    elif data in ("vip_police", "vip_air", "vip_bodykits"):
        sess = sessions.get(uid)
        if not sess: return await safe_edit(query, "❌ Login first.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="shop_menu")]]))
        if uid in pending_injections: return await safe_edit(query, "⏳ Job running.")
        _pending_add(uid)
        p = data == "vip_police"
        a = data == "vip_air"
        b = data == "vip_bodykits"
        title = "Police + Bodykits" if p else "Air Suspension" if a else "Car Bodykits"
        async def _do_vip_cars():
            try:
                lg = await login(sess['email'], sess['password'])
                if not lg or 'idToken' not in lg:
                    await query.message.edit_text("❌ Login failed.")
                    return
                await _prog_edit(query.message, f"🔓 <b>Applying {title}...</b>", 10, "Logging in...")
                async def _cb(txt): 
                    pct = 50
                    if "Processed" in txt:
                        try: pct = 50 + int(txt.split()[1]) * 2
                        except: pass
                    await _prog_edit(query.message, f"🔓 <b>Applying {title}...</b>", min(99, pct), txt)
                if a:
                    if not _AIR_OK:
                        await query.message.edit_text("❌ air_suspension.py missing on server.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Menu", callback_data="shop_menu")]]))
                        return
                    try: await master_startup(lg['idToken'])
                    except Exception: pass
                    async def _acb(txt):
                        pct = 20
                        if txt.startswith("Processed"):
                            try:
                                n_, t_ = txt.split()[1].split("/")
                                pct = 25 + int(70 * int(n_) / max(1, int(t_)))
                            except Exception: pass
                        elif txt.startswith("Syncing"): pct = 96
                        await _prog_edit(query.message, f"🔓 <b>Applying {title}...</b>", min(99, pct), txt)
                    ar = await _unlock_air_suspension(lg['idToken'], lg['localId'], progress_cb=_acb)
                    kb_back = InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Menu", callback_data="shop_menu")]])
                    if ar.get("error"):
                        await query.message.edit_text(f"❌ <b>Air Suspension Failed</b>" + NL + NL + f"Reason: <code>{ar['error']}</code>" + (NL + f"Accepted: {ar.get('sent',0)}/{ar.get('total',0)}" if ar.get('total') else ""), reply_markup=kb_back, parse_mode="HTML")
                    else:
                        warn = (NL + f"⚠️ Skipped/failed: {len(ar.get('errors', []))}") if ar.get("errors") else ""
                        await query.message.edit_text(f"✅ <b>Air Suspension Done!</b>" + NL + NL + f"[{_progress_bar(100)}] 100%" + NL + NL + f"Applied: {ar.get('sent',0)}/{ar.get('total',0)} cars" + NL + f"Verified: {ar.get('verified',0)}" + warn + NL + NL + "↻ Reopen garage in-game.", reply_markup=kb_back, parse_mode="HTML")
                    return
                n = await vip_unlock_cars(lg['idToken'], lg['localId'], police=p, air=a, bodykits=b, update_callback=_cb)
                bar = _progress_bar(100)
                await query.message.edit_text(f"✅ <b>{title} Done!</b>" + NL + NL + f"[{bar}] 100%" + NL + NL + f"Applied to {n} cars.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Menu", callback_data="shop_menu")]]), parse_mode="HTML")
            finally: _pending_discard(uid)
        asyncio.create_task(_do_vip_cars())

    elif data == "13k_king":
        context.user_data['mode'] = 'await_13k_king'
        await safe_edit(query, "🔥 <b>13K King</b>\n\nSend email and password for the new 13K account:\n<code>email password</code>", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Cancel", callback_data="shop_menu")]]), parse_mode="HTML")

    elif data == "auto_farm":
        accs = load_farm(uid)
        items = []
        if accs:
            items.append(InlineKeyboardButton(f"🌾 Run ({len(accs)})", callback_data="run_saved_farm"))
        items.append(InlineKeyboardButton("📁 Upload TXT", callback_data="upload_farm_txt"))
        if len(items) % 2 != 0:
            items.append(InlineKeyboardButton("🔙 Back", callback_data="shop_menu"))
            kb = [items[i:i+2] for i in range(0, len(items), 2)]
        else:
            kb = [items[i:i+2] for i in range(0, len(items), 2)]
            kb.append([InlineKeyboardButton("🔙 Back", callback_data="shop_menu"), InlineKeyboardButton("🏠 Menu", callback_data="main_menu")])
        await safe_edit(query, f"🤖 <b>Auto Farm (Rally)</b>{NL}{NL}Saved Accounts: <b>{len(accs)}/30</b>{NL}Auto-Run: Daily at 3 AM{NL}{NL}Choose an option:", reply_markup=InlineKeyboardMarkup(kb), parse_mode="HTML")

    elif data == "upload_farm_txt":
        context.user_data['mode'] = 'await_farm_file'
        await safe_edit(query, "🤖 <b>Upload Farm File</b>\n\nSend a .txt file with accounts to farm (email:password one per line).", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Cancel", callback_data="auto_farm")]]), parse_mode="HTML")

    elif data == "run_saved_farm":
        accs = load_farm(uid)
        if not accs:
            return await safe_edit(query, "❌ No saved farm accounts. Use /addfarm or upload .txt file.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="auto_farm")]]))
        if uid in pending_injections:
            return await safe_edit(query, "⏳ Job running!", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="auto_farm")]]))
        parsed = []
        for line in accs:
            if ":" in line: parsed.append(line.split(":", 1))
            elif " " in line: parsed.append(line.split(maxsplit=1))
        if not parsed:
            return await safe_edit(query, "❌ Invalid farm format in saved accounts.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="auto_farm")]]))
        _pending_add(uid)
        await safe_edit(query, f"🌾 <b>Starting Rally Auto-Farm...</b>\n\nFarming {len(parsed)} saved accounts...", parse_mode="HTML")
        asyncio.create_task(run_farm_job(uid, parsed, query.message))

    elif data == "account_services":
        sess = sessions.get(uid)
        status = f"✅ {sess['email']}" if sess else '❌ Not logged in'
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔍 Check Cars", callback_data="check_cars"), InlineKeyboardButton("🗑 Delete Car", callback_data="delete_car_menu")],
            [InlineKeyboardButton("✉️ New Email", callback_data="account_change_email"), InlineKeyboardButton("🔑 New Pass", callback_data="account_change_pass")],
            [InlineKeyboardButton("🚪 Logout", callback_data="logout"), InlineKeyboardButton("🔙 Back", callback_data="main_menu")]
        ])
        await safe_edit(query, f"👤 <b>ACCOUNT SERVICES</b>\n\n🔐 Status: {status}\n\n⚡ Select an option:", reply_markup=kb, parse_mode="HTML")

    elif data == "check_cars":
        sess = sessions.get(uid)
        if not sess:
            return await safe_edit(query, "❌ Login first (send email password)")
        bar0 = _progress_bar(0, 20)
        await safe_edit(query, "🔍 <b>Checking Cars</b>" + NL + NL + "[" + bar0 + "] 0%" + NL + "⚡ Starting...", parse_mode="HTML")
        async def _do_check():
            try:
                async def _prog(pct, label=""):
                    try:
                        bar = _progress_bar(pct, 20)
                        txt = "🔍 <b>Checking Cars</b>" + NL + NL + f"[{bar}] {pct}%"
                        if label: txt += NL + f"⚡ {label}"
                        await query.message.edit_text(txt, parse_mode="HTML")
                    except: pass
                cars, err = await _fetch_garage_cars(sess['email'], sess['password'], progress_cb=_prog)
                if err:
                    await query.message.edit_text(f"❌ Failed: {err}", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="account_services")]]))
                    return
                if not cars:
                    await query.message.edit_text("🚗 No cars found.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="account_services")]]))
                    return
                from collections import Counter
                cnt = Counter([c['car_id'] for c in cars])
                lines = [f"🔍 <b>Cars List</b>", f"", f"🚗 Total: {len(cars)} cars", ""]
                for cid in sorted(cnt.keys()):
                    name = CAR_NAMES.get(cid, f'Car {cid}')
                    lines.append(f"• {cid} — {name} ×{cnt[cid]}")
                text = "\n".join(lines)
                if len(text) > 4000:
                    text = text[:3990] + '\n...'
                await query.message.edit_text(text, reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="account_services")]]), parse_mode="HTML")
            except Exception as e:
                try: await query.message.edit_text(f"❌ Error: {str(e)[:100]}", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="account_services")]]))
                except: pass
        asyncio.create_task(_do_check())

    elif data == "delete_car_menu":
        sess = sessions.get(uid)
        if not sess:
            return await safe_edit(query, "❌ Login first.")
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("🗑 Single Car", callback_data="delete_car_single"), InlineKeyboardButton("🧹 Clear Garage", callback_data="delete_car_all")],
            [InlineKeyboardButton("🔙 Back", callback_data="account_services"), InlineKeyboardButton("🏠 Menu", callback_data="main_menu")]
        ])
        await safe_edit(query, f"🗑 <b>DELETE CAR</b>\n\n👤 {sess['email']}\n\n⚠️ Deletions are permanent!", reply_markup=kb, parse_mode="HTML")

    elif data == "delete_car_single":
        sess = sessions.get(uid)
        if not sess:
            return await safe_edit(query, "❌ Login first.")
        await safe_edit(query, "🔍 <b>Fetching garage...</b>", parse_mode="HTML")
        async def _do_fetch():
            try:
                cars, err = await _fetch_garage_cars(sess['email'], sess['password'])
                if err:
                    await query.message.edit_text(f"❌ Failed: {err}", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="delete_car_menu")]]))
                    return
                if not cars:
                    await query.message.edit_text("❌ Garage empty.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="delete_car_menu")]]))
                    return
                context.user_data['delete_cars'] = cars
                context.user_data['delete_page'] = 0
                kb, page = _build_delete_car_keyboard(cars, 0)
                await query.message.edit_text(f"🗑 Pick a car to delete\n\nTotal: {len(cars)} · Page {page + 1}", reply_markup=kb)
            except Exception as e:
                try: await query.message.edit_text(f"❌ Error: {str(e)[:100]}")
                except: pass
        asyncio.create_task(_do_fetch())

    elif data.startswith("delete_car_page_"):
        try:
            page = int(data.split('_')[-1])
        except ValueError:
            return
        cars = context.user_data.get('delete_cars', [])
        if not cars:
            return await safe_edit(query, "❌ Session expired. Start again.")
        context.user_data['delete_page'] = page
        kb, page = _build_delete_car_keyboard(cars, page)
        try:
            await query.edit_message_text(f"🗑 Pick a car to delete\n\nTotal: {len(cars)} · Page {page + 1}", reply_markup=kb)
        except: pass

    elif data == "delete_car_noop":
        pass

    elif data.startswith("delete_car_pick_"):
        try:
            idx = int(data.split('_')[-1])
        except ValueError:
            return
        cars = context.user_data.get('delete_cars', [])
        if idx < 0 or idx >= len(cars):
            return await safe_edit(query, "❌ Invalid selection.")
        car = cars[idx]
        sess = sessions.get(uid)
        if not sess:
            return await safe_edit(query, "❌ Login first.")
        await safe_edit(query, f"🗑 Deleting car{car['car_id']} — {car['name']}...")
        async def _do_del():
            try:
                lg = await login(sess['email'], sess['password'])
                if not lg or 'idToken' not in lg:
                    await query.message.edit_text("❌ Login failed.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="delete_car_menu")]]))
                    return
                ok, code = await _delete_car(lg['idToken'], car['instance'])
                if ok:
                    try:
                        cars.pop(idx)
                        context.user_data['delete_cars'] = cars
                    except: pass
                    await query.message.edit_text(f"✅ Car Deleted!\n\n🗑 car{car['car_id']} — {car['name']}\n📦 Remaining: {len(cars)}", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="delete_car_menu")]]))
                else:
                    await query.message.edit_text(f"❌ Delete failed. Code: {code}", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="delete_car_menu")]]))
            except Exception as e:
                try: await query.message.edit_text(f"❌ Error: {str(e)[:100]}")
                except: pass
        asyncio.create_task(_do_del())

    elif data == "delete_car_all":
        sess = sessions.get(uid)
        if not sess:
            return await safe_edit(query, "❌ Login first.")
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("⚠️ Yes, Clear ALL cars", callback_data="delete_car_all_confirm")],
            [InlineKeyboardButton("❌ Cancel", callback_data="delete_car_menu")]
        ])
        await safe_edit(query, f"⚠️ <b>ARE YOU SURE?</b>\n\n👤 {sess['email']}\n\n🚨 Will delete every car except 1.", reply_markup=kb, parse_mode="HTML")

    elif data == "delete_car_all_confirm":
        sess = sessions.get(uid)
        if not sess:
            return await safe_edit(query, "❌ Login first.")
        await safe_edit(query, "🔍 Fetching garage...")
        async def _do_clear():
            try:
                cars, err = await _fetch_garage_cars(sess['email'], sess['password'])
                if err:
                    await query.message.edit_text(f"❌ Failed: {err}", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="delete_car_menu")]]))
                    return
                if not cars:
                    await query.message.edit_text("✅ Garage already empty.")
                    return
                keep = cars[0]
                to_delete = cars[1:]
                if not to_delete:
                    await query.message.edit_text(f"✅ Only 1 car — nothing to clear.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="delete_car_menu")]]))
                    return
                lg = await login(sess['email'], sess['password'])
                if not lg or 'idToken' not in lg:
                    await query.message.edit_text("❌ Login failed.")
                    return
                tok = lg['idToken']
                total = len(to_delete)
                deleted = failed = 0
                t0 = time.time()
                for i, car in enumerate(to_delete, 1):
                    ok, _ = await _delete_car(tok, car['instance'])
                    if ok: deleted += 1
                    else: failed += 1
                    if i % 3 == 0 or i == total:
                        pct = int(i / total * 100)
                        bar = _progress_bar(pct, 20)
                        elapsed = int(time.time() - t0)
                        avg = elapsed / i if i > 0 else 0
                        eta = int(avg * (total - i))
                        try:
                            await query.message.edit_text("🧹 <b>Clearing Garage</b>" + NL + NL + f"[{bar}] {pct}% ({i}/{total})" + NL + NL + f"✅ Deleted: {deleted}" + NL + f"❌ Failed:  {failed}" + NL + NL + f"⏱ {elapsed}s  ⏳ ETA {eta}s", parse_mode="HTML")
                        except: pass
                    await asyncio.sleep(1.0)
                await query.message.edit_text(f"✅ Garage Cleared\n\n🗑 Deleted: {deleted}/{total}\n❌ Failed: {failed}\n🚗 Kept: car{keep['car_id']} — {keep['name']}", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="account_services")]]))
            except Exception as e:
                try: await query.message.edit_text(f"❌ Error: {str(e)[:100]}")
                except: pass
        asyncio.create_task(_do_clear())

    elif data == "account_change_email":
        context.user_data['mode'] = 'await_change_email'
        await safe_edit(query, "✉️ <b>Change Email</b>\n\nSend in format:\n<code>old_email old_password new_email</code>\n\nExample:\n<code>user@gmail.com mypass123 new@gmail.com</code>", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Cancel", callback_data="account_services")]]), parse_mode="HTML")

    elif data == "account_change_pass":
        context.user_data['mode'] = 'await_change_pass'
        await safe_edit(query, "🔑 <b>Change Password</b>\n\nSend in format:\n<code>email old_password new_password</code>\n\nExample:\n<code>user@gmail.com oldpass newpass456</code>", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Cancel", callback_data="account_services")]]), parse_mode="HTML")

    elif data == "rally_farm":
        if not _RALLY_OK:
            return await safe_edit(query, "❌ Rally module not loaded (cpm2_rally.py missing).",
                                   reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="shop_menu")]]))
        sess = sessions.get(uid)
        if not sess:
            return await safe_edit(query, "❌ Login first.",
                                   reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="shop_menu")]]))
        if uid in pending_injections:
            return await safe_edit(query, "⏳ Job already running.",
                                   reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="shop_menu")]]))
        _pending_add(uid)
        log_activity(uid, query.from_user.username or 'unknown', sess['email'], "RALLY_FARM")
        await safe_edit(query,
            f"🏁 <b>Rally Farm</b>{NL}{NL}[{_progress_bar(0)}] 0%{NL}⚡ Starting...",
            parse_mode="HTML")

        async def _run_rally():
            try:
                async def _prog(status, pct):
                    try:
                        await query.message.edit_text(
                            f"🏁 <b>Rally Farm</b>{NL}{NL}[{_progress_bar(pct)}] {pct}%{NL}⚡ {status}",
                            parse_mode="HTML")
                    except: pass
                result = await _farm_rally_coins(
                    sess['email'], sess['password'],
                    auto_all=True, vary_time=True,
                    progress_cb=_prog,
                    get_proxy=get_async_proxy,
                )
                msg = result.get("message", "Done.")
                await query.message.edit_text(
                    f"🏁 <b>Rally Farm</b>{NL}{NL}{msg}",
                    reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Menu", callback_data="main_menu")]]),
                    parse_mode="HTML")
            except Exception as e:
                try:
                    await query.message.edit_text(f"❌ Error: {str(e)[:120]}")
                except: pass
            finally:
                _pending_discard(uid)

        asyncio.create_task(_run_rally())
    elif data == "farm_all_parallel":
        if not _RALLY_OK:
            return await safe_edit(query, "❌ Rally module missing.",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="shop_menu")]]))
        sess = sessions.get(uid)
        if not sess:
            return await safe_edit(query, "❌ Login first.",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="shop_menu")]]))
        if uid in pending_injections:
            return await safe_edit(query, "⏳ Job already running.",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="shop_menu")]]))
        _pending_add(uid)
        log_activity(uid, query.from_user.username or 'unknown', sess['email'], "FARM_ALL_PARALLEL")
        state = {"drag": "⏳ starting...", "rally": "⏳ starting..."}
        stop_btn = InlineKeyboardMarkup([[InlineKeyboardButton("⏹ Stop", callback_data="stop_job")]])
        await safe_edit(query,
            f"🌾 <b>Farm All (Parallel)</b>{NL}{NL}"
            f"🏁 Drag: {state['drag']}{NL}"
            f"🏎️ Rally: {state['rally']}{NL}{NL}"
            f"<i>Running concurrently (~110 min)</i>",
            reply_markup=stop_btn, parse_mode="HTML")

        async def _updater():
            last = ("", "")
            while True:
                await asyncio.sleep(8)
                cur = (state["drag"], state["rally"])
                if cur == last: continue
                last = cur
                try:
                    await query.message.edit_text(
                        f"🌾 <b>Farm All (Parallel)</b>{NL}{NL}"
                        f"🏁 Drag: {state['drag']}{NL}"
                        f"🏎️ Rally: {state['rally']}{NL}{NL}"
                        f"<i>Both running concurrently</i>",
                        reply_markup=stop_btn, parse_mode="HTML")
                except: pass

        async def _run_both():
            upd = asyncio.create_task(_updater())
            try:
                async def _drag_cb(i, total, hit, alr, fail):
                    state["drag"] = f"{i}/{total} ✅{hit} ⏭{alr} ❌{fail}"

                async def _rally_cb(status, pct):
                    state["rally"] = f"{pct}% {status[:50]}"

                drag_res, rally_res = await asyncio.gather(
                    inject_one(sess['email'], sess['password'], 36, _drag_cb, uid=uid),
                    _farm_rally_coins(sess['email'], sess['password'],
                                      auto_all=True, vary_time=True,
                                      progress_cb=_rally_cb,
                                      get_proxy=get_async_proxy),
                    return_exceptions=True
                )

                if isinstance(drag_res, Exception):
                    d_g = 0; d_msg = f"❌ {str(drag_res)[:60]}"
                else:
                    d_g = drag_res.get("gained", 0)
                    d_msg = f"+{d_g} coins"

                if isinstance(rally_res, Exception):
                    r_g = 0; r_msg = f"❌ {str(rally_res)[:60]}"
                else:
                    r_g = (rally_res.get("data") or {}).get("added", 0)
                    r_stages = (rally_res.get("data") or {}).get("claimedCount", 0)
                    r_msg = f"+{r_g} coins ({r_stages} stages)"

                total = d_g + r_g
                await query.message.edit_text(
                    f"🌾 <b>Farm All Complete!</b>{NL}{NL}"
                    f"🏁 Drag: {d_msg}{NL}"
                    f"🏎️ Rally: {r_msg}{NL}{NL}"
                    f"💰 <b>Total: +{total} coins</b>",
                    reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Menu", callback_data="main_menu")]]),
                    parse_mode="HTML")
            except Exception as e:
                try: await query.message.edit_text(f"❌ Error: {str(e)[:100]}")
                except: pass
            finally:
                upd.cancel()
                _pending_discard(uid)

        asyncio.create_task(_run_both())

    elif data == "car_config":
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔄 Reset KM", callback_data="car_config_mileage"), InlineKeyboardButton("🔩 Rare Rims", callback_data="car_config_rims")],
            [InlineKeyboardButton("🔧 Remove Kits", callback_data="car_config_remove_bodykits"), InlineKeyboardButton("🔙 Back", callback_data="main_menu")]
        ])
        await safe_edit(query, "🚗 <b>CAR CONFIG</b>\n\n⚡ Select option:", reply_markup=kb, parse_mode="HTML")

    elif data == "car_config_mileage":
        sess = sessions.get(uid)
        if not sess:
            return await safe_edit(query, "❌ Login first.")
        if uid in pending_injections:
            return await safe_edit(query, "⏳ Job already running.")
        _pending_add(uid)
        wait = await safe_edit(query, "🔄 <b>Resetting Mileage...</b>\n\n⏳ Please wait...", parse_mode="HTML")
        async def _run_mileage():
            try:
                await _do_reset_mileage(sess['email'], sess['password'], query.message)
            finally:
                _pending_discard(uid)
        asyncio.create_task(_run_mileage())

    elif data == "car_config_rims":
        sess = sessions.get(uid)
        if not sess:
            return await safe_edit(query, "❌ Login first.")
        context.user_data['mode'] = 'await_rim_id'
        await safe_edit(query, "🔩 <b>Rare Rims Setter</b>\n\nEnter Rim Model ID to apply to all cars (1-5000):", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Cancel", callback_data="car_config")]]), parse_mode="HTML")

    elif data == "car_config_remove_bodykits":
        sess = sessions.get(uid)
        if not sess:
            return await safe_edit(query, "❌ Login first.")
        if uid in pending_injections:
            return await safe_edit(query, "⏳ Job already running.")
        _pending_add(uid)
        wait = await safe_edit(query, "🔧 <b>Removing Bodykits...</b>\n\n⏳ Please wait...", parse_mode="HTML")
        async def _run_bodykits():
            try:
                await _do_remove_bodykits(sess['email'], sess['password'], query.message)
            finally:
                _pending_discard(uid)
        asyncio.create_task(_run_bodykits())

    elif data == "inject_car":
        sess = sessions.get(uid)
        if sess:
            context.user_data['car_transfer'] = {'email': sess['email'], 'password': sess['password'], 'configs': []}
            context.user_data['mode'] = 'await_inject_car_config'
            await safe_edit(query, "🚗 <b>Inject Car</b>\n\n✅ Target: " + sess['email'] + "\n\nSend: <code>car_id quantity</code>\n\n<b>Example:</b>\n<code>104 3</code> (3x BMW M5 F90)\n\nCar IDs admin se pucho.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("❌ Cancel", callback_data="inject_car_cancel")]]), parse_mode="HTML")
        else:
            context.user_data['mode'] = 'await_inject_car_creds'
            context.user_data['car_transfer'] = {'configs': []}
            await safe_edit(query, "🚗 <b>Inject Car</b>\n\nSend target account credentials:\n<code>email password</code>", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("❌ Cancel", callback_data="inject_car_cancel")]]), parse_mode="HTML")

    elif data == "inject_car_add_more":
        ct = context.user_data.get('car_transfer', {})
        if not ct.get('email'):
            return await safe_edit(query, "❌ Session expired. Start again.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="shop_menu")]]))
        context.user_data['mode'] = 'await_inject_car_config'
        # NL uses module-level value (no local shadow)
        cfg_lines = NL.join(f"  {c['quantity']}x Car {c['car_id']}" for c in ct.get('configs', []))
        total = sum(c['quantity'] for c in ct.get('configs', []))
        await safe_edit(query, f"📦 Order:{NL}{cfg_lines}{NL}{NL}Total: {total} cars{NL}{NL}Send another: <code>car_id quantity</code>", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("❌ Cancel", callback_data="inject_car_cancel")]]), parse_mode="HTML")

    elif data == "inject_car_start":
        ct = context.user_data.get('car_transfer', {})
        configs = ct.get('configs', [])
        if not configs:
            return await safe_edit(query, "❌ No cars configured.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="shop_menu")]]))
        if uid in pending_injections:
            return await safe_edit(query, "⏳ Job running.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="shop_menu")]]))
        _pending_add(uid)
        total = sum(c['quantity'] for c in configs)
        wait = await safe_edit(query, f"🚗 <b>Starting Transfer...</b>\n\n📦 {total} cars\n⏳ Please wait...", parse_mode="HTML")
        email = ct.get('email')
        pw = ct.get('password')
        context.user_data.pop('car_transfer', None)
        context.user_data.pop('mode', None)
        async def _run():
            try:
                await _run_car_transfer_ft(email, pw, configs, query.message)
            finally:
                _pending_discard(uid)
        asyncio.create_task(_run())

    elif data == "inject_car_cancel":
        context.user_data.pop('car_transfer', None)
        context.user_data.pop('mode', None)
        await safe_edit(query, "❌ Car transfer cancelled.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="shop_menu")]]))

    elif data == "unlock_slots":
        context.user_data["prompt_msg_id"] = query.message.message_id
        sess = sessions.get(uid)
        if sess:
            await safe_edit(query, "🔄 <b>Verifying session...</b>", parse_mode="HTML")
            try:
                _lg = await login(sess["email"], sess["password"])
            except Exception:
                _lg = None
            if not _lg or "idToken" not in _lg:
                context.user_data["mode"] = "await_unlock_creds"
                context.user_data["unlock_state"] = {}
                await safe_edit(query, "🔓 <b>Unlock Garage Slots</b>\n\n❌ Session expired.\n\nSend credentials:\n<code>email password</code>", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("Cancel", callback_data="shop_menu")]]), parse_mode="HTML")
                return
            sessions[uid]["idToken"] = _lg["idToken"]
            sessions[uid]["uid"] = _lg["localId"]
            sessions[uid]["localId"] = _lg["localId"]
            context.user_data["unlock_state"] = {
                "email": sess["email"],
                "password": sess["password"],
                "idToken": _lg["idToken"],
                "uid": _lg["localId"]
            }
            context.user_data["mode"] = "await_unlock_count"
            await safe_edit(query, "🔓 <b>Unlock Garage Slots</b>\n\n✅ Using: <code>" + sess["email"] + "</code>\n\nHow many slots to unlock? (1-22)", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("Cancel", callback_data="shop_menu")]]), parse_mode="HTML")
        else:
            context.user_data["mode"] = "await_unlock_creds"
            context.user_data["unlock_state"] = {}
            await safe_edit(query, "🔓 <b>Unlock Garage Slots</b>\n\n🔐 Not logged in.\n\nSend credentials:\n<code>email password</code>", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("Cancel", callback_data="shop_menu")]]), parse_mode="HTML")

    elif data == "vynils_transfer":
        if not _CT_OK:
            return await safe_edit(query, "car_transfer.py not loaded.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("Back", callback_data="main_menu")]]))
        context.user_data.pop("mode", None); context.user_data.pop("vynils", None)
        kb_ = InlineKeyboardMarkup([
            [InlineKeyboardButton("1️⃣ CPM1 → CPM2", callback_data="vynils_kind_c1"), InlineKeyboardButton("2️⃣ CPM2 → CPM2", callback_data="vynils_kind_c2")],
            [InlineKeyboardButton("🔙 Back", callback_data="shop_cat_cars"), InlineKeyboardButton("🏠 Main Menu", callback_data="main_menu")],
        ])
        await safe_edit(query, "🎨 <b>Vynils Transfer</b>\n\nSelect transfer type:\n\n1️⃣ <b>CPM1 → CPM2</b>  (source = CPM1 account)\n2️⃣ <b>CPM2 → CPM2</b>  (source = CPM2 account)", reply_markup=kb_, parse_mode="HTML")

    elif data in ("vynils_kind_c1", "vynils_kind_c2"):
        if not _CT_OK:
            return await safe_edit(query, "car_transfer.py not loaded.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("Back", callback_data="main_menu")]]))
        kind = "c1" if data.endswith("c1") else "c2"
        sess = sessions.get(uid)
        back_kb = InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="vynils_transfer")]])
        title = "CPM1 → CPM2" if kind == "c1" else "CPM2 → CPM2"
        if kind == "c2" and sess:
            context.user_data["mode"] = "await_vynils_tgt"
            context.user_data["vynils"] = {"kind": kind, "src_email": sess["email"], "src_pass": sess["password"]}
            await safe_edit(query, f"🎨 <b>Vynils Transfer — {title}</b>\n\n✅ Source (CPM2): <code>{sess['email']}</code>\n\nNow send TARGET (CPM2) credentials:\n<code>email password</code>", reply_markup=back_kb, parse_mode="HTML")
        else:
            context.user_data["mode"] = "await_vynils_src"
            context.user_data["vynils"] = {"kind": kind}
            await safe_edit(query, f"🎨 <b>Vynils Transfer — {title}</b>\n\nStep 1: SOURCE ({'CPM1' if kind == 'c1' else 'CPM2'}) credentials\n<code>email password</code>", reply_markup=back_kb, parse_mode="HTML")

    elif data == "admin_add_admin":
        if not await is_admin_with_perm(uid, "add_admin"): return
        context.user_data['mode'] = 'await_admin_new_id'
        await safe_edit(query, "➕ <b>Add Sub-Admin</b>\n\nSend Telegram User ID to grant admin access:\n\n<i>Tip: Get numeric ID from @userinfobot</i>", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Cancel", callback_data="admin_panel")]]), parse_mode="HTML")

    elif data == "admin_view_admins":
        if not await is_admin_with_perm(uid, "view_admins"): return
        await _show_admin_list(query, uid)

    elif data.startswith("admin_manage_") and data != "admin_manage_features":
        if not await is_admin_with_perm(uid, "add_admin"): return
        target = data[len("admin_manage_"):]
        await _show_perm_manager(query, target)

    elif data.startswith("admin_perm_tg_"):
        if not await is_admin_with_perm(uid, "add_admin"): return
        rest = data[len("admin_perm_tg_"):]
        if "|" not in rest: return
        target, perm = rest.split("|", 1)
        if perm not in ADMIN_PERMISSIONS: return
        admins = await load_sub_admins()
        if str(target) not in admins: return
        current = admins[str(target)].get("permissions", [])
        if perm in current: current.remove(perm)
        else: current.append(perm)
        await save_sub_admin(int(target), current, uid)
        await _show_perm_manager(query, target)

    elif data.startswith("admin_del_admin_"):
        if not await is_admin_with_perm(uid, "add_admin"): return
        target = data[len("admin_del_admin_"):]
        ok = await remove_sub_admin(int(target))
        await _show_admin_list(query, uid, msg=f"{'✅ Removed' if ok else '❌ Failed:'} sub-admin <code>{target}</code>")

    elif data == "admin_menu_control":
        if not await is_admin_with_perm(uid, "menu_control"): return
        kb = await _build_menu_control_kb(uid)
        await safe_edit(query, "⚙️ <b>Admin Menu Control</b>\n\nToggle admin menu visibility globally:", reply_markup=kb, parse_mode="HTML")

    elif data.startswith("admin_toggle_menu_"):
        if not await is_admin_with_perm(uid, "menu_control"): return
        key = data[len("admin_toggle_menu_"):]
        if key not in ADMIN_PERMISSIONS or key == "menu_control": return
        cfg = _load_admin_menu_config()
        hidden = cfg.get("hidden", [])
        if key in hidden: hidden.remove(key)
        else: hidden.append(key)
        cfg["hidden"] = hidden
        _save_admin_menu_config(cfg)
        kb = await _build_menu_control_kb(uid)
        await safe_edit(query, "⚙️ <b>Admin Menu Control</b>\n\nToggle admin menu visibility globally:", reply_markup=kb, parse_mode="HTML")

    elif data == "admin_panel":
        if not await is_any_admin(uid): return
        kb = await _build_admin_panel_kb(uid)
        await safe_edit(query, "👑 <b>Admin Panel</b>\n\n⚡ Select action:", reply_markup=kb, parse_mode="HTML")

    elif data == "admin_manage_features" or data.startswith("admin_feat_page_"):
        if not await is_admin_with_perm(uid, "manage_features"): return
        context.user_data.pop('mode', None)
        try: page = int(data.rsplit("_", 1)[1]) if data.startswith("admin_feat_page_") else 0
        except Exception: page = 0
        text_, kb_ = await _build_feature_users_kb(page)
        await safe_edit(query, text_, reply_markup=kb_, parse_mode="HTML")

    elif data == "admin_feat_search":
        if not await is_admin_with_perm(uid, "manage_features"): return
        context.user_data['mode'] = 'await_admin_feat_search'
        await safe_edit(query, "🔍 <b>Search User</b>\n\nSend full or partial USER_ID:", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="admin_manage_features")]]), parse_mode="HTML")

    elif data == "admin_enter_features_id":
        context.user_data['mode'] = 'await_admin_features_id'
        await safe_edit(query, "🎛 <b>Edit Permissions</b>\n\nSend USER_ID to manage their subscription & features:", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Cancel", callback_data="admin_panel")]]), parse_mode="HTML")

    elif data.startswith("admin_edit_user_"):
        if not await is_admin_with_perm(uid, "manage_features"): return
        target_id = data[len("admin_edit_user_"):]
        await _show_user_editor(query, target_id, context=context, reset=True)

    elif data.startswith("admin_toggle_feat_"):
        if not await is_admin_with_perm(uid, "manage_features"): return
        rest = data[len("admin_toggle_feat_"):]
        if "|" not in rest: return
        target_str, feat = rest.split("|", 1)
        if feat not in ALL_FEATURES: return
        d = await _feat_draft_get(context, target_str)
        if feat in d['feats']: d['feats'].remove(feat)
        else: d['feats'].append(feat)
        await _show_user_editor(query, target_str, _feature_category(feat), context=context)

    elif data.startswith("admin_catall_"):
        if not await is_admin_with_perm(uid, "manage_features"): return
        try:
            target_str, cat, flag = data[len("admin_catall_"):].split("|")
        except Exception: return
        if cat not in FEATURE_CATEGORIES: return
        d = await _feat_draft_get(context, target_str)
        flist = FEATURE_CATEGORIES[cat][1]
        if flag == "1":
            d['feats'] = d['feats'] + [f for f in flist if f not in d['feats']]
        else:
            d['feats'] = [f for f in d['feats'] if f not in flist]
        await _show_user_editor(query, target_str, context=context)

    elif data.startswith("admin_cat_"):
        if not await is_admin_with_perm(uid, "manage_features"): return
        try:
            target_str, cat = data[len("admin_cat_"):].split("|", 1)
        except Exception: return
        await _show_user_editor(query, target_str, cat if cat in FEATURE_CATEGORIES else None, context=context)

    elif data.startswith("admin_fsub_unit_"):
        if not await is_admin_with_perm(uid, "manage_features"): return
        try:
            target_str, unit = data[len("admin_fsub_unit_"):].split("|")
        except Exception: return
        if unit not in ("d", "mo", "y", "life"): return
        if unit == "life":
            ok_, msg_ = await _fsub_apply(context, target_str, "life")
            await _show_user_editor(query, target_str, context=context, reset=ok_, note=msg_)
        else:
            context.user_data['mode'] = 'await_admin_fsub'
            context.user_data['fsub'] = {"uid": target_str, "unit": unit}
            nm = {"d": "DAYS", "mo": "MONTHS", "y": "YEARS"}[unit]
            await safe_edit(query, f"🎁 <b>Give Subscription — {nm}</b>\n\nUser: <code>{target_str}</code>\n\nSend number of {nm.lower()} (any number).", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data=f"admin_fsub_{target_str}")]]), parse_mode="HTML")

    elif data.startswith("admin_fsub_"):
        if not await is_admin_with_perm(uid, "manage_features"): return
        context.user_data.pop('mode', None)
        target_str = data[len("admin_fsub_"):]
        d = await _feat_draft_get(context, target_str)
        cats = [lbl for k, (lbl, fl) in FEATURE_CATEGORIES.items() if any(f in d['feats'] for f in fl)]
        kb_ = InlineKeyboardMarkup([
            [InlineKeyboardButton("📅 Days", callback_data=f"admin_fsub_unit_{target_str}|d"), InlineKeyboardButton("📆 Months", callback_data=f"admin_fsub_unit_{target_str}|mo")],
            [InlineKeyboardButton("🗓 Years", callback_data=f"admin_fsub_unit_{target_str}|y"), InlineKeyboardButton("♾ Lifetime", callback_data=f"admin_fsub_unit_{target_str}|life")],
            [InlineKeyboardButton("🔙 Back", callback_data=f"admin_cat_{target_str}|-"), InlineKeyboardButton("🎛 Editor", callback_data=f"admin_edit_user_{target_str}")],
        ])
        await safe_edit(query, f"🎁 <b>Give Subscription</b>\n\nUser: <code>{target_str}</code>\nFeatures: <b>{len(d['feats'])}</b> selected\n{', '.join(cats) if cats else '— none —'}\n\nOnly the selected features will be visible to the user.\nChoose duration type:", reply_markup=kb_, parse_mode="HTML")

    elif data.startswith("admin_feat_save_"):
        if not await is_admin_with_perm(uid, "manage_features"): return
        target_str = data[len("admin_feat_save_"):]
        d = await _feat_draft_get(context, target_str)
        await set_user_features(int(target_str), d['feats'])
        saved = await get_user_features(int(target_str))
        if set(saved) == set(d['feats']):
            d['orig'] = list(d['feats'])
            note = "✅ SAVED - user sees changes on next menu open."
        else:
            note = "❌ SAVE FAILED - DB did not store changes."
        await _show_user_editor(query, target_str, context=context, note=note)

    elif data.startswith("admin_feat_discard_"):
        if not await is_admin_with_perm(uid, "manage_features"): return
        target_str = data[len("admin_feat_discard_"):]
        await _show_user_editor(query, target_str, context=context, reset=True, note="↩️ Changes discarded.")

    elif data.startswith("admin_add_time_"):
        if not await is_admin_with_perm(uid, "manage_features"): return
        target_id = data[len("admin_add_time_"):]
        kb = [
            [InlineKeyboardButton("⏱ Minutes", callback_data=f"admin_time_unit_{target_id}_m"),
             InlineKeyboardButton("🕒 Hours", callback_data=f"admin_time_unit_{target_id}_h")],
            [InlineKeyboardButton("📅 Days", callback_data=f"admin_time_unit_{target_id}_d"),
             InlineKeyboardButton("📆 Months", callback_data=f"admin_time_unit_{target_id}_mo")],
            [InlineKeyboardButton("🗓 Years", callback_data=f"admin_time_unit_{target_id}_y"),
             InlineKeyboardButton("♾ Forever", callback_data=f"admin_time_set_{target_id}_forever")],
            [InlineKeyboardButton("🔙 Back", callback_data=f"admin_edit_user_{target_id}"),
             InlineKeyboardButton("🎛 Editor", callback_data=f"admin_edit_user_{target_id}")]
        ]
        await safe_edit(query, f"➕ <b>Add Time</b>\n\nUser: <code>{target_id}</code>\nSelect time unit:", reply_markup=InlineKeyboardMarkup(kb), parse_mode="HTML")

    elif data.startswith("admin_time_unit_"):
        if not await is_admin_with_perm(uid, "manage_features"): return
        parts = data.split("_")
        target_id = parts[3]
        unit = parts[4]
        presets = []
        if unit == "m": presets = [15, 30, 60, 120]
        elif unit == "h": presets = [1, 3, 6, 12, 24]
        elif unit == "d": presets = [1, 7, 15, 30, 90]
        elif unit == "mo": presets = [1, 3, 6, 12]
        elif unit == "y": presets = [1, 2, 5, 10]
        kb = []
        row = []
        for p_val in presets:
            suffix = "m" if unit == "m" else "h" if unit == "h" else "d" if unit == "d" else "mo" if unit == "mo" else "y"
            row.append(InlineKeyboardButton(f"{p_val} {suffix}", callback_data=f"admin_time_set_{target_id}_{p_val}_{unit}"))
            if len(row) == 2:
                kb.append(row)
                row = []
        if row:
            row.append(InlineKeyboardButton("🔙 Back", callback_data=f"admin_add_time_{target_id}"))
            kb.append(row)
        else:
            kb.append([InlineKeyboardButton("🔙 Back", callback_data=f"admin_add_time_{target_id}"), InlineKeyboardButton("🎛 Editor", callback_data=f"admin_edit_user_{target_id}")])
        await safe_edit(query, f"➕ <b>Add {unit.upper()}</b>\n\nSelect amount to add:", reply_markup=InlineKeyboardMarkup(kb), parse_mode="HTML")

    elif data.startswith("admin_time_set_"):
        if not await is_admin_with_perm(uid, "manage_features"): return
        parts = data.split("_")
        target_id = parts[3]
        amount_str = parts[4]
        if amount_str == "forever":
            _admin_db_extend(target_id, 999999999)
            await query.answer("✅ Added Forever (Lifetime)!", show_alert=True)
            await _show_user_editor(query, target_id, context=context)
            return
        unit = parts[5]
        amount = int(amount_str)
        seconds = 0
        if unit == "m": seconds = amount * 60
        elif unit == "h": seconds = amount * 3600
        elif unit == "d": seconds = amount * 86400
        elif unit == "mo": seconds = amount * 30 * 86400
        elif unit == "y": seconds = amount * 365 * 86400
        _admin_db_extend(target_id, seconds)
        await query.answer(f"✅ Added {amount} {unit}!", show_alert=True)
        await _show_user_editor(query, target_id, context=context)

    elif data.startswith("admin_reset_usage_"):
        if not await is_admin_with_perm(uid, "manage_features"): return
        target_id = data[len("admin_reset_usage_"):]
        _admin_db_reset_usage(int(target_id))
        await query.answer("✅ Usage reset!", show_alert=True)
        await _show_user_editor(query, target_id, context=context)

    elif data == "admin_ignore":
        pass

    elif data == "admin_add_user":
        if not await is_admin_with_perm(uid, "add_user"): return
        context.user_data.pop('mode', None); context.user_data.pop('add_unit', None)
        kb_ = InlineKeyboardMarkup([
            [InlineKeyboardButton("📅 Days", callback_data="admin_addu_unit_d"), InlineKeyboardButton("📆 Months", callback_data="admin_addu_unit_mo")],
            [InlineKeyboardButton("🗓 Years", callback_data="admin_addu_unit_y"), InlineKeyboardButton("♾ Lifetime", callback_data="admin_addu_unit_life")],
            [InlineKeyboardButton("🔙 Back", callback_data="admin_panel"), InlineKeyboardButton("❌ Cancel", callback_data="admin_panel")]
        ])
        await safe_edit(query, "👤 <b>Add User</b>\n\nSelect subscription duration type:", reply_markup=kb_, parse_mode="HTML")

    elif data.startswith("admin_addu_unit_"):
        if not await is_admin_with_perm(uid, "add_user"): return
        unit = data[len("admin_addu_unit_"):]
        if unit not in ("d", "mo", "y", "life"): return
        context.user_data['mode'] = 'await_admin_add_user'
        context.user_data['add_unit'] = unit
        if unit == "life":
            msg_ = "♾ <b>Lifetime User</b>\n\nSend: <code>USER_ID</code>\n\nExample:\n<code>123456789</code>\n\nNo expiry."
        else:
            nm = {"d": "DAYS", "mo": "MONTHS", "y": "YEARS"}[unit]
            ex = {"d": "45", "mo": "2", "y": "1"}[unit]
            msg_ = f"👤 <b>Add User — {nm}</b>\n\nSend: <code>USER_ID {nm}</code>\n\nExample:\n<code>123456789 {ex}</code>\n\nAny number is allowed."
        await safe_edit(query, msg_, reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="admin_add_user")]]), parse_mode="HTML")

    elif data == "admin_remove_user":
        if not await is_admin_with_perm(uid, "remove_user"): return
        context.user_data['mode'] = 'await_admin_remove_user'
        await safe_edit(query, "🗑 <b>Remove User</b>\n\nSend: <code>USER_ID</code>", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Cancel", callback_data="admin_panel")]]), parse_mode="HTML")

    elif data == "admin_give_trial":
        if not await is_admin_with_perm(uid, "give_trial"): return
        context.user_data['mode'] = 'await_admin_trial'
        await safe_edit(query, "💊 <b>Give Trial</b>\n\nSend: <code>USER_ID</code>\n\nTrial = 1 day access", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Cancel", callback_data="admin_panel")]]), parse_mode="HTML")

    elif data == "admin_extend_sub":
        if not await is_admin_with_perm(uid, "extend_sub"): return
        context.user_data['mode'] = 'await_admin_extend_sub'
        await safe_edit(query, "📅 <b>Extend Subscription</b>\n\nSend: <code>USER_ID DAYS</code>\n\n<b>Example:</b>\n<code>123456789 30</code>", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Cancel", callback_data="admin_panel")]]), parse_mode="HTML")

    elif data == "admin_track":
        if not await is_admin_with_perm(uid, "track_users"): return
        await _admin_show_track(query)

    elif data == "admin_usage":
        if not await is_admin_with_perm(uid, "usage"): return
        await _admin_show_usage(query)

    elif data == "admin_topup":
        if not await is_admin_with_perm(uid, "reset_usage"): return
        context.user_data['mode'] = 'await_admin_reset_usage'
        await safe_edit(query, "💰 <b>Reset Daily Usage</b>\n\nSend: <code>USER_ID</code>\n\nResets daily_used and create_used to 0", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Cancel", callback_data="admin_panel")]]), parse_mode="HTML")

    elif data == "admin_broadcast":
        if not await is_admin_with_perm(uid, "broadcast"): return
        context.user_data['mode'] = 'await_broadcast'
        await safe_edit(query, "📢 <b>Broadcast</b>\n\nSend message to broadcast to ALL active users.\n\nType <code>/cancel</code> to cancel.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Cancel", callback_data="admin_panel")]]), parse_mode="HTML")

    elif data == "admin_maintenance":
        if not await is_admin_with_perm(uid, "maintenance"): return
        m = _admin_load_maintenance()
        m['enabled'] = not m.get('enabled', False)
        _admin_save_maintenance(m)
        status = "🔴 ENABLED" if m['enabled'] else "🟢 DISABLED"
        await safe_edit(query, f"🔧 <b>Maintenance Mode</b>\n\nStatus: {status}\n\nNon-admin users will see 'under maintenance' message.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="admin_panel")]]), parse_mode="HTML")

    elif data == "admin_set_welcome":
        if not await is_admin_with_perm(uid, "set_welcome"): return
        context.user_data['mode'] = 'await_welcome_text'
        await safe_edit(query, "👋 <b>Set Welcome Message</b>\n\nSend new welcome text (for /start when not logged in):", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Cancel", callback_data="admin_panel")]]), parse_mode="HTML")

    elif data == "admin_skip_welcome_image":
        if uid not in ADMIN_IDS: return
        wt = context.user_data.pop('welcome_text', '')
        context.user_data.pop('mode', None)
        _admin_save_welcome_config({'text': wt, 'has_image': os.path.exists('king/welcome_image.jpg')})
        await safe_edit(query, "✅ Welcome text saved! (Image unchanged)", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="admin_panel")]]), parse_mode="HTML")

    elif data == "admin_upload_donors":
        if not await is_admin_with_perm(uid, "upload_donors"): return
        context.user_data['mode'] = 'await_donors_file'
        await safe_edit(query, "📂 <b>Upload Donors</b>\n\nSend .txt file (email:password per line)\n\nSaved to donors/donors.txt", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Cancel", callback_data="admin_panel")]]), parse_mode="HTML")

    elif data == "admin_upload_car_db":
        if not await is_admin_with_perm(uid, "upload_car_db"): return
        context.user_data['mode'] = 'await_car_db_file'
        await safe_edit(query, "📤 <b>Upload Car DB</b>\n\nSend .txt file (email:password:car_instance:car_id per line)", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Cancel", callback_data="admin_panel")]]), parse_mode="HTML")

    elif data == "admin_car_stock":
        if not await is_admin_with_perm(uid, "car_stock"): return
        stock = _car_db_parse()
        if not stock:
            return await safe_edit(query, "No car DB. Use Upload Car DB first.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("Back", callback_data="admin_panel")]]))
        total = sum(stock.values())
        # NL uses module-level value (no local shadow)
        lines = ["Car Stock", "", f"Total: {total} cars", f"Unique models: {len(stock)}", ""]
        for cid in sorted(stock.keys()):
            name = CAR_NAMES.get(cid, f'Car {cid}')
            lines.append(f"#{cid} {name} x {stock[cid]}")
        txt = NL.join(lines)
        if len(txt) > 4000: txt = txt[:3990] + "..."
        await safe_edit(query, txt, reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("Back", callback_data="admin_panel")]]))
    elif data == "admin_check_donors":
        if not await is_admin_with_perm(uid, "check_donors"): return
        donors = _donor_read()
        if not donors:
            return await safe_edit(query, "No donors. Upload first.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("Back", callback_data="admin_panel")]]))
        if uid in pending_injections:
            return await safe_edit(query, "Job running.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("Back", callback_data="admin_panel")]]))
        _pending_add(uid)
        # NL uses module-level value (no local shadow)
        await safe_edit(query, "Check Donors" + NL + NL + f"Total: {len(donors)} donors" + NL + "Fetching coins (may take time)...")
        async def _run_check():
            try:
                results = await _donor_check_all(query.message)
                ok = sum(1 for r in results if r['coins'] and r['coins'] > 0)
                low = sum(1 for r in results if r['coins'] is not None and r['coins'] < 2000)
                dead = sum(1 for r in results if r['coins'] is None)
                lines = ["Check Complete", "", f"Total: {len(results)}", f"Has coins: {ok}", f"Low (<2000): {low}", f"Dead: {dead}", ""]
                for r in results[:10]:
                    c = r['coins']
                    icon = "OK" if c and c >= 2000 else "LOW" if c else "DEAD"
                    lines.append(f"[{icon}] {r['email'][:25]} - {c if c is not None else 'fail'}")
                if len(results) > 10:
                    lines.append(f"... and {len(results)-10} more")
                txt = NL.join(lines)
                if len(txt) > 4000: txt = txt[:3990] + "..."
                await query.message.edit_text(txt, reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("Back", callback_data="admin_panel")]]))
            except Exception as e:
                try: await query.message.edit_text(f"Error: {str(e)[:100]}")
                except: pass
            finally:
                _pending_discard(uid)
        asyncio.create_task(_run_check())
    elif data == "admin_max_donor":
        if not await is_admin_with_perm(uid, "max_donor"): return
        donors = _donor_read()
        if not donors:
            return await safe_edit(query, "No donors. Upload via Upload Donors first.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("Back", callback_data="admin_panel")]]))
        if uid in pending_injections:
            return await safe_edit(query, "Job already running.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("Back", callback_data="admin_panel")]]))
        _pending_add(uid)
        # NL uses module-level value (no local shadow)
        await safe_edit(query, "Max Donor" + NL + NL + f"Total: {len(donors)} donors" + NL + "Starting injection (may take time)...")
        async def _run_max():
            try:
                inj, failed = await _donor_inject_all(query.message)
                await query.message.edit_text("Max Donor Complete" + NL + NL + f"Injected: {inj}" + NL + f"Failed: {failed}" + NL + f"Total: {len(donors)}", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("Back", callback_data="admin_panel")]]))
            except Exception as e:
                try: await query.message.edit_text(f"Error: {str(e)[:100]}")
                except: pass
            finally:
                _pending_discard(uid)
        asyncio.create_task(_run_max())


# ─────────────────────────────────────────────────────────
#  MAIN
# ─────────────────────────────────────────────────────────
async def _handle_document_inner(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.message.from_user.id
    mode = context.user_data.get('mode')

    if mode in (None, 'await_bulk_inject') and not await user_has_feature(uid, 'bulk_inject'):
        return await ui_edit(update, context, _DENIED_TXT, parse_mode='HTML')

    if mode == 'await_bulk_inject':
        context.user_data.pop('mode', None)
        mode = None
        
    if mode == 'await_farm_file':
        context.user_data.pop('mode', None)
        doc = update.message.document
        if not doc or not doc.file_name.endswith('.txt'): return await ui_edit(update, context, "❌ Send .txt file")
        file = await context.bot.get_file(doc.file_id)
        path = f"farm_{uid}.txt"
        await file.download_to_drive(path)
        accounts = []
        try:
            with open(path, "r", encoding="utf-8") as f:
                content = f.read()
        except UnicodeDecodeError:
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()
        for line in content.splitlines():
            line = line.strip()
            if ":" in line: accounts.append(line.split(":", 1))
            elif " " in line: accounts.append(line.split(maxsplit=1))
        os.remove(path)
        if not accounts: return await ui_edit(update, context, "❌ No accounts found.")
        msg = await ui_edit(update, context, f"🚀 Starting Rally Auto-Farm on {len(accounts)} accounts...")
        _pending_add(uid)
        await run_farm_job(uid, accounts, msg, context=context)
        return

    if mode == 'await_donors_file':
        if not await is_admin_with_perm(uid, "upload_donors"): return
        context.user_data.pop('mode', None)
        doc = update.message.document
        if not doc or not doc.file_name.endswith('.txt'):
            return await ui_edit(update, context, "❌ Send .txt file")
        os.makedirs('donors', exist_ok=True)
        file = await context.bot.get_file(doc.file_id)
        await file.download_to_drive('donors/donors.txt')
        try:
            with open('donors/donors.txt', 'r') as f:
                count = sum(1 for l in f if l.strip() and ':' in l)
        except:
            count = 0
        await ui_edit(update, context, f"✅ Donors saved!\n\n📂 donors/donors.txt\n📊 {count} accounts\n\n💡 Ready for use!")
        return
    if mode == 'await_car_db_file':
        if not await is_admin_with_perm(uid, "upload_car_db"): return
        context.user_data.pop('mode', None)
        doc = update.message.document
        if not doc or not doc.file_name.endswith('.txt'):
            return await ui_edit(update, context, "❌ Send .txt file")
        os.makedirs('donors', exist_ok=True)
        file = await context.bot.get_file(doc.file_id)
        await file.download_to_drive('donors/car_donors_db.txt')
        try:
            with open('donors/car_donors_db.txt', 'r') as f:
                count = sum(1 for l in f if l.strip() and ':' in l)
        except:
            count = 0
        await ui_edit(update, context, f"✅ Car DB saved!\n\n📂 donors/car_donors_db.txt\n📊 {count} cars\n\n💡 Ready for use!")
        return
        
    sub = await check_subscription(uid)
    if not sub["active"]: return await ui_edit(update, context, "❌ No active subscription.")
    if uid in pending_injections: return await ui_edit(update, context, "⏳ Injection already running!")
    if not update.message.document.file_name.endswith(".txt"): return await ui_edit(update, context, "❌ Upload .txt file.")

    await ui_edit(update, context, "📥 Parsing TXT...")
    file = await context.bot.get_file(update.message.document.file_id)
    path = f"bulk_{uid}.txt"; await file.download_to_drive(path)
    accounts = []
    try:
        with open(path, "r", encoding="utf-8") as f:
            content = f.read()
    except UnicodeDecodeError:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()
            
    for line in content.splitlines():
        line = line.strip()
        if not line: continue
        if ":" in line: accounts.append(line.split(":", 1))
        elif " " in line: accounts.append(line.split(maxsplit=1))
    os.remove(path)

    if not accounts: return await ui_edit(update, context, "❌ No accounts found.")
    if len(accounts) > sub["left"]: return await ui_edit(update, context, f"⚠️ You have {sub['left']} injections left, but file has {len(accounts)}.")
    
    await ui_edit(update, context, f"🚀 Found <b>{len(accounts)}</b> accounts. Starting parallel injection...", parse_mode="HTML")
    await add_limit_usage(uid, len(accounts))
    _pending_add(uid)
    asyncio.create_task(run_bulk_job(uid, accounts, None, context=context))


async def handle_document(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        await _handle_document_inner(update, context)
    except Exception as e:
        logger.error(f"[DOC_ERROR] {e}", exc_info=True)
        try:
            await ui_edit(update, context, f"❌ <b>File Error</b>\n\nCould not parse the file. Ensure it is a valid UTF-8 .txt file.\n\n<i>{str(e)[:100]}</i>", parse_mode="HTML")
        except: pass

async def handle_welcome_image(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.message.from_user.id
    if not await is_admin_with_perm(uid, "set_welcome"): return
    if context.user_data.get('mode') != 'await_welcome_image': return
    if not update.message.photo: return
    context.user_data.pop('mode', None)
    wt = context.user_data.pop('welcome_text', '')
    try:
        photo = update.message.photo[-1]
        file = await context.bot.get_file(photo.file_id)
        os.makedirs('king', exist_ok=True)
        await file.download_to_drive('king/welcome_image.jpg')
        _admin_save_welcome_config({'text': wt, 'has_image': True})
        await ui_edit(update, context, "✅ Welcome message + image saved!")
    except Exception as e:
        await ui_edit(update, context, f"❌ Error: {str(e)[:100]}")

async def cmd_myjobs(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.message.from_user.id
    started = PENDING_STARTED_AT.get(uid)
    if uid in pending_injections:
        elapsed = int(time.time() - started) if started else -1
        return await ui_edit(update, context, 
            f"⏳ <b>Your job is running</b>\n\n"
            f"⏱ Elapsed: {elapsed}s\n"
            f"⏳ Auto-clears in {max(0, STALE_JOB_TIMEOUT_SEC - elapsed)}s if stuck",
            parse_mode="HTML")
    await ui_edit(update, context, "✅ No active jobs for you.")

async def cmd_resetjobs(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.message.from_user.id
    # Admin: reset any user. Non-admin: self only.
    target = uid
    if context.args:
        if not await is_admin_with_perm(uid, "add_user"):
            return await ui_edit(update, context, "❌ Admin permission required to reset others.")
        try: target = int(context.args[0])
        except: return await ui_edit(update, context, "❌ Invalid ID.")
    was = target in pending_injections
    _pending_discard(target)
    await ui_edit(update, context, 
        f"{'✅ Cleared' if was else 'ℹ️  Not stuck'} — uid <code>{target}</code>",
        parse_mode="HTML")

async def cmd_pending(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.message.from_user.id
    if not await is_any_admin(uid): return
    if not PENDING_STARTED_AT:
        return await ui_edit(update, context, "📋 No pending jobs right now.")
    now = time.time()
    lines = [f"📋 <b>Pending Jobs ({len(PENDING_STARTED_AT)})</b>\n"]
    for u, t in sorted(PENDING_STARTED_AT.items(), key=lambda x: x[1]):
        lines.append(f"• <code>{u}</code> — {int(now - t)}s ago")
    await ui_edit(update, context, "\n".join(lines), parse_mode="HTML")


async def global_error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.error(f"Exception while handling an update: {context.error}", exc_info=context.error)
    if isinstance(update, Update):
        try:
            if update.callback_query:
                await update.callback_query.answer("❌ System Error! Please try again or use /start", show_alert=True)
            elif update.message:
                await update.message.reply_text("❌ **System Error!**\n\nThe bot encountered an error (Txt Parsing / Logic). Please use /start to reset.", parse_mode="Markdown")
        except Exception:
            pass

async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        await _handle_text_inner(update, context)
    except Exception as e:
        logger.error(f"[TEXT_ERROR] {e}", exc_info=True)
        try:
            await ui_edit(update, context, f"❌ <b>Input Error</b>\n\nSomething went wrong while processing your text.\n\n<i>{str(e)[:100]}</i>\n\nPlease check your format or use /start.", parse_mode="HTML")
        except: pass


async def resolve_cpm2_endpoints():
    """Probe which endpoint versions exist (HTTP 404 = missing) and pick the newest available."""
    global EP_GET_ALL_CARS, EP_SAVE_CAR, EP_MASTER_STARTUP, MASTER_STARTUP_URL
    async def _exists(sess, name):
        try:
            async with sess.post(f"{CF_BASE}/{name}", json={"data": None}, headers={"Content-Type": "application/json"},
                                 timeout=aiohttp.ClientTimeout(total=10)) as r:
                return r.status != 404
        except Exception:
            return None
    picks = {}
    try:
        async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(ssl=False)) as sess:
            for key, cands in (("cars", CPM2_CARS_FUNCTION_CANDIDATES), ("save", CPM2_SAVE_CAR_FUNCTION_CANDIDATES),
                               ("startup", CPM2_MASTER_STARTUP_CANDIDATES)):
                for name in cands:
                    ex = await _exists(sess, name)
                    if ex:
                        picks[key] = name; break
                    if ex is None: break          # network problem -> keep defaults
    except Exception as e:
        logger.warning(f"endpoint probe failed: {e}")
    if picks.get("cars"): EP_GET_ALL_CARS = picks["cars"]
    if picks.get("save"): EP_SAVE_CAR = picks["save"]
    if picks.get("startup"):
        EP_MASTER_STARTUP = picks["startup"]
        MASTER_STARTUP_URL = f"{CF_BASE}/{EP_MASTER_STARTUP}"
    logger.info(f"CPM2 endpoints -> cars={EP_GET_ALL_CARS} save={EP_SAVE_CAR} startup={EP_MASTER_STARTUP}")

def build_app() -> Application:
    app = Application.builder().token(BOT_TOKEN).concurrent_updates(True).connect_timeout(30).read_timeout(30).write_timeout(30).pool_timeout(30).build()
    app.add_error_handler(global_error_handler)
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("diag", cmd_diag))
    app.add_handler(CommandHandler("addsub", cmd_addsub))
    app.add_handler(CommandHandler("getlog", cmd_getlog))
    app.add_handler(CommandHandler("clearlog", cmd_clearlog))
    app.add_handler(CommandHandler("addfarm", cmd_addfarm))
    app.add_handler(CommandHandler("removefarm", cmd_removefarm))
    app.add_handler(CommandHandler("clearfarm", cmd_clearfarm))
    app.add_handler(CommandHandler("farmstatus", cmd_farmstatus))
    app.add_handler(CommandHandler("farmall", cmd_farmall))
    app.add_handler(CommandHandler("myjobs", cmd_myjobs))
    app.add_handler(CommandHandler("resetjobs", cmd_resetjobs))
    app.add_handler(CommandHandler("pending", cmd_pending))
    app.add_handler(MessageHandler(filters.Document.TXT, handle_document))
    app.add_handler(MessageHandler(filters.PHOTO, handle_welcome_image))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    app.add_handler(CallbackQueryHandler(button_handler))
    return app

if __name__ == "__main__":
    init_db()
    print("🌟 JAXOK Brand Bot Started 🌟")
    app = build_app()
    async def _post_init(app):
        try: await resolve_cpm2_endpoints()
        except Exception as _e: logger.warning(f"resolve endpoints: {_e}")
        asyncio.create_task(farm_scheduler(app))
        asyncio.create_task(_pending_cleanup_loop())
    app.post_init = _post_init
    app.run_polling(drop_pending_updates=True, close_loop=False)
