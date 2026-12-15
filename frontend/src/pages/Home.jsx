import { useState, useEffect, useMemo } from 'react';
import { Link } from 'react-router-dom';
import {
  ArrowRight,
  ShieldCheck,
  Truck,
  RotateCcw,
  Award,
  Keyboard,
  Mouse,
  Monitor,
  Headphones,
  LayoutGrid,
  Tag,
  Sparkles,
} from 'lucide-react';
import catalogApi from '../api/catalog';
import ProductGrid from '../components/product/ProductGrid';

const getCategoryIcon = (name = '') => {
  const lower = name.toLowerCase();
  if (lower.includes('keyboard')) return Keyboard;
  if (lower.includes('mice') || lower.includes('mouse')) return Mouse;
  if (lower.includes('monitor') || lower.includes('display')) return Monitor;
  if (lower.includes('audio') || lower.includes('headphone')) return Headphones;
  return LayoutGrid;
};

export default function Home() {
  const [products, setProducts] = useState([]);
  const [categories, setCategories] = useState([]);
  const [activeCategory, setActiveCategory] = useState('all');
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let isMounted = true;
    const loadHomeData = async () => {
      try {
        setLoading(true);
        const [prodData, catData] = await Promise.all([
          catalogApi.getProducts({ page_size: 12 }),
          catalogApi.getCategories({ root_only: true }),
        ]);
        if (isMounted) {
          setProducts(prodData.results || []);
          setCategories(Array.isArray(catData) ? catData : catData.results || []);
        }
      } catch (err) {
        console.error('Failed to load storefront catalog:', err);
      } finally {
        if (isMounted) setLoading(false);
      }
    };
    loadHomeData();
    return () => {
      isMounted = false;
    };
  }, []);

  const filteredProducts = useMemo(() => {
    if (activeCategory === 'all') return products;
    if (activeCategory === 'deals') {
      return products.filter(
        (p) => p.discount_price && parseFloat(p.discount_price) < parseFloat(p.base_price)
      );
    }
    return products.filter((p) => p.category_slug === activeCategory);
  }, [products, activeCategory]);

  const dealProducts = useMemo(
    () =>
      products
        .filter((p) => p.discount_price && parseFloat(p.discount_price) < parseFloat(p.base_price))
        .slice(0, 4),
    [products]
  );

  return (
    <div className="space-y-8 pb-12">
      {/* 1. Flipkart-Style Top Category Strip */}
      <section className="bg-white rounded-2xl border border-slate-200 shadow-sm px-4 py-3 overflow-x-auto">
        <div className="flex items-center justify-between sm:justify-around gap-3 min-w-max">
          <button
            type="button"
            onClick={() => setActiveCategory('all')}
            className={`flex flex-col items-center gap-1.5 px-4 py-2 rounded-xl transition-all cursor-pointer ${
              activeCategory === 'all'
                ? 'bg-blue-50 text-blue-700 font-semibold ring-1 ring-blue-200'
                : 'text-slate-600 hover:bg-slate-50 hover:text-slate-900'
            }`}
          >
            <div className="w-10 h-10 rounded-xl bg-blue-100/70 text-blue-600 flex items-center justify-center">
              <LayoutGrid className="w-5 h-5" />
            </div>
            <span className="text-xs whitespace-nowrap">All Products</span>
          </button>

          <button
            type="button"
            onClick={() => setActiveCategory('deals')}
            className={`flex flex-col items-center gap-1.5 px-4 py-2 rounded-xl transition-all cursor-pointer ${
              activeCategory === 'deals'
                ? 'bg-rose-50 text-rose-700 font-semibold ring-1 ring-rose-200'
                : 'text-slate-600 hover:bg-slate-50 hover:text-slate-900'
            }`}
          >
            <div className="w-10 h-10 rounded-xl bg-rose-100/80 text-rose-600 flex items-center justify-center">
              <Tag className="w-5 h-5" />
            </div>
            <span className="text-xs whitespace-nowrap">Top Deals</span>
          </button>

          {categories.map((cat) => {
            const Icon = getCategoryIcon(cat.name);
            const isActive = activeCategory === cat.slug;
            return (
              <button
                key={cat.slug}
                type="button"
                onClick={() => setActiveCategory(cat.slug)}
                className={`flex flex-col items-center gap-1.5 px-4 py-2 rounded-xl transition-all cursor-pointer ${
                  isActive
                    ? 'bg-blue-50 text-blue-700 font-semibold ring-1 ring-blue-200'
                    : 'text-slate-600 hover:bg-slate-50 hover:text-slate-900'
                }`}
              >
                <div className="w-10 h-10 rounded-xl bg-slate-100 text-slate-700 flex items-center justify-center">
                  <Icon className="w-5 h-5" />
                </div>
                <span className="text-xs whitespace-nowrap">{cat.name}</span>
              </button>
            );
          })}
        </div>
      </section>

      {/* 2. Immediate Product Grid Above the Fold */}
      <section className="space-y-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <h1 className="text-xl sm:text-2xl font-bold tracking-tight text-slate-900">
              {activeCategory === 'all'
                ? 'Trending Products'
                : activeCategory === 'deals'
                ? 'Top Discounted Deals'
                : categories.find((c) => c.slug === activeCategory)?.name || 'Products'}
            </h1>
            {!loading && (
              <span className="text-xs font-medium text-slate-500 bg-slate-100 px-2.5 py-0.5 rounded-full">
                {filteredProducts.length} items
              </span>
            )}
          </div>
          <Link
            to={
              activeCategory === 'all' || activeCategory === 'deals'
                ? '/products'
                : `/products?category=${activeCategory}`
            }
            className="text-sm font-semibold text-blue-600 hover:text-blue-700 inline-flex items-center gap-1 group"
          >
            <span>View All</span>
            <ArrowRight className="w-4 h-4 group-hover:translate-x-0.5 transition-transform" />
          </Link>
        </div>

        <ProductGrid
          products={filteredProducts}
          loading={loading}
          emptyTitle="No products found in this category"
          emptyMessage="Try selecting All Products or explore the full catalog."
        />
      </section>

      {/* 3. Slim Deal Banner Strip (Compact — Never Dominates Screen) */}
      <section className="rounded-2xl bg-gradient-to-r from-blue-600 to-indigo-700 text-white px-6 py-4 flex flex-col sm:flex-row items-center justify-between gap-4 shadow-md">
        <div className="flex items-center gap-3">
          <div className="p-2 bg-white/15 rounded-xl">
            <Sparkles className="w-5 h-5 text-amber-300" />
          </div>
          <div>
            <p className="font-bold text-sm sm:text-base">Extra 10% OFF on Your First Order</p>
            <p className="text-xs text-blue-100">
              Apply code <span className="font-mono font-bold bg-white/20 px-1.5 py-0.5 rounded">WELCOME10</span> or{' '}
              <span className="font-mono font-bold bg-white/20 px-1.5 py-0.5 rounded">SAVE20</span> at checkout.
            </p>
          </div>
        </div>
        <Link
          to="/products"
          className="px-4 py-2 rounded-xl bg-white text-blue-700 hover:bg-blue-50 text-xs font-bold whitespace-nowrap transition-colors shadow-sm"
        >
          Shop Deals &rarr;
        </Link>
      </section>

      {/* 4. Deals of the Day Row (when viewing All Products) */}
      {activeCategory === 'all' && dealProducts.length > 0 && (
        <section className="space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-xl font-bold tracking-tight text-slate-900">Deals of the Day</h2>
            <Link
              to="/products?sort=price_asc"
              className="text-sm font-semibold text-blue-600 hover:text-blue-700 inline-flex items-center gap-1"
            >
              <span>Best Prices</span>
              <ArrowRight className="w-4 h-4" />
            </Link>
          </div>
          <ProductGrid products={dealProducts} loading={false} />
        </section>
      )}

      {/* 5. Compact Bottom Trust Strip */}
      <section className="grid grid-cols-2 lg:grid-cols-4 gap-4 pt-2">
        <div className="p-4 bg-white rounded-xl border border-slate-200/80 flex items-center gap-3">
          <Truck className="w-5 h-5 text-blue-600 flex-shrink-0" />
          <div>
            <p className="font-semibold text-slate-900 text-xs">Free Shipping</p>
            <p className="text-[11px] text-slate-500">Orders above $150</p>
          </div>
        </div>
        <div className="p-4 bg-white rounded-xl border border-slate-200/80 flex items-center gap-3">
          <ShieldCheck className="w-5 h-5 text-emerald-600 flex-shrink-0" />
          <div>
            <p className="font-semibold text-slate-900 text-xs">Secure Payments</p>
            <p className="text-[11px] text-slate-500">Card, UPI &amp; Razorpay</p>
          </div>
        </div>
        <div className="p-4 bg-white rounded-xl border border-slate-200/80 flex items-center gap-3">
          <Award className="w-5 h-5 text-purple-600 flex-shrink-0" />
          <div>
            <p className="font-semibold text-slate-900 text-xs">2-Year Warranty</p>
            <p className="text-[11px] text-slate-500">100% genuine brands</p>
          </div>
        </div>
        <div className="p-4 bg-white rounded-xl border border-slate-200/80 flex items-center gap-3">
          <RotateCcw className="w-5 h-5 text-amber-600 flex-shrink-0" />
          <div>
            <p className="font-semibold text-slate-900 text-xs">30-Day Returns</p>
            <p className="text-[11px] text-slate-500">Easy instant refunds</p>
          </div>
        </div>
      </section>
    </div>
  );
}
