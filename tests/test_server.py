from __future__ import annotations

import asyncio
from typing import Any

import pytest
from mtn_momo import NetworkError

from momo_mcp import demo
from momo_mcp.server import (
    _live_config,
    momo_get_balance,
    momo_request_collection,
    momo_verify_transaction,
    server,
)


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
    for name in (
        "MOMO_PRODUCT",
        "MOMO_SUBSCRIPTION_KEY",
        "MOMO_API_USER",
        "MOMO_API_KEY",
        "MOMO_TARGET_ENVIRONMENT",
        "MOMO_BASE_URL",
        "MOMO_MCP_ALLOW_PRODUCTION",
        "MOMO_MCP_MAX_AMOUNT",
    ):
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
    assert status["status"] == "SUCCESSFUL"
    assert status["amount"] == "100.00"
    assert "updated_at" in status


def test_demo_balance_and_msisdn() -> None:
    assert call("momo_get_balance", {"currency": "XAF"})["currency"] == "XAF"
    assert call("momo_check_msisdn", {"msisdn": "+237650000000"})["active"] is True


def test_demo_verify_transaction_matches() -> None:
    created = call(
        "momo_request_collection",
        {
            "amount": "100.00",
            "currency": "EUR",
            "external_id": "invoice-001",
            "payer_msisdn": "+237650000000",
        },
    )
    result = call(
        "momo_verify_transaction",
        {
            "reference_id": created["reference_id"],
            "amount": "100.00",
            "currency": "eur",
            "external_id": "invoice-001",
        },
    )
    assert result["verified"] is True
    assert result["mismatches"] == []
    assert result["checks"] == {"amount": True, "currency": True, "external_id": True}


def test_demo_verify_transaction_reports_mismatches() -> None:
    created = call(
        "momo_request_collection",
        {
            "amount": "100.00",
            "currency": "EUR",
            "external_id": "invoice-001",
            "payer_msisdn": "+237650000000",
        },
    )
    result = call(
        "momo_verify_transaction",
        {
            "reference_id": created["reference_id"],
            "amount": "99.00",
            "currency": "USD",
            "external_id": "invoice-002",
        },
    )
    assert result["verified"] is False
    assert result["mismatches"] == ["amount", "currency", "external_id"]
    assert "Do not deliver" in result["next_step"]


def test_pending_transaction_is_not_verified(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "momo_mcp.server.momo_get_transaction_status",
        lambda reference_id: {
            "reference_id": reference_id,
            "status": "PENDING",
            "amount": "100.00",
            "currency": "EUR",
            "external_id": "invoice-001",
        },
    )
    result = momo_verify_transaction(
        reference_id="ref-001",
        amount="100.00",
        currency="EUR",
        external_id="invoice-001",
    )
    assert result["verified"] is False
    assert result["mismatches"] == []
    assert "Wait for SUCCESSFUL" in result["next_step"]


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


def test_live_refuses_non_sandbox_target(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MOMO_MCP_MODE", "live")
    monkeypatch.setenv("MOMO_SUBSCRIPTION_KEY", "key")
    monkeypatch.setenv("MOMO_API_USER", "user")
    monkeypatch.setenv("MOMO_API_KEY", "secret")
    monkeypatch.setenv("MOMO_TARGET_ENVIRONMENT", "mtncongo")
    monkeypatch.setenv("MOMO_BASE_URL", "https://api.momo.example")
    with pytest.raises(RuntimeError, match="MOMO_MCP_ALLOW_PRODUCTION"):
        _live_config()

    monkeypatch.setenv("MOMO_MCP_ALLOW_PRODUCTION", "1")
    assert _live_config().target_environment == "mtncongo"


def test_amount_cap_is_enforced(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MOMO_MCP_MAX_AMOUNT", "50.00")
    with pytest.raises(ValueError, match="MOMO_MCP_MAX_AMOUNT"):
        momo_request_collection(
            amount="100.00",
            currency="EUR",
            external_id="invoice-001",
            payer_msisdn="+237650000000",
        )


def test_live_network_error_preserves_reference(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MOMO_MCP_MODE", "live")
    monkeypatch.setenv("MOMO_SUBSCRIPTION_KEY", "key")
    monkeypatch.setenv("MOMO_API_USER", "user")
    monkeypatch.setenv("MOMO_API_KEY", "secret")

    class FailingProduct:
        def request_to_pay(self, **kwargs: Any) -> None:
            raise NetworkError("response lost")

    monkeypatch.setattr("momo_mcp.server._live_product", lambda config: FailingProduct())
    result = momo_request_collection(
        amount="100.00",
        currency="EUR",
        external_id="invoice-001",
        payer_msisdn="+237650000000",
    )
    assert result["status"] == "UNKNOWN"
    assert result["reference_id"]
    assert "Do not create another collection" in result["next_step"]


def test_live_balance_reports_currency_mismatch(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MOMO_MCP_MODE", "live")
    monkeypatch.setenv("MOMO_SUBSCRIPTION_KEY", "key")
    monkeypatch.setenv("MOMO_API_USER", "user")
    monkeypatch.setenv("MOMO_API_KEY", "secret")

    class BalanceProduct:
        def balance(self) -> dict[str, str]:
            return {"availableBalance": "1000.00", "currency": "XAF"}

    monkeypatch.setattr("momo_mcp.server._live_product", lambda config: BalanceProduct())
    result = momo_get_balance(currency="EUR")
    assert result["requested_currency"] == "EUR"
    assert result["currency_mismatch"] is True
