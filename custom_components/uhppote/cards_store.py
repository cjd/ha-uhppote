"""Read-only YAML cardholder name store with mtime caching and safe export.

Free of Home Assistant imports and works both with PyYAML (inside HA) and
with a minimal stdlib fallback parser (for standalone CLI / unittest runs).
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
import tempfile
from typing import Any

from .protocol import CardRecord

try:
    import yaml  # type: ignore[import-untyped]
except ImportError:  # pragma: no cover - exercised on minimal host Python
    yaml = None

_LOGGER = logging.getLogger(__name__)


def _strip_yaml_comment(line: str) -> str:
    """Strip trailing YAML comment outside single/double quotes."""
    in_quote: str | None = None
    escaped = False
    for idx, ch in enumerate(line):
        if escaped:
            escaped = False
            continue
        if ch == "\\" and in_quote == '"':
            escaped = True
            continue
        if ch in ("'", '"'):
            if in_quote == ch:
                in_quote = None
            elif in_quote is None:
                in_quote = ch
        elif ch == "#" and in_quote is None:
            return line[:idx].rstrip()
    return line.rstrip()


def _unquote_yaml_scalar(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        inner = value[1:-1]
        if value[0] == '"':
            return (
                inner.replace('\\"', '"')
                .replace("\\\\", "\\")
                .replace("\\n", "\n")
                .replace("\\t", "\t")
            )
        return inner.replace("''", "'")
    if value in ("null", "Null", "NULL", "~"):
        return ""
    return value


def _quote_yaml_string(value: str) -> str:
    escaped = (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", "\\n")
        .replace("\r", "")
    )
    return f'"{escaped}"'


def _parse_simple_yaml(text: str) -> dict[Any, Any]:
    """Minimal fallback parser for ``cards: {id: name}`` or flat ``id: name``."""
    root: dict[Any, Any] = {}
    in_cards_block = False
    cards_indent: int | None = None

    for raw_line in text.splitlines():
        cleaned = _strip_yaml_comment(raw_line)
        if not cleaned.strip():
            continue
        indent = len(cleaned) - len(cleaned.lstrip(" "))
        stripped = cleaned.strip()

        if indent == 0 and stripped == "cards:":
            in_cards_block = True
            cards_indent = None
            root.setdefault("cards", {})
            continue

        if ":" not in stripped:
            continue
        key_part, val_part = stripped.split(":", 1)
        key_str = _unquote_yaml_scalar(key_part)
        val_str = _unquote_yaml_scalar(val_part)

        if in_cards_block:
            if indent == 0:
                in_cards_block = False
                root[key_str] = val_str
            else:
                if cards_indent is None:
                    cards_indent = indent
                if indent >= cards_indent:
                    root.setdefault("cards", {})[key_str] = val_str
        else:
            root[key_str] = val_str
    return root


def _normalize_cards_mapping(parsed: Any) -> dict[int, str]:
    """Convert loaded YAML structure into ``{card_id: name}``."""
    if not isinstance(parsed, dict):
        return {}
    mapping = parsed.get("cards", parsed) if "cards" in parsed else parsed
    if not isinstance(mapping, dict):
        return {}

    result: dict[int, str] = {}
    for raw_key, raw_val in mapping.items():
        try:
            card_id = int(str(raw_key).strip())
        except ValueError:
            continue
        if isinstance(raw_val, dict):
            name_val = raw_val.get("name", "")
            result[card_id] = "" if name_val is None else str(name_val).strip()
        elif raw_val is None:
            result[card_id] = ""
        else:
            result[card_id] = str(raw_val).strip()
    return result


def parse_cards_yaml(text: str) -> dict[int, str]:
    """Parse card YAML text into ``{card_id: name}``."""
    if yaml is not None:
        parsed = yaml.safe_load(text)
    else:
        parsed = _parse_simple_yaml(text)
    return _normalize_cards_mapping(parsed)


def format_cards_yaml(
    cards: list[CardRecord],
    existing_names: dict[int, str] | None = None,
) -> str:
    """Format controller cards merged with existing names as clean YAML."""
    names = existing_names or {}
    by_id: dict[int, CardRecord] = {c.card_id: c for c in cards}

    lines = [
        "# UHPPOTE Card ID -> Cardholder Name map",
        "# Read-only lookup used by Home Assistant (never auto-writes to controllers).",
        "# Edit names freely; re-run uhppote.export_cards to refresh IDs without overwriting names.",
        "cards:",
    ]

    all_ids = sorted(set(by_id) | set(names))
    if not all_ids:
        lines.append("  {}")
        return "\n".join(lines) + "\n"

    for card_id in all_ids:
        name = names.get(card_id, "")
        card = by_id.get(card_id)
        if card is not None:
            start_s = card.raw_start_date or "unknown"
            end_s = card.raw_end_date or "unknown"
            comment = f"  # valid {start_s}..{end_s}"
        else:
            comment = "  # not currently on controller"
        lines.append(f"  {card_id}: {_quote_yaml_string(name)}{comment}")
    return "\n".join(lines) + "\n"


def atomic_write_text(path: Path, content: str, mode: int = 0o644) -> None:
    """Atomically write UTF-8 text to path with explicit permissions."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp_name, mode)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


