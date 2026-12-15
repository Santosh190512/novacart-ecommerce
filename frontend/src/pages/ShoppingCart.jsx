import { Link } from 'react-router-dom';
import { Trash2, ArrowRight, ShoppingBag, ShieldCheck, ArrowLeft } from 'lucide-react';
import { useCart } from '../context/CartContext';
import { getOptimizedImageUrl } from '../utils/image';

export default function ShoppingCart() {
  const {
    cartItems,
    removeFromCart,
    updateQuantity,
    clearCart,
    subtotal,
    shippingFee,
    estimatedTax,
    grandTotal,
    totalItems,
  } = useCart();

  if (cartItems.length === 0) {
    return (
      <div className="max-w-3xl mx-auto py-16 px-4 text-center space-y-6">
        <div className="w-20 h-20 bg-blue-50 text-blue-600 rounded-3xl flex items-center justify-center mx-auto shadow-sm">
          <ShoppingBag className="w-10 h-10" />
        </div>
        <div className="space-y-2">
          <h1 className="text-3xl font-bold tracking-tight text-slate-900">Your Cart is Empty</h1>
          <p className="text-sm text-slate-500 max-w-md mx-auto">
            You haven't added any products to your shopping cart yet. Browse our catalog to find hardware and accessories.
          </p>
        </div>
        <Link
          to="/products"
          className="inline-flex items-center gap-2 px-6 py-3.5 bg-blue-600 text-white rounded-xl text-sm font-semibold hover:bg-blue-700 shadow-md shadow-blue-500/25 transition-all"
        >
          <span>Explore Products</span>
          <ArrowRight className="w-4 h-4" />
        </Link>
      </div>
    );
  }

  return (
    <div className="space-y-8 pb-16">
      <div className="flex items-center justify-between border-b border-slate-200 pb-5">
        <div>
          <h1 className="text-3xl font-bold tracking-tight text-slate-900">Shopping Cart</h1>
          <p className="text-sm text-slate-500 mt-1">
            Review your {totalItems} {totalItems === 1 ? 'item' : 'items'} before checkout.
          </p>
        </div>
        <button
          onClick={clearCart}
          className="text-xs font-semibold text-rose-600 hover:text-rose-700 hover:underline"
        >
          Clear Cart
        </button>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-10 items-start">
        {/* Cart Items List */}
        <div className="lg:col-span-2 space-y-4">
          {cartItems.map((item) => (
            <div
              key={item.public_id}
              className="flex flex-col sm:flex-row items-center gap-4 p-5 bg-white rounded-2xl border border-slate-200 shadow-sm"
            >
              {/* Product Image */}
              <Link
                to={`/products/${item.slug}`}
                className="w-24 h-24 sm:w-28 sm:h-28 rounded-xl bg-slate-100 overflow-hidden flex-shrink-0"
              >
                {item.image ? (
                  <img
                    src={getOptimizedImageUrl(item.image, { width: 200, quality: 70 })}
                    alt={item.name}
                    loading="lazy"
                    decoding="async"
                    className="w-full h-full object-cover"
                  />
                ) : (
                  <div className="w-full h-full flex items-center justify-center text-slate-300">
                    <ShoppingBag className="w-8 h-8" />
                  </div>
                )}
              </Link>

              {/* Item Info */}
              <div className="flex-1 text-center sm:text-left space-y-1">
                <span className="text-[10px] font-mono text-slate-400 uppercase">{item.sku}</span>
                <Link
                  to={`/products/${item.slug}`}
                  className="block text-base font-semibold text-slate-900 hover:text-blue-600 transition-colors line-clamp-1"
                >
                  {item.name}
                </Link>
                <div className="text-sm font-mono font-bold text-slate-900">
                  ${item.unitPrice.toFixed(2)}
                </div>
              </div>

              {/* Quantity Controls & Delete */}
              <div className="flex items-center gap-4">
                <div className="flex items-center border border-slate-200 rounded-xl bg-slate-50 overflow-hidden">
                  <button
                    onClick={() => updateQuantity(item.public_id, item.quantity - 1)}
                    className="px-3 py-1.5 text-slate-600 hover:bg-slate-200 font-bold transition-colors"
                  >
                    -
                  </button>
                  <span className="px-3 py-1.5 text-xs font-semibold text-slate-900 font-mono">
                    {item.quantity}
                  </span>
                  <button
                    onClick={() => updateQuantity(item.public_id, item.quantity + 1)}
                    disabled={item.quantity >= item.maxStock}
                    className="px-3 py-1.5 text-slate-600 hover:bg-slate-200 font-bold disabled:opacity-40 transition-colors"
                  >
                    +
                  </button>
                </div>

                <div className="text-sm font-mono font-bold text-slate-950 w-20 text-right">
                  ${(item.unitPrice * item.quantity).toFixed(2)}
                </div>

                <button
                  onClick={() => removeFromCart(item.public_id)}
                  className="p-2 text-slate-400 hover:text-rose-600 transition-colors rounded-lg hover:bg-rose-50"
                  aria-label="Remove item"
                >
                  <Trash2 className="w-4 h-4" />
                </button>
              </div>
            </div>
          ))}

          <div className="pt-2">
            <Link
              to="/products"
              className="inline-flex items-center gap-2 text-sm font-medium text-blue-600 hover:text-blue-700"
            >
              <ArrowLeft className="w-4 h-4" />
              <span>Continue Shopping</span>
            </Link>
          </div>
        </div>

        {/* Order Summary Box */}
        <div className="lg:col-span-1 bg-white rounded-3xl border border-slate-200 p-6 space-y-6 shadow-sm sticky top-24">
          <h2 className="text-lg font-bold text-slate-900 border-b border-slate-100 pb-3">
            Order Summary
          </h2>

          <div className="space-y-3 text-sm">
            <div className="flex justify-between text-slate-600">
              <span>Subtotal ({totalItems} items)</span>
              <span className="font-mono font-semibold text-slate-900">${subtotal.toFixed(2)}</span>
            </div>
            <div className="flex justify-between text-slate-600">
              <span>Shipping Estimate</span>
              <span className="font-mono font-semibold text-slate-900">
                {shippingFee === 0 ? (
                  <span className="text-emerald-600 font-sans font-bold">FREE</span>
                ) : (
                  `$${shippingFee.toFixed(2)}`
                )}
              </span>
            </div>
            {subtotal <= 150 && subtotal > 0 && (
              <p className="text-[11px] text-amber-700 bg-amber-50 p-2 rounded-lg">
                Add ${(150 - subtotal).toFixed(2)} more for <strong>Free Express Shipping</strong>.
              </p>
            )}
            <div className="flex justify-between text-slate-600">
              <span>Estimated Tax (8%)</span>
              <span className="font-mono font-semibold text-slate-900">
                ${estimatedTax.toFixed(2)}
              </span>
            </div>

            <div className="border-t border-slate-200 pt-3 flex justify-between text-base font-bold text-slate-950">
              <span>Total Amount</span>
              <span className="font-mono text-xl text-blue-600">${grandTotal.toFixed(2)}</span>
            </div>
          </div>

          <Link
            to="/checkout"
            className="w-full inline-flex items-center justify-center gap-2 py-3.5 px-6 rounded-xl bg-blue-600 hover:bg-blue-700 text-white font-semibold text-sm shadow-md shadow-blue-500/25 transition-all"
          >
            <span>Proceed to Checkout</span>
            <ArrowRight className="w-4 h-4" />
          </Link>

          <div className="flex items-center justify-center gap-2 text-xs text-slate-400 pt-2">
            <ShieldCheck className="w-4 h-4 text-emerald-500" />
            <span>Guaranteed 256-bit SSL Secure Checkout</span>
          </div>
        </div>
      </div>
    </div>
  );
}
