"""Alert administration CLI.

    uv run python -m app.alerts keys create --name agent-1   # prints the key ONCE
    uv run python -m app.alerts keys list | revoke --name agent-1
    uv run python -m app.alerts subs add --name hook --url https://... --secret-ref HOOK_SECRET
        [--index JCI ...] [--detector ID ...] [--edge-status edge ...] [--include-experimental]
    uv run python -m app.alerts subs list | disable --name hook | enable --name hook
    uv run python -m app.alerts deliver [--budget SECONDS]   # manual enqueue + retry pass

The webhook signing secret is read from the environment variable named by --secret-ref and is
never stored or printed. Exit codes: 0 ok, 1 error/not found, 2 invalid input.
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence
from datetime import datetime, timezone

from sqlalchemy import func, select


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m app.alerts", description="StockHub alerts admin")
    sub = p.add_subparsers(dest="group", required=True)

    keys = sub.add_parser("keys", help="API keys").add_subparsers(dest="action", required=True)
    create = keys.add_parser("create")
    create.add_argument("--name", required=True)
    keys.add_parser("list")
    revoke = keys.add_parser("revoke")
    revoke.add_argument("--name", required=True)

    subs = sub.add_parser("subs", help="webhook subscriptions").add_subparsers(
        dest="action", required=True
    )
    add = subs.add_parser("add")
    add.add_argument("--name", required=True)
    add.add_argument("--url", required=True)
    add.add_argument("--secret-ref", required=True, help="NAME of the env var holding the secret")
    add.add_argument("--index", action="append", dest="index_codes")
    add.add_argument("--detector", action="append", dest="detector_ids")
    add.add_argument(
        "--edge-status",
        action="append",
        dest="edge_statuses",
        choices=["edge", "no_edge", "unproven"],
    )
    add.add_argument("--include-experimental", action="store_true")
    add.add_argument(
        "--actionable-only",
        action="store_true",
        help="only deliver actionable (20-bar edge + profitable) signals (#351)",
    )
    subs.add_parser("list")
    for action in ("disable", "enable"):
        subs.add_parser(action).add_argument("--name", required=True)

    deliver = sub.add_parser("deliver", help="enqueue fresh alerts and make one delivery pass")
    deliver.add_argument("--budget", type=float, default=None, help="time budget in seconds")
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )

    from app.alerts.delivery import SECRET_REF_PATTERN, deliver_pending, enqueue_new_alerts
    from app.alerts.security import generate_api_key
    from app.alerts.ssrf import UnsafeUrlError, vet_url
    from app.db.database import SessionLocal
    from app.models import ApiKey, SignalEvent, WebhookSubscription

    with SessionLocal() as db:
        if args.group == "keys":
            if args.action == "create":
                if db.execute(select(ApiKey).where(ApiKey.name == args.name)).first():
                    print(f"error: a key named {args.name!r} already exists", file=sys.stderr)
                    return 2
                key, prefix, digest = generate_api_key()
                db.add(ApiKey(name=args.name, key_prefix=prefix, key_hash=digest))
                db.commit()
                print(f"created key {args.name!r}; shown once, store it in the OpenBot Vault:")
                print(key)
                return 0
            if args.action == "list":
                for k in db.execute(select(ApiKey).order_by(ApiKey.id)).scalars():
                    state = "revoked" if k.revoked_at else "active"
                    print(f"{k.name} prefix={k.key_prefix} {state} last_used={k.last_used_at}")
                return 0
            key_row = db.execute(
                select(ApiKey).where(ApiKey.name == args.name)
            ).scalar_one_or_none()
            if key_row is None:
                print("error: no such key", file=sys.stderr)
                return 1
            key_row.revoked_at = key_row.revoked_at or datetime.now(timezone.utc)
            db.commit()
            print(f"revoked {args.name!r}")
            return 0

        if args.group == "subs":
            if args.action == "add":
                if not SECRET_REF_PATTERN.fullmatch(args.secret_ref):
                    print(
                        "error: --secret-ref must match STOCKHUB_WEBHOOK_[A-Z0-9_]{1,46}",
                        file=sys.stderr,
                    )
                    return 2
                try:
                    vet_url(args.url)
                except UnsafeUrlError as exc:
                    print(f"error: {exc}", file=sys.stderr)
                    return 2
                filters = {
                    "index_codes": args.index_codes or [],
                    "detector_ids": args.detector_ids or [],
                    "edge_statuses": args.edge_statuses or [],
                    "include_experimental": args.include_experimental,
                    "actionable_only": args.actionable_only,
                }
                # Start at the newest event: a new subscription never replays history.
                head = db.execute(select(func.coalesce(func.max(SignalEvent.id), 0))).scalar_one()
                db.add(
                    WebhookSubscription(
                        name=args.name,
                        url=args.url,
                        secret_ref=args.secret_ref,
                        filters=filters,
                        cursor_event_id=head,
                    )
                )
                db.commit()
                print(f"added subscription {args.name!r}; set {args.secret_ref} in the backend env")
                return 0
            if args.action == "list":
                for s in db.execute(
                    select(WebhookSubscription).order_by(WebhookSubscription.id)
                ).scalars():
                    print(
                        f"{s.name} active={s.active} url={s.url} secret_ref={s.secret_ref} "
                        f"cursor={s.cursor_event_id}"
                    )
                return 0
            sub_row = db.execute(
                select(WebhookSubscription).where(WebhookSubscription.name == args.name)
            ).scalar_one_or_none()
            if sub_row is None:
                print("error: no such subscription", file=sys.stderr)
                return 1
            sub_row.active = args.action == "enable"
            db.commit()
            print(f"{args.action}d {args.name!r}")
            return 0

        queued = enqueue_new_alerts(db)
        stats = deliver_pending(db, budget_seconds=args.budget)
        print(
            f"enqueued={queued} attempted={stats.attempted} delivered={stats.delivered} "
            f"retry_scheduled={stats.retry_scheduled} failed={stats.failed_permanently} "
            f"skipped_budget={stats.skipped_budget}"
        )
        return 0


if __name__ == "__main__":
    sys.exit(main())
