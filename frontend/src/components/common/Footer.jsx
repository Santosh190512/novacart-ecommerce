import { Link } from 'react-router-dom';
import { ShoppingBag, ShieldCheck, Truck, RotateCcw, Headphones } from 'lucide-react';

export default function Footer() {
  return (
    <footer className="bg-slate-950 text-slate-400 border-t border-slate-800 pt-14 pb-10 mt-20">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <div className="grid grid-cols-1 md:grid-cols-4 gap-10">
          {/* Brand Info */}
          <div className="space-y-4">
            <div className="flex items-center gap-2">
              <div className="w-8 h-8 rounded-lg bg-blue-600 flex items-center justify-center text-white">
                <ShoppingBag className="w-4 h-4" />
              </div>
              <span className="text-xl font-bold tracking-tight text-white">
                Nova<span className="text-blue-500">Cart</span>
              </span>
            </div>
            <p className="text-sm text-slate-400 leading-relaxed">
              Curated mechanical keyboards, precision mice, 4K monitors, and studio audio built for modern workspaces.
            </p>
          </div>

          {/* Quick Shop Links */}
          <div>
            <h4 className="text-sm font-semibold uppercase tracking-wider text-white mb-4">Shop &amp; Explore</h4>
            <ul className="space-y-2.5 text-sm">
              <li>
                <Link to="/products" className="hover:text-blue-400 transition-colors">
                  All Products
                </Link>
              </li>
              <li>
                <Link to="/products?is_featured=true" className="hover:text-blue-400 transition-colors">
                  Featured Gear
                </Link>
              </li>
              <li>
                <Link to="/products?in_stock=true" className="hover:text-blue-400 transition-colors">
                  In-Stock Items
                </Link>
              </li>
              <li>
                <Link to="/cart" className="hover:text-blue-400 transition-colors">
                  Shopping Cart
                </Link>
              </li>
            </ul>
          </div>

          {/* Account & Orders */}
          <div>
            <h4 className="text-sm font-semibold uppercase tracking-wider text-white mb-4">Account</h4>
            <ul className="space-y-2.5 text-sm">
              <li>
                <Link to="/profile" className="hover:text-blue-400 transition-colors">
                  User Profile
                </Link>
              </li>
              <li>
                <Link to="/orders" className="hover:text-blue-400 transition-colors">
                  Order History
                </Link>
              </li>
              <li>
                <Link to="/login" className="hover:text-blue-400 transition-colors">
                  Sign In
                </Link>
              </li>
              <li>
                <Link to="/register" className="hover:text-blue-400 transition-colors">
                  Create Account
                </Link>
              </li>
            </ul>
          </div>

          {/* Customer Guarantees */}
          <div>
            <h4 className="text-sm font-semibold uppercase tracking-wider text-white mb-4">Customer Care</h4>
            <ul className="space-y-2.5 text-xs text-slate-400">
              <li className="flex items-center gap-2">
                <Truck className="w-3.5 h-3.5 text-blue-400" />
                <span>Free Express Shipping over $150</span>
              </li>
              <li className="flex items-center gap-2">
                <ShieldCheck className="w-3.5 h-3.5 text-emerald-400" />
                <span>2-Year Genuine Hardware Warranty</span>
              </li>
              <li className="flex items-center gap-2">
                <RotateCcw className="w-3.5 h-3.5 text-amber-400" />
                <span>30-Day Easy Replacement &amp; Returns</span>
              </li>
              <li className="flex items-center gap-2">
                <Headphones className="w-3.5 h-3.5 text-purple-400" />
                <span>Dedicated Order Support</span>
              </li>
            </ul>
          </div>
        </div>

        <div className="border-t border-slate-900 mt-10 pt-6 flex flex-col sm:flex-row items-center justify-between text-xs text-slate-400 gap-4">
          <p>&copy; {new Date().getFullYear()} NovaCart. All rights reserved.</p>
          <p>Secure Payments &middot; Card, UPI &amp; Razorpay</p>
        </div>
      </div>
    </footer>
  );
}
