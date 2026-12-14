import { createContext, useContext, useEffect, useState, useCallback } from 'react';
import ordersApi from '../api/orders';
import AuthContext from './AuthContext';

const OrderContext = createContext(null);

const normalizeAddress = (addr = {}) => ({
  fullName: addr.full_name || addr.fullName || '',
  phoneNumber: addr.phone_number || addr.phoneNumber || '',
  street1: addr.street_line_1 || addr.street1 || '',
  street2: addr.street_line_2 || addr.street2 || '',
  city: addr.city || '',
  state: addr.state || '',
  postalCode: addr.postal_code || addr.postalCode || '',
  country: addr.country || '',
});

const extractApiError = (err, fallback) =>
  err?.response?.data?.error ||
  err?.response?.data?.detail ||
  err?.response?.data?.message ||
  err?.message ||
  fallback;

export const OrderProvider = ({ children }) => {
  const auth = useContext(AuthContext);
  const isAuthenticated = !!auth?.isAuthenticated;
  const [orders, setOrders] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  const normalizeOrder = (raw) => {
    const orderNumber = raw.order_number || raw.id;
    const publicId = raw.public_id || raw.id;
    return {
      ...raw,
      id: orderNumber,
      publicId,
      public_id: publicId,
      orderNumber,
      order_number: orderNumber,
      createdAt: raw.created_at || raw.createdAt || new Date().toISOString(),
      created_at: raw.created_at || raw.createdAt || new Date().toISOString(),
      status: (raw.status || 'PENDING').toUpperCase(),
      statusDisplay: raw.status_display || raw.status,
      paymentStatus: (raw.payment_status || raw.paymentStatus || 'UNPAID').toUpperCase(),
      paymentStatusDisplay: raw.payment_status_display || raw.payment_status || 'Unpaid',
      paymentMethod: raw.payment_method || raw.paymentMethod || 'mock_card',
      transactionId: raw.transaction_id || raw.transactionId || '',
      couponCode: raw.coupon_code || raw.couponCode || '',
      discountAmount: parseFloat(raw.discount_amount || raw.discountAmount || 0),
      subtotal: parseFloat(raw.subtotal || 0),
      shippingFee: parseFloat(raw.shipping_fee || raw.shippingFee || 0),
      estimatedTax: parseFloat(raw.tax_amount || raw.estimatedTax || 0),
      grandTotal: parseFloat(raw.grand_total || raw.grandTotal || 0),
      totalQuantity: raw.total_quantity || raw.items?.length || 1,
      shippingAddress: normalizeAddress(raw.shipping_address_snapshot || raw.shippingAddress || {}),
      payments: raw.payments || [],
      items: (raw.items || []).map((it) => ({
        id: it.public_id || it.id,
        name: it.product_name || it.name,
        sku: it.product_sku || it.sku,
        unitPrice: parseFloat(it.unit_price || it.unitPrice || 0),
        quantity: it.quantity,
        lineTotal: parseFloat(it.line_total || it.lineTotal || 0),
        image: it.image || null,
      })),
    };
  };

  const refreshOrders = useCallback(async () => {
    if (!isAuthenticated) {
      setOrders([]);
      try {
        localStorage.removeItem('novacart_orders');
      } catch {
        // ignore
      }
      return;
    }
    try {
      setLoading(true);
      setError(null);
      const res = await ordersApi.getOrders();
      const list = Array.isArray(res) ? res : res.results || [];
      setOrders(list.map(normalizeOrder));
    } catch (err) {
      setError(extractApiError(err, 'Could not load orders from backend.'));
    } finally {
      setLoading(false);
    }
  }, [isAuthenticated]);

  useEffect(() => {
    refreshOrders();
  }, [refreshOrders]);

  const fetchOrderDetail = useCallback(
    async (publicId) => {
      if (!publicId || !isAuthenticated) return null;
      try {
        const detail = await ordersApi.getOrder(publicId);
        const normalized = normalizeOrder(detail);
        setOrders((prev) =>
          prev.map((o) => (o.publicId === publicId || o.orderNumber === normalized.orderNumber ? normalized : o))
        );
        return normalized;
      } catch {
        return null;
      }
    },
    [isAuthenticated]
  );

  const cancelOrderById = useCallback(async (publicId) => {
    const res = await ordersApi.cancelOrder(publicId);
    const normalized = normalizeOrder(res.order);
    setOrders((prev) =>
      prev.map((o) => (o.publicId === publicId || o.orderNumber === normalized.orderNumber ? normalized : o))
    );
    return normalized;
  }, []);

  /**
   * Step 1: Create a real PENDING / UNPAID order in PostgreSQL + create gateway PaymentIntent.
   * Strictly requires authentication — never creates fake localStorage orders.
   */
  const createOrderAndPaymentIntent = async (orderPayload) => {
    if (!isAuthenticated) {
      throw new Error('Please sign in before placing an order.');
    }

    const idempotencyKey = window.crypto?.randomUUID
      ? window.crypto.randomUUID()
      : `idemp-${Date.now()}-${Math.random().toString(36).substring(2, 9)}`;
    const paymentMethodKey = orderPayload.paymentMethodKey || 'mock_card';

    try {
      setError(null);
      const backendPayload = {
        shipping_address_id: orderPayload.shippingAddressId || null,
        shipping_address_data: orderPayload.shippingAddress || null,
        payment_method: paymentMethodKey,
        coupon_code: orderPayload.couponCode || '',
        idempotency_key: idempotencyKey,
      };

      const orderRes = await ordersApi.createOrder(backendPayload, idempotencyKey);
      const createdOrder = normalizeOrder(orderRes.order);
      setOrders((prev) => [createdOrder, ...prev.filter((o) => o.orderNumber !== createdOrder.orderNumber)]);

      const intentRes = await ordersApi.createPaymentIntent(
        createdOrder.publicId,
        paymentMethodKey,
        `intent-${idempotencyKey}`
      );

      return {
        order: createdOrder,
        intent: intentRes.intent || {},
        payment: intentRes.payment || null,
        idempotencyKey,
      };
    } catch (err) {
      const msg = extractApiError(err, 'Failed to create order. Please ensure you are logged in.');
      setError(msg);
      throw new Error(msg);
    }
  };

  /**
   * Step 2: Explicitly verify payment through backend gateway (Card / UPI / Razorpay / Stripe).
   * Only transitions order to PAID when backend cryptographically verifies payment.
   */
  const completeOrderPayment = async (orderPublicId, paymentPayload, idempotencyKey = null) => {
    if (!isAuthenticated) {
      throw new Error('Please sign in to complete payment.');
    }

    try {
      setError(null);
      const payRes = await ordersApi.verifyPayment(orderPublicId, paymentPayload, idempotencyKey);
      const verifiedOrder = normalizeOrder(payRes.order);
      setOrders((prev) =>
        prev.map((o) =>
          o.publicId === verifiedOrder.publicId || o.orderNumber === verifiedOrder.orderNumber
            ? verifiedOrder
            : o
        )
      );
      return verifiedOrder;
    } catch (err) {
      // Refresh order detail so UI reflects FAILED payment_status accurately from DB
      await fetchOrderDetail(orderPublicId);
      const msg = extractApiError(err, 'Payment verification failed.');
      setError(msg);
      throw new Error(msg);
    }
  };

  const getOrderById = (id) => {
    return orders.find((o) => o.id === id || o.orderNumber === id || o.publicId === id);
  };

  return (
    <OrderContext.Provider
      value={{
        orders,
        createOrderAndPaymentIntent,
        completeOrderPayment,
        getOrderById,
        fetchOrderDetail,
        cancelOrderById,
        refreshOrders,
        loading,
        error,
      }}
    >
      {children}
    </OrderContext.Provider>
  );
};

export const useOrders = () => {
  const context = useContext(OrderContext);
  if (!context) {
    throw new Error('useOrders must be used within an OrderProvider');
  }
  return context;
};

export default OrderContext;
