import time

from django.core.management.base import BaseCommand

from runtime.ide import reap_idle_sessions
from tenancy.connection import ensure_tenant_connection
from tenancy.context import clear_current_tenant, set_current_tenant
from tenancy.provisioning import iter_active_tenants
from django.conf import settings


class Command(BaseCommand):
    help = "Stop idle per-UDF code-server sessions"

    def add_arguments(self, parser):
        parser.add_argument("--loop", action="store_true")
        parser.add_argument("--interval", type=float, default=60.0)
        parser.add_argument("--idle-minutes", type=int, default=None)

    def handle(self, *args, **options):
        idle = options["idle_minutes"]

        def once() -> int:
            if getattr(settings, "MULTI_TENANT", False):
                total = 0
                for tenant in iter_active_tenants():
                    ensure_tenant_connection(tenant)
                    set_current_tenant(tenant)
                    try:
                        total += reap_idle_sessions(idle_minutes=idle)
                    finally:
                        clear_current_tenant()
                return total
            return reap_idle_sessions(idle_minutes=idle)

        if options["loop"]:
            self.stdout.write("IDE reaper started")
            while True:
                n = once()
                if n:
                    self.stdout.write(f"Reaped {n} session(s)")
                time.sleep(options["interval"])
        else:
            n = once()
            self.stdout.write(f"Reaped {n} session(s)")
