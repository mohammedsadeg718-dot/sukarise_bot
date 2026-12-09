from dataclasses import dataclass
from typing import Any, Optional


@dataclass
class Position:
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    facing: str = "FrontRight"


@dataclass
class Location(Position):
    pass


@dataclass
class User:
    id: str = ""
    username: str = ""
    role: str = "member"


@dataclass
class Item:
    id: str = ""
    name: str = ""
    category: str = ""


@dataclass
class Event:
    type: str = ""
    data: Optional[dict[str, Any]] = None
  
