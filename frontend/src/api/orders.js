import apiClient from './client';

export const ordersApi = {
  /** Fetch paginated order history for current authenticated user. */
  async getOrders() {
    const response = await apiClient.get('/orders/');
    return response.data;
  },

  /** Fetch detailed view of a single order by public UUID (includes items & payments). */
  async getOrder(publicId) {
    const response = await apiClient.get(`/orders/${publicId}/`);
    return response.data;
  },

  /** Place an order from active shopping cart with idempotency header. */
  async createOrder(data, idempotencyKey) {
    const headers = {};
    if (idempotencyKey) {
      headers['Idempotency-Key'] = idempotencyKey;
    }
    const response = await apiClient.post('/orders/', data, { headers });
    return response.data;
  },

  /** Step 1 of 2-Step Payment: Create a gateway payment intent (Card / UPI / Razorpay / Stripe). */
  async createPaymentIntent(publicId, paymentMethod, idempotencyKey) {
    const headers = {};
    if (idempotencyKey) {
      headers['Idempotency-Key'] = idempotencyKey;
    }
    const response = await apiClient.post(
      `/orders/${publicId}/payment-intent/`,
      { payment_method: paymentMethod },
      { headers }
    );
    return response.data;
  },

  /** Step 2 of 2-Step Payment: Verify payment credentials or HMAC-SHA256 gateway signature. */
  async verifyPayment(publicId, paymentPayload, idempotencyKey) {
    const headers = {};
    if (idempotencyKey) {
      headers['Idempotency-Key'] = idempotencyKey;
    }
    const response = await apiClient.post(`/orders/${publicId}/pay/`, paymentPayload, { headers });
    return response.data;
  },

  /** Request cancellation of a pending/paid order (restores inventory & refunds if paid). */
  async cancelOrder(publicId) {
    const response = await apiClient.post(`/orders/${publicId}/cancel/`);
    return response.data;
  },

  /** Fetch IDOR-protected tax invoice document for an order. */
  async getInvoice(publicId) {
    const response = await apiClient.get(`/orders/${publicId}/invoice/`);
    return response.data;
  },
};

export default ordersApi;
