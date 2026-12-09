from typing import Callable, Optional


class CommandSpec:
    def __init__(
        self,
        name: str,
        description: str = "",
        aliases: tuple[str, ...] = (),
        cooldown: float = 0.0,
        owner_only: bool = False,
    ):
        self.name = name
        self.description = description
        self.aliases = aliases
        self.cooldown = cooldown
        self.owner_only = owner_only


def command(
    name: str,
    description: str = "",
    aliases: tuple[str, ...] = (),
    cooldown: float = 0.0,
    owner_only: bool = False,
) -> Callable:
    spec = {
        "name": name,
        "description": description,
        "aliases": aliases,
        "cooldown": cooldown,
        "owner_only": owner_only,
    }

    def decorator(func: Callable) -> Callable:
        func._cmd_spec = spec
        return func

    return decorator


def every(seconds: float) -> Callable:
    def decorator(func: Callable) -> Callable:
        func._every_interval = float(seconds)
        return func

    return decorator
  
