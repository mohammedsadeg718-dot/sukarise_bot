"""bot_worker.py — ربات SukaRise (سازگار با sukarisebot 0.3.0)

اجرای مستقل:   python bot_worker.py
اجرا با پنل:    python main.py   (پنل خودش ربات را روشن/خاموش می‌کند)
"""
import asyncio
import hashlib
import random
import threading
import time

import common as C
from sukarisebot import Bot, Context, Phrases, Position, command, every

ROLE_FA = {"owner": "مالک", "admin": "ادمین", "vip": "VIP", "member": "عضو"}

JOKES = [
    "به مرده گفتن چرا نمی‌خندی؟ گفت: من فقط توی مراسم ختم جدی نیستم 😅",
    "معلم گفت: ۵ تا سیب داری، ۲ تاشو بدی به دوستت چی می‌مونه؟ گفت: دوست پیدا کردم 🍎",
    "زنگ زدم پشتیبانی گفتن: لطفاً پشت خط بمانید… هنوز هم مانده‌ام ☎️",
    "کامپیوترم گفت استراحت کن، منم گفتم تو اول ری‌استارت شو 💻",
    "رفتم رژیم بگیرم، یخچال گفت: «دوباره بیا، دلم برات تنگ می‌شه» 🍕",
]
BALL = [
    "قطعاً آره ✅", "به نظرم آره 👍", "شاید 🤔", "بعداً دوباره بپرس 🔮",
    "اصلاً روش حساب نکن ❌", "نه بابا 😅", "نشونه‌ها می‌گن آره ✨", "جوابش معلومه: نه 🚫",
]


