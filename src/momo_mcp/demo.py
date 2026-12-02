"""Credential-free demo backend for local exploration and tests."""

from __future__ import annotations

import threading
from datetime import datetime, timezone
from typing import Any

_LOCK = threading.Lock()
_TRANSACTIONS: dict[str, dict[str, Any]] = {}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def balance(currency: str = "EUR") -> dict[str, Any]:
    return {
        "availableBalance": "100000.00",
        "currency": currency.upper(),
        "mode": "demo",
    }


def request_collection(
    *,
    reference_id: str,
    amount: str,
    currency: str,
    external_id: str,
    payer_msisdn: str,
    payer_message: str = "",
    payee_note: str = "",
) -> dict[str, Any]:
    record: dict[str, Any] = {
        "reference_id": reference_id,
        "status": "PENDING",
        "amount": amount,
        "currency": currency.upper(),
        "external_id": external_id,
        "payer_msisdn": payer_msisdn,
        "payer_message": payer_message,
        "payee_note": payee_note,
        "mode": "demo",
        "created_at": _now(),
    }
    with _LOCK:
        _TRANSACTIONS[reference_id] = record
    return dict(record)


def get_transaction(reference_id: str) -> dict[str, Any]:
    with _LOCK:
        record = _TRANSACTIONS.get(reference_id)
        if record is None:
            return {
                "reference_id": reference_id,
                "status": "UNKNOWN",
                "mode": "demo",
                "detail": "No demo transaction with this reference id. Create one first.",
            }
        if record["status"] == "PENDING":
            record = {**record, "status": "SUCCESSFUL", "updated_at": _now()}
            _TRANSACTIONS[reference_id] = record
        return dict(record)


def list_transactions() -> list[dict[str, Any]]:
    with _LOCK:
        return [dict(record) for record in _TRANSACTIONS.values()]


def reset() -> None:
    with _LOCK:
        _TRANSACTIONS.clear()
