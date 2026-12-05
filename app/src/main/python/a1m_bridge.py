# -*- coding: utf-8 -*-
"""
A1M Master Control Hub & Android Bridge
Wraps original main3.py and guest_generator.py without altering them.
"""

import os
import sys
import re
import json
import time
import shutil
import asyncio
import threading
import traceback
from datetime import datetime
from typing import Dict, List, Optional, Any

# Patch protobuf runtime version check before importing any *_pb2 modules
try:
    from google.protobuf import runtime_version as _rv
    _rv.ValidateProtobufRuntimeVersion = lambda *a, **kw: None
except Exception:
    pass

BUNDLE_DIR = os.path.dirname(os.path.abspath(__file__))
if BUNDLE_DIR not in sys.path:
    sys.path.insert(0, BUNDLE_DIR)

import main3
import guest_generator

# ==================== WRITABLE ANDROID STORAGE SYNC ====================
DATA_DIR = BUNDLE_DIR
ACCOUNTS_JSON_PATH = os.path.join(DATA_DIR, "accounts.json")
ACCOUNTS_TXT_PATH = os.path.join(DATA_DIR, "accounts.txt")
ACCOUNTS_BACKUP_PATH = os.path.join(DATA_DIR, "accounts_backup.json")
DEVICES_JSON_PATH = os.path.join(DATA_DIR, "devices.json")
CLAN_STATE_PATH = os.path.join(DATA_DIR, "clan_state.json")
TOKEN_CACHE_PATH = os.path.join(DATA_DIR, "token_cache.json")
GLORY_JSON_PATH = os.path.join(DATA_DIR, "glory.json")
TEAMS_DIR_PATH = os.path.join(DATA_DIR, "teams")

_STORAGE_LOCK = threading.Lock()


def configure_storage(data_dir: Optional[str] = None) -> str:
    global DATA_DIR, ACCOUNTS_JSON_PATH, ACCOUNTS_TXT_PATH, ACCOUNTS_BACKUP_PATH
    global DEVICES_JSON_PATH, CLAN_STATE_PATH, TOKEN_CACHE_PATH, GLORY_JSON_PATH, TEAMS_DIR_PATH

    target = (data_dir or os.environ.get("A1M_DATA_DIR") or BUNDLE_DIR).strip()
    os.makedirs(target, exist_ok=True)
    DATA_DIR = target

    seed_files = [
        "accounts.json",
        "accounts.txt",
        "devices.json",
        "clan_state.json",
        "token_cache.json",
        "glory.json",
    ]
    for fn in seed_files:
        src = os.path.join(BUNDLE_DIR, fn)
        dst = os.path.join(DATA_DIR, fn)
        if os.path.exists(src) and not os.path.exists(dst):
            try:
                shutil.copy2(src, dst)
            except Exception:
                pass

    ACCOUNTS_JSON_PATH = os.path.join(DATA_DIR, "accounts.json")
    ACCOUNTS_TXT_PATH = os.path.join(DATA_DIR, "accounts.txt")
    ACCOUNTS_BACKUP_PATH = os.path.join(DATA_DIR, "accounts_backup.json")
    DEVICES_JSON_PATH = os.path.join(DATA_DIR, "devices.json")
    CLAN_STATE_PATH = os.path.join(DATA_DIR, "clan_state.json")
    TOKEN_CACHE_PATH = os.path.join(DATA_DIR, "token_cache.json")
    GLORY_JSON_PATH = os.path.join(DATA_DIR, "glory.json")
    TEAMS_DIR_PATH = os.path.join(DATA_DIR, "teams")
    os.makedirs(TEAMS_DIR_PATH, exist_ok=True)

    # Redirect main3 & guest_generator file paths to writable storage
    main3.CURRENT_DIR = DATA_DIR
    main3.ACCOUNTS_FILE = ACCOUNTS_JSON_PATH
    main3.ACCOUNTS_TXT_FILE = ACCOUNTS_TXT_PATH
    main3.TOKEN_CACHE_FILE = TOKEN_CACHE_PATH
    main3.DEVICES_FILE = DEVICES_JSON_PATH
    main3.CLAN_STATE_FILE = CLAN_STATE_PATH
    main3.GLORY_FILE = GLORY_JSON_PATH
    main3.TEAMS_DIR = TEAMS_DIR_PATH
    try:
        main3.GLORY_COUNT = main3._load_glory()
    except Exception:
        pass

    guest_generator.ACCOUNTS_FILE = ACCOUNTS_JSON_PATH
    guest_generator.Config.ACCOUNTS_FILE = ACCOUNTS_JSON_PATH
    guest_generator.DEVICES_FILE = DEVICES_JSON_PATH

    return DATA_DIR


# ==================== CLEAN LOGGING & ANDROID BOT STATE ====================
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def _strip_ansi(s: str) -> str:
    return _ANSI_RE.sub("", str(s))


class AndroidBotState:
    def __init__(self):
        self.accounts: Dict[str, dict] = {}
        self.account_workers: Dict[str, asyncio.Task] = {}
        self.account_credentials: Dict[str, dict] = {}
        self.refresh_callbacks: Dict[str, Any] = {}
        self.auth_to_game_id: Dict[str, str] = {}
        self.game_to_auth_id: Dict[str, str] = {}
        self.paused_uids = set()
        self.logs: List[str] = []
        self.matches_completed = 0
        self.matches_started = 0
        self._lock = threading.Lock()

    def log(self, msg: str, level: str = "info"):
        clean = _strip_ansi(msg).rstrip()
        if not clean:
            return
        ts = datetime.now().strftime("%H:%M:%S")
        line = f"[{ts}] {clean}" if not clean.startswith("[") else clean
        with self._lock:
            self.logs.append(line)
            if len(self.logs) > 350:
                self.logs = self.logs[-300:]

    def register_account(self, **k):
        uid = str(k.get("uid") or "")
        if not uid:
            return
        with self._lock:
            cur = self.accounts.get(uid, {})
            cur.update(k)
            self.accounts[uid] = cur
            au = str(k.get("auth_uid") or "")
            if au:
                self.auth_to_game_id[au] = uid
                self.game_to_auth_id[uid] = au

    def update_status(self, uid: Any, status: str, active_matches: Optional[int] = None):
        u = str(uid)
        with self._lock:
            cur = self.accounts.setdefault(u, {"uid": u})
            cur["status"] = status
            if active_matches is not None:
                cur["active_matches"] = int(active_matches)

    def update_exp(self, uid: Any, exp: int, level: int):
        u = str(uid)
        with self._lock:
            cur = self.accounts.setdefault(u, {"uid": u})
            cur["exp"] = exp
            cur["level"] = level

    def increment_match(self, uid: Any = None):
        with self._lock:
            self.matches_completed += 1

    def increment_match_started(self):
        with self._lock:
            self.matches_started += 1

    def is_paused(self, uid: Any) -> bool:
        return str(uid) in self.paused_uids

    def toggle_pause(self, uid: Any) -> bool:
        u = str(uid)
        if u in self.paused_uids:
            self.paused_uids.discard(u)
            return False
        self.paused_uids.add(u)
        return True

    def register_writer(self, *a, **k):
        pass

    def unregister_writer(self, *a, **k):
        pass

    def close_writers_for_account(self, *a, **k):
        pass

    def clear_logs(self):
        with self._lock:
            self.logs.clear()

    def get_logs_tail(self, n: int = 120) -> List[str]:
        with self._lock:
            return list(self.logs[-n:])


