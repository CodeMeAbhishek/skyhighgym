"""GymOWl ID ↔ SHG PK maps and cross-entity join keys."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class IdMap:
    """In-memory relational map persisted to maps/gymowl_to_shg.json."""

    def __init__(self) -> None:
        self.members: dict[str, int] = {}          # gymowl user_id or client_id → Member.pk
        self.members_by_phone: dict[str, int] = {}
        self.members_by_client_id: dict[str, int] = {}
        self.employees: dict[str, int] = {}
        self.packages: dict[str, int] = {}          # plan name or gymowl plan id → package pk
        self.packages_by_name: dict[str, int] = {}
        self.memberships: dict[str, int] = {}      # gymowl membership_id → MemberMembership.pk
        self.payments: dict[str, int] = {}          # gymowl payment_id or invoice → PaymentHistory.pk
        self.payments_by_invoice: dict[str, int] = {}
        self.leads: dict[str, int] = {}
        self.leads_by_phone: dict[str, int] = {}
        self.follow_ups: dict[str, int] = {}
        self.devices: dict[str, int] = {}
        self.expenses: dict[str, int] = {}
        self.join_keys: list[dict[str, Any]] = []
        self.quarantine: list[dict[str, Any]] = []

    def record_join(self, *, kind: str, gymowl: str, shg: int, via: str = '') -> None:
        self.join_keys.append({'kind': kind, 'gymowl': str(gymowl), 'shg': shg, 'via': via})

    def quarantine_row(self, *, entity: str, reason: str, row: dict | None = None) -> None:
        self.quarantine.append({
            'entity': entity,
            'reason': reason,
            'keys': {k: row.get(k) for k in list((row or {}).keys())[:12]} if row else {},
        })

    def to_dict(self) -> dict:
        return {
            'members': self.members,
            'members_by_phone': self.members_by_phone,
            'members_by_client_id': self.members_by_client_id,
            'employees': self.employees,
            'packages': self.packages,
            'packages_by_name': self.packages_by_name,
            'memberships': self.memberships,
            'payments': self.payments,
            'payments_by_invoice': self.payments_by_invoice,
            'leads': self.leads,
            'leads_by_phone': self.leads_by_phone,
            'follow_ups': self.follow_ups,
            'devices': self.devices,
            'expenses': self.expenses,
            'quarantine_count': len(self.quarantine),
        }

    def save(self, run_dir: Path) -> None:
        maps = run_dir / 'maps'
        maps.mkdir(parents=True, exist_ok=True)
        (maps / 'gymowl_to_shg.json').write_text(
            json.dumps(self.to_dict(), indent=2, ensure_ascii=False),
            encoding='utf-8',
        )
        with (maps / 'join_keys.jsonl').open('w', encoding='utf-8') as fh:
            for row in self.join_keys:
                fh.write(json.dumps(row, ensure_ascii=False) + '\n')
        with (maps / 'quarantine.jsonl').open('w', encoding='utf-8') as fh:
            for row in self.quarantine:
                fh.write(json.dumps(row, ensure_ascii=False) + '\n')

    @classmethod
    def load(cls, run_dir: Path) -> 'IdMap':
        path = run_dir / 'maps' / 'gymowl_to_shg.json'
        obj = cls()
        if not path.is_file():
            return obj
        data = json.loads(path.read_text(encoding='utf-8'))
        for attr in (
            'members', 'members_by_phone', 'members_by_client_id', 'employees',
            'packages', 'packages_by_name', 'memberships', 'payments',
            'payments_by_invoice', 'leads', 'leads_by_phone', 'follow_ups',
            'devices', 'expenses',
        ):
            setattr(obj, attr, {str(k): int(v) for k, v in (data.get(attr) or {}).items()})
        return obj
