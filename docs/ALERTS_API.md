# Signal alert API and webhooks (#155)

Two ways for an agent to receive audited signals: **pull** with a read-only API, or **push** with a
signed webhook. Both use the same rules, so they always agree.

## What counts as an alert

- **Fresh only.** A signal is delivered only if its `signal_date` is at most one session behind the
  index's latest stored session. Backfills and rebuilds insert old signals with new ids, so they
  never alert. Pull clients can opt in with `include_backfill=true`; webhooks never replay history,
  and `python -m app.signals backfill` never triggers a delivery.
- **Edge gate (#186).** Every alert has `edge_status`: `edge`, `no_edge` or `unproven`
  (measured at the 20-bar horizon). `no_edge` signals are excluded unless the client passes
  `include_experimental=true` (webhooks: `include_experimental` filter), an explicit
  `edge_status` / `edge_statuses` filter, or `actionable_only=true` (which filters to 20-bar
  per-market `edge` + `profitable` signals and does not apply the default hiding of pooled
  `no_edge`, while still honoring an explicit `edge_status` / `edge_statuses` filter). The
  legacy `edge_status` comes from the strategy's 20-bar bucket stats (`app.signals.edge`); it
  stays `unproven` until stats with baseline-excess CIs exist (rebuilt after each sync).
- **Audit.** Each alert carries the strategy's `audit` stats (`n`, `win_rate`, `expectancy_pct`,
  `baseline_excess_pct`, `low_sample`). `low_sample` means fewer than 30 resolved outcomes: read it
  as anecdotal.
