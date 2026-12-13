"""Create the shared Postgres database if an old volume still lacks it."""

from __future__ import annotations

import time

from django.conf import settings
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Ensure POSTGRES_DB / shared database exists (safe for reused Docker volumes)"

    def add_arguments(self, parser):
        parser.add_argument("--retries", type=int, default=30)
        parser.add_argument("--delay", type=float, default=1.0)

    def handle(self, *args, **options):
        shared = settings.DATABASES.get("shared") or settings.DATABASES["default"]
        engine = shared.get("ENGINE", "")
        if "postgresql" not in engine:
            self.stdout.write("Not Postgres — nothing to ensure.")
            return

        target = shared["NAME"]
        if not target.replace("_", "").isalnum():
            raise SystemExit(f"Refusing unsafe database name: {target!r}")

        user = shared.get("USER") or "governance"
        password = shared.get("PASSWORD") or ""
        host = shared.get("HOST") or "localhost"
        port = str(shared.get("PORT") or "5432")

        import psycopg

        last_err = None
        for attempt in range(1, options["retries"] + 1):
            try:
                with psycopg.connect(
                    dbname="postgres",
                    user=user,
                    password=password,
                    host=host,
                    port=port,
                    autocommit=True,
                ) as conn:
                    with conn.cursor() as cur:
                        cur.execute(
                            "SELECT 1 FROM pg_database WHERE datname = %s", [target]
                        )
                        if cur.fetchone():
                            self.stdout.write(
                                self.style.SUCCESS(f"Database '{target}' already exists")
                            )
                        else:
                            cur.execute(f'CREATE DATABASE "{target}"')
                            self.stdout.write(
                                self.style.SUCCESS(f"Created database '{target}'")
                            )
                return
            except Exception as exc:  # noqa: BLE001
                last_err = exc
                self.stdout.write(
                    f"Waiting for Postgres ({attempt}/{options['retries']}): {exc}"
                )
                time.sleep(options["delay"])

        raise SystemExit(f"Could not ensure database '{target}': {last_err}")
