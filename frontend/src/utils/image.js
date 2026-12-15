/**
 * Optimizes external image URLs (especially Unsplash) to serve fast, lightweight WebP
 * thumbnails sized appropriately for product cards, cart thumbnails, and detail views.
 */
export function getOptimizedImageUrl(url, { width = 480, quality = 75 } = {}) {
  if (!url || typeof url !== 'string') return null;
  try {
    if (url.includes('images.unsplash.com')) {
      const parsed = new URL(url);
      parsed.searchParams.set('auto', 'format');
      parsed.searchParams.set('fit', 'crop');
      parsed.searchParams.set('w', String(width));
      parsed.searchParams.set('q', String(quality));
      parsed.searchParams.set('fm', 'webp');
      return parsed.toString();
    }
  } catch {
    return url;
  }
  return url;
}
