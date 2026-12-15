import { useState } from 'react';
import { Link } from 'react-router-dom';
import { ShoppingCart, Check, Sparkles } from 'lucide-react';
import { useCart } from '../../context/CartContext';
import { getOptimizedImageUrl } from '../../utils/image';

export default function ProductCard({ product }) {
  const { addToCart } = useCart();
  const [justAdded, setJustAdded] = useState(false);
  const [imgLoaded, setImgLoaded] = useState(false);

  const basePrice = parseFloat(product.base_price || 0);
  const discountPrice = product.discount_price ? parseFloat(product.discount_price) : null;
  const effectivePrice = discountPrice !== null ? discountPrice : basePrice;
  const hasDiscount = discountPrice !== null && discountPrice < basePrice;
  const discountPercent = hasDiscount ? Math.round(((basePrice - discountPrice) / basePrice) * 100) : 0;

  const rawImageUrl =
    product.primary_image ||
    product.primary_image_url ||
    (product.images && product.images[0]?.image_url) ||
    null;
  const imageUrl = getOptimizedImageUrl(rawImageUrl, { width: 480, quality: 75 });

  const handleAddToCart = (e) => {
    e.preventDefault();
    e.stopPropagation();
    if (!product.in_stock && product.stock_quantity <= 0) return;

    addToCart(product, 1);
    setJustAdded(true);
    setTimeout(() => setJustAdded(false), 1500);
  };

  return (
    <div className="group relative flex flex-col bg-white rounded-2xl border border-slate-200 hover:border-slate-300 hover:shadow-xl transition-all duration-300 overflow-hidden">
      {/* Badges Overlay */}
      <div className="absolute top-3 left-3 z-10 flex flex-col gap-1.5">
        {product.is_featured && (
          <span className="inline-flex items-center gap-1 bg-amber-500 text-white text-[11px] font-bold px-2 py-0.5 rounded-full shadow-sm">
            <Sparkles className="w-3 h-3" />
            Featured
          </span>
        )}
        {hasDiscount && (
          <span className="bg-rose-600 text-white text-[11px] font-bold px-2 py-0.5 rounded-full shadow-sm">
            -{discountPercent}%
          </span>
        )}
      </div>

      {/* Stock badge */}
      <div className="absolute top-3 right-3 z-10">
        {!product.in_stock || product.stock_quantity <= 0 ? (
          <span className="bg-slate-900/80 backdrop-blur-sm text-slate-200 text-[11px] font-semibold px-2.5 py-0.5 rounded-full">
            Out of Stock
          </span>
        ) : product.stock_quantity <= 5 ? (
          <span className="bg-amber-100 text-amber-800 text-[11px] font-semibold px-2 py-0.5 rounded-full">
            Only {product.stock_quantity} left
          </span>
        ) : null}
      </div>

      {/* Product Image Link with Skeleton Shimmer */}
      <Link to={`/products/${product.slug}`} className="relative block aspect-square bg-slate-100 overflow-hidden">
        {imageUrl ? (
          <>
            {!imgLoaded && <div className="absolute inset-0 bg-slate-200 animate-pulse" />}
            <img
              src={imageUrl}
              alt={product.name}
              width="480"
              height="480"
              loading="lazy"
              decoding="async"
              onLoad={() => setImgLoaded(true)}
              className={`w-full h-full object-cover group-hover:scale-105 transition-all duration-500 ${
                imgLoaded ? 'opacity-100' : 'opacity-0'
              }`}
            />
          </>
        ) : (
          <div className="w-full h-full flex flex-col items-center justify-center bg-gradient-to-br from-slate-100 to-slate-200 text-slate-400 p-6 text-center">
            <ShoppingCart className="w-12 h-12 stroke-[1.5] text-slate-300 mb-2" />
            <span className="text-xs font-medium text-slate-400">NovaCart</span>
          </div>
        )}
      </Link>

      {/* Card Body */}
      <div className="flex flex-col flex-1 p-5">
        <div className="flex items-center justify-between text-xs text-slate-500 mb-1.5">
          <span className="font-medium text-blue-600 uppercase tracking-wider text-[11px]">
            {product.category_name || product.category?.name || 'General'}
          </span>
          <span className="font-mono text-slate-400 text-[10px]">{product.sku}</span>
        </div>

        <Link
          to={`/products/${product.slug}`}
          className="text-base font-semibold text-slate-900 group-hover:text-blue-600 transition-colors line-clamp-2 leading-snug mb-3"
          title={product.name}
        >
          {product.name}
        </Link>

        <div className="mt-auto pt-3 border-t border-slate-100 flex items-center justify-between gap-2">
          <div className="flex flex-col">
            <div className="flex items-baseline gap-1.5">
              <span className="text-lg font-bold text-slate-950 font-mono">
                ${effectivePrice.toFixed(2)}
              </span>
              {hasDiscount && (
                <span className="text-xs text-slate-400 line-through font-mono">
                  ${basePrice.toFixed(2)}
                </span>
              )}
            </div>
          </div>

          <button
            onClick={handleAddToCart}
            disabled={!product.in_stock && product.stock_quantity <= 0}
            className={`inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-xl text-xs font-semibold transition-all ${
              justAdded
                ? 'bg-emerald-600 text-white shadow-sm'
                : !product.in_stock && product.stock_quantity <= 0
                ? 'bg-slate-100 text-slate-400 cursor-not-allowed'
                : 'bg-blue-600 hover:bg-blue-700 text-white shadow-md shadow-blue-500/20 active:scale-95'
            }`}
            aria-label="Add to Cart"
          >
            {justAdded ? (
              <>
                <Check className="w-3.5 h-3.5" />
                <span>Added</span>
              </>
            ) : (
              <>
                <ShoppingCart className="w-3.5 h-3.5" />
                <span>Add</span>
              </>
            )}
          </button>
        </div>
      </div>
    </div>
  );
}