class _StdoutRedirector:
    def __init__(self, state: AndroidBotState, orig):
        self.state = state
        self.orig = orig
        self._buf = ""

    def write(self, s: str):
        if self.orig:
            try:
                self.orig.write(s)
            except Exception:
                pass
        self._buf += s
        while "\n" in self._buf:
            line, self._buf = self._buf.split("\n", 1)
            clean = _strip_ansi(line).strip()
            if clean:
                self.state.log(clean)

    def flush(self):
        if self.orig:
            try:
                self.orig.flush()
            except Exception:
                pass


_STATE = AndroidBotState()
main3.set_bot_state(_STATE)


def _out(msg: str):
    _STATE.log(msg)


# ==================== CENTRAL ACCOUNT STORAGE HELPERS ====================
def load_all_accounts() -> List[Dict[str, Any]]:
    with _STORAGE_LOCK:
        by_uid: Dict[str, Dict[str, Any]] = {}
        order: List[str] = []

        if os.path.exists(ACCOUNTS_JSON_PATH):
            try:
                with open(ACCOUNTS_JSON_PATH, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, list):
                    for item in data:
                        if not isinstance(item, dict):
                            continue
                        u = str(item.get("uid") or "").strip()
                        if not u:
                            continue
                        if u not in by_uid:
                            by_uid[u] = dict(item)
                            order.append(u)
                        else:
                            _merge_acc_dict(by_uid[u], item)
            except Exception:
                pass

        if os.path.exists(ACCOUNTS_TXT_PATH):
            try:
                with open(ACCOUNTS_TXT_PATH, "r", encoding="utf-8") as f:
                    for raw in f:
                        line = raw.strip()
                        if not line or line.startswith("#"):
                            continue
                        u, p = "", ""
                        for sep in (":", "|", ","):
                            if sep in line:
                                u, p = [x.strip() for x in line.split(sep, 1)]
                                break
                        if u and p:
                            if u not in by_uid:
                                by_uid[u] = {"uid": u, "password": p, "status": "ACTIVE"}
                                order.append(u)
                            elif not by_uid[u].get("password"):
                                by_uid[u]["password"] = p
            except Exception:
                pass

        return [by_uid[u] for u in order]


def _merge_acc_dict(dst: Dict[str, Any], src: Dict[str, Any]):
    old_clan_id = str(dst.get("clan_id") or "").strip()
    old_clan_name = str(dst.get("clan_name") or "").strip()
    for k, v in src.items():
        if v is not None and v != "":
            dst[k] = v
    if not str(dst.get("clan_id") or "").strip() and old_clan_id:
        dst["clan_id"] = old_clan_id
    if not str(dst.get("clan_name") or "").strip() and old_clan_name:
        dst["clan_name"] = old_clan_name


def save_all_accounts(accounts: List[Dict[str, Any]], create_backup: bool = False):
    with _STORAGE_LOCK:
        if create_backup and os.path.exists(ACCOUNTS_JSON_PATH):
            try:
                shutil.copy2(ACCOUNTS_JSON_PATH, ACCOUNTS_BACKUP_PATH)
            except Exception:
                pass

        dedup: Dict[str, Dict[str, Any]] = {}
        order: List[str] = []
        for acc in accounts:
            u = str(acc.get("uid") or "").strip()
            if not u:
                continue
            if u not in dedup:
                dedup[u] = dict(acc)
                order.append(u)
            else:
                _merge_acc_dict(dedup[u], acc)

        final_list = [dedup[u] for u in order]
        try:
            tmp = ACCOUNTS_JSON_PATH + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(final_list, f, indent=2, ensure_ascii=False)
            os.replace(tmp, ACCOUNTS_JSON_PATH)
        except Exception as e:
            _out(f"[ERROR] Save accounts.json failed: {e}")

        try:
            tmp_txt = ACCOUNTS_TXT_PATH + ".tmp"
            with open(tmp_txt, "w", encoding="utf-8") as f:
                for acc in final_list:
                    u = str(acc.get("uid") or "").strip()
                    p = str(acc.get("password") or "").strip()
                    if u and p:
                        f.write(f"{u}:{p}\n")
            os.replace(tmp_txt, ACCOUNTS_TXT_PATH)
        except Exception:
            pass


def upsert_account(record: Dict[str, Any]):
    accs = load_all_accounts()
    u = str(record.get("uid") or "").strip()
    if not u:
        return
    found = False
    for acc in accs:
        if str(acc.get("uid")).strip() == u:
            _merge_acc_dict(acc, record)
            found = True
            break
    if not found:
        accs.append(dict(record))
    save_all_accounts(accs, create_backup=False)


# ==================== RUNTIME SQUAD & WORKER CONTROL ====================
_CYCLE_TASK: Optional[asyncio.Task] = None
_CURRENT_PROMPT = "Enter command (1-0 or gen/play/list/guide):"


def get_running_uids() -> set:
    running = set()
    for u, t in list(_STATE.account_workers.items()):
        if t and not t.done():
            running.add(str(u))
            gid = _STATE.auth_to_game_id.get(str(u))
            if gid:
                running.add(str(gid))
    return running


