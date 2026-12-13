import time

from django.core.management.base import BaseCommand

from common.outbox import process_pending


class Command(BaseCommand):
    help = "Process transactional outbox messages"

    def add_arguments(self, parser):
        parser.add_argument("--loop", action="store_true", help="Run continuously")
        parser.add_argument("--interval", type=float, default=2.0)
        parser.add_argument("--limit", type=int, default=50)

    def handle(self, *args, **options):
        if options["loop"]:
            self.stdout.write("Outbox worker started")
            while True:
                n = process_pending(limit=options["limit"])
                if n:
                    self.stdout.write(f"Processed {n} message(s)")
                time.sleep(options["interval"])
        else:
            n = process_pending(limit=options["limit"])
            self.stdout.write(f"Processed {n} message(s)")
