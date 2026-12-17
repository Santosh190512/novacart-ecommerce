import { Link } from 'react-router-dom';
import { Trash2, ArrowRight, ShoppingBag, ShieldCheck, ArrowLeft } from 'lucide-react';
import { useCart } from '../context/CartContext';
import { getOptimizedImageUrl } from '../utils/image';

export default function ShoppingCart() {
  const { cartItems, removeFromCart, updateQuantity, clearCart, subtotal, shippingFee, estimatedTax, grandTotal, totalItems } = useCart();

  if (cartItems.length === 0) {
    return (
      <div className="max-w-2xl mx-auto py-16 text-center space-y-5">
        <div className="w-16 h-16 bg-blue-50 text-blue-600 rounded-2xl flex items-center justify-center mx-auto">
          <ShoppingBag className="w-8 h-8" />
        </div>
        <h1 className="text-3xl font-bold text-slate-900">Your Cart is Empty</h1>
        <p className="text-sm text-slate-500">Browse our catalog to add products to your cart.</p>
        <Link to="/products" className="inline-flex items-center gap-2 px-6 py-3 bg-blue-600 text-white rounded-xl text-sm font-semibold hover:bg-blue-700">
          <span>Explore Products</span>
          <ArrowRight className="w-4 h-4" />
        </Link>
      </div>
    );
  }

  return (
    <div className="space-y-8 pb-16">
      <div className="flex items-center justify-between border-b border-slate-200 pb-4">
        <div>
          <h1 className="text-3xl font-bold text-slate-900">Shopping Cart</h1>
          <p className="text-sm text-slate-500 mt-1">{totalItems} {totalItems === 1 ? 'item' : 'items'} in your cart.</p>
        </div>
        <button onClick={clearCart} className="text-xs font-semibold text-rose-600 hover:underline">Clear Cart</button>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-8 items-start">
        <div className="lg:col-span-2 space-y-4">
          {cartItems.map((item) => (
            <div key={item.public_id} className="flex flex-col sm:flex-row items-center gap-4 p-4 bg-white rounded-2xl border border-slate-200">
              <Link to={`/products/${item.slug}`} className="w-24 h-24 rounded-xl bg-slate-100 overflow-hidden flex-shrink-0">
                {item.image ? (
                  <img src={getOptimizedImageUrl(item.image, { width: 200, quality: 70 })} alt={item.name} loading="lazy" decoding="async" className="w-full h-full object-cover" />
                ) : (
                  <div className="w-full h-full flex items-center justify-center text-slate-300"><ShoppingBag className="w-8 h-8" /></div>
                )}
              </Link>

              <div className="flex-1 text-center sm:text-left space-y-0.5">
                <span className="text-[10px] font-mono text-slate-400 uppercase">{item.sku}</span>
                <Link to={`/products/${item.slug}`} className="block text-base font-semibold text-slate-900 hover:text-blue-600 line-clamp-1">{item.name}</Link>
                <div className="text-sm font-mono font-bold text-slate-900">${item.unitPrice.toFixed(2)}</div>
              </div>

              <div className="flex items-center gap-3">
                <div className="flex items-center border border-slate-200 rounded-xl bg-slate-50 overflow-hidden">
                  <button onClick={() => updateQuantity(item.public_id, item.quantity - 1)} className="px-3 py-1.5 text-slate-600 hover:bg-slate-200 font-bold">-</button>
                  <span className="px-3 py-1.5 text-xs font-semibold font-mono">{item.quantity}</span>
                  <button onClick={() => updateQuantity(item.public_id, item.quantity + 1)} disabled={item.quantity >= item.maxStock} className="px-3 py-1.5 text-slate-600 hover:bg-slate-200 font-bold disabled:opacity-40">+</button>
                </div>
                <div className="text-sm font-mono font-bold text-slate-950 w-20 text-right">${(item.unitPrice * item.quantity).toFixed(2)}</div>
                <button onClick={() => removeFromCart(item.public_id)} className="p-2 text-slate-400 hover:text-rose-600 rounded-lg hover:bg-rose-50" aria-label="Remove item">
                  <Trash2 className="w-4 h-4" />
                </button>
              </div>
            </div>
          ))}
          <Link to="/products" className="inline-flex items-center gap-1.5 text-sm font-medium text-blue-600 hover:underline pt-2">
            <ArrowLeft className="w-4 h-4" /> Continue Shopping
          </Link>
        </div>

        <div className="bg-white rounded-3xl border border-slate-200 p-6 space-y-5 sticky top-24">
          <h2 className="text-lg font-bold text-slate-900 border-b border-slate-100 pb-3">Order Summary</h2>
          <div className="space-y-2.5 text-sm">
            <div className="flex justify-between text-slate-600"><span>Subtotal</span><span className="font-mono font-semibold">${subtotal.toFixed(2)}</span></div>
            <div className="flex justify-between text-slate-600">
              <span>Shipping</span>
              <span className="font-mono font-semibold">{shippingFee === 0 ? <span className="text-emerald-600">FREE</span> : `$${shippingFee.toFixed(2)}`}</span>
            </div>
            {subtotal > 0 && subtotal <= 150 && (
              <p className="text-[11px] text-amber-700 bg-amber-50 p-2 rounded-lg">Add ${(150 - subtotal).toFixed(2)} more for Free Shipping.</p>
            )}
            <div className="flex justify-between text-slate-600"><span>Estimated Tax (8%)</span><span className="font-mono font-semibold">${estimatedTax.toFixed(2)}</span></div>
            <div className="border-t border-slate-200 pt-3 flex justify-between font-bold text-slate-950">
              <span>Total</span>
              <span className="font-mono text-xl text-blue-600">${grandTotal.toFixed(2)}</span>
            </div>
          </div>
          <Link to="/checkout" className="w-full inline-flex items-center justify-center gap-2 py-3.5 rounded-xl bg-blue-600 hover:bg-blue-700 text-white font-semibold text-sm">
            <span>Proceed to Checkout</span>
            <ArrowRight className="w-4 h-4" />
          </Link>
          <div className="flex items-center justify-center gap-1.5 text-xs text-slate-400">
            <ShieldCheck className="w-4 h-4 text-emerald-500" />
            <span>Secure Checkout</span>
          </div>
        </div>
      </div>
    </div>
  );
}
