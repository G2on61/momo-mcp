"""MCP server exposing MTN Mobile Money sandbox tools to AI agents."""

from __future__ import annotations

import os
import re
from decimal import Decimal, InvalidOperation
from typing import Any

from mcp.server.mcpserver import MCPServer
from mtn_momo import (
    APIError,
    Collections,
    Config,
    Disbursements,
    MoMoError,
    NetworkError,
    Remittances,
    Transaction,
    new_reference_id,
)

from momo_mcp import __version__, demo

SERVER_NAME = "momo-mcp"
PRODUCTS = ("collections", "disbursements", "remittances")
SANDBOX_TARGET_ENVIRONMENT = "sandbox"
DEFAULT_MAX_AMOUNT = "1000.00"
_CURRENCY_RE = re.compile(r"^[A-Za-z]{3}$")
_MSISDN_RE = re.compile(r"^\+?\d{6,15}$")

server = MCPServer(
    name=SERVER_NAME,
    title="MTN Mobile Money",
    description=(
        "Sandbox-first MTN MoMo tools for AI agents: collections, disbursements, "
        "remittances, balances and transaction status."
    ),
    version=__version__,
    instructions=(
        "Demo mode is enabled by default and never moves real money. "
        "Set MOMO_MCP_MODE=live plus MOMO_SUBSCRIPTION_KEY, MOMO_API_USER and "
        "MOMO_API_KEY to call the MTN sandbox. Live mode refuses non-sandbox "
        "targets unless MOMO_MCP_ALLOW_PRODUCTION=1 is set explicitly. Collection "
        "amounts are capped by MOMO_MCP_MAX_AMOUNT. Always show the reference id "
        "and status returned by a tool. If a request returns UNKNOWN, verify that "
        "reference id instead of creating a second collection. Never invent a "
        "successful payment status."
    ),
)


def _mode() -> str:
    mode = os.getenv("MOMO_MCP_MODE", "demo").strip().lower()
    if mode not in {"demo", "live"}:
        raise ValueError("MOMO_MCP_MODE must be 'demo' or 'live'")
    return mode


def _product_name() -> str:
    product = os.getenv("MOMO_PRODUCT", "collections").strip().lower()
    if product not in PRODUCTS:
        raise ValueError(f"MOMO_PRODUCT must be one of: {', '.join(PRODUCTS)}")
    return product


