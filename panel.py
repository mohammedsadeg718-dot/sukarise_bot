"""panel.py — پنل وب سبک (فقط کتابخانه‌ی استاندارد، بدون FastAPI)."""
import base64
import hmac
import json
import os
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import common as C

_runner = None


def get_runner():
    """ربات را تنبل import می‌کنیم تا اگر sukarisebot مشکل داشت، پنل بالا بیاید."""
    global _runner
    if _runner is None:
        try:
            import bot_worker
            _runner = bot_worker.Runner()
        except Exception as e:
            C.log("❌ بارگذاری ربات ناموفق بود: %r" % (e,))
    return _runner


def state():
    cfg = C.read_json(C.CONFIG)
    data = C.read_json(C.BOT_DATA)
    st = C.read_json(C.STATUS)
    tok = cfg["token"]
    r = _runner
    return {
        "running": bool(r and r.running()),
        "online": bool(st.get("connected")) and time.time() - st.get("ts", 0) < 15,
        "users": st.get("users", 0),
        "config": {"room_id": cfg["room_id"], "owner": cfg["owner"],
                   "has_token": bool(tok), "token_hint": tok[-4:] if tok else ""},
        "welcome": data["welcome"], "bye": data["bye"],
        "admins": data["admins"], "vips": data["vips"],
        "bans": sorted(data["bans"].keys()),
        "logs": C.tail_log(120),
    }


# ----------------------------------------------------------- عملیات‌ها
def a_start(b):
    r = get_runner()
    if not r:
        return {"msg": "ربات بارگذاری نشد؛ لاگ‌ها رو ببین."}
    return {"msg": r.start()[1]}


def a_stop(b):
    r = _runner
    return {"msg": r.stop()[1] if r else "ربات الان خاموشه."}


def a_config(b):
    def f(d):
        if str(b.get("room_id", "")).strip():
            d["room_id"] = str(b["room_id"]).strip()
        if str(b.get("owner", "")).strip():
            d["owner"] = str(b["owner"]).strip().lstrip("@")
        if str(b.get("token", "")).strip():
            d["token"] = str(b["token"]).strip()

    C.update_json(C.CONFIG, f)
    return {"msg": "ذخیره شد. برای اعمال، ربات رو خاموش/روشن کن."}


def a_say(b):
    text = str(b.get("text", "")).strip()
    if not text:
        return {"msg": "متن خالیه."}
    C.push(C.CHAT_QUEUE, text[:300])
    online = state()["online"]
    return {"msg": "ارسال می‌شه..." if online else "ربات آنلاین نیست؛ پیام تو صف موند."}


def a_welcome(b):
    C.set_greeting(b.get("kind"), on=b.get("on"), text=b.get("text"))
    return {"msg": "ذخیره شد ✅"}


def a_role(b):
    return {"msg": C.edit_role(b.get("role"), b.get("action"), b.get("name"))}


def a_mod(b):
    action = b.get("action")
    name = C.norm(b.get("name"))
    if action not in ("kick", "ban", "unban", "mute", "unmute") or not name:
        return {"msg": "اسم کاربر و نوع عملیات رو درست انتخاب کن."}
    m = b.get("minutes")
    minutes = int(m) if str(m).isdigit() and int(m) > 0 else None
    C.push(C.PANEL_COMMANDS, {"action": action, "name": name, "minutes": minutes})
    return {"msg": "دستور به ربات داده شد."}


def a_clearlog(b):
    C.clear_log()
    return {"msg": "لاگ پاک شد."}


ACTIONS = {"start": a_start, "stop": a_stop, "config": a_config, "say": a_say,
           "welcome": a_welcome, "role": a_role, "mod": a_mod, "clearlog": a_clearlog}


def _auth_credentials():
    user = os.environ.get("PANEL_USER", "").strip()
    pw = os.environ.get("PANEL_PASS", "").strip()
    return user, pw


def _is_render():
    return bool(os.environ.get("RENDER") or os.environ.get("RENDER_SERVICE_ID"))


