import { useState, useEffect, useMemo } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, ShieldCheck, Truck, RotateCcw, Award, Keyboard, Mouse, Monitor, Headphones, LayoutGrid, Tag, Sparkles } from 'lucide-react';
import catalogApi from '../api/catalog';
import ProductGrid from '../components/product/ProductGrid';

const getCategoryIcon = (name = '') => {
  const s = name.toLowerCase();
  if (s.includes('keyboard')) return Keyboard;
  if (s.includes('mice') || s.includes('mouse')) return Mouse;
  if (s.includes('monitor') || s.includes('display')) return Monitor;
  if (s.includes('audio') || s.includes('headphone')) return Headphones;
  return LayoutGrid;
};

const isDiscounted = (p) => p.discount_price && parseFloat(p.discount_price) < parseFloat(p.base_price);

const TRUST_BADGES = [
  { icon: Truck, color: 'text-blue-600', title: 'Free Shipping', sub: 'Orders above $150' },
  { icon: ShieldCheck, color: 'text-emerald-600', title: 'Secure Payments', sub: 'Card, UPI & Razorpay' },
  { icon: Award, color: 'text-purple-600', title: '2-Year Warranty', sub: '100% genuine brands' },
  { icon: RotateCcw, color: 'text-amber-600', title: '30-Day Returns', sub: 'Easy instant refunds' },
];

export default function Home() {
  const [products, setProducts] = useState([]);
  const [categories, setCategories] = useState([]);
  const [activeCategory, setActiveCategory] = useState('all');
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    Promise.all([catalogApi.getProducts({ page_size: 12 }), catalogApi.getCategories({ root_only: true })])
      .then(([prodData, catData]) => {
        if (!active) return;
        setProducts(prodData.results || []);
        setCategories(Array.isArray(catData) ? catData : catData.results || []);
      })
      .catch(() => {})
      .finally(() => active && setLoading(false));
    return () => { active = false; };
  }, []);

  const filteredProducts = useMemo(() => {
    if (activeCategory === 'all') return products;
    if (activeCategory === 'deals') return products.filter(isDiscounted);
    return products.filter((p) => p.category_slug === activeCategory);
  }, [products, activeCategory]);

  const dealProducts = useMemo(() => products.filter(isDiscounted).slice(0, 4), [products]);

  const heading =
    activeCategory === 'all'
      ? 'Trending Products'
      : activeCategory === 'deals'
      ? 'Top Discounted Deals'
      : categories.find((c) => c.slug === activeCategory)?.name || 'Products';

  const tabs = [
    { key: 'all', label: 'All Products', icon: LayoutGrid, iconBg: 'bg-blue-100/70 text-blue-600' },
    { key: 'deals', label: 'Top Deals', icon: Tag, iconBg: 'bg-rose-100/80 text-rose-600' },
    ...categories.map((c) => ({ key: c.slug, label: c.name, icon: getCategoryIcon(c.name), iconBg: 'bg-slate-100 text-slate-700' })),
  ];

  return (
    <div className="space-y-8 pb-12">
      {/* Top Category Strip */}
      <section className="bg-white rounded-2xl border border-slate-200 shadow-sm px-4 py-3 overflow-x-auto">
        <div className="flex items-center justify-between sm:justify-around gap-3 min-w-max">
          {tabs.map(({ key, label, icon: Icon, iconBg }) => (
            <button
              key={key}
              type="button"
              onClick={() => setActiveCategory(key)}
              className={`flex flex-col items-center gap-1.5 px-4 py-2 rounded-xl cursor-pointer transition-all ${
                activeCategory === key ? 'bg-blue-50 text-blue-700 font-semibold ring-1 ring-blue-200' : 'text-slate-600 hover:bg-slate-50'
              }`}
            >
              <div className={`w-10 h-10 rounded-xl flex items-center justify-center ${iconBg}`}>
                <Icon className="w-5 h-5" />
              </div>
              <span className="text-xs whitespace-nowrap">{label}</span>
            </button>
          ))}
        </div>
      </section>

      {/* Main Product Grid */}
      <section className="space-y-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <h1 className="text-xl sm:text-2xl font-bold text-slate-900">{heading}</h1>
            {!loading && <span className="text-xs font-medium text-slate-500 bg-slate-100 px-2.5 py-0.5 rounded-full">{filteredProducts.length} items</span>}
          </div>
          <Link to={activeCategory === 'all' || activeCategory === 'deals' ? '/products' : `/products?category=${activeCategory}`} className="text-sm font-semibold text-blue-600 hover:underline inline-flex items-center gap-1">
            <span>View All</span>
            <ArrowRight className="w-4 h-4" />
          </Link>
        </div>
        <ProductGrid products={filteredProducts} loading={loading} emptyTitle="No products found in this category" emptyMessage="Try All Products or browse the full catalog." />
      </section>

      {/* Slim Deal Strip */}
      <section className="rounded-2xl bg-gradient-to-r from-blue-600 to-indigo-700 text-white px-6 py-4 flex flex-col sm:flex-row items-center justify-between gap-4 shadow-md">
        <div className="flex items-center gap-3">
          <div className="p-2 bg-white/15 rounded-xl"><Sparkles className="w-5 h-5 text-amber-300" /></div>
          <div>
            <p className="font-bold text-sm sm:text-base">Extra 10% OFF on Your First Order</p>
            <p className="text-xs text-blue-100">
              Use <span className="font-mono font-bold bg-white/20 px-1.5 py-0.5 rounded">WELCOME10</span> or{' '}
              <span className="font-mono font-bold bg-white/20 px-1.5 py-0.5 rounded">SAVE20</span> at checkout.
            </p>
          </div>
        </div>
        <Link to="/products" className="px-4 py-2 rounded-xl bg-white text-blue-700 hover:bg-blue-50 text-xs font-bold whitespace-nowrap">Shop Deals &rarr;</Link>
      </section>

      {/* Deals of the Day */}
      {activeCategory === 'all' && dealProducts.length > 0 && (
        <section className="space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-xl font-bold text-slate-900">Deals of the Day</h2>
            <Link to="/products?sort=price_asc" className="text-sm font-semibold text-blue-600 hover:underline inline-flex items-center gap-1">
              <span>Best Prices</span>
              <ArrowRight className="w-4 h-4" />
            </Link>
          </div>
          <ProductGrid products={dealProducts} loading={false} />
        </section>
      )}

      {/* Trust Strip */}
      <section className="grid grid-cols-2 lg:grid-cols-4 gap-4 pt-2">
        {TRUST_BADGES.map(({ icon: Icon, color, title, sub }) => (
          <div key={title} className="p-4 bg-white rounded-xl border border-slate-200 flex items-center gap-3">
            <Icon className={`w-5 h-5 ${color} flex-shrink-0`} />
            <div>
              <p className="font-semibold text-slate-900 text-xs">{title}</p>
              <p className="text-[11px] text-slate-500">{sub}</p>
            </div>
          </div>
        ))}
      </section>
    </div>
  );
}
