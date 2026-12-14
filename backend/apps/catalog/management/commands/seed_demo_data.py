"""
Idempotent management command to seed curated demo categories and hardware products.
Safe to run repeatedly on fresh cloud deployments (`AUTO_SEED_DEMO_DATA=True`).
"""
from decimal import Decimal
from django.core.management.base import BaseCommand

from apps.catalog.models import Category, Product, ProductImage


DEMO_CATEGORIES = [
    ("Mechanical Keyboards", "Custom hot-swappable mechanical keyboards for developers."),
    ("Precision Mice", "Ultra-lightweight ergonomic wireless mice."),
    ("4K Monitors", "Color-accurate IPS and OLED studio displays."),
    ("Studio Audio", "Noise-cancelling headphones and DAC amplifiers."),
]

DEMO_PRODUCTS = [
    {
        "category": "Mechanical Keyboards",
        "name": "Keychron Q1 Pro Wireless",
        "sku": "NV-KB-101",
        "base_price": Decimal("199.00"),
        "discount_price": Decimal("179.00"),
        "stock_quantity": 25,
        "is_featured": True,
        "description": "CNC machined aluminum 75% QMK/VIA wireless mechanical keyboard with tactile switches.",
        "attributes": {"brand": "Keychron", "switch": "Banana Tactile", "layout": "75%", "connectivity": "Bluetooth 5.1 / USB-C"},
        "image_url": "https://images.unsplash.com/photo-1595225476474-87563907a212?auto=format&fit=crop&w=900&q=80",
    },
    {
        "category": "Mechanical Keyboards",
        "name": "NovaType 65 Low-Profile",
        "sku": "NV-KB-102",
        "base_price": Decimal("149.00"),
        "discount_price": None,
        "stock_quantity": 18,
        "is_featured": False,
        "description": "Ultra-slim 65% anodized frame mechanical keyboard built for portable engineering setups.",
        "attributes": {"brand": "NovaCart", "switch": "Linear Red", "layout": "65%", "connectivity": "USB-C / 2.4GHz"},
        "image_url": "https://images.unsplash.com/photo-1618384887929-16ec33fab9ef?auto=format&fit=crop&w=900&q=80",
    },
    {
        "category": "Precision Mice",
        "name": "MX Master 3S Developer Edition",
        "sku": "NV-MS-201",
        "base_price": Decimal("119.00"),
        "discount_price": Decimal("99.00"),
        "stock_quantity": 40,
        "is_featured": True,
        "description": "8000 DPI quiet-click ergonomic mouse with MagSpeed electromagnetic scroll wheel.",
        "attributes": {"brand": "Logitech", "dpi": "8000", "connectivity": "Logi Bolt / Bluetooth"},
        "image_url": "https://images.unsplash.com/photo-1527864550417-7fd91fc51a46?auto=format&fit=crop&w=900&q=80",
    },
    {
        "category": "Precision Mice",
        "name": "AeroGlide Pro Superlight",
        "sku": "NV-MS-202",
        "base_price": Decimal("139.00"),
        "discount_price": Decimal("124.00"),
        "stock_quantity": 15,
        "is_featured": False,
        "description": "58g esports-grade optical sensor wireless mouse with 70-hour battery life.",
        "attributes": {"brand": "NovaCart", "weight": "58g", "dpi": "26000"},
        "image_url": "https://images.unsplash.com/photo-1615663245857-ac93bb7c39e7?auto=format&fit=crop&w=900&q=80",
    },
    {
        "category": "4K Monitors",
        "name": "Dell UltraSharp 27 4K USB-C Hub",
        "sku": "NV-MN-301",
        "base_price": Decimal("649.00"),
        "discount_price": Decimal("589.00"),
        "stock_quantity": 12,
        "is_featured": True,
        "description": "IPS Black 4K display with 90W USB-C power delivery, 98% DCI-P3 color accuracy, and built-in KVM.",
        "attributes": {"brand": "Dell", "resolution": "3840x2160", "panel": "IPS Black", "power_delivery": "90W"},
        "image_url": "https://images.unsplash.com/photo-1527443224154-c4a3942d3acf?auto=format&fit=crop&w=900&q=80",
    },
    {
        "category": "4K Monitors",
        "name": "StudioView 34 Curved Ultrawide",
        "sku": "NV-MN-302",
        "base_price": Decimal("799.00"),
        "discount_price": None,
        "stock_quantity": 8,
        "is_featured": False,
        "description": "34-inch WQHD curved monitor designed for side-by-side IDE, terminal, and browser workflows.",
        "attributes": {"brand": "NovaCart", "resolution": "3440x1440", "refresh_rate": "144Hz"},
        "image_url": "https://images.unsplash.com/photo-1586210579191-33b45e38fa2c?auto=format&fit=crop&w=900&q=80",
    },
    {
        "category": "Studio Audio",
        "name": "Sony WH-1000XM5 ANC Headphones",
        "sku": "NV-AU-401",
        "base_price": Decimal("399.00"),
        "discount_price": Decimal("349.00"),
        "stock_quantity": 22,
        "is_featured": True,
        "description": "Industry-leading multi-microphone active noise cancellation with 30-hour battery life.",
        "attributes": {"brand": "Sony", "anc": "Yes", "battery": "30h", "multipoint": "Yes"},
        "image_url": "https://images.unsplash.com/photo-1505740420928-5e560c06d30e?auto=format&fit=crop&w=900&q=80",
    },
    {
        "category": "Studio Audio",
        "name": "NovaDAC Desktop Headphone Amp",
        "sku": "NV-AU-402",
        "base_price": Decimal("189.00"),
        "discount_price": Decimal("159.00"),
        "stock_quantity": 14,
        "is_featured": False,
        "description": "32-bit/384kHz Hi-Res USB-C DAC and balanced headphone amplifier for crisp studio monitoring.",
        "attributes": {"brand": "NovaCart", "dac": "32-bit/384kHz", "output": "4.4mm Balanced + 6.35mm"},
        "image_url": "https://images.unsplash.com/photo-1546435770-a3e426bf472b?auto=format&fit=crop&w=900&q=80",
    },
]


class Command(BaseCommand):
    help = "Seeds idempotent demo categories and hardware products for fresh deployments."

    def handle(self, *args, **options):
        cat_map = {}
        created_cats = 0
        for name, desc in DEMO_CATEGORIES:
            cat, created = Category.objects.get_or_create(
                name=name,
                defaults={"description": desc, "is_active": True},
            )
            cat_map[name] = cat
            if created:
                created_cats += 1

        created_prods = 0
        for item in DEMO_PRODUCTS:
            if Product.objects.filter(sku=item["sku"]).exists():
                continue
            product = Product.objects.create(
                category=cat_map[item["category"]],
                name=item["name"],
                sku=item["sku"],
                base_price=item["base_price"],
                discount_price=item["discount_price"],
                stock_quantity=item["stock_quantity"],
                is_featured=item["is_featured"],
                description=item["description"],
                attributes=item["attributes"],
            )
            ProductImage.objects.create(
                product=product,
                image_url=item["image_url"],
                alt_text=product.name,
                is_primary=True,
            )
            created_prods += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Demo seed complete: {created_cats} new categories, {created_prods} new products."
            )
        )
