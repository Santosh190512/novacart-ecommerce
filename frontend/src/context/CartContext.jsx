import { createContext, useContext, useEffect, useState, useCallback } from 'react';
import cartApi from '../api/cart';
import AuthContext from './AuthContext';

const CartContext = createContext(null);

const mapBackendItem = (item) => ({
  public_id: item.public_id,
  item_id: item.public_id,
  product_id: item.product.public_id,
  name: item.product.name,
  slug: item.product.slug,
  sku: item.product.sku,
  unitPrice: parseFloat(item.unit_price || item.product.effective_price || 0),
  lineTotal: parseFloat(item.line_total || 0),
  quantity: item.quantity,
  maxStock: item.product.stock_quantity ?? 99,
  image: item.product.primary_image_url || null,
});

export const CartProvider = ({ children }) => {
  const auth = useContext(AuthContext);
  const isAuthenticated = Boolean(auth?.isAuthenticated);
  const [cartData, setCartData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [cartItems, setCartItems] = useState(() => {
    try {
      return JSON.parse(localStorage.getItem('novacart_cart') || '[]');
    } catch {
      return [];
    }
  });

  const syncFromBackend = useCallback((backendCart) => {
    if (!backendCart) return;
    setCartData(backendCart);
    const items = (backendCart.items || []).map(mapBackendItem);
    setCartItems(items);
    try {
      localStorage.setItem('novacart_cart', JSON.stringify(items));
    } catch {
      // ignore storage quota errors
    }
  }, []);

  const refreshCart = useCallback(async () => {
    try {
      setLoading(true);
      setError(null);
      syncFromBackend(await cartApi.getCart());
    } catch {
      // Keep local items if offline
    } finally {
      setLoading(false);
    }
  }, [syncFromBackend]);

  useEffect(() => {
    const syncOnAuth = async () => {
      const guestKey = localStorage.getItem('novacart_session_key');
      if (isAuthenticated && guestKey) {
        try {
          const res = await cartApi.mergeCart(guestKey);
          syncFromBackend(res.cart);
          localStorage.removeItem('novacart_session_key');
          return;
        } catch {
          // Fall back to regular refresh
        }
      }
      refreshCart();
    };
    syncOnAuth();
  }, [isAuthenticated, refreshCart, syncFromBackend]);

  const targetId = (id) => cartItems.find((i) => i.public_id === id || i.item_id === id)?.item_id || id;

  const addToCart = async (product, quantity = 1) => {
    try {
      setError(null);
      const res = await cartApi.addItem(product.public_id, quantity);
      syncFromBackend(res.cart);
      return res;
    } catch (err) {
      if (err.response?.data?.error) {
        setError(err.response.data.error);
        throw new Error(err.response.data.error);
      }
      // Offline fallback for local UI tests
      setCartItems((prev) => {
        const idx = prev.findIndex((i) => i.product_id === product.public_id || i.public_id === product.public_id);
        const unitPrice = parseFloat(product.effective_price || product.discount_price || product.base_price || 0);
        const maxStock = product.stock_quantity ?? 99;
        if (idx > -1) {
          return prev.map((item, i) =>
            i === idx ? { ...item, quantity: Math.min(item.quantity + quantity, maxStock), unitPrice } : item
          );
        }
        return [
          ...prev,
          {
            public_id: product.public_id,
            item_id: product.public_id,
            product_id: product.public_id,
            name: product.name,
            slug: product.slug,
            sku: product.sku,
            unitPrice,
            image: product.primary_image_url || product.primary_image || product.images?.[0]?.image_url || null,
            quantity: Math.min(quantity, maxStock),
            maxStock,
          },
        ];
      });
    }
  };

  const removeFromCart = async (id) => {
    try {
      const res = await cartApi.removeItem(targetId(id));
      syncFromBackend(res.cart);
    } catch {
      setCartItems((prev) => prev.filter((i) => i.public_id !== id && i.item_id !== id));
    }
  };

  const updateQuantity = async (id, quantity) => {
    if (quantity <= 0) return removeFromCart(id);
    try {
      setError(null);
      const res = await cartApi.updateItem(targetId(id), quantity);
      syncFromBackend(res.cart);
    } catch (err) {
      if (err.response?.data?.error) {
        setError(err.response.data.error);
        throw new Error(err.response.data.error);
      }
      setCartItems((prev) =>
        prev.map((i) =>
          i.public_id === id || i.item_id === id ? { ...i, quantity: Math.min(quantity, i.maxStock || 99) } : i
        )
      );
    }
  };

  const clearCart = async () => {
    try {
      const res = await cartApi.clearCart();
      syncFromBackend(res.cart);
    } catch {
      setCartItems([]);
      localStorage.removeItem('novacart_cart');
    }
  };

  const totalItems = cartData?.total_items ?? cartItems.reduce((sum, i) => sum + i.quantity, 0);
  const subtotal = cartData?.subtotal !== undefined ? parseFloat(cartData.subtotal) : cartItems.reduce((sum, i) => sum + i.unitPrice * i.quantity, 0);
  const shippingFee = cartData?.shipping_fee !== undefined ? parseFloat(cartData.shipping_fee) : subtotal === 0 ? 0 : subtotal > 150 ? 0 : 15;
  const estimatedTax = cartData?.estimated_tax !== undefined ? parseFloat(cartData.estimated_tax) : subtotal * 0.08;
  const grandTotal = cartData?.grand_total !== undefined ? parseFloat(cartData.grand_total) : subtotal + shippingFee + estimatedTax;

  return (
    <CartContext.Provider
      value={{
        cartItems, addToCart, removeFromCart, updateQuantity, clearCart, refreshCart,
        totalItems, subtotal, shippingFee, estimatedTax, grandTotal, loading, error,
      }}
    >
      {children}
    </CartContext.Provider>
  );
};

export const useCart = () => {
  const ctx = useContext(CartContext);
  if (!ctx) throw new Error('useCart must be used within a CartProvider');
  return ctx;
};

export default CartContext;
