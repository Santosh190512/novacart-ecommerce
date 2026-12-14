"""
NovaCart Database & Query Optimization Benchmark Script.
Generates reproducible measurements, EXPLAIN ANALYZE execution plans,
N+1 query comparisons, and index performance evaluations.
"""
import os
import sys
import time
import django

# Set up Django environment
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")
django.setup()

from decimal import Decimal
from django.db import connection, reset_queries
from django.test.utils import CaptureQueriesContext
from apps.catalog.models import Category, Product, ProductImage


def print_header(title):
    print("\n" + "=" * 70)
    print(f" {title}")
    print("=" * 70)


def seed_benchmark_data(num_products=5000):
    """Seeds categories, products, and images for realistic performance benchmarking."""
    existing_count = Product.objects.count()
    if existing_count >= num_products:
        print(f"Database already has {existing_count} products. Skipping seeding.")
        return

    print(f"Seeding database with realistic catalog data (~{num_products} products)...")
    start_time = time.perf_counter()

    # 1. Create Categories
    categories = []
    cat_names = [
        "Mechanical Keyboards", "Ergonomic Keyboards", "Gaming Mice",
        "Wireless Mice", "Monitors", "Audio Hardware",
        "Microphones", "Headphones", "Desk Mats", "Keycaps"
    ]
    for name in cat_names:
        cat, _ = Category.objects.get_or_create(
            name=name,
            defaults={"description": f"High quality {name.lower()} for engineers."}
        )
        categories.append(cat)

    # 2. Bulk create Products
    products_to_create = []
    for i in range(existing_count + 1, num_products + 1):
        cat = categories[i % len(categories)]
        is_featured = (i % 10 == 0)
        is_active = True
        base_price = Decimal(str(20 + (i % 500) * 1.5))
        discount_price = Decimal(str(base_price - Decimal("10.00"))) if (i % 4 == 0) else None

        products_to_create.append(
            Product(
                category=cat,
                name=f"Pro Hardware Item {i}",
                slug=f"pro-hardware-item-{i}",
                sku=f"SKU-PRO-{i:06d}",
                description=f"Professional engineering grade equipment unit number {i}.",
                base_price=base_price,
                discount_price=discount_price,
                stock_quantity=(i % 100),
                attributes={"brand": "NovaCart", "warranty": "2 years", "weight_g": 200 + (i % 800)},
                is_active=is_active,
                is_featured=is_featured,
            )
        )

    Product.objects.bulk_create(products_to_create, batch_size=1000)
    print(f"Created {len(products_to_create)} products.")

    # 3. Bulk create Images (1 primary + 1 secondary per product for a sample)
    created_products = list(Product.objects.only("id", "slug"))
    images_to_create = []
    for prod in created_products:
        images_to_create.append(
            ProductImage(
                product=prod,
                image_url=f"https://images.unsplash.com/photo-sample-{prod.id}?w=600",
                alt_text=f"Primary view of {prod.slug}",
                is_primary=True,
                display_order=0,
            )
        )
        if prod.id % 2 == 0:
            images_to_create.append(
                ProductImage(
                    product=prod,
                    image_url=f"https://images.unsplash.com/photo-sample-{prod.id}-alt?w=600",
                    alt_text=f"Alternate view of {prod.slug}",
                    is_primary=False,
                    display_order=1,
                )
            )

    ProductImage.objects.bulk_create(images_to_create, batch_size=2000)
    elapsed = time.perf_counter() - start_time
    print(f"Seeding completed in {elapsed:.2f} seconds. Total Products: {Product.objects.count()}, Images: {ProductImage.objects.count()}")


def run_explain_analyze(sql, params=None):
    """Executes EXPLAIN (ANALYZE, BUFFERS) and returns the text plan."""
    with connection.cursor() as cursor:
        explain_sql = f"EXPLAIN (ANALYZE, BUFFERS) {sql}"
        cursor.execute(explain_sql, params or [])
        rows = cursor.fetchall()
        return "\n".join(r[0] for r in rows)