async def stop_all_bots(include_cycle: bool = True):
    global _CYCLE_TASK
    if include_cycle and _CYCLE_TASK and not _CYCLE_TASK.done():
        _CYCLE_TASK.cancel()
        try:
            await _CYCLE_TASK
        except (asyncio.CancelledError, Exception):
            pass
        _CYCLE_TASK = None

    tasks = list(_STATE.account_workers.items())
    _STATE.account_workers.clear()
    for uid, t in tasks:
        try:
            main3.cancel_matches_for_uid(uid)
        except Exception:
            pass
        if t and not t.done():
            t.cancel()
    if tasks:
        await asyncio.gather(*(t for _, t in tasks if t), return_exceptions=True)

    # Reset team states cleanly
    try:
        for ts in list(main3._team_states.values()):
            await main3._trigger_squad_restart(ts, "Bot stopped by user")
    except Exception:
        pass
    _out("[STOPBOT] All active bots & squads stopped.")


async def _a1m_launch_accounts_list(
    acc_list: List[Dict[str, Any]],
    region_override: Optional[str] = None,
    clan_override: Optional[str] = None,
    squad_size: int = 4,
):
    valid = [a for a in acc_list if a.get("uid") and a.get("password")]
    if not valid:
        _out("[ERROR] No valid accounts (UID + Password) to launch.")
        return 0

    running = get_running_uids()
    to_launch = [a for a in valid if str(a["uid"]) not in running]
    if not to_launch:
        _out("[WARN] Selected accounts are already running!")
        return 0

    sz = max(1, min(int(squad_size or 4), 8))
    main3.TEAM_MODE = sz > 1
    main3.TEAM_SIZE = sz
    main3.TEAM_BOTS = sz
    if clan_override and str(clan_override).isdigit():
        main3.CLAN_ID = str(clan_override)
        main3.AUTO_JOIN_CLAN = True

    launched = 0
    for idx, acc in enumerate(to_launch):
        u = str(acc["uid"]).strip()
        p = str(acc["password"]).strip()
        reg = (region_override or acc.get("region") or "BD").upper()
        gid = f"squad_{(idx // sz) + 1}"
        t = asyncio.create_task(
            main3.account_loop_guest(
                u,
                p,
                region_override=reg,
                clan_override=clan_override,
                group_id=gid,
            )
        )
        _STATE.account_workers[u] = t
        launched += 1
        await asyncio.sleep(0.15)

    _out(f"[PLAY] Launched {launched} account(s) across {(launched + sz - 1) // sz} squad(s)!")
    return launched


def _parse_index_selection(raw: str, max_len: int) -> List[int]:
    s = raw.strip().lower()
    if s == "all":
        return list(range(max_len))
    idxs: List[int] = []
    for part in s.replace(" ", ",").split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            if a.isdigit() and b.isdigit():
                for x in range(int(a), int(b) + 1):
                    if 1 <= x <= max_len and (x - 1) not in idxs:
                        idxs.append(x - 1)
        elif part.isdigit():
            x = int(part)
            if 1 <= x <= max_len and (x - 1) not in idxs:
                idxs.append(x - 1)
    return idxs


def _is_in_guild(acc: Dict[str, Any]) -> bool:
    cid = str(acc.get("clan_id") or "").strip()
    return cid.isdigit() and int(cid) > 0


def _is_banned(acc: Dict[str, Any]) -> bool:
    return str(acc.get("status") or "").upper() == "BANNED"


# ==================== WIZARD & MENU CONTROLLERS ====================
class _NavMenu(Exception):
    pass


class _NavBack(Exception):
    pass


class _SwitchCmd(Exception):
    def __init__(self, cmd: str):
        self.cmd = cmd


_CMD_QUEUE: Optional[asyncio.Queue] = None
_LOOP: Optional[asyncio.AbstractEventLoop] = None
_ENGINE_STARTED = False

GLOBAL_COMMANDS = {
    "gen", "create", "bulk",
    "list", "ls", "show",
    "guildinfo", "guilds", "ginfo",
    "cycle", "rotate", "loop",
    "guild", "join",
    "play", "load", "start",
    "match", "glory", "squad",
    "check", "ban", "verify",
    "add", "import", "manual",
    "guide", "help", "bangla", "info",
    "quick", "auto",
}


async def _ask(prompt: str, allow_switch: bool = False) -> str:
    global _CURRENT_PROMPT
    _CURRENT_PROMPT = prompt
    _out(f"> {prompt}")
    raw = await _CMD_QUEUE.get()
    val = str(raw if raw is not None else "").strip()
    low = val.lower()

    if low in ("menu", "home"):
        raise _NavMenu()
    if low == "back":
        raise _NavBack()
    if low in ("clear", "cls"):
        _STATE.clear_logs()
        _out("[CLEAR] Console cleared.")
        return await _ask(prompt, allow_switch=allow_switch)
    if low in ("status", "stat"):
        _print_status()
        return await _ask(prompt, allow_switch=allow_switch)
    if low in ("stopbot", "stopbots", "pause"):
        await stop_all_bots(include_cycle=True)
        return await _ask(prompt, allow_switch=allow_switch)
    if low in ("link", "accounts", "json", "url"):
        accs = load_all_accounts()
        _out(f"[ACCOUNTS] Total saved: {len(accs)} | Storage: {DATA_DIR}")
        return await _ask(prompt, allow_switch=allow_switch)
    if allow_switch and low in GLOBAL_COMMANDS:
        raise _SwitchCmd(low)
    return val


def _print_status():
    accs = load_all_accounts()
    running = get_running_uids()
    live_m = sum(v for v in main3._match_counters.values())
    _out("------------------------------------------")
    _out(f"[STATUS] Glory: {main3.GLORY_COUNT} | Saved IDs: {len(accs)}")
    _out(f"[STATUS] Active Workers: {len(running)} | Live UDP Matches: {live_m}")
    if running:
        _out(f"[STATUS] Running UIDs: {', '.join(sorted(running))}")
    _out("------------------------------------------")


def _print_main_menu():
    _out("==========================================")
    _out("      A1M MASTER CONTROL HUB (v2.0)       ")
    _out("==========================================")
    _out("  1 | gen       -> নতুন অ্যাকাউন্ট তৈরি (1-40)")
    _out("  2 | list      -> সংরক্ষিত অ্যাকাউন্ট তালিকা")
    _out("  3 | guildinfo -> Guild Dashboard")
    _out("  4 | cycle     -> Auto Team Cycling")
    _out("  5 | guild     -> অ্যাকাউন্ট Guild-এ Join")
    _out("  6 | play      -> Saved Account দিয়ে Squad চালু")
    _out("  7 | match     -> Custom Squad তৈরি ও চালু")
    _out("  8 | check     -> Ban, Online ও Guild যাচাই")
    _out("  9 | add       -> পুরোনো অ্যাকাউন্ট যোগ করা")
    _out("  0 | guide     -> বাংলা গাইড")
    _out("------------------------------------------")
    _out("Extra: menu | back | status | stopbot | clear")


