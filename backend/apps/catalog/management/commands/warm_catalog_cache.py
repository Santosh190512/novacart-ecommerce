from django.core.management.base import BaseCommand

from apps.catalog.tasks import warm_catalog_cache


class Command(BaseCommand):
    help = "Proactively warms hot catalog keys (categories, featured list, top products) in Redis."

    def add_arguments(self, parser):
        parser.add_argument(
            "--limit",
            type=int,
            default=20,
            help="Number of hot product detail pages to pre-warm (default: 20).",
        )

    def handle(self, *args, **options):
        result = warm_catalog_cache(product_limit=options["limit"])
        self.stdout.write(
            self.style.SUCCESS(
                f"Catalog cache warmed successfully: {result['warmed_count']} keys "
                f"({result['products_warmed']} product details)."
            )
        )
