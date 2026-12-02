from __future__ import annotations

import asyncio
from typing import Any

import pytest

from momo_mcp import demo
from momo_mcp.server import momo_get_balance, momo_request_collection, server


def call(name: str, arguments: dict[str, Any]) -> Any:
    result: Any = asyncio.run(server.call_tool(name, arguments))
    assert not result.is_error, result
    data = result.structured_content
    if isinstance(data, dict) and set(data) == {"result"}:
        return data["result"]
    return data


@pytest.fixture(autouse=True)
def demo_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    demo.reset()
    monkeypatch.setenv("MOMO_MCP_MODE", "demo")
    monkeypatch.delenv("MOMO_PRODUCT", raising=False)
    for name in ("MOMO_SUBSCRIPTION_KEY", "MOMO_API_USER", "MOMO_API_KEY"):
        monkeypatch.delenv(name, raising=False)


def test_config_is_demo_by_default() -> None:
    config = call("momo_get_config", {})
    assert config["mode"] == "demo"
    assert config["product"] == "collections"
    assert config["demo_by_default"] is True


def test_list_products() -> None:
    products = call("momo_list_products", {})
    assert [product["name"] for product in products] == [
        "collections",
        "disbursements",
        "remittances",
    ]


def test_demo_collection_and_status_round_trip() -> None:
    created = call(
        "momo_request_collection",
        {
            "amount": "100.00",
            "currency": "eur",
            "external_id": "invoice-001",
            "payer_msisdn": "+237650000000",
        },
    )
    reference_id = created["reference_id"]
    assert created["status"] == "PENDING"
    assert created["currency"] == "EUR"

    status = call("momo_get_transaction_status", {"reference_id": reference_id})
    assert status["reference_id"] == reference_id
    assert status["status"] == "PENDING"
    assert status["amount"] == "100.00"


def test_demo_balance_and_msisdn() -> None:
    assert call("momo_get_balance", {"currency": "XAF"})["currency"] == "XAF"
    assert call("momo_check_msisdn", {"msisdn": "+237650000000"})["active"] is True


def test_unknown_demo_reference_is_not_invented() -> None:
    status = call("momo_get_transaction_status", {"reference_id": "missing"})
    assert status["status"] == "UNKNOWN"


def test_invalid_amount_is_rejected() -> None:
    with pytest.raises(ValueError, match="greater than zero"):
        momo_request_collection(
            amount="-1",
            currency="EUR",
            external_id="invoice-001",
            payer_msisdn="+237650000000",
        )


def test_live_mode_without_credentials_reports_missing_variables(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MOMO_MCP_MODE", "live")
    with pytest.raises(RuntimeError, match="MOMO_SUBSCRIPTION_KEY"):
        momo_get_balance()


def test_collection_requires_collections_product(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MOMO_PRODUCT", "disbursements")
    with pytest.raises(ValueError, match="MOMO_PRODUCT=collections"):
        momo_request_collection(
            amount="100.00",
            currency="EUR",
            external_id="invoice-001",
            payer_msisdn="+237650000000",
        )
