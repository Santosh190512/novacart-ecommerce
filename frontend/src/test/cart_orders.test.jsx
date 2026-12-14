import { useState } from 'react';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { describe, it, expect, beforeEach, vi } from 'vitest';
import AuthContext from '../context/AuthContext';
import { CartProvider, useCart } from '../context/CartContext';
import { OrderProvider, useOrders } from '../context/OrderContext';
import ordersApi from '../api/orders';

// Test consumer component for CartContext
function CartConsumer() {
  const {
    cartItems,
    addToCart,
    updateQuantity,
    removeFromCart,
    clearCart,
    totalItems,
    subtotal,
    shippingFee,
    grandTotal,
  } = useCart();

  const dummyProduct = {
    public_id: 'prod-uuid-1',
    name: 'Wireless Mouse',
    slug: 'wireless-mouse',
    sku: 'NV-MOU-001',
    effective_price: '50.00',
    stock_quantity: 3,
  };

  return (
    <div>
      <div data-testid="total-items">{totalItems}</div>
      <div data-testid="subtotal">{subtotal}</div>
      <div data-testid="shipping-fee">{shippingFee}</div>
      <div data-testid="grand-total">{grandTotal}</div>
      <button onClick={() => addToCart(dummyProduct, 1)}>Add 1</button>
      <button onClick={() => addToCart(dummyProduct, 5)}>Add 5</button>
      <button onClick={() => updateQuantity('prod-uuid-1', 2)}>Set Qty 2</button>
      <button onClick={() => removeFromCart('prod-uuid-1')}>Remove</button>
      <button onClick={() => clearCart()}>Clear</button>
      <ul>
        {cartItems.map((item) => (
          <li key={item.public_id} data-testid={`item-${item.public_id}`}>
            {item.name} - Qty: {item.quantity}
          </li>
        ))}
      </ul>
    </div>
  );
}

// Test consumer for OrderContext verifying Auth + 2-Step Payment flow
function OrderConsumer() {
  const { orders, createOrderAndPaymentIntent, completeOrderPayment } = useOrders();
  const [errMsg, setErrMsg] = useState('');
  const [pendingId, setPendingId] = useState(null);

  const handleStep1 = async () => {
    try {
      setErrMsg('');
      const res = await createOrderAndPaymentIntent({
        shippingAddress: { full_name: 'Test Customer', city: 'Test City' },
        paymentMethodKey: 'mock_card',
      });
      setPendingId(res.order.publicId);
    } catch (e) {
      setErrMsg(e.message);
    }
  };

  const handleStep2 = async () => {
    await completeOrderPayment(pendingId, { payment_method: 'mock_card', cvv: '999' });
  };

  return (
    <div>
      <div data-testid="order-count">{orders.length}</div>
      <div data-testid="order-error">{errMsg}</div>
      <button onClick={handleStep1}>Step 1 Create Order</button>
      {pendingId && <button onClick={handleStep2}>Step 2 Confirm Payment</button>}
      <ul>
        {orders.map((o) => (
          <li key={o.id} data-testid="order-row">
            {o.orderNumber} - {o.status} - {o.paymentStatus} - ${o.grandTotal}
          </li>
        ))}
      </ul>
    </div>
  );
}

describe('Cart & Order Full Workflows', () => {
  beforeEach(() => {
    localStorage.clear();
    vi.restoreAllMocks();
  });

  it('calculates cart totals and enforces maximum stock bounds', async () => {
    render(
      <CartProvider>
        <CartConsumer />
      </CartProvider>
    );

    expect(screen.getByTestId('total-items').textContent).toBe('0');

    fireEvent.click(screen.getByText('Add 1'));
    await waitFor(() => {
      expect(screen.getByTestId('total-items').textContent).toBe('1');
    });

    expect(screen.getByTestId('subtotal').textContent).toBe('50');
    expect(screen.getByTestId('shipping-fee').textContent).toBe('15');

    fireEvent.click(screen.getByText('Add 5'));
    await waitFor(() => {
      expect(screen.getByTestId('total-items').textContent).toBe('3');
    });

    expect(screen.getByTestId('subtotal').textContent).toBe('150');

    fireEvent.click(screen.getByText('Clear'));
    await waitFor(() => {
      expect(screen.getByTestId('total-items').textContent).toBe('0');
    });
  });

  it('blocks unauthenticated users from placing fake local orders', async () => {
    render(
      <AuthContext.Provider value={{ isAuthenticated: false, user: null }}>
        <OrderProvider>
          <OrderConsumer />
        </OrderProvider>
      </AuthContext.Provider>
    );

    fireEvent.click(screen.getByText('Step 1 Create Order'));
    await waitFor(() => {
      expect(screen.getByTestId('order-error').textContent).toContain('sign in');
    });
    expect(screen.getByTestId('order-count').textContent).toBe('0');
  });

  it('enforces real 2-step checkout (PENDING/UNPAID -> PAID only after payment verification)', async () => {
    vi.spyOn(ordersApi, 'getOrders').mockResolvedValue({ results: [] });
    vi.spyOn(ordersApi, 'createOrder').mockResolvedValue({
      order: {
        public_id: 'ord-uuid-1',
        order_number: 'ORD-20261214-TEST0001',
        status: 'pending',
        payment_status: 'unpaid',
        grand_total: '69.00',
      },
    });
    vi.spyOn(ordersApi, 'createPaymentIntent').mockResolvedValue({
      intent: { session_id: 'mock_sess_123' },
      payment: { public_id: 'pay-uuid-1' },
    });
    vi.spyOn(ordersApi, 'verifyPayment').mockResolvedValue({
      order: {
        public_id: 'ord-uuid-1',
        order_number: 'ORD-20261214-TEST0001',
        status: 'paid',
        payment_status: 'paid',
        transaction_id: 'TXN_CARD_123',
        grand_total: '69.00',
      },
    });

    render(
      <AuthContext.Provider value={{ isAuthenticated: true, user: { email: 'buyer@novacart.dev' } }}>
        <OrderProvider>
          <OrderConsumer />
        </OrderProvider>
      </AuthContext.Provider>
    );

    // Step 1: Order created as PENDING + UNPAID (NOT auto-paid!)
    fireEvent.click(screen.getByText('Step 1 Create Order'));
    await waitFor(() => {
      expect(screen.getByTestId('order-row').textContent).toContain('PENDING - UNPAID - $69');
    });

    // Step 2: Explicit payment confirmation transitions order to PAID
    fireEvent.click(screen.getByText('Step 2 Confirm Payment'));
    await waitFor(() => {
      expect(screen.getByTestId('order-row').textContent).toContain('PAID - PAID - $69');
    });
  });
});
