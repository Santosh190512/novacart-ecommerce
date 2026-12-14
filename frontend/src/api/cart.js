import apiClient from './client';

export const cartApi = {
  /**
   * Fetch current user/session cart with authoritative server calculations.
   */
  async getCart() {
    const response = await apiClient.get('/cart/');
    return response.data;
  },

  /**
   * Add a product to the cart with backend inventory validation.
   * @param {string} productPublicId
   * @param {number} quantity
   */
  async addItem(productPublicId, quantity = 1) {
    const response = await apiClient.post('/cart/items/', {
      product_public_id: productPublicId,
      quantity,
    });
    return response.data;
  },

  /**
   * Update item quantity on the server.
   * @param {string} itemPublicId
   * @param {number} quantity
   */
  async updateItem(itemPublicId, quantity) {
    const response = await apiClient.patch(`/cart/items/${itemPublicId}/`, {
      quantity,
    });
    return response.data;
  },

  /**
   * Remove item from cart.
   * @param {string} itemPublicId
   */
  async removeItem(itemPublicId) {
    const response = await apiClient.delete(`/cart/items/${itemPublicId}/`);
    return response.data;
  },

  /**
   * Clear all items from the active cart.
   */
  async clearCart() {
    const response = await apiClient.post('/cart/clear/');
    return response.data;
  },

  /**
   * Merge guest session cart into user account upon login/registration.
   * @param {string} sessionKey
   */
  async mergeCart(sessionKey) {
    const response = await apiClient.post('/cart/merge/', { session_key: sessionKey });
    return response.data;
  },
};

export default cartApi;
