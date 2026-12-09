import asyncio
import inspect
import os
import re
import time
from typing import Any, Callable, Optional

ENV_TOKEN = "SUKARISE_BOT_TOKEN"
ENV_ROOM_ID = "SUKARISE_ROOM_ID"
ENV_URL = "SUKARISE_WS_URL"


class _DummyRoom:
    def __init__(self):
        self._users = {}

    def users(self):
        return list(self._users.values())

    def get(self, user_id):
        return self._users.get(user_id)


class _DummyAPI:
    def __init__(self, bot):
        self.bot = bot

    async def chat(self, text: str):
        print(f"[CHAT] {text}")

    async def list_room_users(self):
        return self.bot.room.users()

    async def move_to(self, position):
        pass

    async def kick(self, user_id):
        pass

    async def ban(self, user_id, seconds: Optional[int] = None):
        pass

    async def unban(self, user_id):
        pass

    async def mute(self, user_id, seconds: int):
        pass

    async def moderate(self, user_id, action: str):
        pass

    async def react(self, reaction: str, user_id):
        pass


class Context:
    def __init__(self, bot, user, text: str = "", raw_args: list[str] | None = None):
        self.bot = bot
        self.user = user
        self._text = text
        self._args = raw_args if raw_args is not None else text.split()

    def arg(self, index: int) -> Optional[str]:
        if 0 <= index < len(self._args):
            return self._args[index]
        return None

    def rest(self) -> str:
        return self._text

    async def reply(self, message: str):
        await self.bot.api.chat(message)


class Phrases:
    def __init__(
        self,
        owner_only: str = "",
        cooldown: str = "",
        help: str = "",
        help_separator: str = " | ",
    ):
        self.owner_only = owner_only
        self.cooldown = cooldown
        self.help = help
        self.help_separator = help_separator


class Bot:
    phrases: Phrases = Phrases()

    def __init__(self):
        self.api = _DummyAPI(self)
        self.room = _DummyRoom()
        self.session: Any = None
        self.connected: bool = False
        self._stop_event: Optional[asyncio.Event] = None
        self._tasks: list[asyncio.Task] = []
        self._commands: dict[str, tuple[Callable, dict]] = {}
        self._timers: list[tuple[float, Callable]] = []

        for _, member in inspect.getmembers(self):
            cmd_spec = getattr(member, "_cmd_spec", None)
            if cmd_spec:
                names = [cmd_spec["name"], *cmd_spec.get("aliases", ())]
                for name in names:
                    self._commands[name.lower()] = (member, cmd_spec)
            interval = getattr(member, "_every_interval", None)
            if interval is not None:
                self._timers.append((float(interval), member))

    def is_owner(self, user) -> bool:
        return False

    async def on_start(self, session):
        pass

    async def on_error(self, error, event=None):
        pass

    async def on_user_join(self, user, position):
        pass

    async def on_user_leave(self, user):
        pass

    async def _run_timer(self, interval: float, fn: Callable):
        while self._stop_event and not self._stop_event.is_set():
            try:
                if inspect.iscoroutinefunction(fn):
                    await fn()
                else:
                    fn()
            except Exception as e:
                await self.on_error(e, "timer")
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=interval)
            except asyncio.TimeoutError:
                continue

    async def _dispatch_message(self, user, content: str):
        if not content.startswith("!"):
            return
        parts = content[1:].strip().split()
        if not parts:
            return
        cmd_name = parts[0].lower()
        entry = self._commands.get(cmd_name)
        if not entry:
            return
        handler, _ = entry
        rest_str = re.sub(rf"^!{re.escape(parts[0])}\s*", "", content.strip())
        ctx = Context(self, user, text=rest_str, raw_args=parts[1:])
        await handler(ctx)

    async def run(
        self,
        token: Optional[str] = None,
        room_id: Optional[str] = None,
        url: Optional[str] = None,
    ):
        token = token or os.getenv(ENV_TOKEN, "")
        room_id = room_id or os.getenv(ENV_ROOM_ID, "")
        url = url or os.getenv(ENV_URL, "")

        self._stop_event = asyncio.Event()
        self.connected = True
        self.session = {"token": token, "room_id": room_id, "url": url}
        await self.on_start(self.session)

        self._tasks = [
            asyncio.create_task(self._run_timer(interval, fn))
            for interval, fn in self._timers
        ]

        try:
            await self._stop_event.wait()
        finally:
            self.connected = False
            for t in self._tasks:
                t.cancel()
            if self._tasks:
                await asyncio.gather(*self._tasks, return_exceptions=True)

    def stop(self):
        if self._stop_event and not self._stop_event.is_set():
            self._stop_event.set()

    def start(
        self,
        token: Optional[str] = None,
        room_id: Optional[str] = None,
        url: Optional[str] = None,
    ):
        asyncio.run(self.run(token=token, room_id=room_id, url=url))
                            
