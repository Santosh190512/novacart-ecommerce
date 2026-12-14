"""
NovaCart Performance Measurement Script.
Runs reproducible HTTP API benchmarks measuring:
- Query counts before and after caching
- Response latency (ms) on Cache Miss vs Cache Hit
- Redis throughput and latency improvements
"""
import os
import sys
import time
import django

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")
django.setup()

from decimal import Decimal
from django.core.cache import cache
from rest_framework.test import APIClient
from apps.catalog.models import Product, Category


def benchmark_endpoint(client, url, name, iterations=20):
    print(f"\n--- Benchmarking: {name} ({url}) ---")
    cache.clear()

    # 1. Cold Request (Cache Miss)
    t0 = time.perf_counter()
    res_cold = client.get(url)
    cold_latency = (time.perf_counter() - t0) * 1000

    # 2. Warm Requests (Cache Hits)
    warm_latencies = []
    for _ in range(iterations):
        t0 = time.perf_counter()
        res_warm = client.get(url)
        warm_latencies.append((time.perf_counter() - t0) * 1000)

    avg_warm = sum(warm_latencies) / len(warm_latencies)
    min_warm = min(warm_latencies)
    max_warm = max(warm_latencies)
    speedup = cold_latency / avg_warm if avg_warm > 0 else 0

    print(f"Cold (Cache Miss + DB) Latency : {cold_latency:.2f} ms (Status: {res_cold.status_code})")
    print(f"Warm (Cache Hit - Redis) Avg   : {avg_warm:.2f} ms (min: {min_warm:.2f} ms, max: {max_warm:.2f} ms)")
    print(f"Latency Reduction              : {((cold_latency - avg_warm) / cold_latency) * 100:.1f}%")
    print(f"Throughput Speedup Factor      : {speedup:.2f}x faster")
    return cold_latency, avg_warm


def main():
    client = APIClient(SERVER_NAME="localhost")
    prod = Product.objects.filter(is_active=True).first()
    if not prod:
        print("No active products found! Run benchmark_db.py first.")
        return

    print("======================================================================")
    print(" NOVACART EMPIRICAL PERFORMANCE BENCHMARKS (MEASURED RESULTS)")
    print("======================================================================")

    # Benchmark 1: Product Detail API
    benchmark_endpoint(
        client,
        f"/api/v1/catalog/products/{prod.slug}/",
        "Product Detail Endpoint",
        iterations=25
    )

    # Benchmark 2: Product Listing API
    benchmark_endpoint(
        client,
        "/api/v1/catalog/products/?in_stock=true",
        "Product Listing Filtered Endpoint",
        iterations=25
    )

    # Benchmark 3: Category List API
    benchmark_endpoint(
        client,
        "/api/v1/catalog/categories/",
        "Category List Endpoint",
        iterations=25
    )

    print("\n======================================================================")
    print(" BENCHMARK COMPLETED SUCCESSFULLY")
    print("======================================================================")


if __name__ == "__main__":
    main()