def _print_bangla_guide():
    _out("============== বাংলা নির্দেশিকা ==============")
    _out("1 (gen): ১-৪০টি নতুন গেস্ট অ্যাকাউন্ট তৈরি ও গিল্ডে জয়েন।")
    _out("   * শুরু করার আগে 2050 লিখলে নিজের পছন্দমতো নাম দেওয়া যায়।")
    _out("2 (list): All, IN_GUILD, NO_GUILD, BANNED ফিল্টারসহ তালিকা।")
    _out("3 (guildinfo): গিল্ড অনুযায়ী অ্যাকাউন্ট দেখা, প্লে বা ফ্রি আইডি জয়েন।")
    _out("4 (cycle): একাধিক টিম বানিয়ে নির্দিষ্ট সময় পরপর অটো রোটেশন।")
    _out("5 (guild): পুরোনো বা ফ্রি অ্যাকাউন্ট নির্দিষ্ট Guild UID-তে জয়েন।")
    _out("6 (play): সেভ করা অ্যাকাউন্ট থেকে ৪ জন বা সব নিয়ে স্কোয়াড চালু।")
    _out("7 (match): নিজের পছন্দমতো ১-৪ আইডি দিয়ে একাধিক কাস্টম স্কোয়াড।")
    _out("8 (check): অ্যাকাউন্ট Active/Banned কি না যাচাই ও ব্যান ক্লিনআপ।")
    _out("9 (add): একটি করে অথবা JSON / UID:PASS বাল্ক ইমপোর্ট।")
    _out("Extra: status (অবস্থা), stopbot (সব বট বন্ধ), menu (মূল মেনু)।")
    _out("==========================================")


# ---------- 1. GEN WIZARD ----------
async def _wizard_gen(preset_guild: Optional[str] = None):
    step = 1
    count = 4
    region = "BD"
    guild_uid = preset_guild or ""
    custom_name = ""

    while True:
        try:
            if step == 1:
                ans = await _ask("Account Count (1-40) [default 4]:")
                if not ans:
                    count = 4
                elif ans.isdigit() and 1 <= int(ans) <= 40:
                    count = int(ans)
                else:
                    _out("[WARN] Enter a number between 1 and 40.")
                    continue
                step = 2

            elif step == 2:
                ans = await _ask("Select Region: 1=BD, 2=IND (0=Back) [1]:")
                if ans == "0":
                    return
                if ans in ("2", "ind", "IND"):
                    region = "IND"
                else:
                    region = "BD"
                step = 3 if not preset_guild else 4

            elif step == 3:
                ans = await _ask("Enter Guild UID to auto-join (0 or empty to skip):")
                if ans in ("", "0"):
                    guild_uid = ""
                elif ans.isdigit():
                    guild_uid = ans
                else:
                    _out("[WARN] Invalid Guild UID. Enter digits or 0.")
                    continue
                step = 4

            elif step == 4:
                ans = await _ask(
                    f"Ready: {count} {region} IDs | Guild: {guild_uid or 'None'}. Press ENTER to start (or 2050 for custom name):"
                )
                if ans == "2050":
                    nm = await _ask("Enter Manual Account Base Name (e.g. NAHID):")
                    if nm:
                        custom_name = nm.strip()
                        _out(f"[GEN] Custom Name Base set: {custom_name}")
                break
        except _NavBack:
            if step > 1:
                step -= 1
            else:
                return

    prefix = custom_name if custom_name else "ARIYAN"
    _out(f"[GEN] Starting generation of {count} {region} account(s) (Prefix: {prefix})...")
    loop = asyncio.get_running_loop()
    created_records: List[Dict[str, Any]] = []

    for idx in range(1, count + 1):
        _out(f"[GEN] [{idx}/{count}] Creating account...")
        rec = await loop.run_in_executor(
            None,
            lambda: guest_generator.AccountGenerator.create_one(
                region=region,
                prefix=prefix,
                active_mode=True,
            ),
        )
        if not rec:
            _out(f"[GEN] [{idx}/{count}] Failed to register, skipping...")
            continue

        uid = str(rec["uid"])
        pwd = str(rec["password"])
        _out(f"[GEN] [{idx}/{count}] Created: {rec.get('name')} | UID: {uid}")

        if guild_uid:
            jwt_tok = rec.get("jwt_token")
            srv_url = rec.get("server_url")
            if not jwt_tok:
                ad = await main3.process_account_uid_pass(uid, pwd, region_hint=region)
                if isinstance(ad, dict):
                    jwt_tok = ad.get("token")
                    srv_url = ad.get("server_url")
            if jwt_tok:
                ok_j, err_j = await main3.join_clan(
                    jwt_tok, guild_uid, region_hint=region, server_url=srv_url
                )
                if ok_j or "ALREADY" in str(err_j).upper():
                    rec["clan_id"] = guild_uid
                    _out(f"[CLAN] UID {uid} joined Guild {guild_uid}")
                else:
                    _out(f"[CLAN] UID {uid} join failed: {err_j}")

        upsert_account(rec)
        created_records.append(rec)

    _out(f"[GEN] Completed! {len(created_records)}/{count} accounts saved & synced.")
    if created_records:
        yn = await _ask("Start Squad now with these new accounts? (y/n) [n]:")
        if yn.lower().startswith("y"):
            await _a1m_launch_accounts_list(
                created_records, region_override=region, clan_override=guild_uid or None
            )


# ---------- 2. LIST WIZARD ----------
async def _wizard_list():
    accs = load_all_accounts()
    if not accs:
        _out("[LIST] No saved accounts found.")
        return
    ans = await _ask("Filter: 1=All, 2=IN_GUILD, 3=NO_GUILD, 4=BANNED (0=Menu) [1]:")
    if ans == "0":
        return
    if ans == "2":
        filtered = [a for a in accs if _is_in_guild(a) and not _is_banned(a)]
        title = "IN_GUILD"
    elif ans == "3":
        filtered = [a for a in accs if not _is_in_guild(a) and not _is_banned(a)]
        title = "NO_GUILD"
    elif ans == "4":
        filtered = [a for a in accs if _is_banned(a)]
        title = "BANNED"
    else:
        filtered = accs
        title = "ALL"

    running = get_running_uids()
    _out(f"--- ACCOUNT LIST ({title}: {len(filtered)}) ---")
    for i, a in enumerate(filtered, 1):
        u = str(a.get("uid"))
        nm = a.get("name") or a.get("nickname") or "-"
        lv = a.get("level", 1)
        cid = a.get("clan_id") or "-"
        cnm = a.get("clan_name") or ""
        st = "RUNNING" if u in running else (a.get("status") or "ACTIVE")
        g_txt = f"{cnm} ({cid})" if cnm else str(cid)
        _out(f"{i}. {nm} | UID:{u} | Lv.{lv} | Guild:{g_txt} | {st}")


