import { createContext, useContext, useEffect, useState, useMemo, useCallback } from 'react';
import cartApi from '../api/cart';
import AuthContext from './AuthContext';

const CartContext = createContext(null);

export const CartProvider = ({ children }) => {
  const auth = useContext(AuthContext);
  const user = auth?.user || null;
  const isAuthenticated = !!auth?.isAuthenticated;
  const [cartData, setCartData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  // Local fallback storage
  const [localItems, setLocalItems] = useState(() => {
    try {
      const stored = localStorage.getItem('novacart_cart');
      return stored ? JSON.parse(stored) : [];
    } catch {
      return [];
    }
  });

  const syncStateFromBackendCart = useCallback((backendCart) => {
    if (!backendCart) return;
    setCartData(backendCart);
    const mapped = (backendCart.items || []).map((item) => ({
      public_id: item.public_id, // CartItem public id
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
    }));
    setLocalItems(mapped);
    try {
      localStorage.setItem('novacart_cart', JSON.stringify(mapped));
    } catch (e) {
      console.warn('Could not cache cart locally', e);
    }
  }, []);

  const refreshCart = useCallback(async () => {
    try {
      setLoading(true);
      setError(null);
      const data = await cartApi.getCart();
      syncStateFromBackendCart(data);
    } catch (err) {
      // Backend might be offline or initializing, keep local state
      console.warn('Backend cart fetch skipped, using local fallback:', err.message);
    } finally {
      setLoading(false);
    }
  }, [syncStateFromBackendCart]);

  // Merge guest session cart when user logs in
  useEffect(() => {
    const handleLoginMerge = async () => {
      const guestSession = localStorage.getItem('novacart_session_key');
      if (isAuthenticated && guestSession) {
        try {
          const res = await cartApi.mergeCart(guestSession);
          syncStateFromBackendCart(res.cart);
          localStorage.removeItem('novacart_session_key');
          return;
        } catch (err) {
          console.warn('Guest cart merge failed:', err);
        }
      }
      refreshCart();
    };

    handleLoginMerge();
  }, [isAuthenticated, refreshCart, syncStateFromBackendCart]);

  const addToCart = async (product, quantity = 1) => {
    try {
      setError(null);
      // Try backend first
      const res = await cartApi.addItem(product.public_id, quantity);
      syncStateFromBackendCart(res.cart);
      return res;
    } catch (err) {
      // If server error with stock message, throw so UI can show alert
      if (err.response?.data?.error) {
        setError(err.response.data.error);
        throw new Error(err.response.data.error);
      }
      // Offline fallback: update local items
      setLocalItems((prev) => {
        const existingIdx = prev.findIndex((item) => item.product_id === product.public_id || item.public_id === product.public_id);
        const unitPrice = parseFloat(product.effective_price || product.discount_price || product.base_price || 0);
        if (existingIdx > -1) {
          const updated = [...prev];
          const newQty = Math.min(updated[existingIdx].quantity + quantity, product.stock_quantity ?? 99);
          updated[existingIdx] = { ...updated[existingIdx], quantity: newQty, unitPrice };
          return updated;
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
            image: product.primary_image_url || (product.images && product.images[0]?.image_url) || null,
            quantity: Math.min(quantity, product.stock_quantity ?? 99),
            maxStock: product.stock_quantity ?? 99,
          },
        ];
      });
    }
  };

  const updateQuantity = async (itemIdOrProductId, quantity) => {
    if (quantity <= 0) {
      return removeFromCart(itemIdOrProductId);
    }

    try {
      setError(null);
      // Find item
      const item = localItems.find((i) => i.public_id === itemIdOrProductId || i.item_id === itemIdOrProductId);
      const targetId = item?.item_id || itemIdOrProductId;

      const res = await cartApi.updateItem(targetId, quantity);
      syncStateFromBackendCart(res.cart);
    } catch (err) {
      if (err.response?.data?.error) {
        setError(err.response.data.error);
        throw new Error(err.response.data.error);
      }
      setLocalItems((prev) =>
        prev.map((i) => {
          if (i.public_id === itemIdOrProductId || i.item_id === itemIdOrProductId) {
            return { ...i, quantity: Math.min(quantity, i.maxStock || 99) };
          }
          return i;
        })
      );
    }
  };

  const removeFromCart = async (itemIdOrProductId) => {
    try {
      const item = localItems.find((i) => i.public_id === itemIdOrProductId || i.item_id === itemIdOrProductId);
      const targetId = item?.item_id || itemIdOrProductId;

      const res = await cartApi.removeItem(targetId);
      syncStateFromBackendCart(res.cart);
    } catch {
      setLocalItems((prev) => prev.filter((i) => i.public_id !== itemIdOrProductId && i.item_id !== itemIdOrProductId));
    }
  };

  const clearCart = async () => {
    try {
      const res = await cartApi.clearCart();
      syncStateFromBackendCart(res.cart);
    } catch {
      setLocalItems([]);
      try {
        localStorage.removeItem('novacart_cart');
      } catch (e) {
        // ignore
      }
    }
  };

  const cartItems = localItems;

  const totalItems = useMemo(() => {
    if (cartData?.total_items !== undefined) return cartData.total_items;
    return cartItems.reduce((acc, item) => acc + item.quantity, 0);
  }, [cartData, cartItems]);

  const subtotal = useMemo(() => {
    if (cartData?.subtotal !== undefined) return parseFloat(cartData.subtotal);
    return cartItems.reduce((acc, item) => acc + item.unitPrice * item.quantity, 0);
  }, [cartData, cartItems]);

  const shippingFee = useMemo(() => {
    if (cartData?.shipping_fee !== undefined) return parseFloat(cartData.shipping_fee);
    if (subtotal === 0) return 0;
    return subtotal > 150 ? 0 : 15;
  }, [cartData, subtotal]);

  const estimatedTax = useMemo(() => {
    if (cartData?.estimated_tax !== undefined) return parseFloat(cartData.estimated_tax);
    return subtotal * 0.08;
  }, [cartData, subtotal]);

  const grandTotal = useMemo(() => {
    if (cartData?.grand_total !== undefined) return parseFloat(cartData.grand_total);
    return subtotal + shippingFee + estimatedTax;
  }, [cartData, subtotal, shippingFee, estimatedTax]);

  return (
    <CartContext.Provider
      value={{
        cartItems,
        addToCart,
        removeFromCart,
        updateQuantity,
        clearCart,
        refreshCart,
        totalItems,
        subtotal,
        shippingFee,
        estimatedTax,
        grandTotal,
        loading,
        error,
      }}
    >
      {children}
    </CartContext.Provider>
  );
};

export const useCart = () => {
  const context = useContext(CartContext);
  if (!context) {
    throw new Error('useCart must be used within a CartProvider');
  }
  return context;
};

export default CartContext;
