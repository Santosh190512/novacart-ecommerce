import { useState, useEffect, useCallback } from 'react';
import { useSearchParams } from 'react-router-dom';
import { SlidersHorizontal, X } from 'lucide-react';
import catalogApi from '../api/catalog';
import ProductGrid from '../components/product/ProductGrid';
import FilterSidebar from '../components/product/FilterSidebar';
import SearchBar from '../components/product/SearchBar';
import Pagination from '../components/common/Pagination';
import ErrorMessage from '../components/common/ErrorMessage';

const PAGE_SIZE = 12;

export default function ProductListing() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [products, setProducts] = useState([]);
  const [categories, setCategories] = useState([]);
  const [totalCount, setTotalCount] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [mobileFilterOpen, setMobileFilterOpen] = useState(false);

  const query = searchParams.get('q') || '';
  const category = searchParams.get('category') || '';
  const minPrice = searchParams.get('min_price') || '';
  const maxPrice = searchParams.get('max_price') || '';
  const inStock = searchParams.get('in_stock') === 'true';
  const isFeatured = searchParams.get('is_featured') === 'true';
  const sort = searchParams.get('sort') || 'newest';
  const page = parseInt(searchParams.get('page') || '1', 10);

  useEffect(() => {
    catalogApi.getCategories()
      .then((data) => setCategories(Array.isArray(data) ? data : data.results || []))
      .catch(() => {});
  }, []);

  const fetchProducts = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await catalogApi.getProducts({
        q: query,
        category,
        min_price: minPrice,
        max_price: maxPrice,
        in_stock: inStock ? 'true' : undefined,
        is_featured: isFeatured ? 'true' : undefined,
        sort,
        page,
        page_size: PAGE_SIZE,
      });
      setProducts(data.results || []);
      setTotalCount(data.count || 0);
    } catch (err) {
      setError(err.response?.data?.detail || 'Unable to load products right now. Please try again.');
    } finally {
      setLoading(false);
    }
  }, [query, category, minPrice, maxPrice, inStock, isFeatured, sort, page]);

  useEffect(() => {
    fetchProducts();
  }, [fetchProducts]);

  const updateParams = (changes) => {
    const next = new URLSearchParams(searchParams);
    Object.entries(changes).forEach(([key, val]) => {
      if (!val) next.delete(key);
      else next.set(key, String(val));
    });
    if (!('page' in changes)) next.delete('page');
    setSearchParams(next);
  };

  const resetFilters = () => setSearchParams(new URLSearchParams());

  const sidebarProps = {
    categories,
    selectedCategory: category,
    onSelectCategory: (slug) => { updateParams({ category: slug }); setMobileFilterOpen(false); },
    minPrice,
    maxPrice,
    onPriceChange: ({ minPrice: min, maxPrice: max }) => { updateParams({ min_price: min, max_price: max }); setMobileFilterOpen(false); },
    inStockOnly: inStock,
    onStockChange: (val) => updateParams({ in_stock: val }),
    featuredOnly: isFeatured,
    onFeaturedChange: (val) => updateParams({ is_featured: val }),
    sortBy: sort,
    onSortChange: (val) => updateParams({ sort: val }),
    onResetFilters: () => { resetFilters(); setMobileFilterOpen(false); },
  };

  const activeCategoryName = categories.find((c) => c.slug === category)?.name || category;
  const hasFilters = Boolean(query || category || minPrice || maxPrice || inStock || isFeatured);

  return (
    <div className="space-y-6 pb-12">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 border-b border-slate-200 pb-4">
        <div>
          <h1 className="text-3xl font-bold text-slate-900">
            {category ? `Category: ${activeCategoryName}` : 'Product Catalog'}
          </h1>
          <p className="text-sm text-slate-500 mt-1">Browse keyboards, mice, 4K monitors, and studio audio.</p>
        </div>
        <button onClick={() => setMobileFilterOpen(true)} className="lg:hidden inline-flex items-center gap-2 px-4 py-2 bg-slate-900 text-white rounded-xl text-sm font-semibold">
          <SlidersHorizontal className="w-4 h-4" />
          <span>Filters & Sort</span>
        </button>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-4 gap-8 items-start">
        <div className="hidden lg:block lg:col-span-1 sticky top-24">
          <FilterSidebar {...sidebarProps} />
        </div>

        <div className="lg:col-span-3 space-y-5">
          <SearchBar value={query} onChange={(q) => updateParams({ q })} placeholder="Search products by name or SKU..." />

          {hasFilters && (
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="text-slate-400">Active:</span>
              {query && <FilterPill label={`"${query}"`} onClear={() => updateParams({ q: '' })} />}
              {category && <FilterPill label={activeCategoryName} onClear={() => updateParams({ category: '' })} />}
              {(minPrice || maxPrice) && <FilterPill label={`$${minPrice || '0'} - $${maxPrice || '∞'}`} onClear={() => updateParams({ min_price: '', max_price: '' })} />}
              {inStock && <FilterPill label="In Stock" onClear={() => updateParams({ in_stock: false })} />}
              {isFeatured && <FilterPill label="Featured" onClear={() => updateParams({ is_featured: false })} />}
              <button onClick={resetFilters} className="text-blue-600 hover:underline font-semibold ml-1">Clear all</button>
            </div>
          )}

          {error ? (
            <ErrorMessage title="Catalog Error" message={error} onRetry={fetchProducts} />
          ) : (
            <>
              <ProductGrid products={products} loading={loading} />
              {!loading && products.length > 0 && (
                <Pagination
                  currentPage={page}
                  totalCount={totalCount}
                  pageSize={PAGE_SIZE}
                  onPageChange={(p) => { updateParams({ page: p }); window.scrollTo({ top: 0, behavior: 'smooth' }); }}
                />
              )}
            </>
          )}
        </div>
      </div>

      {mobileFilterOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden bg-slate-900/60 backdrop-blur-sm">
          <div className="relative ml-auto w-full max-w-xs h-full bg-white p-6 shadow-2xl overflow-y-auto">
            <div className="flex items-center justify-between pb-4 border-b border-slate-200 mb-4">
              <h3 className="font-bold text-slate-900 text-lg">Filters</h3>
              <button onClick={() => setMobileFilterOpen(false)} className="p-1.5 rounded-lg text-slate-500 hover:bg-slate-100">
                <X className="w-5 h-5" />
              </button>
            </div>
            <FilterSidebar {...sidebarProps} />
          </div>
        </div>
      )}
    </div>
  );
}

function FilterPill({ label, onClear }) {
  return (
    <span className="inline-flex items-center gap-1 bg-slate-100 text-slate-700 px-2.5 py-1 rounded-full font-medium">
      {label}
      <button onClick={onClear} className="hover:text-slate-900"><X className="w-3 h-3" /></button>
    </span>
  );
}