# ---------- 3. GUILDINFO DASHBOARD ----------
async def _wizard_guildinfo():
    accs = load_all_accounts()
    guilds: Dict[str, List[Dict[str, Any]]] = {}
    free_accs: List[Dict[str, Any]] = []
    for a in accs:
        if _is_in_guild(a):
            cid = str(a["clan_id"]).strip()
            guilds.setdefault(cid, []).append(a)
        else:
            free_accs.append(a)

    _out("======== GUILD DASHBOARD ========")
    g_keys = sorted(guilds.keys())
    if not g_keys:
        _out("No accounts with saved Guild ID found.")
    for idx, cid in enumerate(g_keys, 1):
        members = guilds[cid]
        banned_c = sum(1 for m in members if _is_banned(m))
        active_c = len(members) - banned_c
        cname = next((m.get("clan_name") for m in members if m.get("clan_name")), "")
        label = f"{cname} ({cid})" if cname else cid
        _out(f"  {idx}) Guild {label} -> {len(members)} IDs (Active:{active_c}, Ban:{banned_c})")
    _out(f"  Free / NO_GUILD Accounts -> {len(free_accs)}")

    if not g_keys:
        return

    sel = await _ask("Select Guild number (0=Menu):")
    if sel == "0" or not sel.isdigit() or not (1 <= int(sel) <= len(g_keys)):
        return
    chosen_cid = g_keys[int(sel) - 1]
    members = guilds[chosen_cid]

    sub = await _ask(
        f"Guild {chosen_cid}: 1=Play Active IDs, 2=Join Free IDs, 3=Generate New IDs, 4=Members List (0=Back):"
    )
    if sub == "1":
        playable = [m for m in members if not _is_banned(m)]
        for i, m in enumerate(playable, 1):
            _out(f"  {i}. {m.get('name','-')} ({m['uid']})")
        pick = await _ask("Select accounts (e.g. 1,2,3,4 or all):")
        idxs = _parse_index_selection(pick, len(playable))
        chosen = [playable[i] for i in idxs]
        await _a1m_launch_accounts_list(chosen, clan_override=chosen_cid)
    elif sub == "2":
        free_ok = [a for a in free_accs if not _is_banned(a)]
        if not free_ok:
            _out("[GUILDINFO] No Free accounts available.")
            return
        for i, m in enumerate(free_ok, 1):
            _out(f"  {i}. {m.get('name','-')} ({m['uid']})")
        pick = await _ask("Select Free accounts to join (e.g. 1,2,3 or all):")
        idxs = _parse_index_selection(pick, len(free_ok))
        await _run_guild_join_batch([free_ok[i] for i in idxs], chosen_cid)
    elif sub == "3":
        await _wizard_gen(preset_guild=chosen_cid)
    elif sub == "4":
        _out(f"--- Members of Guild {chosen_cid} ---")
        for i, m in enumerate(members, 1):
            _out(f"  {i}. {m.get('name','-')} | UID:{m['uid']} | Lv.{m.get('level',1)} | {m.get('status','ACTIVE')}")


# ---------- 4. CYCLE (AUTO TEAM CYCLING) ----------
async def _wizard_cycle():
    global _CYCLE_TASK
    accs = [a for a in load_all_accounts() if not _is_banned(a) and a.get("password")]
    if len(accs) < 2:
        _out("[CYCLE] Need at least 2 active saved accounts.")
        return

    guilds: Dict[str, List[Dict[str, Any]]] = {}
    for a in accs:
        if _is_in_guild(a):
            guilds.setdefault(str(a["clan_id"]), []).append(a)
    g_keys = sorted(guilds.keys())

    _out("Pool Options:")
    for i, cid in enumerate(g_keys, 1):
        _out(f"  {i}) Guild {cid} ({len(guilds[cid])} IDs)")
    _out("  G) All Guild Accounts | F) Free Accounts | A) All Active | 0) Menu")

    pool_ans = (await _ask("Select Pool (number / G / F / A / 0):")).strip()
    if pool_ans == "0":
        return
    if pool_ans.isdigit() and 1 <= int(pool_ans) <= len(g_keys):
        pool = guilds[g_keys[int(pool_ans) - 1]]
    elif pool_ans.upper() == "G":
        pool = [a for a in accs if _is_in_guild(a)]
    elif pool_ans.upper() == "F":
        pool = [a for a in accs if not _is_in_guild(a)]
    else:
        pool = accs

    sz_ans = await _ask("Team Size (1-8) [4]:")
    team_size = int(sz_ans) if sz_ans.isdigit() and 1 <= int(sz_ans) <= 8 else 4

    teams = [pool[i : i + team_size] for i in range(0, len(pool), team_size)]
    if len(teams) < 2:
        _out(f"[CYCLE] Need at least 2 teams (got {len(teams)} from {len(pool)} IDs with size {team_size}).")
        return

    dur_ans = await _ask("Play Duration per Team in seconds (min 15) [180]:")
    play_sec = max(15, int(dur_ans)) if dur_ans.isdigit() else 180

    gap_ans = await _ask("Gap/Break Duration between Teams in seconds (min 3) [10]:")
    gap_sec = max(3, int(gap_ans)) if gap_ans.isdigit() else 10

    if _CYCLE_TASK and not _CYCLE_TASK.done():
        _CYCLE_TASK.cancel()

    async def _cycle_runner():
        round_num = 0
        try:
            while True:
                for t_idx, team in enumerate(teams, 1):
                    round_num += 1
                    _out(f"[CYCLE] Round #{round_num} -> Starting Team {t_idx}/{len(teams)} ({len(team)} IDs) for {play_sec}s...")
                    await stop_all_bots(include_cycle=False)
                    await _a1m_launch_accounts_list(team, squad_size=len(team))
                    await asyncio.sleep(play_sec)
                    _out(f"[CYCLE] Team {t_idx} time up -> stopping & waiting {gap_sec}s gap...")
                    await stop_all_bots(include_cycle=False)
                    await asyncio.sleep(gap_sec)
        except asyncio.CancelledError:
            _out("[CYCLE] Auto Team Cycling stopped.")

    _CYCLE_TASK = asyncio.create_task(_cycle_runner())
    _out(f"[CYCLE] Started cycling {len(teams)} teams ({play_sec}s play / {gap_sec}s gap). Type 'stopbot' to stop.")


