import apiClient from './client';

export const healthApi = {
  /**
   * Check backend server & PostgreSQL database health.
   */
  async checkHealth() {
    const response = await apiClient.get('/health/');
    return response.data;
  },
};

export default healthApi;
