import apiClient from './client';

const CACHE_TTL_MS = 60 * 1000; // 60 seconds in-memory cache for instant page transitions
const memoryCache = new Map();

function getCached(key) {
  const entry = memoryCache.get(key);
  if (!entry) return null;
  if (Date.now() > entry.expiresAt) {
    memoryCache.delete(key);
    return null;
  }
  return entry.data;
}

function setCached(key, data) {
  memoryCache.set(key, { data, expiresAt: Date.now() + CACHE_TTL_MS });
}

export const catalogApi = {
  /**
   * Fetch paginated products with search, category filter, price, stock, and sorting.
   */
  async getProducts(params = {}) {
    const cleanParams = {};
    Object.keys(params)
      .sort()
      .forEach((key) => {
        const val = params[key];
        if (val !== undefined && val !== null && val !== '') {
          cleanParams[key] = val;
        }
      });

    const cacheKey = `products:${JSON.stringify(cleanParams)}`;
    const cached = getCached(cacheKey);
    if (cached) return cached;

    const response = await apiClient.get('/catalog/products/', { params: cleanParams });
    setCached(cacheKey, response.data);
    return response.data;
  },

  /**
   * Fetch single product details by slug.
   */
  async getProduct(slug) {
    const cacheKey = `product:${slug}`;
    const cached = getCached(cacheKey);
    if (cached) return cached;

    const response = await apiClient.get(`/catalog/products/${slug}/`);
    setCached(cacheKey, response.data);
    return response.data;
  },

  /**
   * Fetch category hierarchy or flat listing.
   */
  async getCategories(params = {}) {
    const cacheKey = `categories:${JSON.stringify(params)}`;
    const cached = getCached(cacheKey);
    if (cached) return cached;

    const response = await apiClient.get('/catalog/categories/', { params });
    setCached(cacheKey, response.data);
    return response.data;
  },
};

export default catalogApi;
