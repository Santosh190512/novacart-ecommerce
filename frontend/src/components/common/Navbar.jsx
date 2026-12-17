import { useState } from 'react';
import { Link, useNavigate, useLocation } from 'react-router-dom';
import { ShoppingBag, User, LogOut, Menu, X, Search, Truck } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { useCart } from '../../context/CartContext';

export default function Navbar() {
  const { user, isAuthenticated, logout } = useAuth();
  const { totalItems } = useCart();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const [menuOpen, setMenuOpen] = useState(false);
  const [query, setQuery] = useState('');

  const handleSearch = (e) => {
    e.preventDefault();
    if (!query.trim()) return;
    navigate(`/products?q=${encodeURIComponent(query.trim())}`);
    setQuery('');
    setMenuOpen(false);
  };

  const navLinkCls = (path) =>
    `text-sm font-medium ${pathname === path ? 'text-blue-600 font-semibold' : 'text-slate-600 hover:text-slate-900'}`;

  return (
    <header className="sticky top-0 z-40 bg-white/95 backdrop-blur-md border-b border-slate-200">
      <div className="bg-slate-900 text-slate-200 text-xs py-1.5 px-4 text-center flex items-center justify-center gap-2">
        <Truck className="w-3.5 h-3.5 text-blue-400" />
        <span>
          Free Shipping over <strong>$150</strong> &middot; Use <strong className="text-blue-300 font-mono">WELCOME10</strong> for 10% OFF
        </span>
      </div>

      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between gap-4">
        <Link to="/" onClick={() => setMenuOpen(false)} className="flex items-center gap-2 flex-shrink-0">
          <div className="w-9 h-9 rounded-xl bg-blue-600 flex items-center justify-center text-white">
            <ShoppingBag className="w-5 h-5" />
          </div>
          <span className="text-xl font-bold text-slate-900">Nova<span className="text-blue-600">Cart</span></span>
        </Link>

        <form onSubmit={handleSearch} className="hidden md:flex flex-1 max-w-md relative">
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search keyboards, mice, monitors, audio..."
            className="w-full pl-9 pr-4 py-2 text-sm bg-slate-100 focus:bg-white rounded-full border border-transparent focus:border-blue-500 focus:outline-none"
          />
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
        </form>

        <nav className="hidden md:flex items-center gap-6">
          <Link to="/products" className={navLinkCls('/products')}>Shop All</Link>
          {isAuthenticated ? (
            <>
              <Link to="/orders" className={navLinkCls('/orders')}>My Orders</Link>
              <Link to="/profile" className={`flex items-center gap-1.5 ${navLinkCls('/profile')}`}>
                <User className="w-4 h-4" />
                <span>{user?.profile?.first_name || user?.email?.split('@')[0] || 'Profile'}</span>
              </Link>
              <button onClick={logout} title="Sign out" className="p-1.5 text-slate-500 hover:text-rose-600 rounded-lg hover:bg-slate-100">
                <LogOut className="w-4 h-4" />
              </button>
            </>
          ) : (
            <div className="flex items-center gap-3">
              <Link to="/login" className="text-sm font-semibold text-slate-700 hover:text-blue-600">Log in</Link>
              <Link to="/register" className="px-3.5 py-1.5 text-sm font-semibold text-white bg-blue-600 hover:bg-blue-700 rounded-lg">Sign up</Link>
            </div>
          )}
          <Link to="/cart" aria-label="View Shopping Cart" className="relative p-2 text-slate-700 hover:text-blue-600 rounded-full hover:bg-slate-100">
            <ShoppingBag className="w-5 h-5" />
            {totalItems > 0 && (
              <span className="absolute -top-1 -right-1 bg-blue-600 text-white text-[11px] font-bold w-5 h-5 rounded-full flex items-center justify-center">
                {totalItems}
              </span>
            )}
          </Link>
        </nav>

        <div className="flex md:hidden items-center gap-2">
          <Link to="/cart" onClick={() => setMenuOpen(false)} aria-label="View Shopping Cart" className="relative p-2 text-slate-700">
            <ShoppingBag className="w-6 h-6" />
            {totalItems > 0 && (
              <span className="absolute -top-1 -right-1 bg-blue-600 text-white text-xs font-bold w-5 h-5 rounded-full flex items-center justify-center">
                {totalItems}
              </span>
            )}
          </Link>
          <button onClick={() => setMenuOpen(!menuOpen)} aria-label="Toggle navigation menu" className="p-2 text-slate-700">
            {menuOpen ? <X className="w-6 h-6" /> : <Menu className="w-6 h-6" />}
          </button>
        </div>
      </div>

      {menuOpen && (
        <div className="md:hidden border-t border-slate-200 bg-white px-4 py-4 space-y-3">
          <form onSubmit={handleSearch} className="relative">
            <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search products..." className="w-full pl-9 pr-4 py-2 text-sm bg-slate-100 rounded-lg focus:outline-none" />
            <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
          </form>
          <div className="flex flex-col space-y-1">
            <Link to="/products" onClick={() => setMenuOpen(false)} className="px-3 py-2 rounded-lg text-sm font-medium text-slate-700 hover:bg-slate-100">Shop All</Link>
            {isAuthenticated ? (
              <>
                <Link to="/orders" onClick={() => setMenuOpen(false)} className="px-3 py-2 rounded-lg text-sm font-medium text-slate-700 hover:bg-slate-100">My Orders</Link>
                <Link to="/profile" onClick={() => setMenuOpen(false)} className="px-3 py-2 rounded-lg text-sm font-medium text-slate-700 hover:bg-slate-100">Profile</Link>
                <button onClick={() => { logout(); setMenuOpen(false); }} className="text-left px-3 py-2 rounded-lg text-sm font-medium text-rose-600 hover:bg-rose-50">Sign Out</button>
              </>
            ) : (
              <div className="grid grid-cols-2 gap-2 pt-2">
                <Link to="/login" onClick={() => setMenuOpen(false)} className="text-center py-2 border border-slate-300 rounded-lg text-sm font-semibold">Log In</Link>
                <Link to="/register" onClick={() => setMenuOpen(false)} className="text-center py-2 bg-blue-600 text-white rounded-lg text-sm font-semibold">Sign Up</Link>
              </div>
            )}
          </div>
        </div>
      )}
    </header>
  );
}
