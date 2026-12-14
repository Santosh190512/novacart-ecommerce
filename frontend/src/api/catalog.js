import apiClient from './client';

export const catalogApi = {
  /**
   * Fetch paginated products with search, category filter, price, stock, and sorting.
   * @param {Object} params - { q, category, min_price, max_price, in_stock, is_featured, sort, page, page_size }
   */
  async getProducts(params = {}) {
    const cleanParams = {};
    Object.keys(params).forEach((key) => {
      const val = params[key];
      if (val !== undefined && val !== null && val !== '') {
        cleanParams[key] = val;
      }
    });
    const response = await apiClient.get('/catalog/products/', { params: cleanParams });
    return response.data;
  },

  /**
   * Fetch single product details by slug.
   * @param {string} slug
   */
  async getProduct(slug) {
    const response = await apiClient.get(`/catalog/products/${slug}/`);
    return response.data;
  },

  /**
   * Fetch category hierarchy or flat listing.
   * @param {Object} params - { root_only }
   */
  async getCategories(params = {}) {
    const response = await apiClient.get('/catalog/categories/', { params });
    return response.data;
  },
};

export default catalogApi;
