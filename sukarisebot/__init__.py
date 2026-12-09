"""Бот — это аккаунт SukaRise, которым управляет программа через один websocket.
Наследуйте :class:`Bot`, переопределите нужные обработчики и запустите::

    from sukarisebot import Bot, Location, User

    class Greeter(Bot):
        async def on_user_join(self, user: User, position: Location) -> None:
            await self.api.chat(f"Добро пожаловать, {user.username}!")

    Greeter().start(token="srbot_...", room_id="room-...")

Что где лежит:

* :class:`Bot` — база для вашего бота: обработчики ``on_...``, команды, таймеры;
* :class:`BotAPI` — действия бота (``bot.api``): чат, движение, модерация, чаевые, сообщения;
* модели данных — :class:`User`, :class:`Position`, :class:`Item` и классы событий ``*Event``;
* исключения — :class:`SukaRiseError` и его потомки;
* :class:`JsonStore` — хранилище данных между запусками;
* :class:`Harness` — тестирование бота без сервера.

Полная документация — в каталоге ``docs/`` репозитория.
"""
