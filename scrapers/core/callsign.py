"""Callsign normalization, Korean station classification, and alias resolution."""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

KR_CALLSIGN_REGEX = re.compile(
    r"^(?:HL|DS|DT|6[K-N]|D[7-9])[0-9]{1,4}[A-Z][A-Z0-9]{0,7}$"
)


class CsvEncodingError(ValueError):
    """Raised when a CSV file is encoded in CP949/EUC-KR instead of UTF-8."""


def read_utf8_bom_csv(path: Path | str) -> list[tuple[int, dict[str, str]]]:
    """Read a CSV file expecting UTF-8 (with or without BOM), rejecting CP949 with guidance."""
    p = Path(path)
    raw_bytes = p.read_bytes()
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        try:
            raw_bytes.decode("cp949")
            raise CsvEncodingError(
                f"[B1] {p.as_posix()} Line 1: CP949 인코딩이 감지되었습니다. "
                "Excel에서 'CSV UTF-8(쉼표로 분리)(*.csv)' 형식으로 다시 저장해 주세요."
            ) from exc
        except UnicodeDecodeError:
            raise CsvEncodingError(
                f"[B1] {p.as_posix()} Line 1: UTF-8 디코딩에 실패했습니다. "
                "CSV UTF-8(쉼표로 분리) 형식으로 저장해 주세요."
            ) from exc

    lines = text.splitlines()
    if not lines:
        return []
    reader = csv.DictReader(lines)
    return [(idx + 2, row) for idx, row in enumerate(reader)]


def normalize_callsign(token: str) -> str:
    """Normalize a callsign token and pick the base callsign segment (Section 3.8).

    Does NOT strip inline Honor Roll totals like '/354'; that is handled by
    the Honor Roll adapter before calling this function.
    """
    clean = re.sub(r"^[^\w]+|[^\w]+$", "", token.strip().upper())
    if "/" in clean:
        parts = [
            p
            for p in clean.split("/")
            if any(c.isalpha() for c in p) and any(c.isdigit() for c in p)
        ]
        if parts:
            return max(parts, key=len)
    return clean


def is_korean_callsign(base_callsign: str) -> bool:
    """Return True if the normalized base callsign belongs to South Korea."""
    return bool(KR_CALLSIGN_REGEX.match(base_callsign.strip().upper()))


@dataclass(frozen=True)
class AliasEntry:
    old_callsign: str
    new_callsign: str
    effective_date: str = ""
    public_alias: bool = True
    note: str = ""


class AliasCycleError(ValueError):
    """Raised when a cycle is detected in callsign_aliases.csv (B2)."""


class AliasResolver:
    """Resolves callsign alias chains and bidirectional equivalence groups."""

    def __init__(self, entries: Iterable[AliasEntry] = ()) -> None:
        self._forward: dict[str, AliasEntry] = {}
        self._reverse: dict[str, list[str]] = {}

        for entry in entries:
            old_c = normalize_callsign(entry.old_callsign)
            new_c = normalize_callsign(entry.new_callsign)
            if not old_c or not new_c:
                continue
            norm_entry = AliasEntry(
                old_callsign=old_c,
                new_callsign=new_c,
                effective_date=entry.effective_date,
                public_alias=entry.public_alias,
                note=entry.note,
            )
            self._forward[old_c] = norm_entry
            self._reverse.setdefault(new_c, []).append(old_c)

        self._validate_no_cycles()

    @classmethod
    def from_csv(cls, path: Path | str) -> "AliasResolver":
        p = Path(path)
        if not p.exists():
            return cls([])
        rows = read_utf8_bom_csv(p)
        entries: list[AliasEntry] = []
        for line_no, row in rows:
            old_c = (row.get("old_callsign") or "").strip()
            new_c = (row.get("new_callsign") or "").strip()
            if not old_c or not new_c:
                continue
            pub_raw = (row.get("public_alias") or "true").strip().lower()
            public_alias = pub_raw not in ("false", "0", "no", "n")
            entries.append(
                AliasEntry(
                    old_callsign=old_c,
                    new_callsign=new_c,
                    effective_date=(row.get("effective_date") or "").strip(),
                    public_alias=public_alias,
                    note=(row.get("note") or "").strip(),
                )
            )
        return cls(entries)

    def _validate_no_cycles(self) -> None:
        for start in self._forward:
            visited: set[str] = set()
            cur = start
            while cur in self._forward:
                if cur in visited:
                    raise AliasCycleError(
                        f"[B2] callsign_aliases.csv에 순환 참조가 감지되었습니다: {cur}"
                    )
                visited.add(cur)
                cur = self._forward[cur].new_callsign

    def resolve(self, callsign: str) -> tuple[str, list[str]]:
        """Resolve a callsign to (canonical_callsign, public_aliases)."""
        cur = normalize_callsign(callsign)
        while cur in self._forward:
            cur = self._forward[cur].new_callsign

        # Collect all ancestors in the tree pointing to `cur`
        public_aliases: list[str] = []
        stack = list(self._reverse.get(cur, []))
        seen: set[str] = set()
        while stack:
            anc = stack.pop()
            if anc in seen:
                continue
            seen.add(anc)
            entry = self._forward.get(anc)
            if entry and entry.public_alias:
                public_aliases.append(anc)
            stack.extend(self._reverse.get(anc, []))

        return cur, sorted(public_aliases)

    def get_equivalence_group(self, callsign: str) -> set[str]:
        """Return all callsigns connected to `callsign` (past and present) for Opt-out."""
        canonical, _ = self.resolve(callsign)
        group: set[str] = {canonical}
        stack = [canonical]
        while stack:
            node = stack.pop()
            for anc in self._reverse.get(node, []):
                if anc not in group:
                    group.add(anc)
                    stack.append(anc)
        return group
