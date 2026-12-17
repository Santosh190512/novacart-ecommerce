import { Link } from 'react-router-dom';
import { ShoppingBag, ShieldCheck, Truck, RotateCcw, Headphones } from 'lucide-react';

export default function Footer() {
  return (
    <footer className="bg-slate-950 text-slate-400 border-t border-slate-800 pt-12 pb-8 mt-16">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <div className="grid grid-cols-1 md:grid-cols-4 gap-8 text-sm">
          <div className="space-y-3">
            <div className="flex items-center gap-2 text-white font-bold text-xl">
              <div className="w-8 h-8 rounded-lg bg-blue-600 flex items-center justify-center"><ShoppingBag className="w-4 h-4" /></div>
              <span>Nova<span className="text-blue-500">Cart</span></span>
            </div>
            <p className="text-xs leading-relaxed">Mechanical keyboards, wireless mice, 4K monitors, and studio audio for modern workspaces.</p>
          </div>

          <div>
            <h4 className="font-semibold uppercase text-xs text-white mb-3">Shop</h4>
            <ul className="space-y-2">
              <li><Link to="/products" className="hover:text-blue-400">All Products</Link></li>
              <li><Link to="/products?is_featured=true" className="hover:text-blue-400">Featured Gear</Link></li>
              <li><Link to="/products?in_stock=true" className="hover:text-blue-400">In-Stock Items</Link></li>
              <li><Link to="/cart" className="hover:text-blue-400">Shopping Cart</Link></li>
            </ul>
          </div>

          <div>
            <h4 className="font-semibold uppercase text-xs text-white mb-3">Account</h4>
            <ul className="space-y-2">
              <li><Link to="/profile" className="hover:text-blue-400">User Profile</Link></li>
              <li><Link to="/orders" className="hover:text-blue-400">Order History</Link></li>
              <li><Link to="/login" className="hover:text-blue-400">Sign In</Link></li>
              <li><Link to="/register" className="hover:text-blue-400">Create Account</Link></li>
            </ul>
          </div>

          <div>
            <h4 className="font-semibold uppercase text-xs text-white mb-3">Customer Care</h4>
            <ul className="space-y-2 text-xs">
              <li className="flex items-center gap-2"><Truck className="w-3.5 h-3.5 text-blue-400" /> Free Shipping over $150</li>
              <li className="flex items-center gap-2"><ShieldCheck className="w-3.5 h-3.5 text-emerald-400" /> 2-Year Warranty</li>
              <li className="flex items-center gap-2"><RotateCcw className="w-3.5 h-3.5 text-amber-400" /> 30-Day Easy Returns</li>
              <li className="flex items-center gap-2"><Headphones className="w-3.5 h-3.5 text-purple-400" /> Order Support</li>
            </ul>
          </div>
        </div>

        <div className="border-t border-slate-900 mt-8 pt-6 flex flex-col sm:flex-row items-center justify-between text-xs gap-2">
          <p>&copy; {new Date().getFullYear()} NovaCart. All rights reserved.</p>
          <p>Secure Payments &middot; Card, UPI &amp; Razorpay</p>
        </div>
      </div>
    </footer>
  );
}