# ---------- 5. GUILD JOIN WIZARD ----------
async def _run_guild_join_batch(selected: List[Dict[str, Any]], target_guild: str):
    if not selected:
        _out("[GUILD] No accounts selected.")
        return
    _out(f"[GUILD] Joining {len(selected)} account(s) into Guild {target_guild}...")
    joined_ok: List[Dict[str, Any]] = []
    for i, acc in enumerate(selected, 1):
        u = str(acc["uid"])
        p = str(acc.get("password") or "")
        reg = (acc.get("region") or "BD").upper()
        if not p:
            _out(f"[GUILD] [{i}/{len(selected)}] {u} missing password, skip.")
            continue
        ad = await main3.process_account_uid_pass(u, p, region_hint=reg)
        if ad == "BANNED":
            acc["status"] = "BANNED"
            upsert_account(acc)
            _out(f"[GUILD] [{i}/{len(selected)}] {u} is BANNED.")
            continue
        if not isinstance(ad, dict):
            _out(f"[GUILD] [{i}/{len(selected)}] {u} login failed.")
            continue
        ok_j, err_j = await main3.join_clan(
            ad["token"], target_guild, region_hint=reg, server_url=ad.get("server_url")
        )
        if ok_j or "ALREADY" in str(err_j).upper():
            acc["clan_id"] = target_guild
            acc["status"] = "ACTIVE"
            upsert_account(acc)
            joined_ok.append(acc)
            _out(f"[GUILD] [{i}/{len(selected)}] {u} -> JOINED!")
        else:
            _out(f"[GUILD] [{i}/{len(selected)}] {u} -> Failed: {err_j}")

    _out(f"[GUILD] Result: {len(joined_ok)}/{len(selected)} joined Guild {target_guild}.")
    if joined_ok:
        yn = await _ask("Start Squad with joined accounts now? (y/n) [n]:")
        if yn.lower().startswith("y"):
            await _a1m_launch_accounts_list(joined_ok, clan_override=target_guild)


async def _wizard_guild():
    accs = [a for a in load_all_accounts() if not _is_banned(a)]
    if not accs:
        _out("[GUILD] No active saved accounts found.")
        return
    free_list = [a for a in accs if not _is_in_guild(a)]
    in_list = [a for a in accs if _is_in_guild(a)]
    ordered = free_list + in_list

    _out(f"--- ACCOUNTS (FREE: {len(free_list)} | IN_GUILD: {len(in_list)}) ---")
    for i, a in enumerate(ordered, 1):
        tag = f"GUILD:{a['clan_id']}" if _is_in_guild(a) else "FREE"
        _out(f"  {i}. {a.get('name','-')} | {a['uid']} | [{tag}]")

    tg = await _ask("Enter Target Guild UID (0=Menu):")
    if tg == "0" or not tg.isdigit():
        return

    sel = await _ask("Select accounts (e.g. 1,2,3 / free / all / 0):")
    if sel == "0":
        return
    if sel.lower() == "free":
        chosen = free_list
    elif sel.lower() == "all":
        chosen = ordered
    else:
        idxs = _parse_index_selection(sel, len(ordered))
        chosen = [ordered[i] for i in idxs]
    await _run_guild_join_batch(chosen, tg)


# ---------- 6. PLAY WIZARD ----------
async def _wizard_play():
    accs = [a for a in load_all_accounts() if not _is_banned(a) and a.get("password")]
    if not accs:
        _out("[PLAY] No playable saved accounts found.")
        return

    guilds: Dict[str, List[Dict[str, Any]]] = {}
    for a in accs:
        if _is_in_guild(a):
            guilds.setdefault(str(a["clan_id"]), []).append(a)
    g_keys = sorted(guilds.keys())

    _out("Select Group to Play:")
    for i, cid in enumerate(g_keys, 1):
        _out(f"  {i}) Guild {cid} ({len(guilds[cid])} IDs)")
    _out("  A) All Guild Accounts | F) Free Accounts | 0) Menu")

    grp = (await _ask("Group choice:")).strip()
    if grp == "0":
        return
    if grp.isdigit() and 1 <= int(grp) <= len(g_keys):
        pool = guilds[g_keys[int(grp) - 1]]
        clan_ov = g_keys[int(grp) - 1]
    elif grp.upper() == "F":
        pool = [a for a in accs if not _is_in_guild(a)]
        clan_ov = None
    else:
        pool = [a for a in accs if _is_in_guild(a)] or accs
        clan_ov = None

    running = get_running_uids()
    ready = [a for a in pool if str(a["uid"]) not in running]
    if not ready:
        _out("[PLAY] No ready (non-running) accounts in this group.")
        return

    _out(f"--- READY ACCOUNTS ({len(ready)}) ---")
    for i, a in enumerate(ready, 1):
        _out(f"  {i}. {a.get('name','-')} | {a['uid']} | Lv.{a.get('level',1)}")

    pick = await _ask("Select: 'all', '4' (first 4), '1,2,3,4', or '0':")
    if pick == "0":
        return
    if pick.lower() == "all":
        chosen = ready
    elif pick.isdigit() and "," not in pick and int(pick) <= len(ready) and len(ready) > 1 and int(pick) in (2, 3, 4):
        # e.g. typing "4" selects first 4 ready accounts
        chosen = ready[: int(pick)]
    else:
        idxs = _parse_index_selection(pick, len(ready))
        chosen = [ready[i] for i in idxs]

    await _a1m_launch_accounts_list(chosen, clan_override=clan_ov, squad_size=min(4, max(1, len(chosen))))


