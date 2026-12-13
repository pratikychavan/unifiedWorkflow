import time

from django.core.management.base import BaseCommand

from common.outbox import process_pending
from tenancy.connection import ensure_tenant_connection
from tenancy.context import clear_current_tenant, set_current_tenant
from tenancy.provisioning import iter_active_tenants


def process_all_tenants(limit: int = 50) -> int:
    total = 0
    for tenant in iter_active_tenants():
        ensure_tenant_connection(tenant)
        set_current_tenant(tenant)
        try:
            total += process_pending(limit=limit)
        finally:
            clear_current_tenant()
    return total


class Command(BaseCommand):
    help = "Process transactional outbox messages across all active tenants"

    def add_arguments(self, parser):
        parser.add_argument("--loop", action="store_true", help="Run continuously")
        parser.add_argument("--interval", type=float, default=2.0)
        parser.add_argument("--limit", type=int, default=50)

    def handle(self, *args, **options):
        if options["loop"]:
            self.stdout.write("Outbox worker started (multi-tenant)")
            while True:
                n = process_all_tenants(limit=options["limit"])
                if n:
                    self.stdout.write(f"Processed {n} message(s)")
                time.sleep(options["interval"])
        else:
            n = process_all_tenants(limit=options["limit"])
            self.stdout.write(f"Processed {n} message(s)")