# ------------------------------------------------------------- سرور
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, code, body, ctype, extra_headers=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False), "application/json; charset=utf-8")

    def _host_ok(self):
        host = (self.headers.get("Host") or "").split(":")[0].lower()
        if not host:
            return False
        if host in ("127.0.0.1", "localhost"):
            return True
        if _is_render() and host.endswith(".onrender.com"):
            return True
        # اگر روی سرور دیگری اجرا شد و RENDER ست نبود، Host معتبر را بپذیر
        return _is_render() is False and self.server.server_address[0] == "0.0.0.0"

    def _auth_ok(self):
        user, pw = _auth_credentials()
        if not user or not pw:
            # در محیط ابری/Render بدون رمز عبور اجازه ورود نده
            return not _is_render()
        auth = self.headers.get("Authorization") or ""
        if not auth.startswith("Basic "):
            return False
        try:
            raw = base64.b64decode(auth.split(" ", 1)[1].strip()).decode("utf-8")
            u, p = raw.split(":", 1)
        except Exception:
            return False
        return hmac.compare_digest(u, user) and hmac.compare_digest(p, pw)

    def _require_auth(self):
        if self._auth_ok():
            return True
        user, pw = _auth_credentials()
        if _is_render() and (not user or not pw):
            self._send(503, "PANEL_USER و PANEL_PASS در متغیرهای محیطی Render تنظیم نشده‌اند.",
                       "text/plain; charset=utf-8")
            return False
        self._send(401, "احراز هویت لازم است.", "text/plain; charset=utf-8",
                   {"WWW-Authenticate": 'Basic realm="SukaRise Panel"'})
        return False

    def do_GET(self):
        try:
            if not self._host_ok():
                return self._json({"msg": "forbidden"}, 403)
            if not self._require_auth():
                return
            path = self.path.split("?")[0]
            if path in ("/", "/index.html"):
                self._send(200, PAGE, "text/html; charset=utf-8")
            elif path == "/api/state":
                self._json(state())
            else:
                self._json({"msg": "not found"}, 404)
        except Exception as e:
            C.log("خطای پنل: %r" % (e,))
            try:
                self._json({"msg": "خطا"}, 500)
            except Exception:
                pass

    def do_POST(self):
        try:
            if not self._host_ok() or self.headers.get("X-Panel") != "1":
                return self._json({"msg": "forbidden"}, 403)
            if not self._require_auth():
                return
            n = min(int(self.headers.get("Content-Length") or 0), 100_000)
            body = json.loads(self.rfile.read(n) or b"{}")
            fn = ACTIONS.get(self.path.split("?")[0].replace("/api/", "", 1))
            if not fn:
                return self._json({"msg": "نامعتبر"}, 404)
            self._json(fn(body if isinstance(body, dict) else {}))
        except Exception as e:
            C.log("خطای پنل: %r" % (e,))
            try:
                self._json({"msg": "خطا: %r" % (e,)}, 500)
            except Exception:
                pass


