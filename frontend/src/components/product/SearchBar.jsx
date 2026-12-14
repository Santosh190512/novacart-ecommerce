import { useState, useEffect } from 'react';
import { Search, X } from 'lucide-react';

export default function SearchBar({
  value = '',
  onChange,
  placeholder = 'Search products by name or SKU...',
  className = '',
  debounceMs = 350,
}) {
  const [query, setQuery] = useState(value);

  // Sync external value
  useEffect(() => {
    setQuery(value);
  }, [value]);

  // Debounced callback to reduce unnecessary network traffic
  useEffect(() => {
    const handler = setTimeout(() => {
      if (query !== value && onChange) {
        onChange(query);
      }
    }, debounceMs);

    return () => clearTimeout(handler);
  }, [query, debounceMs, onChange, value]);

  const handleClear = () => {
    setQuery('');
    if (onChange) onChange('');
  };

  return (
    <div className={`relative w-full ${className}`}>
      <div className="absolute inset-y-0 left-0 pl-3.5 flex items-center pointer-events-none text-slate-400">
        <Search className="w-5 h-5" />
      </div>
      <input
        type="text"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        placeholder={placeholder}
        className="w-full pl-10 pr-10 py-2.5 text-sm bg-white rounded-xl border border-slate-200 text-slate-900 placeholder:text-slate-400 focus:outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 shadow-sm transition-all"
      />
      {query && (
        <button
          type="button"
          onClick={handleClear}
          className="absolute inset-y-0 right-0 pr-3 flex items-center text-slate-400 hover:text-slate-600"
          aria-label="Clear search query"
        >
          <X className="w-4 h-4" />
        </button>
      )}
    </div>
  );
}
