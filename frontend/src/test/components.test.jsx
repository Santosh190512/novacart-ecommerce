import { render, screen, fireEvent, waitFor, act } from '@testing-library/react';
import { describe, it, expect, vi } from 'vitest';
import { BrowserRouter } from 'react-router-dom';
import { CartProvider } from '../context/CartContext';

import SearchBar from '../components/product/SearchBar';
import Pagination from '../components/common/Pagination';
import ErrorMessage from '../components/common/ErrorMessage';
import LoadingSpinner from '../components/common/LoadingSpinner';
import ProductCard from '../components/product/ProductCard';

describe('LoadingSpinner Component', () => {
  it('renders with status role and custom message', () => {
    render(<LoadingSpinner message="Loading products..." />);
    expect(screen.getByRole('status')).toBeInTheDocument();
    expect(screen.getByText('Loading products...')).toBeInTheDocument();
  });
});

describe('ErrorMessage Component', () => {
  it('renders custom error title and message', () => {
    render(<ErrorMessage title="Network Error" message="Server unreachable" />);
    expect(screen.getByText('Network Error')).toBeInTheDocument();
    expect(screen.getByText('Server unreachable')).toBeInTheDocument();
  });

  it('calls onRetry callback when retry button is clicked', () => {
    const handleRetry = vi.fn();
    render(<ErrorMessage message="Failed" onRetry={handleRetry} />);
    const retryBtn = screen.getByRole('button', { name: /retry/i });
    fireEvent.click(retryBtn);
    expect(handleRetry).toHaveBeenCalledTimes(1);
  });
});

describe('Pagination Component', () => {
  it('renders correctly and calculates total pages', () => {
    const handlePageChange = vi.fn();
    render(
      <Pagination
        currentPage={1}
        totalCount={36}
        pageSize={12}
        onPageChange={handlePageChange}
      />
    );

    // Showing 1 to 12 of 36 results
    expect(screen.getByText(/Showing/i)).toBeInTheDocument();
    expect(screen.getByText('36')).toBeInTheDocument();

    // Click next page
    const nextBtn = screen.getByRole('button', { name: /next page/i });
    fireEvent.click(nextBtn);
    expect(handlePageChange).toHaveBeenCalledWith(2);
  });

  it('disables previous button on first page', () => {
    render(
      <Pagination
        currentPage={1}
        totalCount={20}
        pageSize={10}
        onPageChange={vi.fn()}
      />
    );
    const prevBtn = screen.getByRole('button', { name: /previous page/i });
    expect(prevBtn).toBeDisabled();
  });
});

describe('SearchBar Component with Debouncing', () => {
  it('debounces input changes before calling onChange', async () => {
    vi.useFakeTimers();
    const handleChange = vi.fn();

    render(<SearchBar value="" onChange={handleChange} debounceMs={300} />);
    const input = screen.getByPlaceholderText(/search/i);

    fireEvent.change(input, { target: { value: 'keychron' } });

    // Should not have fired immediately
    expect(handleChange).not.toHaveBeenCalled();

    // Fast-forward 300ms
    act(() => {
      vi.advanceTimersByTime(300);
    });

    expect(handleChange).toHaveBeenCalledWith('keychron');
    vi.useRealTimers();
  });
});

describe('ProductCard Component', () => {
  const mockProduct = {
    public_id: 'prod-uuid-1',
    name: 'Keychron Q1 Mechanical Keyboard',
    slug: 'keychron-q1-mechanical-keyboard',
    sku: 'NV-KB-001',
    category_name: 'Keyboards',
    base_price: '219.00',
    discount_price: '189.00',
    effective_price: '189.00',
    stock_quantity: 10,
    in_stock: true,
    is_featured: true,
    primary_image_url: 'https://example.com/keyboard.jpg',
  };

  it('renders product details, pricing, and discount badge', () => {
    render(
      <BrowserRouter>
        <CartProvider>
          <ProductCard product={mockProduct} />
        </CartProvider>
      </BrowserRouter>
    );

    expect(screen.getByText('Keychron Q1 Mechanical Keyboard')).toBeInTheDocument();
    expect(screen.getByText('Keyboards')).toBeInTheDocument();
    expect(screen.getByText('NV-KB-001')).toBeInTheDocument();
    expect(screen.getByText('$189.00')).toBeInTheDocument();
    expect(screen.getByText('$219.00')).toBeInTheDocument();
    expect(screen.getByText('Featured')).toBeInTheDocument();
    expect(screen.getByText('-14%')).toBeInTheDocument();
  });

  it('adds product to cart when Add button is clicked', async () => {
    render(
      <BrowserRouter>
        <CartProvider>
          <ProductCard product={mockProduct} />
        </CartProvider>
      </BrowserRouter>
    );

    const addBtn = screen.getByRole('button', { name: /add to cart/i });
    fireEvent.click(addBtn);

    expect(await screen.findByText('Added')).toBeInTheDocument();
  });
});
