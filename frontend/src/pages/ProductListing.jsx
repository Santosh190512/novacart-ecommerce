import { useState, useEffect, useCallback } from 'react';
import { useSearchParams } from 'react-router-dom';
import { SlidersHorizontal, X } from 'lucide-react';
import catalogApi from '../api/catalog';
import ProductGrid from '../components/product/ProductGrid';
import FilterSidebar from '../components/product/FilterSidebar';
import SearchBar from '../components/product/SearchBar';
import Pagination from '../components/common/Pagination';
import ErrorMessage from '../components/common/ErrorMessage';

export default function ProductListing() {
  const [searchParams, setSearchParams] = useSearchParams();

  const [products, setProducts] = useState([]);
  const [categories, setCategories] = useState([]);
  const [totalCount, setTotalCount] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [mobileFilterOpen, setMobileFilterOpen] = useState(false);

  // Extract query parameters from URL
  const query = searchParams.get('q') || '';
  const category = searchParams.get('category') || '';
  const minPrice = searchParams.get('min_price') || '';
  const maxPrice = searchParams.get('max_price') || '';
  const inStock = searchParams.get('in_stock') === 'true';
  const isFeatured = searchParams.get('is_featured') === 'true';
  const sort = searchParams.get('sort') || 'newest';
  const page = parseInt(searchParams.get('page') || '1', 10);
  const pageSize = 12;

  // Load categories once
  useEffect(() => {
    let isMounted = true;
    const fetchCategories = async () => {
      try {
        const data = await catalogApi.getCategories();
        if (isMounted) {
          setCategories(Array.isArray(data) ? data : data.results || []);
        }
      } catch (err) {
        console.error('Failed to load categories:', err);
      }
    };
    fetchCategories();
    return () => {
      isMounted = false;
    };
  }, []);

  // Fetch products whenever search params change
  const fetchProducts = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await catalogApi.getProducts({
        q: query,
        category: category,
        min_price: minPrice,
        max_price: maxPrice,
        in_stock: inStock ? 'true' : undefined,
        is_featured: isFeatured ? 'true' : undefined,
        sort: sort,
        page: page,
        page_size: pageSize,
      });

      setProducts(data.results || []);
      setTotalCount(data.count || 0);
    } catch (err) {
      console.error('Failed to fetch products:', err);
      setError(
        err.isNetworkError
          ? 'Unable to connect to the Django API. Please verify the backend server is running on port 8000.'
          : err.response?.data?.detail || 'Failed to load products from server.'
      );
    } finally {
      setLoading(false);
    }
  }, [query, category, minPrice, maxPrice, inStock, isFeatured, sort, page]);

  useEffect(() => {
    fetchProducts();
  }, [fetchProducts]);

  // Update query params helper
  const updateParams = (newParams) => {
    const updated = new URLSearchParams(searchParams);
    Object.keys(newParams).forEach((key) => {
      const val = newParams[key];
      if (val === undefined || val === null || val === '' || val === false) {
        updated.delete(key);
      } else {
        updated.set(key, String(val));
      }
    });
    // Reset to page 1 on filter/search change (unless explicitly setting page)
    if (!('page' in newParams)) {
      updated.delete('page');
    }
    setSearchParams(updated);
  };

  const handleSearch = (newQuery) => {
    updateParams({ q: newQuery });
  };

  const handleSelectCategory = (catSlug) => {
    updateParams({ category: catSlug });
  };

  const handlePriceChange = ({ minPrice: min, maxPrice: max }) => {
    updateParams({ min_price: min, max_price: max });
  };

  const handleStockChange = (inStockVal) => {
    updateParams({ in_stock: inStockVal });
  };

  const handleFeaturedChange = (featuredVal) => {
    updateParams({ is_featured: featuredVal });
  };

  const handleSortChange = (sortVal) => {
    updateParams({ sort: sortVal });
  };

  const handleResetFilters = () => {
    setSearchParams(new URLSearchParams());
  };

  const handlePageChange = (newPage) => {
    updateParams({ page: newPage });
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  return (
    <div className="space-y-6 pb-12">
      {/* Top Banner / Heading */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 border-b border-slate-200 pb-5">
        <div>
          <h1 className="text-3xl font-bold tracking-tight text-slate-900">
            {category
              ? `Category: ${categories.find((c) => c.slug === category)?.name || category}`
              : 'Product Catalog'}
          </h1>
          <p className="text-sm text-slate-500 mt-1">
            Browse high-quality peripherals, hardware, and engineering gear.
          </p>
        </div>

        {/* Mobile Filter Toggle Button */}
        <button
          onClick={() => setMobileFilterOpen(true)}
          className="lg:hidden inline-flex items-center gap-2 px-4 py-2 bg-slate-900 text-white rounded-xl text-sm font-semibold shadow-sm"
        >
          <SlidersHorizontal className="w-4 h-4" />
          <span>Filters & Sort</span>
        </button>
      </div>

      {/* Main Content Layout */}
      <div className="grid grid-cols-1 lg:grid-cols-4 gap-8 items-start">
        {/* Desktop Filter Sidebar */}
        <div className="hidden lg:block lg:col-span-1 sticky top-24">
          <FilterSidebar
            categories={categories}
            selectedCategory={category}
            onSelectCategory={handleSelectCategory}
            minPrice={minPrice}
            maxPrice={maxPrice}
            onPriceChange={handlePriceChange}
            inStockOnly={inStock}
            onStockChange={handleStockChange}
            featuredOnly={isFeatured}
            onFeaturedChange={handleFeaturedChange}
            sortBy={sort}
            onSortChange={handleSortChange}
            onResetFilters={handleResetFilters}
          />
        </div>

        {/* Products Listing Column */}
        <div className="lg:col-span-3 space-y-6">
          {/* Search bar inside listing */}
          <div className="flex items-center gap-4">
            <SearchBar
              value={query}
              onChange={handleSearch}
              placeholder="Search catalog by product name or SKU..."
            />
          </div>

          {/* Active Filter Badges */}
          {(query || category || minPrice || maxPrice || inStock || isFeatured) && (
            <div className="flex flex-wrap items-center gap-2 pt-1 text-xs">
              <span className="text-slate-400 font-medium">Active filters:</span>
              {query && (
                <span className="inline-flex items-center gap-1 bg-slate-100 text-slate-700 px-2.5 py-1 rounded-full font-medium">
                  Query: "{query}"
                  <button onClick={() => updateParams({ q: '' })} className="hover:text-slate-900">
                    <X className="w-3 h-3" />
                  </button>
                </span>
              )}
              {category && (
                <span className="inline-flex items-center gap-1 bg-blue-50 text-blue-700 px-2.5 py-1 rounded-full font-medium">
                  Category: {category}
                  <button onClick={() => updateParams({ category: '' })} className="hover:text-blue-900">
                    <X className="w-3 h-3" />
                  </button>
                </span>
              )}
              {(minPrice || maxPrice) && (
                <span className="inline-flex items-center gap-1 bg-slate-100 text-slate-700 px-2.5 py-1 rounded-full font-medium">
                  Price: ${minPrice || '0'} - ${maxPrice || '∞'}
                  <button onClick={() => updateParams({ min_price: '', max_price: '' })} className="hover:text-slate-900">
                    <X className="w-3 h-3" />
                  </button>
                </span>
              )}
              {inStock && (
                <span className="inline-flex items-center gap-1 bg-emerald-50 text-emerald-700 px-2.5 py-1 rounded-full font-medium">
                  In Stock Only
                  <button onClick={() => updateParams({ in_stock: false })} className="hover:text-emerald-900">
                    <X className="w-3 h-3" />
                  </button>
                </span>
              )}
              {isFeatured && (
                <span className="inline-flex items-center gap-1 bg-amber-50 text-amber-700 px-2.5 py-1 rounded-full font-medium">
                  Featured Only
                  <button onClick={() => updateParams({ is_featured: false })} className="hover:text-amber-900">
                    <X className="w-3 h-3" />
                  </button>
                </span>
              )}
              <button
                onClick={handleResetFilters}
                className="text-blue-600 hover:underline font-semibold ml-1"
              >
                Clear all
              </button>
            </div>
          )}

          {/* Results display or errors */}
          {error ? (
            <ErrorMessage title="Catalog Error" message={error} onRetry={fetchProducts} />
          ) : (
            <>
              <ProductGrid products={products} loading={loading} />

              {!loading && products.length > 0 && (
                <Pagination
                  currentPage={page}
                  totalCount={totalCount}
                  pageSize={pageSize}
                  onPageChange={handlePageChange}
                />
              )}
            </>
          )}
        </div>
      </div>

      {/* Mobile Filters Drawer */}
      {mobileFilterOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden bg-slate-900/60 backdrop-blur-sm">
          <div className="relative ml-auto w-full max-w-xs h-full bg-white p-6 shadow-2xl overflow-y-auto">
            <div className="flex items-center justify-between pb-4 border-b border-slate-200 mb-4">
              <h3 className="font-bold text-slate-900 text-lg">Filters</h3>
              <button
                onClick={() => setMobileFilterOpen(false)}
                className="p-1.5 rounded-lg text-slate-500 hover:bg-slate-100"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <FilterSidebar
              categories={categories}
              selectedCategory={category}
              onSelectCategory={(slug) => {
                handleSelectCategory(slug);
                setMobileFilterOpen(false);
              }}
              minPrice={minPrice}
              maxPrice={maxPrice}
              onPriceChange={(p) => {
                handlePriceChange(p);
                setMobileFilterOpen(false);
              }}
              inStockOnly={inStock}
              onStockChange={handleStockChange}
              featuredOnly={isFeatured}
              onFeaturedChange={handleFeaturedChange}
              sortBy={sort}
              onSortChange={handleSortChange}
              onResetFilters={() => {
                handleResetFilters();
                setMobileFilterOpen(false);
              }}
            />
          </div>
        </div>
      )}
    </div>
  );
}
