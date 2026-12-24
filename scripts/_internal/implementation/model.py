"""Shared source positions and interface inventory."""

from dataclasses import dataclass


DIRECTIONS = ("输入", "输出")
Position = tuple[str | int, ...]


@dataclass
class SourceInterface:
    line: int
    ports: dict[str, set[Position]]
    unresolved: dict[str, list[str]]
    aliases: dict[str, set[Position]]
    column: int = 0
