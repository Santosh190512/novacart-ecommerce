import apiClient from './client';

export const authApi = {
  /**
   * Register a new user account.
   * @param {Object} data - { email, password, first_name, last_name, phone_number }
   */
  async register(data) {
    const response = await apiClient.post('/auth/register/', data);
    return response.data;
  },

  /**
   * Authenticate user credentials and retrieve JWT pair.
   * @param {Object} data - { email, password }
   */
  async login(data) {
    const response = await apiClient.post('/auth/login/', data);
    return response.data;
  },

  /**
   * Fetch current authenticated user and profile.
   */
  async getProfile() {
    const response = await apiClient.get('/auth/me/');
    return response.data;
  },

  /**
   * Update authenticated user profile details.
   * @param {Object} data - { first_name, last_name, phone_number, avatar_url, date_of_birth }
   */
  async updateProfile(data) {
    const response = await apiClient.patch('/auth/me/', data);
    return response.data;
  },

  /**
   * Refresh JWT access token.
   * @param {string} refresh
   */
  async refreshToken(refresh) {
    const response = await apiClient.post('/auth/refresh/', { refresh });
    return response.data;
  },
};

export default authApi;
