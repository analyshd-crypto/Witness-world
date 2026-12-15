# Paystack support payments

## Runtime states

GET /api/integrations/payments/status reports not_configured, misconfigured, or ready. With no payment secrets, support requests remain explicitly unprocessed intents. A local loopback server cannot receive Paystack webhooks and must not be used for live payment traffic.

## Production setup

1. Put TRION_PAYSTACK_SECRET_KEY, TRION_PAYSTACK_WEBHOOK_SECRET, TRION_PAYSTACK_CURRENCY, and TRION_PUBLIC_BASE_URL in the protected deployment environment. The secret key must be a Paystack test or live key, the webhook secret starts with whsec_, and the public base URL must be HTTPS on a public DNS host.
2. In the matching Paystack test/live dashboard, set the webhook URL to https://<host>/api/integrations/payments/paystack/webhook and subscribe to charge.success.
3. Keep TLS termination, backups, database credentials and process supervision outside the loopback development setup. Never put provider credentials in React, SDK code, source control, logs or a browser request.
4. Verify /api/health and the authenticated /api/integrations/payments/status endpoint after deployment. The latter reports only provider readiness, currency and the proposed percentage split.

The public callback is /payments/return. It contains only an opaque payment reference. The React app calls the server return endpoint, which re-verifies the transaction; SameSite-strict session cookies are not needed on the provider redirect.

## Creator and supporter flow

- A creator signs in with a verified email, loads supported bank names from GET /api/payments/banks?currency=NGN, resolves the account with POST /api/payments/accounts/resolve, checks the returned account name, and confirms it using POST /api/payments/accounts.
- Bank account numbers are sent to Paystack for resolution and subaccount creation. Witness World stores only the provider subaccount code, currency and last four account-number digits. The returned full account name is shown only during confirmation and is not persisted.
- A supporter submits an idempotent support request to POST /api/creations/{creation_id}/support. The API opens Paystack's hosted checkout, validates its HTTPS checkout host, and stores the reference/URL. It never accepts card details.
- A signed webhook or the browser return triggers a server-to-server transaction verification. Settlement requires the exact known reference, successful provider status, exact minor-unit amount and currency, valid transaction ID, and a reported integer provider fee.
- A single database transaction records one immutable ledger row, one provider transaction ID, the provider fee, the 85/15 gross allocation, the four commons accounting buckets, the creation total, the audit event and a creator notification. Unique constraints and an append-only provider-event log make retries safe.

Paystack subaccounts use percentage_charge: 15, which routes 15% to the platform account and the balance to the creator subaccount. Paystack documents that the main account bears transaction fees by default, so initialization explicitly uses bearer: account. The settlement ledger records those fees separately; commons_net_after_provider_fees_cents is the platform's gross commons share less provider fees. This integration does not initiate transfers for the 40/30/20/10 commons accounting categories.

## Security and operations

The webhook verifier reads the exact raw bytes, validates the timestamped Paystack-Signature HMAC-SHA512 (t=..., one or more v1=whk_id:hex values), enforces a 300-second clock window and uses constant-time comparison. It ignores unknown signature-header fields and rejects malformed timestamps/signatures. A valid event is then checked against Paystack's transaction verification endpoint; webhook JSON by itself cannot settle a payment.

Provider calls use a fixed HTTPS API origin, certificate verification, an eight-second timeout, no redirects and a one-megabyte response cap. Support, bank lookup, account resolution and return-verification calls have a per-IP budget. The database stores no raw webhook body, card information, full bank account number or full resolved account name.

The immutable ledger currently models successful gross support and provider fees. Refunds, disputes, chargebacks, failed transfers, account replacement and payout reversals need additional reconciliation workflows before treating the system as a complete financial operations platform. The current local server has no Paystack credentials and makes no external payment calls.

## Provider references

- [Paystack split payments](https://paystack.com/docs/payments/split-payments/) documents subaccount creation, percentage_charge semantics, initializing a split with subaccount, and which account bears provider fees.
- [Paystack webhook signatures](https://paystack.com/docs/payments/webhooks/) documents raw-body HMAC validation, timestamp windows, key IDs and multiple signatures during key rotation.
- [Paystack transaction API](https://paystack.com/docs/api/transaction/) documents initializing and verifying the transaction reference and the verified amount, currency, status, transaction ID and fee.
