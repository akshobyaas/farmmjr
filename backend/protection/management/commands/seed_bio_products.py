from django.core.management.base import BaseCommand

from protection.catalogue import seed_bio_products


class Command(BaseCommand):
    help = "Create or update the cited biological product catalogue."

    def handle(self, *args, **options):
        seed_bio_products(self.stdout)
