import { Link } from 'react-router-dom';
import { ShoppingBag, Shield, Terminal, Database, Cpu } from 'lucide-react';

export default function Footer() {
  return (
    <footer className="bg-slate-950 text-slate-400 border-t border-slate-800 pt-16 pb-12 mt-20">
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
              Engineered with modern Full-Stack best practices: React 19, Tailwind CSS v4, Django REST Framework, PostgreSQL 16, and Redis.
            </p>
            <div className="flex items-center gap-3 pt-2 text-slate-500">
              <div className="flex items-center gap-1.5 text-xs font-mono bg-slate-900 border border-slate-800 rounded-md px-2.5 py-1 text-slate-300">
                <Terminal className="w-3.5 h-3.5 text-emerald-400" />
                <span>REST API v1</span>
              </div>
              <div className="flex items-center gap-1.5 text-xs font-mono bg-slate-900 border border-slate-800 rounded-md px-2.5 py-1 text-slate-300">
                <Database className="w-3.5 h-3.5 text-blue-400" />
                <span>PostgreSQL 16</span>
              </div>
            </div>
          </div>

          {/* Quick Shop Links */}
          <div>
            <h4 className="text-sm font-semibold uppercase tracking-wider text-white mb-4">Shop & Explore</h4>
            <ul className="space-y-2.5 text-sm">
              <li>
                <Link to="/products" className="hover:text-blue-400 transition-colors">
                  All Products
                </Link>
              </li>
              <li>
                <Link to="/products?is_featured=true" className="hover:text-blue-400 transition-colors">
                  Featured Hardware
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
                  Customer Sign In
                </Link>
              </li>
              <li>
                <Link to="/register" className="hover:text-blue-400 transition-colors">
                  Create Account
                </Link>
              </li>
            </ul>
          </div>

          {/* CS & System Design Architecture */}
          <div>
            <h4 className="text-sm font-semibold uppercase tracking-wider text-white mb-4">Core CS Pillars</h4>
            <ul className="space-y-2 text-xs text-slate-400">
              <li className="flex items-center gap-2">
                <Shield className="w-3.5 h-3.5 text-emerald-400" />
                <span>JWT Dual-Token Security & RBAC</span>
              </li>
              <li className="flex items-center gap-2">
                <Database className="w-3.5 h-3.5 text-blue-400" />
                <span>3NF Schema & Partial Unique Constraints</span>
              </li>
              <li className="flex items-center gap-2">
                <Cpu className="w-3.5 h-3.5 text-purple-400" />
                <span>O(1) SQL via Select/Prefetch Related</span>
              </li>
              <li className="flex items-center gap-2">
                <Terminal className="w-3.5 h-3.5 text-amber-400" />
                <span>Dual-ID Pattern (UUID4 + BigInt PK)</span>
              </li>
            </ul>
          </div>
        </div>

        <div className="border-t border-slate-900 mt-12 pt-8 flex flex-col sm:flex-row items-center justify-between text-xs text-slate-400 gap-4">
          <p>© {new Date().getFullYear()} NovaCart E-Commerce. All rights reserved.</p>
          <p className="font-mono">Production-Minded Portfolio Project</p>
        </div>
      </div>
    </footer>
  );
}
