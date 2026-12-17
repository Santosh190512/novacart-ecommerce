import { useState, useEffect } from 'react';
import { useParams, Link } from 'react-router-dom';
import { ShoppingCart, Check, ArrowLeft, ShieldCheck, Truck, RotateCcw, Sparkles, Package, Layers } from 'lucide-react';
import catalogApi from '../api/catalog';
import { useCart } from '../context/CartContext';
import LoadingSpinner from '../components/common/LoadingSpinner';
import ErrorMessage from '../components/common/ErrorMessage';
import { getOptimizedImageUrl } from '../utils/image';

export default function ProductDetails() {
  const { slug } = useParams();
  const { addToCart } = useCart();

  const [product, setProduct] = useState(null);
  const [selectedImage, setSelectedImage] = useState(null);
  const [quantity, setQuantity] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [added, setAdded] = useState(false);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    catalogApi.getProduct(slug)
      .then((data) => {
        if (!active) return;
        setProduct(data);
        const primary = data.images?.find((img) => img.is_primary)?.image_url || data.images?.[0]?.image_url || null;
        setSelectedImage(primary);
      })
      .catch((err) => {
        if (!active) return;
        setError(
          err.response?.status === 404
            ? 'Product not found.'
            : 'Unable to load product details right now. Please try again.'
        );
      })
      .finally(() => active && setLoading(false));
    return () => { active = false; };
  }, [slug]);

  if (loading) return <LoadingSpinner size="lg" message="Loading product..." />;
  if (error || !product) {
    return (
      <div className="py-12 text-center space-y-4">
        <ErrorMessage title="Product Unavailable" message={error || 'Product not found.'} />
        <Link to="/products" className="inline-flex items-center gap-2 px-5 py-2.5 bg-blue-600 text-white rounded-xl text-sm font-semibold">
          <ArrowLeft className="w-4 h-4" />
          <span>Back to Catalog</span>
        </Link>
      </div>
    );
  }

  const basePrice = parseFloat(product.base_price || 0);
  const discountPrice = product.discount_price ? parseFloat(product.discount_price) : null;
  const effectivePrice = discountPrice ?? basePrice;
  const hasDiscount = discountPrice !== null && discountPrice < basePrice;
  const discountPercent = hasDiscount ? Math.round(((basePrice - discountPrice) / basePrice) * 100) : 0;
  const inStock = product.in_stock && product.stock_quantity > 0;
  const catSlug = product.category_slug || product.category?.slug;
  const catName = product.category_name || product.category?.name || 'Hardware';

  const handleAddToCart = () => {
    if (!inStock) return;
    addToCart(product, quantity);
    setAdded(true);
    setTimeout(() => setAdded(false), 2000);
  };

  return (
    <div className="space-y-8 pb-16">
      <nav className="flex items-center gap-2 text-xs text-slate-500 pt-2">
        <Link to="/" className="hover:text-slate-900">Home</Link>
        <span>/</span>
        <Link to="/products" className="hover:text-slate-900">Products</Link>
        {catSlug && (
          <>
            <span>/</span>
            <Link to={`/products?category=${catSlug}`} className="hover:text-slate-900">{catName}</Link>
          </>
        )}
        <span>/</span>
        <span className="text-slate-900 font-medium truncate max-w-xs">{product.name}</span>
      </nav>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-10 items-start">
        <div className="space-y-4">
          <div className="relative aspect-square bg-slate-100 rounded-3xl border border-slate-200 overflow-hidden">
            {selectedImage ? (
              <img src={getOptimizedImageUrl(selectedImage, { width: 800, quality: 80 })} alt={product.name} decoding="async" className="w-full h-full object-cover" />
            ) : (
              <div className="w-full h-full flex flex-col items-center justify-center text-slate-400">
                <Package className="w-16 h-16 stroke-[1.2] text-slate-300 mb-2" />
                <span className="text-sm">No image available</span>
              </div>
            )}
            <div className="absolute top-4 left-4 flex flex-col gap-2">
              {product.is_featured && (
                <span className="inline-flex items-center gap-1 bg-amber-500 text-white text-xs font-bold px-3 py-1 rounded-full">
                  <Sparkles className="w-3.5 h-3.5" /> Featured
                </span>
              )}
              {hasDiscount && (
                <span className="bg-rose-600 text-white text-xs font-bold px-3 py-1 rounded-full">Save {discountPercent}%</span>
              )}
            </div>
          </div>

          {product.images?.length > 1 && (
            <div className="flex gap-3 overflow-x-auto pb-2">
              {product.images.map((img, idx) => (
                <button
                  key={img.public_id || idx}
                  onClick={() => setSelectedImage(img.image_url)}
                  className={`w-20 h-20 rounded-xl overflow-hidden border-2 flex-shrink-0 bg-slate-100 ${
                    selectedImage === img.image_url ? 'border-blue-600' : 'border-slate-200 opacity-75 hover:opacity-100'
                  }`}
                >
                  <img src={getOptimizedImageUrl(img.image_url, { width: 160, quality: 70 })} alt={img.alt_text || product.name} loading="lazy" decoding="async" className="w-full h-full object-cover" />
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="space-y-5">
          <div>
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-blue-600 mb-1">
              <span>{catName}</span>
              <span className="text-slate-300">•</span>
              <span className="font-mono text-slate-500">SKU: {product.sku}</span>
            </div>
            <h1 className="text-3xl font-extrabold text-slate-900">{product.name}</h1>
          </div>

          <div className="p-4 rounded-2xl bg-slate-50 border border-slate-200 flex items-baseline gap-3">
            <span className="text-3xl font-extrabold text-slate-950 font-mono">${effectivePrice.toFixed(2)}</span>
            {hasDiscount && <span className="text-base text-slate-400 line-through font-mono">${basePrice.toFixed(2)}</span>}
            <span className="text-xs text-slate-500 ml-auto">Taxes & shipping at checkout</span>
          </div>

          <div className="flex items-center gap-2 text-sm font-semibold text-slate-800">
            <span className={`w-2.5 h-2.5 rounded-full ${inStock ? 'bg-emerald-500' : 'bg-rose-500'}`} />
            <span>{inStock ? `In Stock (${product.stock_quantity} available)` : 'Out of Stock'}</span>
          </div>

          {product.description && <p className="text-sm text-slate-600 leading-relaxed border-t border-slate-200 pt-4">{product.description}</p>}

          {product.attributes && Object.keys(product.attributes).length > 0 && (
            <div className="border-t border-slate-200 pt-4 space-y-2">
              <h3 className="text-xs font-semibold uppercase text-slate-500 flex items-center gap-1.5">
                <Layers className="w-3.5 h-3.5" /> Specifications
              </h3>
              <div className="grid grid-cols-2 gap-2 text-xs">
                {Object.entries(product.attributes).map(([key, val]) => (
                  <div key={key} className="bg-slate-50 p-2.5 rounded-lg border border-slate-200/60">
                    <span className="text-slate-500 capitalize">{key.replace(/_/g, ' ')}:</span>
                    <span className="font-semibold text-slate-900 ml-1">{String(val)}</span>
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="border-t border-slate-200 pt-5 flex items-center gap-4">
            <div className="flex items-center border border-slate-200 rounded-xl bg-white overflow-hidden">
              <button type="button" onClick={() => setQuantity(Math.max(1, quantity - 1))} disabled={quantity <= 1 || !inStock} className="px-3.5 py-2.5 text-slate-600 hover:bg-slate-100 disabled:opacity-40">-</button>
              <span className="px-4 py-2.5 text-sm font-semibold font-mono">{quantity}</span>
              <button type="button" onClick={() => setQuantity(Math.min(product.stock_quantity, quantity + 1))} disabled={quantity >= product.stock_quantity || !inStock} className="px-3.5 py-2.5 text-slate-600 hover:bg-slate-100 disabled:opacity-40">+</button>
            </div>
            <button
              type="button"
              onClick={handleAddToCart}
              disabled={!inStock}
              className={`flex-1 inline-flex items-center justify-center gap-2 py-3 px-6 rounded-xl font-semibold text-sm ${
                added ? 'bg-emerald-600 text-white' : !inStock ? 'bg-slate-200 text-slate-400 cursor-not-allowed' : 'bg-blue-600 hover:bg-blue-700 text-white'
              }`}
            >
              {added ? <><Check className="w-5 h-5" /><span>Added to Cart!</span></> : <><ShoppingCart className="w-5 h-5" /><span>Add {quantity} to Cart</span></>}
            </button>
          </div>

          <div className="grid grid-cols-3 gap-3 pt-4 border-t border-slate-200 text-center text-xs text-slate-500">
            <div className="flex flex-col items-center gap-1"><Truck className="w-4 h-4 text-slate-700" /><span>Fast Dispatch</span></div>
            <div className="flex flex-col items-center gap-1"><ShieldCheck className="w-4 h-4 text-slate-700" /><span>2-Year Warranty</span></div>
            <div className="flex flex-col items-center gap-1"><RotateCcw className="w-4 h-4 text-slate-700" /><span>30-Day Returns</span></div>
          </div>
        </div>
      </div>
    </div>
  );
}