# ---------- 7. MATCH (CUSTOM SQUADS) ----------
async def _wizard_match():
    accs = [a for a in load_all_accounts() if not _is_banned(a) and a.get("password")]
    running = get_running_uids()
    ready = [a for a in accs if str(a["uid"]) not in running]
    if not ready:
        _out("[MATCH] No ready accounts available.")
        return

    _out(f"--- READY ACCOUNTS FOR CUSTOM SQUADS ({len(ready)}) ---")
    for i, a in enumerate(ready, 1):
        g_tag = a.get("clan_id") or "FREE"
        _out(f"  {i}. {a.get('name','-')} | {a['uid']} | Guild:{g_tag}")

    squads: List[List[Dict[str, Any]]] = []
    used_uids = set()
    sq_num = 1
    while True:
        ans = await _ask(f"Squad #{sq_num} accounts (e.g. 1,2,3,4 | empty ENTER to launch, 0=Cancel):")
        if ans == "0":
            return
        if ans == "":
            break
        idxs = _parse_index_selection(ans, len(ready))[:4]
        if not idxs:
            _out("[WARN] Invalid selection.")
            continue
        sq = []
        for idx in idxs:
            u = str(ready[idx]["uid"])
            if u in used_uids:
                _out(f"[WARN] UID {u} already assigned to another squad, skipping duplicate.")
                continue
            used_uids.add(u)
            sq.append(ready[idx])
        if sq:
            squads.append(sq)
            _out(f"[MATCH] Added Squad #{sq_num} with {len(sq)} account(s).")
            sq_num += 1

    if not squads:
        _out("[MATCH] No squads configured.")
        return

    for idx, sq in enumerate(squads, 1):
        sz = len(sq)
        main3.TEAM_MODE = sz > 1
        main3.TEAM_SIZE = sz
        main3.TEAM_BOTS = sz
        for acc in sq:
            u = str(acc["uid"])
            p = str(acc["password"])
            reg = (acc.get("region") or "BD").upper()
            t = asyncio.create_task(
                main3.account_loop_guest(u, p, region_override=reg, group_id=f"custom_sq_{idx}")
            )
            _STATE.account_workers[u] = t
            await asyncio.sleep(0.15)
        _out(f"[MATCH] Launched Custom Squad #{idx} ({sz} IDs)!")


# ---------- 8. CHECK (BAN, ONLINE & GUILD CHECKER) ----------
async def _wizard_check():
    accs = load_all_accounts()
    if not accs:
        _out("[CHECK] No saved accounts to verify.")
        return

    _out(f"[CHECK] Verifying {len(accs)} saved account(s) (max 4 concurrent workers)...")
    sem = asyncio.Semaphore(4)
    running = get_running_uids()
    banned_uids: List[str] = []
    active_c = online_c = guild_c = ban_c = 0

    async def _verify_one(acc: Dict[str, Any]):
        nonlocal active_c, online_c, guild_c, ban_c
        u = str(acc["uid"])
        p = str(acc.get("password") or "")
        reg = (acc.get("region") or "BD").upper()
        if not p:
            return
        async with sem:
            res = await main3.process_account_uid_pass(u, p, region_hint=reg)
        is_on = u in running
        if res == "BANNED":
            acc["status"] = "BANNED"
            banned_uids.append(u)
            ban_c += 1
        elif isinstance(res, dict):
            acc["status"] = "ACTIVE"
            acc["level"] = res.get("level", acc.get("level", 1))
            if res.get("nickname"):
                acc["name"] = res["nickname"]
            active_c += 1
        else:
            acc["status"] = "RETRY"
        if is_on:
            online_c += 1
        if _is_in_guild(acc):
            guild_c += 1
        _out(
            f"  UID:{u} | {acc.get('name','-')} | Lv.{acc.get('level',1)} | Guild:{acc.get('clan_id','-')} | {acc['status']}{' (ONLINE)' if is_on else ''}"
        )

    await asyncio.gather(*(_verify_one(a) for a in accs))
    save_all_accounts(accs, create_backup=False)
    _out(f"[CHECK SUMMARY] Active:{active_c} | Online:{online_c} | InGuild:{guild_c} | Banned:{ban_c}")

    if banned_uids:
        yn = await _ask(f"Remove {len(banned_uids)} BANNED account(s) from accounts.json? (y/n) [n]:")
        if yn.lower().startswith("y"):
            clean_list = [a for a in accs if str(a["uid"]) not in set(banned_uids)]
            save_all_accounts(clean_list, create_backup=True)
            _out(f"[CHECK] Removed {len(banned_uids)} banned IDs (backup saved to accounts_backup.json).")


# ---------- 9. ADD (MANUAL ACCOUNT ADD) ----------
async def _wizard_add():
    mode = await _ask("Add Method: 1=One-by-One, 2=JSON / Bulk Paste (0=Menu) [1]:")
    if mode == "0":
        return

    entries: List[Dict[str, Any]] = []
    if mode == "2":
        _out("Paste JSON array or 'UID:PASSWORD' lines, then send 'DONE' (or empty ENTER):")
        lines: List[str] = []
        while True:
            ln = await _ask("Paste line (or DONE):")
            if ln == "" or ln.strip().upper() == "DONE":
                break
            lines.append(ln)
        raw_blob = "\n".join(lines).strip()
        if not raw_blob:
            return
        if raw_blob.startswith("[") or raw_blob.startswith("{"):
            try:
                parsed = json.loads(raw_blob)
                if isinstance(parsed, dict):
                    parsed = [parsed]
                for item in parsed:
                    u = str(item.get("uid") or "").strip()
                    p = str(item.get("password") or "").strip()
                    if u.isdigit() and len(u) >= 5 and p:
                        entries.append(item)
            except Exception as e:
                _out(f"[ADD] JSON parse error: {e}")
                return
        else:
            for token in raw_blob.replace("\n", " ").split():
                if ":" in token:
                    u, p = token.split(":", 1)
                    if u.strip().isdigit() and len(u.strip()) >= 5 and p.strip():
                        entries.append({"uid": u.strip(), "password": p.strip()})
    else:
        while True:
            u = await _ask("Enter Account UID (empty ENTER to finish):")
            if not u:
                break
            if not (u.isdigit() and len(u) >= 5):
                _out("[WARN] UID must be numeric and at least 5 digits.")
                continue
            p = await _ask(f"Enter Password for {u}:")
            if not p:
                _out("[WARN] Password cannot be empty.")
                continue
            entries.append({"uid": u, "password": p})

    if not entries:
        _out("[ADD] No valid accounts entered.")
        return

    _out(f"[ADD] Verifying & saving {len(entries)} account(s)...")
    for item in entries:
        u = str(item["uid"]).strip()
        p = str(item["password"]).strip()
        reg = (item.get("region") or "BD").upper()
        res = await main3.process_account_uid_pass(u, p, region_hint=reg)
        if res == "BANNED":
            item["status"] = "BANNED"
            upsert_account(item)
            _out(f"  {u} -> BANNED (saved)")
        elif isinstance(res, dict):
            item["status"] = "VERIFIED"
            item["level"] = res.get("level", 1)
            if res.get("nickname") and not item.get("name"):
                item["name"] = res["nickname"]
            item["region"] = res.get("region", reg)
            upsert_account(item)
            _out(f"  {u} -> VERIFIED ({item.get('name','-')}, Lv.{item['level']})")
        else:
            item["status"] = "LOGIN_FAILED"
            upsert_account(item)
            _out(f"  {u} -> LOGIN FAILED (credentials saved)")


