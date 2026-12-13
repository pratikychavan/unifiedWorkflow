import time

from django.core.management.base import BaseCommand

from runtime.services import process_pending_jobs
from tenancy.connection import ensure_tenant_connection
from tenancy.context import clear_current_tenant, set_current_tenant
from tenancy.provisioning import iter_active_tenants


def process_all_tenants(limit: int = 10) -> int:
    total = 0
    for tenant in iter_active_tenants():
        ensure_tenant_connection(tenant)
        set_current_tenant(tenant)
        try:
            total += process_pending_jobs(limit=limit)
        finally:
            clear_current_tenant()
    return total


class Command(BaseCommand):
    help = "Claim and execute pending UDF runtime jobs across tenants"

    def add_arguments(self, parser):
        parser.add_argument("--loop", action="store_true")
        parser.add_argument("--interval", type=float, default=1.0)
        parser.add_argument("--limit", type=int, default=10)

    def handle(self, *args, **options):
        if options["loop"]:
            self.stdout.write("Runtime worker started (multi-tenant)")
            while True:
                n = process_all_tenants(limit=options["limit"])
                if n:
                    self.stdout.write(f"Completed {n} job(s)")
                time.sleep(options["interval"])
        else:
            n = process_all_tenants(limit=options["limit"])
            self.stdout.write(f"Completed {n} job(s)")
