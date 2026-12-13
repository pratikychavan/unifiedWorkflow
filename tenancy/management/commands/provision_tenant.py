from django.core.management.base import BaseCommand, CommandError

from tenancy.provisioning import provision_tenant


class Command(BaseCommand):
    help = "Create a tenant database on the shared Postgres instance and migrate it"

    def add_arguments(self, parser):
        parser.add_argument("--slug", required=True, help="Tenant slug (e.g. demo)")
        parser.add_argument("--name", default="", help="Display name")
        parser.add_argument(
            "--domain",
            default="",
            help="Hostname for tenant routing (default: <slug>.localhost)",
        )
        parser.add_argument(
            "--seed",
            action="store_true",
            help="Run seed_demo inside the new tenant database",
        )

    def handle(self, *args, **options):
        try:
            tenant = provision_tenant(
                slug=options["slug"],
                name=options["name"],
                domain=options["domain"],
                seed=options["seed"],
            )
        except Exception as exc:  # noqa: BLE001
            raise CommandError(str(exc)) from exc
        self.stdout.write(
            self.style.SUCCESS(
                f"Tenant '{tenant.slug}' ready (db={tenant.db_name}, status={tenant.status})"
            )
        )