class CardsStore:
    """mtime-cached reader and safe writer for ``uhppote_cards.yaml``."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._mtime_ns: int | None = None
        self._names: dict[int, str] = {}

    def reload(self, force: bool = False) -> dict[int, str]:
        """Reload the YAML file if missing/changed or when force=True."""
        try:
            stat = self.path.stat()
        except FileNotFoundError:
            self._mtime_ns = None
            self._names = {}
            return dict(self._names)
        except OSError as err:
            _LOGGER.warning("Failed to stat %s: %s", self.path, err)
            return dict(self._names)

        if not force and self._mtime_ns == stat.st_mtime_ns:
            return dict(self._names)

        try:
            text = self.path.read_text(encoding="utf-8")
            self._names = parse_cards_yaml(text)
            self._mtime_ns = stat.st_mtime_ns
        except Exception as err:  # noqa: BLE001 - keep last valid map on syntax typo
            _LOGGER.warning("Failed to parse %s (keeping prior map): %s", self.path, err)
        return dict(self._names)

    def get_name(self, card_id: int) -> str | None:
        """Return mapped cardholder name (or None if unmapped/blank)."""
        self.reload()
        name = self._names.get(card_id, "").strip()
        return name or None

    def get_all_names(self) -> dict[int, str]:
        """Return a copy of all mapped card ID -> name entries."""
        self.reload()
        return dict(self._names)

    def get_display_name(self, card_id: int) -> str:
        """Return mapped name if present, else string card ID."""
        if card_id == 0:
            return ""
        return self.get_name(card_id) or str(card_id)

    def export_cards(self, cards: list[CardRecord]) -> Path:
        """Merge controller card list into YAML file without clobbering names."""
        existing = self.reload(force=True)
        content = format_cards_yaml(cards, existing_names=existing)
        atomic_write_text(self.path, content, mode=0o644)
        self.reload(force=True)
        return self.path

    def update_card_name(self, card_id: int, name: str) -> Path:
        """Insert or update a single card ID -> name without deleting others."""
        name = name.strip()
        if not self.path.exists():
            content = format_cards_yaml([], existing_names={card_id: name})
            atomic_write_text(self.path, content, mode=0o644)
            self.reload(force=True)
            return self.path

        text = self.path.read_text(encoding="utf-8")
        lines = text.splitlines()
        new_lines: list[str] = []
        updated = False
        has_cards_header = False
        prefix_target = f"{card_id}:"

        for raw_line in lines:
            stripped = raw_line.strip()
            if stripped == "cards:" and raw_line.startswith("cards:"):
                has_cards_header = True
                new_lines.append(raw_line)
                continue
            if stripped.startswith(prefix_target):
                indent = raw_line[: len(raw_line) - len(raw_line.lstrip(" "))]
                comment = ""
                if "#" in raw_line:
                    comment_idx = raw_line.find("#")
                    # Preserve inline comment after scalar value
                    cleaned_prefix = _strip_yaml_comment(raw_line)
                    if comment_idx >= len(cleaned_prefix):
                        comment = "  " + raw_line[comment_idx:].strip()
                new_lines.append(f"{indent}{card_id}: {_quote_yaml_string(name)}{comment}")
                updated = True
                continue
            if stripped == "{}" and has_cards_header:
                continue
            new_lines.append(raw_line)

        if not updated:
            if not has_cards_header:
                new_lines.append("cards:")
            new_lines.append(f"  {card_id}: {_quote_yaml_string(name)}")

        atomic_write_text(self.path, "\n".join(new_lines) + "\n", mode=0o644)
        self.reload(force=True)
        return self.path

    def remove_card_name(self, card_id: int) -> Path:
        """Remove a single card ID entry from uhppote_cards.yaml, preserving others."""
        if not self.path.exists():
            return self.path

        text = self.path.read_text(encoding="utf-8")
        lines = text.splitlines()
        new_lines: list[str] = []
        prefix_target = f"{card_id}:"
        removed = False
        has_cards_header = False
        remaining_entries = 0

        for raw_line in lines:
            stripped = raw_line.strip()
            if stripped == "cards:" and raw_line.startswith("cards:"):
                has_cards_header = True
                new_lines.append(raw_line)
                continue
            if stripped.startswith(prefix_target):
                removed = True
                continue
            if stripped == "{}" and has_cards_header:
                continue
            new_lines.append(raw_line)
            if stripped and not stripped.startswith("#") and ":" in stripped:
                remaining_entries += 1

        if not removed:
            return self.path

        if has_cards_header and remaining_entries == 0:
            new_lines.append("  {}")

        atomic_write_text(self.path, "\n".join(new_lines) + "\n", mode=0o644)
        self.reload(force=True)
        return self.path