class SukaBot(Bot):
    phrases = Phrases(
        owner_only="@{username}، دستور {prefix}{command} فقط برای مالک روم هست.",
        cooldown="@{username}، {seconds} ثانیه صبر کن بعد دوباره {prefix}{command} رو بزن.",
        help="دستورها: {commands}",
        help_separator="  |  ",
    )

    def __init__(self):
        super().__init__()
        self.t0 = time.time()
        self._hb = 0.0

    # ------------------------------------------------------------ کمکی‌ها
    def is_self(self, user):
        try:
            s = self.session
            for a in ("bot_id", "user_id", "id", "bot_user_id", "account_id"):
                v = getattr(s, a, None)
                if v and v == user.id:
                    return True
        except Exception:
            pass
        return False

    def role_of(self, user):
        n = C.norm(user.username)
        try:
            real_owner = self.is_owner(user)
        except Exception:
            real_owner = False
        if real_owner or n == C.norm(C.read_json(C.CONFIG)["owner"]):
            return "owner"
        d = C.read_json(C.BOT_DATA)
        if n in d["admins"]:
            return "admin"
        if n in d["vips"]:
            return "vip"
        return "member"

    def render(self, text, user):
        return (text.replace("{user}", user.username)
                    .replace("{role}", ROLE_FA[self.role_of(user)]))

    async def need_staff(self, ctx, owner_only=False):
        r = self.role_of(ctx.user)
        ok = r == "owner" or (r == "admin" and not owner_only)
        if not ok:
            who = "مالک" if owner_only else "ادمین‌ها"
            await ctx.reply("این دستور فقط برای %s هست." % who)
        return ok

    async def find_user(self, name):
        name = C.norm(name)
        for ru in self.room.users():
            if C.norm(ru.user.username) == name:
                return ru
        try:
            for ru in await self.api.list_room_users():
                if C.norm(ru.user.username) == name:
                    return ru
        except Exception:
            pass
        return None

    async def walk_to(self, user):
        """ربات تا کنار کاربر می‌آید (اگر موقعیتش معلوم باشد)."""
        try:
            ru = self.room.get(user.id)
            loc = getattr(ru, "location", None)
            if loc is None or not hasattr(loc, "x"):
                return False
            await self.api.move_to(Position(
                x=loc.x + 0.8, y=loc.y, z=loc.z,
                facing=getattr(loc, "facing", "FrontRight")))
            return True
        except Exception as e:
            C.log("حرکت به سمت کاربر نشد: %r" % (e,))
            return False

    # ------------------------------------------------- هسته‌ی مدیریت
    async def do_mod(self, action, name, actor_role, actor_name, minutes=None):
        """kick / ban / unban / mute / unmute — نتیجه را به‌صورت متن برمی‌گرداند."""
        name = C.norm(name)
        if action not in ("kick", "ban", "unban", "mute", "unmute"):
            return "دستور نامعتبر."
        if not name:
            return "اسم کاربر رو بنویس."
        ru = await self.find_user(name)
        uid = ru.user.id if ru else None
        shown = ru.user.username if ru else name
        if ru:
            if self.is_self(ru.user):
                return "من که نمی‌تونم خودمو تنبیه کنم 😄"
            trole = self.role_of(ru.user)
            if trole == "owner" or (trole == "admin" and actor_role != "owner"):
                return "اجازه‌ی این کار روی %s رو ندارم." % shown
        gone = "%s الان توی روم نیست." % shown
        now = time.time()
        try:
            if action == "kick":
                if not uid:
                    return gone
                await self.api.kick(uid)
                msg = "%s اخراج شد." % shown

            elif action == "ban":
                if not uid:
                    return gone
                secs = int(minutes) * 60 if minutes else None
                await self.api.ban(uid, seconds=secs)
                rec = {"id": uid, "username": shown, "by": actor_name, "time": int(now),
                       "until": int(now + secs) if secs else None}
                C.update_json(C.BOT_DATA, lambda d: d["bans"].__setitem__(name, rec))
                msg = "%s بن شد%s." % (shown, " (%d دقیقه)" % minutes if minutes else "")

            elif action == "unban":
                rec = C.read_json(C.BOT_DATA)["bans"].get(name, {})
                target = uid or rec.get("id")
                if not target:
                    return "آیدی %s توی لاگ بن نیست؛ نمی‌تونم آنبنش کنم." % shown
                await self.api.unban(target)
                C.drop("bans", name)
                msg = "%s آنبن شد." % shown

            elif action == "mute":
                if not uid:
                    return gone
                secs = int(minutes or 5) * 60
                await self.api.mute(uid, secs)
                rec = {"id": uid, "until": int(now + secs), "by": actor_name}
                C.update_json(C.BOT_DATA, lambda d: d["mutes"].__setitem__(name, rec))
                msg = "%s برای %d دقیقه میوت شد." % (shown, secs // 60)

            else:  # unmute
                if not uid:
                    return gone
                C.drop("mutes", name)
                try:
                    await self.api.moderate(uid, "unmute")
                    msg = "%s آنمیوت شد." % shown
                except Exception:
                    # کتابخانه unmute نداره؛ میوت رو به ۱ ثانیه کم می‌کنیم
                    await self.api.mute(uid, 1)
                    msg = "میوت %s برداشته شد (به ۱ ثانیه کم شد)." % shown
        except Exception as e:
            C.log("❌ %s روی %s ناموفق: %r" % (action, shown, e))
            return "انجام نشد: %s" % (e,)
        C.log("🛡 %s | %s توسط %s" % (action, shown, actor_name))
        return msg

    async def _mod(self, ctx, action):
        if not await self.need_staff(ctx):
            return
        minutes = None
        a1 = ctx.arg(1)
        if a1 and a1.isdigit():
            minutes = int(a1)
        await ctx.reply(await self.do_mod(
            action, ctx.arg(0) or "", self.role_of(ctx.user), ctx.user.username, minutes))

    # ---------------------------------------------------------- رویدادها
    async def on_start(self, session):
        C.log("✅ ربات به روم وصل شد")
        self._heartbeat(force=True)

    async def on_error(self, error, event):
        C.log("⚠️ خطا: %r" % (error,))

    async def on_user_join(self, user, position):
        if self.is_self(user):
            return
        w = C.read_json(C.BOT_DATA)["welcome"]
        if w["on"] and w["text"].strip():
            await self.api.chat(self.render(w["text"], user))

    async def on_user_leave(self, user):
        if self.is_self(user):
            return
        b = C.read_json(C.BOT_DATA)["bye"]
        if b["on"] and b["text"].strip():
            await self.api.chat(self.render(b["text"], user))

    # ------------------------------------- صف پنل + وضعیت (هر ۲ ثانیه)
    def _heartbeat(self, force=False):
        if force or time.time() - self._hb > 5:
            self._hb = time.time()
            st = {"ts": self._hb, "connected": bool(self.connected),
                  "users": len(self.room.users())}
            C.update_json(C.STATUS, lambda d: d.update(st))

    @every(2)
    async def pump(self):
        self._heartbeat()
        for text in C.drain(C.CHAT_QUEUE):
            try:
                await self.api.chat(str(text)[:300])
            except Exception as e:
                C.log("ارسال پیام پنل ناموفق: %r" % (e,))
        for c in C.drain(C.PANEL_COMMANDS):
            res = await self.do_mod(c.get("action", ""), c.get("name", ""),
                                    "owner", "پنل", c.get("minutes"))
            C.log("پنل ← " + res)

    # ------------------------------------------------ خوش‌آمد / خداحافظی
    async def _toggle(self, ctx, kind):
        if not await self.need_staff(ctx):
            return
        arg = (ctx.arg(0) or "").lower()
        if arg in ("on", "off"):
            C.set_greeting(kind, on=(arg == "on"))
            await ctx.reply("روشن شد ✅" if arg == "on" else "خاموش شد ⛔")
        else:
            on = C.read_json(C.BOT_DATA)[kind]["on"]
            await ctx.reply("الان %s. برای تغییر: !%s on  یا  !%s off"
                            % ("روشنه" if on else "خاموشه", kind, kind))

    async def _set_text(self, ctx, kind):
        if not await self.need_staff(ctx):
            return
        t = ctx.rest().strip()
        if not t:
            await ctx.reply("متن رو بعد از دستور بنویس. از {user} و {role} می‌تونی استفاده کنی.")
            return
        C.set_greeting(kind, text=t)
        await ctx.reply("متن عوض شد ✅")

    @command("welcome", description="روشن/خاموش خوش‌آمد: !welcome on|off")
    async def cmd_welcome(self, ctx: Context):
        await self._toggle(ctx, "welcome")

    @command("bye", description="روشن/خاموش خداحافظی: !bye on|off")
    async def cmd_bye(self, ctx: Context):
        await self._toggle(ctx, "bye")

    @command("setwelcome", description="متن خوش‌آمد: !setwelcome متن")
    async def cmd_setwelcome(self, ctx: Context):
        await self._set_text(ctx, "welcome")

    @command("setbye", description="متن خداحافظی: !setbye متن")
    async def cmd_setbye(self, ctx: Context):
        await self._set_text(ctx, "bye")

    # ----------------------------------------------------------- نقش‌ها
    async def _role_cmd(self, ctx, role, action):
        if not await self.need_staff(ctx, owner_only=(role == "admin")):
            return
        await ctx.reply(C.edit_role(role, action, ctx.arg(0) or ""))

    async def _role_list(self, ctx, role):
        d = C.read_json(C.BOT_DATA)
        if role == "admin":
            names = [C.read_json(C.CONFIG)["owner"] + " (مالک)"] + d["admins"]
            title = "ادمین‌ها"
        else:
            names, title = d["vips"], "VIPها"
        await ctx.reply("%s: %s" % (title, "، ".join(names) if names else "خالیه"))

    @command("addadmin", description="افزودن ادمین (مالک): !addadmin نام")
    async def cmd_addadmin(self, ctx: Context):
        await self._role_cmd(ctx, "admin", "add")

    @command("deladmin", description="حذف ادمین (مالک): !deladmin نام")
    async def cmd_deladmin(self, ctx: Context):
        await self._role_cmd(ctx, "admin", "del")

    @command("admins", description="لیست ادمین‌ها")
    async def cmd_admins(self, ctx: Context):
        await self._role_list(ctx, "admin")

    @command("addvip", description="افزودن VIP (ادمین): !addvip نام")
    async def cmd_addvip(self, ctx: Context):
        await self._role_cmd(ctx, "vip", "add")

    @command("delvip", description="حذف VIP (ادمین): !delvip نام")
    async def cmd_delvip(self, ctx: Context):
        await self._role_cmd(ctx, "vip", "del")

    @command("vips", description="لیست VIPها")
    async def cmd_vips(self, ctx: Context):
        await self._role_list(ctx, "vip")

    @command("vip", description="دستور ویژه‌ی VIPها")
    async def cmd_vip(self, ctx: Context):
        if self.role_of(ctx.user) == "member":
            await ctx.reply("این دستور مخصوص VIPهاست 💎")
            return
        await ctx.reply("خوش اومدی %s جان، VIP عزیز! 💎👑" % ctx.user.username)
        try:
            await self.api.react("heart", ctx.user.id)
        except Exception:
            pass

    # ------------------------------------------------------ مدیریتی
    @command("kick", description="اخراج: !kick نام")
    async def cmd_kick(self, ctx: Context):
        await self._mod(ctx, "kick")

    @command("ban", description="بن: !ban نام [دقیقه]")
    async def cmd_ban(self, ctx: Context):
        await self._mod(ctx, "ban")

    @command("unban", description="آنبن: !unban نام")
    async def cmd_unban(self, ctx: Context):
        await self._mod(ctx, "unban")

    @command("mute", description="میوت: !mute نام [دقیقه]")
    async def cmd_mute(self, ctx: Context):
        await self._mod(ctx, "mute")

    @command("unmute", description="آنمیوت: !unmute نام")
    async def cmd_unmute(self, ctx: Context):
        await self._mod(ctx, "unmute")

    @command("say", description="ربات بگه: !say متن")
    async def cmd_say(self, ctx: Context):
        if not await self.need_staff(ctx):
            return
        text = ctx.rest().strip()
        if not text:
            await ctx.reply("استفاده: !say متن")
        elif text.startswith("!"):
            await ctx.reply("متن نباید با ! شروع بشه.")
        else:
            await self.api.chat(text[:300])

    # --------------------------------------------------- سرگرمی
    @command("ping", description="تست زنده بودن")
    async def cmd_ping(self, ctx: Context):
        await ctx.reply("pong 🏓")

    @command("info", description="اطلاعات ربات")
    async def cmd_info(self, ctx: Context):
        h, m = divmod(int(time.time() - self.t0) // 60, 60)
        await ctx.reply("ربات SukaRise | آنلاین: %dس %dد | تو روم: %d نفر | نقش تو: %s"
                        % (h, m, len(self.room.users()), ROLE_FA[self.role_of(ctx.user)]))

    @command("roll", description="عدد تصادفی: !roll [حداکثر]")
    async def cmd_roll(self, ctx: Context):
        a = ctx.arg(0)
        top = int(a) if a and a.isdigit() and 1 <= int(a) <= 1_000_000 else 100
        await ctx.reply("🎲 %s: %d (از ۱ تا %d)" % (ctx.user.username, random.randint(1, top), top))

    @command("coin", description="شیر یا خط")
    async def cmd_coin(self, ctx: Context):
        await ctx.reply("🪙 " + random.choice(["شیر", "خط"]))

    @command("dice", description="تاس: !dice [تعداد ۱ تا ۵]")
    async def cmd_dice(self, ctx: Context):
        a = ctx.arg(0)
        n = int(a) if a and a.isdigit() and 1 <= int(a) <= 5 else 1
        rolls = [random.randint(1, 6) for _ in range(n)]
        await ctx.reply("🎲 " + " + ".join(map(str, rolls)) + (" = %d" % sum(rolls) if n > 1 else ""))

    @command("8ball", description="توپ جادویی: !8ball سوال")
    async def cmd_8ball(self, ctx: Context):
        if not ctx.rest().strip():
            await ctx.reply("یه سوال بپرس: !8ball سوالت")
            return
        await ctx.reply("🎱 " + random.choice(BALL))

    @command("joke", description="جوک")
    async def cmd_joke(self, ctx: Context):
        await ctx.reply(random.choice(JOKES))

    @command("hug", description="بغل کردن: !hug نام")
    async def cmd_hug(self, ctx: Context):
        t = (ctx.arg(0) or "").lstrip("@")
        if not t:
            await ctx.reply("استفاده: !hug نام")
            return
        await ctx.reply("🤗 %s محکم %s رو بغل کرد!" % (ctx.user.username, t))
        ru = await self.find_user(t)
        if ru:
            try:
                await self.api.react("heart", ru.user.id)
            except Exception:
                pass

    @command("slap", description="سیلی: !slap نام")
    async def cmd_slap(self, ctx: Context):
        t = (ctx.arg(0) or "").lstrip("@")
        if not t:
            await ctx.reply("استفاده: !slap نام")
            return
        await ctx.reply("🐟 %s با یه ماهی خیس زد تو گوش %s!" % (ctx.user.username, t))

    @command("ship", description="درصد عشق: !ship نام1 [نام2]")
    async def cmd_ship(self, ctx: Context):
        a, b = ctx.arg(0), ctx.arg(1)
        if not a:
            await ctx.reply("استفاده: !ship نام1 نام2")
            return
        a = a.lstrip("@")
        b = (b or "").lstrip("@")
        if not b:
            a, b = ctx.user.username, a
        key = "|".join(sorted([a.lower(), b.lower()]))
        pct = int(hashlib.md5(key.encode()).hexdigest(), 16) % 101
        await ctx.reply("💘 %s و %s: %d%% سازگارن!" % (a, b, pct))

    @command("bot", aliases=("ربات",), description="صدا زدن ربات")
    async def cmd_bot(self, ctx: Context):
        await ctx.reply("جانم %s! 👋 من همین‌جام." % ctx.user.username)
        try:
            await self.api.react("wave", ctx.user.id)
        except Exception:
            pass
        await self.walk_to(ctx.user)


# ======================================================= اجرا داخل پنل
class Runner:
    """اجرای ربات در یک ترد جدا — پنل از همین برای روشن/خاموش کردن استفاده می‌کند."""

    def __init__(self):
        self.thread = None
        self.loop = None
        self.bot = None

    def running(self):
        return self.thread is not None and self.thread.is_alive()

    def start(self):
        if self.running():
            return False, "ربات قبلاً روشن شده."
        cfg = C.read_json(C.CONFIG)
        if not cfg["token"]:
            return False, "اول توکن ربات رو توی تنظیمات وارد کن."
        self.thread = threading.Thread(target=self._main, daemon=True)
        self.thread.start()
        return True, "در حال روشن شدن..."

    def _main(self):
        cfg = C.read_json(C.CONFIG)
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self.loop = loop
        self.bot = SukaBot()
        C.log("در حال اتصال به %s ..." % cfg["room_id"])
        try:
            loop.run_until_complete(self.bot.run(
                token=cfg["token"], room_id=cfg["room_id"], url=cfg["url"] or None))
        except Exception as e:
            C.log("❌ ربات متوقف شد: %r" % (e,))
        finally:
            C.update_json(C.STATUS, lambda d: d.update(connected=False, ts=0))
            try:
                loop.close()
            except Exception:
                pass
            C.log("ربات خاموش شد.")

    def stop(self):
        if not self.running():
            return False, "ربات الان خاموشه."
        try:
            self.loop.call_soon_threadsafe(self.bot.stop)
        except Exception as e:
            return False, "خاموش نشد: %r" % (e,)
        self.thread.join(timeout=10)
        if self.thread.is_alive():
            return True, "داره خاموش می‌شه..."
        return True, "ربات خاموش شد."


if __name__ == "__main__":
    cfg = C.read_json(C.CONFIG)
    if not cfg["token"]:
        print("توکن توی config.json خالیه. اول پنل رو اجرا کن (main.py) و توکن رو بزن.")
    else:
        SukaBot().start(token=cfg["token"], room_id=cfg["room_id"], url=cfg["url"] or None)