def _env_flag(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes", "on"}


def _allow_production() -> bool:
    return _env_flag("MOMO_MCP_ALLOW_PRODUCTION")


def _max_amount() -> Decimal:
    raw = os.getenv("MOMO_MCP_MAX_AMOUNT", DEFAULT_MAX_AMOUNT).strip()
    try:
        value = Decimal(raw)
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("MOMO_MCP_MAX_AMOUNT must be a decimal number") from exc
    if not value.is_finite() or value <= 0:
        raise ValueError("MOMO_MCP_MAX_AMOUNT must be a finite number greater than zero")
    return value


def _live_config() -> Config:
    env_names = ("MOMO_SUBSCRIPTION_KEY", "MOMO_API_USER", "MOMO_API_KEY")
    missing = [name for name in env_names if not os.getenv(name)]
    if missing:
        raise RuntimeError(f"Live mode needs these environment variables: {', '.join(missing)}")
    config = Config.from_env()
    if config.target_environment != SANDBOX_TARGET_ENVIRONMENT and not _allow_production():
        raise RuntimeError(
            "Live mode refuses non-sandbox targets. Set MOMO_MCP_ALLOW_PRODUCTION=1 "
            "only after reviewing transaction limits and approval controls."
        )
    return config


def _live_product(config: Config) -> Any:
    product = _product_name()
    if product == "collections":
        return Collections(config)
    if product == "disbursements":
        return Disbursements(config)
    return Remittances(config)


def _parse_amount(amount: str) -> Decimal:
    try:
        value = Decimal(str(amount))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("amount must be a decimal number, for example '100.00'") from exc
    if not value.is_finite() or value <= 0:
        raise ValueError("amount must be a finite number greater than zero")
    return value


def _validate_amount(amount: str) -> str:
    value = _parse_amount(amount)
    maximum = _max_amount()
    if value > maximum:
        raise ValueError(f"amount exceeds MOMO_MCP_MAX_AMOUNT ({maximum})")
    return str(amount)


def _validate_currency(currency: str) -> str:
    if not _CURRENCY_RE.fullmatch(currency):
        raise ValueError("currency must be a 3-letter ISO code, for example 'EUR'")
    return currency.upper()


def _validate_msisdn(msisdn: str) -> str:
    if not _MSISDN_RE.fullmatch(msisdn):
        raise ValueError("payer_msisdn must be digits with an optional leading +")
    return msisdn


def _transaction_dict(transaction: Transaction) -> dict[str, Any]:
    return {
        "reference_id": transaction.reference_id,
        "status": transaction.status.value,
        "amount": transaction.amount,
        "currency": transaction.currency,
        "external_id": transaction.external_id,
        "financial_transaction_id": transaction.financial_transaction_id,
        "reason": transaction.reason,
    }


@server.tool(description="Show the active mode, product and safe configuration summary.")
def momo_get_config() -> dict[str, Any]:
    mode = _mode()
    product = _product_name()
    live_ready = all(
        os.getenv(name)
        for name in ("MOMO_SUBSCRIPTION_KEY", "MOMO_API_USER", "MOMO_API_KEY")
    )
    return {
        "mode": mode,
        "product": product,
        "target_environment": os.getenv("MOMO_TARGET_ENVIRONMENT", "sandbox"),
        "live_ready": live_ready,
        "production_allowed": _allow_production(),
        "max_amount": str(_max_amount()),
        "demo_by_default": True,
    }


@server.tool(
    description="List the MTN MoMo products and the actions available through this server."
)
def momo_list_products() -> list[dict[str, Any]]:
    return [
        {
            "name": "collections",
            "description": "Request payments from a payer and read collection status.",
            "actions": [
                "request_collection",
                "get_transaction_status",
                "verify_transaction",
                "get_balance",
            ],
        },
        {
            "name": "disbursements",
            "description": "Read disbursement balance and transfer status.",
            "actions": ["get_transaction_status", "verify_transaction", "get_balance"],
        },
        {
            "name": "remittances",
            "description": "Read remittance balance and transfer status.",
            "actions": ["get_transaction_status", "verify_transaction", "get_balance"],
        },
    ]


@server.tool(description="Read the MTN MoMo account balance for the active product.")
def momo_get_balance(currency: str = "EUR") -> dict[str, Any]:
    currency = _validate_currency(currency)
    if _mode() == "demo":
        return demo.balance(currency)
    result = dict(_live_product(_live_config()).balance())
    result["requested_currency"] = currency
    actual_currency = str(result.get("currency", "")).upper()
    if actual_currency and actual_currency != currency:
        result["currency_mismatch"] = True
    return result


@server.tool(description="Check whether a mobile money number is active for the active product.")
def momo_check_msisdn(msisdn: str) -> dict[str, Any]:
    msisdn = _validate_msisdn(msisdn)
    if _mode() == "demo":
        return {"msisdn": msisdn, "active": True, "mode": "demo"}
    active = bool(_live_product(_live_config()).is_active(msisdn))
    return {"msisdn": msisdn, "active": active, "mode": "live"}


@server.tool(
    description=(
        "Create a sandbox collection request (request-to-pay) and return its reference id. "
        "In demo mode this never contacts MTN and never moves money."
    )
)
def momo_request_collection(
    amount: str,
    currency: str,
    external_id: str,
    payer_msisdn: str,
    payer_message: str = "",
    payee_note: str = "",
) -> dict[str, Any]:
    if _product_name() != "collections":
        raise ValueError("momo_request_collection requires MOMO_PRODUCT=collections")
    amount = _validate_amount(amount)
    currency = _validate_currency(currency)
    payer_msisdn = _validate_msisdn(payer_msisdn)
    if not external_id.strip():
        raise ValueError("external_id must not be empty")
    reference_id = new_reference_id()

    if _mode() == "demo":
        record = demo.request_collection(
            reference_id=reference_id,
            amount=amount,
            currency=currency,
            external_id=external_id,
            payer_msisdn=payer_msisdn,
            payer_message=payer_message,
            payee_note=payee_note,
        )
        return {
            **record,
            "next_step": "Call momo_get_transaction_status with this reference_id.",
        }

    result: dict[str, Any] = {
        "reference_id": reference_id,
        "amount": amount,
        "currency": currency,
        "external_id": external_id,
        "mode": "live",
    }
    try:
        product = _live_product(_live_config())
        product.request_to_pay(
            reference_id=reference_id,
            amount=amount,
            currency=currency,
            external_id=external_id,
            msisdn=payer_msisdn,
            payer_message=payer_message,
            payee_note=payee_note,
        )
    except APIError as exc:
        if exc.status_code < 500 and exc.status_code not in {408, 409, 429}:
            return {
                **result,
                "status": "FAILED",
                "error": str(exc),
                "next_step": (
                    "The request was rejected before acceptance. "
                    "Fix the error before retrying."
                ),
            }
        return {
            **result,
            "status": "UNKNOWN",
            "error": str(exc),
            "next_step": (
                "Do not create another collection. Call momo_get_transaction_status "
                "with this reference_id first."
            ),
        }
    except NetworkError as exc:
        return {
            **result,
            "status": "UNKNOWN",
            "error": type(exc).__name__,
            "next_step": (
                "Do not create another collection. Call momo_get_transaction_status "
                "with this reference_id first."
            ),
        }
    except MoMoError as exc:
        return {
            **result,
            "status": "UNKNOWN",
            "error": type(exc).__name__,
            "next_step": (
                "Do not create another collection. Call momo_get_transaction_status "
                "with this reference_id first."
            ),
        }
    return {
        **result,
        "status": "PENDING",
        "next_step": "Call momo_get_transaction_status with this reference_id.",
    }


@server.tool(
    description=(
        "Read the status of a collection, disbursement or remittance by reference id. "
        "Use the reference id returned by momo_request_collection."
    )
)
def momo_get_transaction_status(reference_id: str) -> dict[str, Any]:
    if not reference_id.strip():
        raise ValueError("reference_id must not be empty")
    if _mode() == "demo":
        return demo.get_transaction(reference_id)

    product_name = _product_name()
    config = _live_config()
    if product_name == "collections":
        transaction = Collections(config).get_payment(reference_id)
    elif product_name == "disbursements":
        transaction = Disbursements(config).get_transfer(reference_id)
    else:
        transaction = Remittances(config).get_transfer(reference_id)
    return _transaction_dict(transaction)


@server.tool(
    description=(
        "Verify a transaction against the expected amount, currency and external id. "
        "Call this before delivering goods or marking an order as paid."
    )
)
def momo_verify_transaction(
    reference_id: str,
    amount: str,
    currency: str,
    external_id: str,
) -> dict[str, Any]:
    if not reference_id.strip():
        raise ValueError("reference_id must not be empty")
    if not external_id.strip():
        raise ValueError("external_id must not be empty")
    expected_amount = _parse_amount(amount)
    expected_currency = _validate_currency(currency)
    transaction = momo_get_transaction_status(reference_id)

    try:
        actual_amount = Decimal(str(transaction.get("amount", "")))
    except (InvalidOperation, ValueError):
        actual_amount = None
    checks = {
        "amount": actual_amount == expected_amount,
        "currency": str(transaction.get("currency", "")).upper() == expected_currency,
        "external_id": transaction.get("external_id") == external_id,
    }
    mismatches = [name for name, matches in checks.items() if not matches]
    status = str(transaction.get("status", "UNKNOWN"))
    verified = status == "SUCCESSFUL" and not mismatches
    if verified:
        next_step = "Transaction verified. Safe to continue the business flow."
    elif mismatches:
        next_step = "Do not deliver. Inspect mismatches and the MTN transaction record."
    else:
        next_step = "Do not deliver yet. Wait for SUCCESSFUL and verify again."
    return {
        **transaction,
        "verified": verified,
        "checks": checks,
        "mismatches": mismatches,
        "expected": {
            "amount": str(amount),
            "currency": expected_currency,
            "external_id": external_id,
        },
        "next_step": next_step,
    }


@server.tool(
    description="List transactions created in this demo process. Unavailable in live mode."
)
def momo_list_demo_transactions() -> list[dict[str, Any]]:
    if _mode() != "demo":
        raise RuntimeError("momo_list_demo_transactions is only available in demo mode")
    return demo.list_transactions()


def main() -> None:
    server.run()


if __name__ == "__main__":
    main()
