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

_env_admins = os.getenv("ADMIN_IDS", "")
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

LIFETIME_EXPIRY = 4102444800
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

HIDDEN_FEATURES = {"shop"}
SHOP_MENU_FEATURES = ["drag_racing", "daily_coins", "inject_money", "king_rank", "13k_king", "auto_farm",
                      "vynils_transfer", "car_transfer", "vip_unlock", "vip_police", "vip_air", "vip_bodykits",
                      "rally_farm", "farm_all_parallel", "unlock_slots", "car_config"]

def _feature_category(feat):
    for key, (_, fl) in FEATURE_CATEGORIES.items():
        if feat in fl: return key
    return None

API_KEY        = "AIzaSyCQDz9rgjgmvmFkvVfmvr2-7fT4tfrzRRQ"
LOGIN_URL      = f"https://www.googleapis.com/identitytoolkit/v3/relyingparty/verifyPassword?key={API_KEY}"
REFRESH_URL    = f"https://securetoken.googleapis.com/v1/token?key={API_KEY}"
VERSION        = "1.3.3.6"
UNITY_VER      = "2022.3.62f2"
USER_AGENT     = "UnityPlayer/2022.3.62f2 (UnityWebRequest/1.0, libcurl/8.10.1-DEV)"
CLIENT_HASH    = "F05A72840B40DC4FAADF539C5E38062527AE6422"
CF_BASE        = "https://europe-west1-cpm-2-7cea1.cloudfunctions.net"
CPM2_API_BASE  = CF_BASE
OG_BASE        = "https://cpm-2.ogames.kz/api"

CONFIG_URL         = "https://olzhas1.b-cdn.net/configs/cpm2/prod/android/1_3_2_2.json"
SESSION_START_URL  = f"{OG_BASE}/check-service/v1/session/start"
SESSION_EXTEND_URL = f"{OG_BASE}/check-service/v1/session/extend"
RATING_UPDATE_URL  = f"{OG_BASE}/progress-service/v1/rating/update"
MASTER_STARTUP_URL = f"{CF_BASE}/MasterMainStartup26_2"
GET_COINS_URL      = f"{CF_BASE}/GetCoins26_1"
GET_REWARDS_URL    = f"{CF_BASE}/GetRewards26_1"
GET_OFFERS_URL     = f"{CF_BASE}/GetOffersForPlayer26_1"
GET_EVENTS_URL     = f"{CF_BASE}/GetAllCurrentEvents26_1"
DRAG_URL           = f"{OG_BASE}/progress-service/fb/v1/racing/drag/update-client"
SLOT_PURCHASE_URL  = f"{CF_BASE}/PurchaseInAppItem26_2"
CIRCUIT_TOKEN_URL  = f"{OG_BASE}/progress-service/fb/v1/racing/circuit/token-client"
CIRCUIT_UPDATE_URL = f"{OG_BASE}/progress-service/fb/v1/racing/circuit/update-client"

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

EP_GET_ALL_CARS = "GetAllCars26_2"
EP_SAVE_CAR = "SaveCar26_1"
EP_MASTER_STARTUP = "MasterMainStartup26_2"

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

try:
    from cpm2_rally import farm_rally_coins as _farm_rally_coins
    _RALLY_OK = True
except Exception as _e:
    _farm_rally_coins = None
    _RALLY_OK = False
    logger.warning(f"cpm2_rally not loaded: {_e}")

try:
    from air_suspension import unlock_air_suspension as _unlock_air_suspension
    _AIR_OK = True
except Exception as _e:
    _unlock_air_suspension = None
    _AIR_OK = False
    logger.warning(f"air_suspension not loaded: {_e}")

_cars_function_name: str | None = None
_cars_function_lock = asyncio.Lock()
_balance_http_session: ContextVar[aiohttp.ClientSession | None] = ContextVar("balance_http_session", default=None)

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

def _game_session(proxy_url: Optional[str] = None, timeout: int = 90):
    client_timeout = aiohttp.ClientTimeout(total=timeout)
    if proxy_url and proxy_url.startswith("socks5"):
        from aiohttp_socks import ProxyConnector
        connector = ProxyConnector.from_url(proxy_url, ssl=False)
        return aiohttp.ClientSession(connector=connector, timeout=client_timeout)
    return aiohttp.ClientSession(connector=aiohttp.TCPConnector(ssl=False, force_close=True, limit=1000), proxy=proxy_url, timeout=client_timeout)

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

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    sub = await check_subscription(uid)
    await update.effective_message.reply_text(
        f"⚡ <b>CPM2 Bot Online</b>\n👤 UID: <code>{uid}</code>\n📦 Plan: <b>{sub.get('plan', 'none')}</b>\n🌐 Proxy: <code>{PROXY_HOST or 'Direct'}</code>",
        parse_mode="HTML"
    )

async def global_error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.error("Exception while handling an update: %s", context.error, exc_info=context.error)

def build_app() -> Application:
    app = (
        Application.builder()
        .token(BOT_TOKEN)
        .concurrent_updates(True)
        .connect_timeout(30)
        .read_timeout(30)
        .write_timeout(30)
        .pool_timeout(30)
        .build()
    )
    app.add_error_handler(global_error_handler)
    app.add_handler(CommandHandler("start", cmd_start))
    return app

if __name__ == "__main__":
    init_db()
    logger.info("Starting CPM2 Bot with proxy=%s", PROXY_HOST or "DIRECT")
    app = build_app()
    app.run_polling(drop_pending_updates=True, close_loop=False)
