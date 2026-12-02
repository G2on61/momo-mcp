---
name: momo-mcp
description: Use when the user asks to test MTN Mobile Money, create a MoMo sandbox collection, check a MoMo transaction status, inspect a MoMo balance, or verify whether a mobile money number is active. Defaults to a safe demo mode with no real money.
---

# MTN Mobile Money sandbox with `momo-mcp`

Use the `momo-mcp` tools when the user wants to exercise MTN MoMo flows.

## Safety rules

1. Assume demo mode unless the user explicitly configured live credentials.
2. Never claim a payment succeeded. Report the exact `status` returned by a tool.
3. Always keep and show the `reference_id`.
4. Do not retry a collection request with a new reference id to "make it work".
   First read the status of the existing reference id.
5. Never ask for or print `MOMO_SUBSCRIPTION_KEY`, `MOMO_API_USER` or
   `MOMO_API_KEY`.

## Typical flow

1. Call `momo_get_config` to see whether the server is in demo or live mode.
2. Call `momo_list_products` if the user is unsure which product they need.
3. For a collection:
   - call `momo_request_collection` with amount, currency, external_id and
     payer MSISDN;
   - keep the returned `reference_id`;
   - call `momo_get_transaction_status` with that reference id.
4. For balances, call `momo_get_balance`.
5. For number validation, call `momo_check_msisdn`.

## Example

User: "Create a 100 EUR sandbox collection for +237650000000 and check it."

```json
{
  "amount": "100.00",
  "currency": "EUR",
  "external_id": "invoice-2026-001",
  "payer_msisdn": "+237650000000",
  "payer_message": "Test payment",
  "payee_note": "Sandbox collection"
}
```

Then read the returned `reference_id` with `momo_get_transaction_status`.

## Failure handling

- If a tool says the reference id is unknown, do not invent a status. Create a
  new request only if the user asks.
- If live mode reports missing credentials, explain which environment variables
  are missing without printing any values.
- If the API returns an error, show the error and the reference id, and stop.
