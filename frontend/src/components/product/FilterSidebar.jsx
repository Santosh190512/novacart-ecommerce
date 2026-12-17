import { useState } from 'react';
import { Filter, RotateCcw, Check } from 'lucide-react';

export default function FilterSidebar({
  categories = [],
  selectedCategory = '',
  onSelectCategory,
  minPrice = '',
  maxPrice = '',
  onPriceChange,
  inStockOnly = false,
  onStockChange,
  featuredOnly = false,
  onFeaturedChange,
  sortBy = 'newest',
  onSortChange,
  onResetFilters,
  className = '',
}) {
  const [localMin, setLocalMin] = useState(minPrice);
  const [localMax, setLocalMax] = useState(maxPrice);

  const applyPrice = (e) => {
    e.preventDefault();
    onPriceChange?.({ minPrice: localMin, maxPrice: localMax });
  };

  const resetAll = () => {
    setLocalMin('');
    setLocalMax('');
    onResetFilters?.();
  };

  const catBtnCls = (active) =>
    `w-full text-left px-2.5 py-1.5 rounded-lg text-sm flex items-center justify-between ${
      active ? 'bg-blue-50 text-blue-600 font-semibold' : 'text-slate-600 hover:bg-slate-50'
    }`;

  return (
    <aside className={`bg-white rounded-2xl border border-slate-200 p-5 space-y-5 ${className}`}>
      <div className="flex items-center justify-between pb-3 border-b border-slate-100">
        <span className="flex items-center gap-2 font-semibold text-sm text-slate-900">
          <Filter className="w-4 h-4 text-blue-600" /> Filters & Sort
        </span>
        <button onClick={resetAll} className="text-xs text-slate-500 hover:text-blue-600 flex items-center gap-1 font-medium">
          <RotateCcw className="w-3 h-3" /> Reset
        </button>
      </div>

      <div>
        <label className="block text-xs font-semibold uppercase text-slate-500 mb-1.5">Sort By</label>
        <select
          value={sortBy}
          onChange={(e) => onSortChange?.(e.target.value)}
          className="w-full text-sm bg-slate-50 border border-slate-200 rounded-xl px-3 py-2 focus:outline-none focus:border-blue-500"
        >
          <option value="newest">Newest Arrivals</option>
          <option value="price_asc">Price: Low to High</option>
          <option value="price_desc">Price: High to Low</option>
          <option value="name_asc">Name: A to Z</option>
        </select>
      </div>

      <div>
        <label className="block text-xs font-semibold uppercase text-slate-500 mb-1.5">Categories</label>
        <div className="space-y-1 max-h-56 overflow-y-auto">
          <button onClick={() => onSelectCategory?.('')} className={catBtnCls(!selectedCategory)}>
            <span>All Categories</span>
            {!selectedCategory && <Check className="w-3.5 h-3.5" />}
          </button>
          {categories.map((cat) => (
            <button key={cat.slug} onClick={() => onSelectCategory?.(cat.slug)} className={catBtnCls(selectedCategory === cat.slug)}>
              <span className="truncate">{cat.name}</span>
              {typeof cat.product_count === 'number' && <span className="text-[11px] font-mono text-slate-400">({cat.product_count})</span>}
            </button>
          ))}
        </div>
      </div>

      <form onSubmit={applyPrice} className="space-y-2">
        <label className="block text-xs font-semibold uppercase text-slate-500">Price Range ($)</label>
        <div className="grid grid-cols-2 gap-2">
          <input type="number" min="0" step="any" placeholder="Min" value={localMin} onChange={(e) => setLocalMin(e.target.value)} className="w-full text-xs bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1.5" />
          <input type="number" min="0" step="any" placeholder="Max" value={localMax} onChange={(e) => setLocalMax(e.target.value)} className="w-full text-xs bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1.5" />
        </div>
        <button type="submit" className="w-full py-1.5 text-xs font-semibold bg-slate-900 hover:bg-slate-800 text-white rounded-lg">Apply Price</button>
      </form>

      <div className="space-y-2.5 pt-2 border-t border-slate-100 text-sm text-slate-700">
        <label className="flex items-center gap-2 cursor-pointer">
          <input type="checkbox" checked={inStockOnly} onChange={(e) => onStockChange?.(e.target.checked)} className="w-4 h-4 rounded text-blue-600" />
          <span>In Stock Only</span>
        </label>
        <label className="flex items-center gap-2 cursor-pointer">
          <input type="checkbox" checked={featuredOnly} onChange={(e) => onFeaturedChange?.(e.target.checked)} className="w-4 h-4 rounded text-blue-600" />
          <span>Featured Items Only</span>
        </label>
      </div>
    </aside>
  );
}