- **Market-wide move (#354).** Each alert has `same_day_count`, `same_day_share` (0 to 1) and
  `market_wide` (5% or more of the market and at least 10 tickers with the same detector and
  direction that day). Alerts with `market_wide=true` are one event more than separate ones; group
  them by `rating_market`, `detector_id`, `direction` and `signal_date`. Information only: it never
  filters an alert. Definition: [API_CONTRACT.md](../API_CONTRACT.md), `GET /signals/confluence`.

## Pull: `GET /api/v1/alerts/signals`

```
curl -H "Authorization: Bearer $STOCKHUB_API_KEY" \
  "https://<host>/api/v1/alerts/signals?since=0&index_code=JCI&limit=50"
```

| Parameter | Default | Meaning |
|---|---|---|
| `since` | `0` | Cursor: only `event_id > since`. Store `next_cursor` and send it next time. |
| `index_code`, `detector_id` | none | Filters. |
| `edge_status` | none | Only this status (overrides `include_experimental`). |
| `include_experimental` | `false` | Also return `no_edge`. |
| `include_backfill` | `false` | Also return signals older than latest session - 1. |
| `actionable_only` | `false` | Only return 20-bar per-market `edge` + `profitable` (`actionable`) signals (#351). Bypasses the default hiding of pooled `no_edge`; an explicit `edge_status` filter still applies. |
| `limit` | `50` | 1 to 200. |

Response: `{"items": [...], "next_cursor": <int|null>}`. `next_cursor` is the highest id examined,
even if every row was filtered out, so a client always advances. `null` means nothing newer.

Errors: `401` missing, wrong or revoked key (`WWW-Authenticate: Bearer`); `403` key lacks the
`signals:read` scope; `429` rate limited, with `Retry-After` seconds.

### Keys and rate limit

- Keys look like `shk_...` (32 random bytes). Only a SHA-256 hash and a 12-character lookup prefix
  are stored; the key is shown once, at creation. Lookups compare hashes with
  `hmac.compare_digest`. One scope exists: `signals:read`.
- `last_used_at` is written at most once a minute per key.
- Rate limit: 60 requests per minute per key (`ALERT_RATE_LIMIT_PER_MINUTE`), a token bucket held
  **in the process**. It assumes a single uvicorn worker (as deployed). With more than one worker
  each worker would allow the full rate; move the counter to PostgreSQL before scaling out.

## Push: signed webhooks

A subscription is a URL, the **name** of an environment variable holding the signing secret
(`secret_ref`, which must match `STOCKHUB_WEBHOOK_[A-Z0-9_]{1,46}` so it can never name an unrelated variable such as `POSTGRES_PASSWORD`), and filters (`index_codes`, `detector_ids`, `edge_statuses`,
`include_experimental`, `actionable_only`). The database never holds the secret, and logs never print it or any
signature.

Request: `POST` with a JSON body

```json
{"type": "signal.created", "delivery_id": 12, "sent_at": "2026-12-10T11:00:00+00:00",
 "alert": {"event_id": 91, "symbol": "BBCA", "index_code": "JCI", "...": "same as the pull API"}}
```

Headers: `X-StockHub-Timestamp` (unix seconds), `X-StockHub-Event-Id`, `X-StockHub-Delivery-Id`,
`X-StockHub-Signature: sha256=<hex>` where the HMAC-SHA256 key is the secret and the message is
`"<timestamp>.<raw body>"`. Reply with any `2xx` to acknowledge; anything else is retried.

### Verify (Python receiver)

```python
import hashlib, hmac, time

def verify(secret: str, headers: dict, raw_body: bytes, tolerance: int = 300) -> bool:
    ts = headers["X-StockHub-Timestamp"]
    if abs(time.time() - int(ts)) > tolerance:          # 5-minute replay window
        return False
    expected = "sha256=" + hmac.new(
        secret.encode(), ts.encode() + b"." + raw_body, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, headers["X-StockHub-Signature"])
```

Also de-duplicate on `X-StockHub-Delivery-Id`: a delivery can arrive twice if your `2xx` is lost.

### Delivery rules

- After each completed sync, `app.sync` queues fresh alerts and makes **one** attempt per pending
  delivery (5 s timeout, about 60 s total budget), so the heavy-job lock is never held for long.
  Failures wait (5 min, 30 min, 2 h, 12 h) and are retried by the next sync run, up to 5 attempts,
  then marked `failed`. `python -m app.alerts deliver` makes a manual pass. No new timer.
- A failed or slow webhook never fails the sync.
- **SSRF guard.** `https` only, no credentials in the URL, no redirects, response body capped. The
  hostname is resolved once; if ANY address is private, loopback, link-local, CGNAT, multicast or
  reserved the URL is rejected. The connection then goes to that exact vetted IP (TLS still
  verifies the hostname), so DNS rebinding cannot swap the address. URLs are validated when a
  subscription is created and again on every delivery. By default receivers on a private LAN are
  therefore not supported; use a public https endpoint.
- **LAN receivers (opt-in).** Set `ALERT_WEBHOOK_ALLOWED_TARGETS` (comma separated, default empty,
  in `/opt/stockhub/alerts.env`) to exact hostnames or IP addresses, for example
  `hooks.lan,192.168.100.54`. No wildcards, CIDR ranges, ports or URLs (the setting is rejected at
  startup). Only a URL whose host is listed exactly may resolve to a private LAN address. Loopback,
  link-local (including 169.254.169.254), cloud metadata, unspecified, multicast and reserved
  addresses stay blocked even when listed, and if any resolved address is one of those the URL is
  rejected. IP pinning, `https` only, no redirects and the response cap are unchanged.

## Administration (CLI, run inside the backend container)

```
python -m app.alerts keys create --name openbot      # prints the key ONCE: store it in the Vault
python -m app.alerts keys list
python -m app.alerts keys revoke --name openbot
python -m app.alerts subs add --name hook --url https://example.com/in \
    --secret-ref STOCKHUB_WEBHOOK_HOOK --index JCI [--actionable-only]
python -m app.alerts subs list | disable --name hook | enable --name hook
python -m app.alerts deliver
```

A new subscription starts at the newest event: it never replays history. The secret goes in the
backend `.env` on CT 202 (or the OpenBot Vault), never in git or chat. Running these commands on
CT 202 and setting the secret is a host action for Elymas.
