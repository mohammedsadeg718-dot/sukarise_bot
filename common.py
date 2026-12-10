"""common.py — ابزارهای مشترک ربات و پنل (بدون هیچ وابستگی به sukarisebot)."""
import contextlib
import copy
import json
import os
import threading
import time

BASE = os.path.dirname(os.path.abspath(__file__))

CONFIG = "config.json"
BOT_DATA = "bot_data.json"
CHAT_QUEUE = "chat_queue.json"
PANEL_COMMANDS = "panel_commands.json"
STATUS = "bot_status.json"
LOG = "bot.log"


def _env(name, default=""):
    return os.environ.get(name, default).strip()


def _env_port():
    raw = _env("PORT")
    if raw.isdigit():
        return int(raw)
    return 8000


def _env_config():
    """مقادیر تنظیمات از متغیرهای محیطی (روی Render دیسک موقتیه، پس این‌ها منبع اصلی‌اند)."""
    return {
        "token": _env("BOT_TOKEN"),
        "room_id": _env("ROOM_ID"),
        "owner": _env("OWNER_NAME", "Tachim").lstrip("@"),
        "url": _env("BOT_URL"),
        "port": _env_port(),
    }


DEFAULTS = {
    CONFIG: _env_config(),
    BOT_DATA: {
        "welcome": {"on": True, "text": "سلام {user}! خوش اومدی 🌹"},
        "bye": {"on": True, "text": "خداحافظ {user}! 👋"},
        "admins": [],
        "vips": [],
        "bans": {},
        "mutes": {},
    },
    CHAT_QUEUE: [],
    PANEL_COMMANDS: [],
    STATUS: {},
}


def p(name):
    return os.path.join(BASE, name)


def norm(name):
    """نام کاربری را برای مقایسه یکدست می‌کند."""
    return str(name or "").strip().lstrip("@").lower()


# ---------- قفل فایل (بین ربات و پنل) ----------
@contextlib.contextmanager
def file_lock(path, timeout=5.0):
    lock = path + ".lock"
    end = time.time() + timeout
    while True:
        try:
            os.close(os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            break
        except FileExistsError:
            try:
                if time.time() - os.path.getmtime(lock) > timeout:
                    os.remove(lock)  # قفل کهنه
                    continue
            except OSError:
                pass
            if time.time() > end:
                break
            time.sleep(0.02)
        except OSError:
            break
    try:
        yield
    finally:
        try:
            os.remove(lock)
        except OSError:
            pass


def _fill(d, default):
    if isinstance(default, dict) and isinstance(d, dict):
        for k, v in default.items():
            d[k] = _fill(d[k], v) if k in d else copy.deepcopy(v)
        return d
    return d if isinstance(d, type(default)) else copy.deepcopy(default)


def read_json(name):
    default = DEFAULTS[name]
    try:
        with open(p(name), encoding="utf-8") as f:
            data = _fill(json.load(f), default)
    except (OSError, ValueError):
        data = copy.deepcopy(default)

    if name == CONFIG:
        # مقدار خالی در فایل => از متغیر محیطی پر کن (هر بار تازه خوانده می‌شود)
        env = _env_config()
        for k in ("token", "room_id", "owner", "url"):
            if not str(data.get(k, "")).strip() and env[k]:
                data[k] = env[k]
        # روی Render پورت را خود پلتفرم تعیین می‌کند
        if _env("PORT").isdigit():
            data["port"] = int(_env("PORT"))
    return data


def _write(name, data):
    tmp = p(name) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, p(name))


def update_json(name, fn):
    """fn(data) داده را تغییر می‌دهد (یا مقدار جدید برمی‌گرداند)؛ نتیجه ذخیره می‌شود."""
    with file_lock(p(name)):
        data = read_json(name)
        res = fn(data)
        if res is not None:
            data = res
        _write(name, data)
        return data


def drain(name):
    """همه‌ی آیتم‌های صف را برمی‌دارد و صف را خالی می‌کند."""
    if not read_json(name):
        return []
    out = []

    def f(d):
        out.extend(d)
        d.clear()

    update_json(name, f)
    return out


def push(name, item):
    update_json(name, lambda d: d.append(item))


# ---------- لاگ ----------
_log_lock = threading.Lock()


def log(msg):
    line = "%s  %s" % (time.strftime("%H:%M:%S"), str(msg).replace("\n", " "))
    print(line)
    with _log_lock:
        try:
            fp = p(LOG)
            with open(fp, "a", encoding="utf-8") as f:
                f.write(line + "\n")
            if os.path.getsize(fp) > 200_000:
                with open(fp, encoding="utf-8") as f:
                    lines = f.read().splitlines()[-300:]
                with open(fp, "w", encoding="utf-8") as f:
                    f.write("\n".join(lines) + "\n")
        except OSError:
            pass


def tail_log(n=120):
    try:
        with open(p(LOG), encoding="utf-8") as f:
            return f.read().splitlines()[-n:]
    except OSError:
        return []


def clear_log():
    with _log_lock:
        try:
            open(p(LOG), "w").close()
        except OSError:
            pass


# ---------- ویرایش نقش‌ها و پیام‌ها (هم ربات، هم پنل) ----------
ROLE_KEYS = {"admin": "admins", "vip": "vips"}
ROLE_FA = {"admin": "ادمین", "vip": "VIP"}


def edit_role(role, action, name):
    key = ROLE_KEYS.get(role)
    name = norm(name)
    if not key or action not in ("add", "del"):
        return "دستور نامعتبر."
    if not name:
        return "اسم کاربر رو بنویس."
    fa = ROLE_FA[role]
    res = []

    def f(d):
        lst = d[key]
        if action == "add":
            if name in lst:
                res.append("%s از قبل %s بود." % (name, fa))
            else:
                lst.append(name)
                res.append("%s شد %s ✅" % (name, fa))
        else:
            if name in lst:
                lst.remove(name)
                res.append("%s از لیست %s حذف شد." % (name, fa))
            else:
                res.append("%s توی لیست %s نبود." % (name, fa))

    update_json(BOT_DATA, f)
    return res[0]


def set_greeting(kind, on=None, text=None):
    """kind: 'welcome' یا 'bye'"""
    if kind not in ("welcome", "bye"):
        return

    def f(d):
        if on is not None:
            d[kind]["on"] = bool(on)
        if text is not None:
            d[kind]["text"] = str(text)[:200]

    update_json(BOT_DATA, f)


def drop(section, key):
    """حذف یک کلید از bans یا mutes."""
    def f(d):
        d[section].pop(key, None)

    update_json(BOT_DATA, f)