class Server(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def _autostart():
    cfg = C.read_json(C.CONFIG)
    if not cfg["token"]:
        C.log("توکن ثبت نشده؛ از پنل یا متغیر BOT_TOKEN توکن رو وارد کن.")
        return
    r = get_runner()
    if r:
        C.log(r.start()[1])


def main(autostart=True):
    port = C._env_port() if os.environ.get("PORT", "").strip().isdigit() else int(
        C.read_json(C.CONFIG).get("port", 8000)
    )
    host = "0.0.0.0" if _is_render() or os.environ.get("BIND_ALL") == "1" else "127.0.0.1"
    try:
        srv = Server((host, port), Handler)
    except OSError as e:
        print("پورت %d آزاد نیست (%s). احتمالاً نسخه‌ی قبلی هنوز بازه؛ "
              "کامل ببندش یا port رو توی config.json عوض کن." % (port, e))
        return
    url = "http://%s:%d" % ("127.0.0.1" if host == "0.0.0.0" else host, port)
    C.log("پنل روی %s:%d بالا اومد" % (host, port))
    if autostart:
        threading.Thread(target=_autostart, daemon=True).start()
    if host == "127.0.0.1":
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if _runner and _runner.running():
            _runner.stop()
        srv.server_close()


PAGE = r"""<!doctype html>
<html lang="fa" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>پنل ربات SukaRise</title>
<style>
body{font-family:system-ui,sans-serif;background:#0f1115;color:#e8e8e8;margin:0 auto;padding:12px;max-width:720px}
.card{background:#1a1d24;border-radius:12px;padding:12px;margin:10px 0}
h3{margin:0 0 8px;font-size:16px}
input,textarea,select{width:100%;box-sizing:border-box;background:#0f1115;color:#fff;border:1px solid #333;border-radius:8px;padding:8px;margin:4px 0;font:inherit}
input[type=checkbox]{width:auto}
button{background:#3b82f6;color:#fff;border:0;border-radius:8px;padding:8px 14px;margin:4px 2px;font:inherit}
button.r{background:#dc2626}button.g{background:#16a34a}
.row{display:flex;gap:6px}.row>*{flex:1}
.chip{display:inline-block;background:#2a2f3a;border-radius:20px;padding:3px 10px;margin:3px}
.chip b{cursor:pointer;color:#f87171;margin-right:8px}
small{color:#9aa}
#logs{background:#000;font:12px monospace;direction:ltr;text-align:left;height:220px;overflow:auto;white-space:pre-wrap;padding:8px;border-radius:8px}
</style></head><body>
<div class="card"><h3>وضعیت</h3><div id="st">...</div>
<button class="g" onclick="post('start').then(toast)">▶ روشن</button>
<button class="r" onclick="post('stop').then(toast)">⏹ خاموش</button>
<div id="msg"><small></small></div></div>

<div class="card"><h3>تنظیمات</h3>
<input id="token" type="password" placeholder="توکن ربات (srbot_...)">
<small id="tokhint"></small>
<input id="room" placeholder="آیدی روم">
<input id="owner" placeholder="نام مالک">
<button onclick="saveCfg()">ذخیره</button></div>

<div class="card"><h3>ارسال پیام به روم</h3>
<div class="row"><input id="say" placeholder="متن پیام"><button style="flex:0" onclick="say()">ارسال</button></div></div>

<div class="card"><h3>خوش‌آمدگویی / خداحافظی</h3><small>متغیرها: {user} و {role}</small>
<label><input type="checkbox" id="won" onchange="post('welcome',{kind:'welcome',on:this.checked}).then(toast)"> خوش‌آمد روشن</label>
<textarea id="wt" rows="2"></textarea>
<button onclick="post('welcome',{kind:'welcome',text:$('wt').value}).then(toast)">ذخیره متن خوش‌آمد</button>
<label><input type="checkbox" id="bon" onchange="post('welcome',{kind:'bye',on:this.checked}).then(toast)"> خداحافظی روشن</label>
<textarea id="bt" rows="2"></textarea>
<button onclick="post('welcome',{kind:'bye',text:$('bt').value}).then(toast)">ذخیره متن خداحافظی</button></div>

<div class="card"><h3>ادمین‌ها و VIPها</h3>
<div id="admins"></div>
<div class="row"><input id="an" placeholder="نام کاربر"><button style="flex:0" onclick="role('admin')">+ادمین</button><button style="flex:0" onclick="role('vip')">+VIP</button></div>
<h3 style="margin-top:10px">VIPها</h3><div id="vips"></div></div>

<div class="card"><h3>مدیریت کاربر</h3>
<div class="row"><input id="mn" placeholder="نام کاربر"><input id="mm" placeholder="دقیقه (اختیاری)" inputmode="numeric"></div>
<select id="ma"><option value="kick">kick اخراج</option><option value="ban">ban بن</option><option value="unban">unban آنبن</option><option value="mute">mute میوت</option><option value="unmute">unmute آنمیوت</option></select>
<button onclick="mod()">اجرا</button>
<div><small>بن‌شده‌ها:</small> <span id="bans"></span></div></div>

<div class="card"><h3>لاگ‌ها</h3><div id="logs"></div>
<button onclick="post('clearlog').then(toast)">پاک کردن</button></div>

<script>
const $=id=>document.getElementById(id);
async function post(a,b){const r=await fetch('/api/'+a,{method:'POST',headers:{'X-Panel':'1','Content-Type':'application/json'},body:JSON.stringify(b||{})});return r.json();}
function toast(r){if(r&&r.msg)$('msg').textContent=r.msg;refresh();}
function chips(id,arr,role){const el=$(id);el.textContent='';arr.forEach(n=>{const s=document.createElement('span');s.className='chip';s.textContent=n;const x=document.createElement('b');x.textContent='✕';x.onclick=()=>post('role',{action:'del',role:role,name:n}).then(toast);s.appendChild(x);el.appendChild(s);});}
function saveCfg(){post('config',{token:$('token').value,room_id:$('room').value,owner:$('owner').value}).then(r=>{$('token').value='';toast(r);});}
function say(){post('say',{text:$('say').value}).then(r=>{$('say').value='';toast(r);});}
function role(r){post('role',{action:'add',role:r,name:$('an').value}).then(r=>{$('an').value='';toast(r);});}
function mod(){post('mod',{action:$('ma').value,name:$('mn').value,minutes:$('mm').value}).then(toast);}
let first=true;
async function refresh(){
 let s;try{s=await (await fetch('/api/state')).json();}catch(e){$('st').textContent='ارتباط با پنل قطع شد';return;}
 $('st').textContent=(s.running?'🟢 فرایند ربات روشنه':'⚪ فرایند ربات خاموشه')+' | '+(s.online?('متصل به روم ('+s.users+' نفر)'):'به روم وصل نیست');
 $('tokhint').textContent=s.config.has_token?('توکن ذخیره شده: ...'+s.config.token_hint+' (خالی بذار تا عوض نشه)'):'توکن ثبت نشده';
 if(first){$('room').value=s.config.room_id;$('owner').value=s.config.owner;$('wt').value=s.welcome.text;$('bt').value=s.bye.text;first=false;}
 $('won').checked=s.welcome.on;$('bon').checked=s.bye.on;
 chips('admins',s.admins,'admin');chips('vips',s.vips,'vip');
 $('bans').textContent=s.bans.join('، ')||'—';
 const L=$('logs');const bottom=L.scrollTop+L.clientHeight>=L.scrollHeight-20;
 L.textContent=s.logs.join('\n');if(bottom)L.scrollTop=L.scrollHeight;
}
refresh();setInterval(refresh,2000);
</script></body></html>
"""

if __name__ == "__main__":
    main()
    
