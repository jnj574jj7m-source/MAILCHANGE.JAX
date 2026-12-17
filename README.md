# CPM2 Multi-Feature Bot & API (AADI Brand)

Cleaned, safely patched, and optimized edition of the CPM2 Telegram Bot and API project.

---

## 📁 Files Structure

| File | Purpose | Status |
|------|---------|--------|
| `aadi.py` | Main Telegram Bot worker with full admin panel, feature limits, donor management, and CPM2 services. | **Patched & Optimized** (Fast Daily Coins direct claim, Rally Auto-Farm integration, dead code removed, unified crypto). |
| `car_transfer.py` | CPM1 ➔ CPM2 and CPM2 ➔ CPM2 car transfer engine. | **Active & Ready** |
| `cpm2_rally.py` | Full multi-stage Rally coins farming engine with automatic cooldowns. | **Active & Ready** |
| `air_suspension.py` | Air suspension unlock module with garage memorypack parsing & verification. | **Active & Ready** |
| `main.py` | Standalone FastAPI web service for CPM2 endpoints (inject, bulk, transfer). | **Fixed** (`CPM2_API_KEY` and `CPM2_API_BASE` defined). |
| `Procfile` | Deployment command (`worker: python -u aadi.py`). | **Configured** |
| `requirements.txt` | Python dependencies. | **Updated** |

---

## 🛠️ Changes & Fixes Applied

1. **Fast Daily Coins Implementation (From Reference `bot.js`)**:
   - Replaced old 1.5-hour Drag Racing execution (36 races * 120s) with **Fast Daily Rewards Claim** (`claim_daily_coins`).
   - Directly claims rewards via `GetRewards` cloud endpoint and updates battlepass tasks, syncing updated coins balance in ~2 seconds.

2. **Switched Auto-Farm to Rally Coins Farm (`run_farm_job`)**:
   - Previously, Auto-Farm (`auto_farm` upload, 3 AM scheduler, `/farmall`) was executing `run_bulk_job` which ran slow Drag Race injections.
   - Now connected to `cpm2_rally.py` (`_farm_rally_coins`) via `run_farm_job` with concurrent account handling, live progress tracking, and detailed coin yield reporting.
   - Users can now also run Auto-Farm directly on saved farm accounts or via `.txt` upload from the menu.

3. **Fixed Fatal `_prog_edit` Bug in `aadi.py`**:
   - Switched to proper `m.edit_text(text, parse_mode="HTML")` to avoid crashes on undefined `update`/`context`.

4. **Unified Duplicate XOR / MemoryPack Cryptography**:
   - Consolidated 5 duplicate implementations of XOR key derivation and byte-XOR operations into standard `get_xor_key` and `xor_bytes`.

5. **Fixed Missing API Constants in `main.py`**:
   - Added missing `CPM2_API_KEY` and `CPM2_API_BASE`.
