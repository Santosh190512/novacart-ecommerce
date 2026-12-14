import apiClient from './client';

export const addressApi = {
  /**
   * Fetch user addresses.
   */
  async getAddresses() {
    const response = await apiClient.get('/users/addresses/');
    return response.data;
  },

  /**
   * Create a new shipping/billing address.
   * @param {Object} data
   */
  async createAddress(data) {
    const response = await apiClient.post('/users/addresses/', data);
    return response.data;
  },

  /**
   * Update an existing address.
   * @param {string} publicId
   * @param {Object} data
   */
  async updateAddress(publicId, data) {
    const response = await apiClient.patch(`/users/addresses/${publicId}/`, data);
    return response.data;
  },

  /**
   * Delete an address.
   * @param {string} publicId
   */
  async deleteAddress(publicId) {
    const response = await apiClient.delete(`/users/addresses/${publicId}/`);
    return response.data;
  },
};

export default addressApi;
