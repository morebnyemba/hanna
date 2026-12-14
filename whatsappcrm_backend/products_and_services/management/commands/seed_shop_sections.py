"""
Create the root categories that define the storefront's sections
(Solar, Appliances, Phones, Starlink, Tech, Furniture). Idempotent.

    python manage.py seed_shop_sections            # create missing sections
    python manage.py seed_shop_sections --dry-run  # show what would happen

The admin panel's Product Categories page offers the same via a button.
"""
from django.core.management.base import BaseCommand
from django.db import transaction

from products_and_services.sections import ensure_section_categories


class Command(BaseCommand):
    help = "Create the top-level shop section categories (Solar, Appliances, Phones, ...)."

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true', help="Report only; write nothing.")

    def handle(self, *args, dry_run=False, **options):
        with transaction.atomic():
            report = ensure_section_categories(dry_run=dry_run)
        prefix = '[dry-run] ' if dry_run else ''
        for row in report:
            line = f"{prefix}{row['name']} ({row['key']}): {row['status']}"
            if row['detail']:
                line += f" — {row['detail']}"
            style = {'created': self.style.SUCCESS, 'nested': self.style.WARNING}.get(row['status'], str)
            self.stdout.write(style(line))
