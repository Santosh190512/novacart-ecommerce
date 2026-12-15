import { useState, useEffect } from 'react';
import { useParams, Link, useNavigate } from 'react-router-dom';
import {
  ShoppingCart,
  Check,
  ArrowLeft,
  ShieldCheck,
  Truck,
  RotateCcw,
  Sparkles,
  Package,
  Layers,
} from 'lucide-react';
import catalogApi from '../api/catalog';
import { useCart } from '../context/CartContext';
import LoadingSpinner from '../components/common/LoadingSpinner';
import ErrorMessage from '../components/common/ErrorMessage';
import { getOptimizedImageUrl } from '../utils/image';

export default function ProductDetails() {
  const { slug } = useParams();
  const navigate = useNavigate();
  const { addToCart } = useCart();

  const [product, setProduct] = useState(null);
  const [selectedImage, setSelectedImage] = useState(null);
  const [quantity, setQuantity] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [added, setAdded] = useState(false);

  useEffect(() => {
    let isMounted = true;
    const fetchProduct = async () => {
      setLoading(true);
      setError(null);
      try {
        const data = await catalogApi.getProduct(slug);
        if (isMounted) {
          setProduct(data);
          const primary =
            data.images?.find((img) => img.is_primary)?.image_url ||
            data.images?.[0]?.image_url ||
            null;
          setSelectedImage(primary);
        }
      } catch (err) {
        console.error('Failed to load product details:', err);
        if (isMounted) {
          setError(
            err.response?.status === 404
              ? 'Product not found. It may have been removed or is temporarily unavailable.'
              : err.isNetworkError
              ? 'Unable to connect to the store right now. Please try again in a moment.'
              : 'Failed to load product details.'
          );
        }
      } finally {
        if (isMounted) setLoading(false);
      }
    };

    fetchProduct();
    return () => {
      isMounted = false;
    };
  }, [slug]);

  if (loading) {
    return <LoadingSpinner size="lg" message="Loading product specs and pricing..." />;
  }

  if (error || !product) {
    return (
      <div className="py-12 text-center space-y-4">
        <ErrorMessage
          title="Product Unavailable"
          message={error || 'We could not find the product you requested.'}
        />
        <Link
          to="/products"
          className="inline-flex items-center gap-2 px-5 py-2.5 bg-blue-600 text-white rounded-xl text-sm font-semibold hover:bg-blue-700 transition-colors"
        >
          <ArrowLeft className="w-4 h-4" />
          <span>Back to Catalog</span>
        </Link>
      </div>
    );
  }

  const basePrice = parseFloat(product.base_price || 0);
  const discountPrice = product.discount_price ? parseFloat(product.discount_price) : null;
  const effectivePrice = discountPrice !== null ? discountPrice : basePrice;
  const hasDiscount = discountPrice !== null && discountPrice < basePrice;
  const discountPercent = hasDiscount ? Math.round(((basePrice - discountPrice) / basePrice) * 100) : 0;

  const handleAddToCart = () => {
    if (!product.in_stock && product.stock_quantity <= 0) return;
    addToCart(product, quantity);
    setAdded(true);
    setTimeout(() => setAdded(false), 2000);
  };

  return (
    <div className="space-y-8 pb-16">
      {/* Breadcrumb Navigation */}
      <nav className="flex items-center gap-2 text-xs text-slate-500 pt-2">
        <Link to="/" className="hover:text-slate-900 transition-colors">
          Home
        </Link>
        <span>/</span>
        <Link to="/products" className="hover:text-slate-900 transition-colors">
          Products
        </Link>
        <span>/</span>
        {(product.category_slug || product.category?.slug) && (
          <>
            <Link
              to={`/products?category=${product.category_slug || product.category?.slug}`}
              className="hover:text-slate-900 transition-colors"
            >
              {product.category_name || product.category?.name}
            </Link>
            <span>/</span>
          </>
        )}
        <span className="text-slate-900 font-medium truncate max-w-xs">{product.name}</span>
      </nav>

      {/* Main Details Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-12 items-start">
        {/* Left Column: Image Showcase & Gallery */}
        <div className="space-y-4">
          <div className="relative aspect-square bg-slate-100 rounded-3xl border border-slate-200 overflow-hidden shadow-sm">
            {selectedImage ? (
              <img
                src={getOptimizedImageUrl(selectedImage, { width: 800, quality: 80 })}
                alt={product.name}
                decoding="async"
                className="w-full h-full object-cover transition-all duration-300"
              />
            ) : (
              <div className="w-full h-full flex flex-col items-center justify-center text-slate-400 p-8 text-center">
                <Package className="w-16 h-16 stroke-[1.2] text-slate-300 mb-2" />
                <span className="text-sm">Studio Product Imagery</span>
              </div>
            )}

            {/* Badges */}
            <div className="absolute top-4 left-4 flex flex-col gap-2">
              {product.is_featured && (
                <span className="inline-flex items-center gap-1 bg-amber-500 text-white text-xs font-bold px-3 py-1 rounded-full shadow-md">
                  <Sparkles className="w-3.5 h-3.5" />
                  Featured Hardware
                </span>
              )}
              {hasDiscount && (
                <span className="bg-rose-600 text-white text-xs font-bold px-3 py-1 rounded-full shadow-md">
                  Save {discountPercent}%
                </span>
              )}
            </div>
          </div>

          {/* Thumbnail list */}
          {product.images && product.images.length > 1 && (
            <div className="flex items-center gap-3 overflow-x-auto pb-2">
              {product.images.map((img, idx) => (
                <button
                  key={img.public_id || img.id || idx}
                  onClick={() => setSelectedImage(img.image_url)}
                  className={`w-20 h-20 rounded-xl overflow-hidden border-2 transition-all flex-shrink-0 bg-slate-100 ${
                    selectedImage === img.image_url
                      ? 'border-blue-600 ring-2 ring-blue-500/20 shadow-sm'
                      : 'border-slate-200 hover:border-slate-300 opacity-70 hover:opacity-100'
                  }`}
                >
                  <img
                    src={getOptimizedImageUrl(img.image_url, { width: 160, quality: 70 })}
                    alt={img.alt_text || product.name}
                    loading="lazy"
                    decoding="async"
                    className="w-full h-full object-cover"
                  />
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Right Column: Specs, Pricing, and Cart Actions */}
        <div className="space-y-6">
          <div>
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-blue-600 mb-2">
              <span>{product.category_name || product.category?.name || 'Hardware'}</span>
              <span className="text-slate-300">•</span>
              <span className="font-mono text-slate-500">SKU: {product.sku}</span>
            </div>

            <h1 className="text-3xl sm:text-4xl font-extrabold tracking-tight text-slate-900 leading-tight">
              {product.name}
            </h1>
          </div>

          {/* Pricing Box */}
          <div className="p-5 rounded-2xl bg-slate-50 border border-slate-200/80 flex items-baseline gap-3">
            <span className="text-3xl sm:text-4xl font-extrabold text-slate-950 font-mono">
              ${effectivePrice.toFixed(2)}
            </span>
            {hasDiscount && (
              <span className="text-base text-slate-400 line-through font-mono">
                ${basePrice.toFixed(2)}
              </span>
            )}
            <span className="text-xs text-slate-500 ml-auto">Taxes & shipping calculated at checkout</span>
          </div>

          {/* Stock Status */}
          <div className="flex items-center gap-3">
            <span
              className={`w-3 h-3 rounded-full ${
                product.in_stock && product.stock_quantity > 0 ? 'bg-emerald-500' : 'bg-rose-500'
              }`}
            />
            <span className="text-sm font-semibold text-slate-800">
              {product.in_stock && product.stock_quantity > 0
                ? `In Stock (${product.stock_quantity} units available)`
                : 'Currently Out of Stock'}
            </span>
          </div>

          {/* Description */}
          {product.description && (
            <div className="prose prose-slate text-sm text-slate-600 leading-relaxed border-t border-slate-200 pt-4">
              <p>{product.description}</p>
            </div>
          )}

          {/* Attributes / Tech Specs (JSONB) */}
          {product.attributes && Object.keys(product.attributes).length > 0 && (
            <div className="border-t border-slate-200 pt-4 space-y-3">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500 flex items-center gap-1.5">
                <Layers className="w-3.5 h-3.5 text-slate-400" />
                <span>Technical Specifications</span>
              </h3>
              <div className="grid grid-cols-2 gap-2 text-xs">
                {Object.entries(product.attributes).map(([key, val]) => (
                  <div key={key} className="bg-slate-50 p-2.5 rounded-lg border border-slate-200/60">
                    <span className="text-slate-500 capitalize">{key.replace(/_/g, ' ')}:</span>
                    <span className="font-semibold text-slate-900 ml-1.5">{String(val)}</span>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Quantity Selector & Add to Cart */}
          <div className="border-t border-slate-200 pt-6 space-y-4">
            <div className="flex items-center gap-4">
              <div className="flex items-center border border-slate-200 rounded-xl bg-white shadow-sm overflow-hidden">
                <button
                  type="button"
                  onClick={() => setQuantity(Math.max(1, quantity - 1))}
                  disabled={quantity <= 1 || !product.in_stock}
                  className="px-3.5 py-2.5 text-slate-600 hover:bg-slate-100 disabled:opacity-40 transition-colors"
                >
                  -
                </button>
                <span className="px-4 py-2.5 text-sm font-semibold text-slate-900 font-mono">
                  {quantity}
                </span>
                <button
                  type="button"
                  onClick={() => setQuantity(Math.min(product.stock_quantity, quantity + 1))}
                  disabled={quantity >= product.stock_quantity || !product.in_stock}
                  className="px-3.5 py-2.5 text-slate-600 hover:bg-slate-100 disabled:opacity-40 transition-colors"
                >
                  +
                </button>
              </div>

              <button
                type="button"
                onClick={handleAddToCart}
                disabled={!product.in_stock || product.stock_quantity <= 0}
                className={`flex-1 inline-flex items-center justify-center gap-2 py-3 px-6 rounded-xl font-semibold text-sm transition-all shadow-md ${
                  added
                    ? 'bg-emerald-600 text-white shadow-emerald-500/20'
                    : !product.in_stock || product.stock_quantity <= 0
                    ? 'bg-slate-200 text-slate-400 cursor-not-allowed shadow-none'
                    : 'bg-blue-600 hover:bg-blue-700 text-white shadow-blue-500/25 active:scale-[0.98]'
                }`}
              >
                {added ? (
                  <>
                    <Check className="w-5 h-5" />
                    <span>Added to Cart!</span>
                  </>
                ) : (
                  <>
                    <ShoppingCart className="w-5 h-5" />
                    <span>Add {quantity} to Cart</span>
                  </>
                )}
              </button>
            </div>
          </div>

          {/* Guarantee Badges */}
          <div className="grid grid-cols-3 gap-3 pt-4 border-t border-slate-200 text-center text-xs text-slate-500">
            <div className="flex flex-col items-center gap-1.5 p-2">
              <Truck className="w-4 h-4 text-slate-700" />
              <span>Fast Tracked Dispatch</span>
            </div>
            <div className="flex flex-col items-center gap-1.5 p-2">
              <ShieldCheck className="w-4 h-4 text-slate-700" />
              <span>2-Year Manufacturer Warranty</span>
            </div>
            <div className="flex flex-col items-center gap-1.5 p-2">
              <RotateCcw className="w-4 h-4 text-slate-700" />
              <span>30-Day Hassle-Free Returns</span>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