def benchmark_n_plus_one():
    """Compares naive N+1 queries vs optimized prefetch."""
    print_header("DEMONSTRATION OF N+1 QUERIES VS EAGER LOADING (select_related & prefetch_related)")

    # Warmup
    _ = list(Product.objects.filter(is_active=True)[:10])

    # 1. NAIVE (Unoptimized)
    reset_queries()
    with CaptureQueriesContext(connection) as naive_ctx:
        naive_start = time.perf_counter()
        naive_prods = list(Product.objects.filter(is_active=True)[:12])
        naive_data = []
        for p in naive_prods:
            # Each of these triggers a separate SQL query!
            cat_name = p.category.name
            imgs = list(p.images.all())
            primary = imgs[0].image_url if imgs else None
            naive_data.append({"name": p.name, "category": cat_name, "primary_image": primary})
        naive_duration = (time.perf_counter() - naive_start) * 1000

    print(f"1. Naive Access (N+1 Problem):")
    print(f"   - Products retrieved: {len(naive_prods)}")
    print(f"   - Total SQL queries executed: {len(naive_ctx)}")
    print(f"   - Wall-clock time: {naive_duration:.2f} ms")
    print(f"   - Breakdown: 1 query for products + {len(naive_prods)} queries for Category + {len(naive_prods)} queries for Images")

    # 2. OPTIMIZED (select_related + prefetch_related)
    reset_queries()
    with CaptureQueriesContext(connection) as opt_ctx:
        opt_start = time.perf_counter()
        opt_prods = list(
            Product.objects.select_related("category")
            .prefetch_related("images")
            .filter(is_active=True)[:12]
        )
        opt_data = []
        for p in opt_prods:
            # In-memory access — 0 additional queries!
            cat_name = p.category.name
            imgs = list(p.images.all())
            primary = imgs[0].image_url if imgs else None
            opt_data.append({"name": p.name, "category": cat_name, "primary_image": primary})
        opt_duration = (time.perf_counter() - opt_start) * 1000

    print(f"\n2. Optimized Access (select_related + prefetch_related):")
    print(f"   - Products retrieved: {len(opt_prods)}")
    print(f"   - Total SQL queries executed: {len(opt_ctx)} (Constant O(1) query count!)")
    print(f"   - Wall-clock time: {opt_duration:.2f} ms")
    print(f"   - Query reduction: {len(naive_ctx)} queries -> {len(opt_ctx)} queries ({(1 - len(opt_ctx)/len(naive_ctx))*100:.1f}% fewer queries!)")


def benchmark_listing_query():
    """Runs EXPLAIN ANALYZE on representative product queries."""
    print_header("POSTGRESQL EXPLAIN ANALYZE: PRODUCT LISTING QUERY")

    # Representative Query 1: Default Product Listing (Newest first, Page 1)
    sql_default_listing = """
        SELECT "catalog_products"."id", "catalog_products"."name", "catalog_products"."base_price", "catalog_products"."created_at"
        FROM "catalog_products"
        WHERE "catalog_products"."is_active" = true
        ORDER BY "catalog_products"."created_at" DESC, "catalog_products"."id" DESC
        LIMIT 12;
    """
    plan = run_explain_analyze(sql_default_listing)
    print("Query: WHERE is_active = true ORDER BY created_at DESC, id DESC LIMIT 12")
    print("PostgreSQL Plan:")
    print(plan)

    # Representative Query 2: Category Filtered Listing
    cat = Category.objects.first()
    if cat:
        print_header("POSTGRESQL EXPLAIN ANALYZE: CATEGORY FILTERED QUERY")
        sql_cat_listing = f"""
            SELECT "catalog_products"."id", "catalog_products"."name", "catalog_products"."created_at"
            FROM "catalog_products"
            WHERE "catalog_products"."category_id" = {cat.id} AND "catalog_products"."is_active" = true
            ORDER BY "catalog_products"."created_at" DESC, "catalog_products"."id" DESC
            LIMIT 12;
        """
        plan_cat = run_explain_analyze(sql_cat_listing)
        print(f"Query: WHERE category_id = {cat.id} AND is_active = true ORDER BY created_at DESC LIMIT 12")
        print("PostgreSQL Plan:")
        print(plan_cat)


if __name__ == "__main__":
    seed_benchmark_data(5000)
    benchmark_n_plus_one()
    benchmark_listing_query()