# ---------- QUICK CLASSIC ONE-CLICK PRESET ----------
async def _wizard_quick_classic():
    reg_ans = await _ask("Quick Classic -> Region: 1=BD, 2=IND [1]:")
    region = "IND" if reg_ans.startswith("2") or "ind" in reg_ans.lower() else "BD"
    clan_ans = await _ask("Quick Classic -> Enter Guild UID (or empty to skip):")
    clan_uid = clan_ans if clan_ans.isdigit() else ""

    _out(f"[QUICK] Generating 4 {region} accounts & auto-launching Squad...")
    loop = asyncio.get_running_loop()
    created: List[Dict[str, Any]] = []
    for idx in range(1, 5):
        rec = await loop.run_in_executor(
            None,
            lambda: guest_generator.AccountGenerator.create_one(
                region=region, prefix="ARIYAN", active_mode=True
            ),
        )
        if rec:
            if clan_uid and rec.get("jwt_token"):
                ok_j, _ = await main3.join_clan(
                    rec["jwt_token"], clan_uid, region_hint=region, server_url=rec.get("server_url")
                )
                if ok_j:
                    rec["clan_id"] = clan_uid
            upsert_account(rec)
            created.append(rec)
            _out(f"[QUICK] [{len(created)}/4] Ready: {rec['uid']}")

    if len(created) < 4:
        accs = load_all_accounts()
        fallback = [a for a in accs if not _is_banned(a) and a.get("password")][-4:]
        if len(fallback) >= 4:
            _out("[QUICK] Using last 4 saved active accounts to complete squad...")
            created = fallback

    if created:
        await _a1m_launch_accounts_list(created, region_override=region, clan_override=clan_uid or None, squad_size=4)


# ==================== MAIN HUB LOOP ====================
async def _hub_main_loop():
    _print_main_menu()
    pending_cmd: Optional[str] = None
    while True:
        try:
            if pending_cmd is not None:
                cmd = pending_cmd
                pending_cmd = None
            else:
                cmd = (await _ask("Main Hub (1-0 or command):", allow_switch=True)).lower()

            if cmd in ("", "menu", "home"):
                _print_main_menu()
            elif cmd in ("1", "gen", "create", "bulk"):
                await _wizard_gen()
                _print_main_menu()
            elif cmd in ("2", "list", "ls", "show"):
                await _wizard_list()
            elif cmd in ("3", "guildinfo", "guilds", "ginfo"):
                await _wizard_guildinfo()
            elif cmd in ("4", "cycle", "rotate", "loop"):
                await _wizard_cycle()
            elif cmd in ("5", "guild", "join"):
                await _wizard_guild()
            elif cmd in ("6", "play", "load", "start"):
                await _wizard_play()
            elif cmd in ("7", "match", "glory", "squad"):
                await _wizard_match()
            elif cmd in ("8", "check", "ban", "verify"):
                await _wizard_check()
            elif cmd in ("9", "add", "import", "manual"):
                await _wizard_add()
            elif cmd in ("0", "guide", "help", "bangla", "info"):
                _print_bangla_guide()
            elif cmd in ("quick", "auto"):
                await _wizard_quick_classic()
            else:
                _out(f"[WARN] Unknown command '{cmd}'. Type '0' or 'guide' for help.")
        except _SwitchCmd as sc:
            pending_cmd = sc.cmd
        except (_NavMenu, _NavBack):
            _print_main_menu()
        except asyncio.CancelledError:
            break
        except Exception as e:
            _out(f"[ERROR] {e}")
            traceback.print_exc()
            await asyncio.sleep(0.5)


def _thread_entry(data_dir: str):
    global _LOOP, _CMD_QUEUE
    configure_storage(data_dir)
    sys.stdout = _StdoutRedirector(_STATE, sys.stdout)
    sys.stderr = _StdoutRedirector(_STATE, sys.stderr)

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    _LOOP = loop
    _CMD_QUEUE = asyncio.Queue()

    try:
        loop.run_until_complete(_hub_main_loop())
    finally:
        loop.close()


# ==================== PUBLIC API CALLED FROM KOTLIN ====================
def start_engine(data_dir: str) -> str:
    global _ENGINE_STARTED
    if _ENGINE_STARTED and _LOOP is not None and _LOOP.is_running():
        return "ALREADY_RUNNING"
    _ENGINE_STARTED = True
    t = threading.Thread(target=_thread_entry, args=(data_dir,), name="A1MPythonEngine", daemon=True)
    t.start()
    return "STARTED"


def send_command(cmd: str) -> bool:
    if _LOOP is None or _CMD_QUEUE is None:
        return False
    try:
        _LOOP.call_soon_threadsafe(_CMD_QUEUE.put_nowait, "" if cmd is None else str(cmd))
        return True
    except Exception:
        return False


def stop_engine() -> bool:
    if _LOOP is None:
        return False
    try:
        asyncio.run_coroutine_threadsafe(stop_all_bots(include_cycle=True), _LOOP)
        return True
    except Exception:
        return False


def get_snapshot_json() -> str:
    try:
        accs = load_all_accounts()
        running = get_running_uids()
        live_m = sum(v for v in main3._match_counters.values())
        payload = {
            "running": bool(_ENGINE_STARTED and _LOOP is not None and _LOOP.is_running()),
            "glory": int(getattr(main3, "GLORY_COUNT", 0)),
            "saved_count": len(accs),
            "active_workers": len(running),
            "live_matches": int(live_m),
            "prompt": _CURRENT_PROMPT,
            "logs": _STATE.get_logs_tail(140),
        }
        return json.dumps(payload, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"running": False, "glory": 0, "saved_count": 0, "active_workers": 0, "live_matches": 0, "prompt": "", "logs": [str(e)]})
