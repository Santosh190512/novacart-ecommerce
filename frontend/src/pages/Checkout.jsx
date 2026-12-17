import { useState, useEffect } from 'react';
import { useNavigate, Link } from 'react-router-dom';
import { ShieldCheck, CheckCircle2, ArrowRight, Tag, Lock, AlertTriangle } from 'lucide-react';
import { useCart } from '../context/CartContext';
import { useAuth } from '../context/AuthContext';
import { useOrders } from '../context/OrderContext';
import addressApi from '../api/addresses';
import ErrorMessage from '../components/common/ErrorMessage';

const EMPTY_ADDRESS = {
  full_name: '', phone_number: '', street_line_1: '', street_line_2: '',
  city: '', state: '', postal_code: '', country: 'India',
};

const GATEWAYS = [
  { id: 'mock_card', title: 'Credit / Debit Card', sub: 'Visa / Mastercard Sandbox' },
  { id: 'upi', title: 'UPI / Instant QR', sub: 'GPay, PhonePe, Paytm' },
  { id: 'razorpay', title: 'Razorpay Sandbox', sub: 'HMAC-SHA256 Verified' },
];

const INPUT_CLS =
  'w-full px-3.5 py-2.5 text-sm bg-slate-50 rounded-xl border border-slate-200 focus:outline-none focus:border-blue-500 focus:bg-white';

export default function Checkout() {
  const navigate = useNavigate();
  const { cartItems, subtotal, shippingFee, estimatedTax, grandTotal, clearCart } = useCart();
  const { isAuthenticated, user } = useAuth();
  const { createOrderAndPaymentIntent, completeOrderPayment } = useOrders();

  const [savedAddresses, setSavedAddresses] = useState([]);
  const [selectedAddressId, setSelectedAddressId] = useState('new');
  const [form, setForm] = useState(EMPTY_ADDRESS);
  const [paymentMethod, setPaymentMethod] = useState('mock_card');
  const [cvv, setCvv] = useState('999');
  const [upiVpa, setUpiVpa] = useState('customer@okaxis');
  const [couponCode, setCouponCode] = useState('');

  const [error, setError] = useState(null);
  const [processing, setProcessing] = useState(false);
  const [pendingSession, setPendingSession] = useState(null);
  const [paying, setPaying] = useState(false);
  const [paymentError, setPaymentError] = useState(null);

  useEffect(() => {
    if (!isAuthenticated) return;
    addressApi.getAddresses().then((res) => {
      const list = Array.isArray(res) ? res : res.results || [];
      setSavedAddresses(list);
      if (list.length > 0) {
        const def = list.find((a) => a.is_default) || list[0];
        setSelectedAddressId(def.public_id);
        setForm({ ...EMPTY_ADDRESS, ...def });
      }
    }).catch(() => {});
  }, [isAuthenticated]);

  if (cartItems.length === 0 && !pendingSession) {
    return (
      <div className="py-16 text-center space-y-4">
        <h2 className="text-2xl font-bold text-slate-900">Your cart is empty</h2>
        <Link to="/products" className="inline-flex items-center gap-2 px-5 py-2.5 bg-blue-600 text-white rounded-xl text-sm font-semibold">
          <span>Browse Products</span>
          <ArrowRight className="w-4 h-4" />
        </Link>
      </div>
    );
  }

  const selectAddress = (id) => {
    setSelectedAddressId(id);
    if (id === 'new') {
      setForm({ ...EMPTY_ADDRESS, full_name: user?.profile?.full_name || '', phone_number: user?.profile?.phone_number || '' });
    } else {
      const addr = savedAddresses.find((a) => a.public_id === id);
      if (addr) setForm({ ...EMPTY_ADDRESS, ...addr });
    }
  };

  const onChange = (e) => setForm((prev) => ({ ...prev, [e.target.name]: e.target.value }));

  // Step 1: Create PENDING/UNPAID order + payment intent
  const handleProceed = async (e) => {
    e.preventDefault();
    setError(null);
    const required = ['full_name', 'phone_number', 'street_line_1', 'city', 'state', 'postal_code'];
    if (required.some((f) => !form[f]?.trim())) return setError('Please fill in all required shipping fields.');
    if (paymentMethod === 'upi' && !upiVpa.includes('@')) return setError('Enter a valid UPI ID (e.g., name@okaxis).');

    setProcessing(true);
    try {
      if (isAuthenticated && selectedAddressId === 'new') {
        addressApi.createAddress({ ...form, address_type: 'HOME', is_default: savedAddresses.length === 0 }).catch(() => {});
      }
      const session = await createOrderAndPaymentIntent({
        shippingAddressId: selectedAddressId !== 'new' ? selectedAddressId : null,
        shippingAddress: form,
        paymentMethodKey: paymentMethod,
        couponCode: couponCode.trim().toUpperCase(),
      });
      await clearCart();
      setPaymentError(null);
      setPendingSession(session);
    } catch (err) {
      setError(err.message || 'Could not initiate checkout.');
    } finally {
      setProcessing(false);
    }
  };

  // Step 2: Verify payment on the selected gateway
  const handleConfirmPayment = async ({ simulateFailure = false } = {}) => {
    if (!pendingSession?.order) return;
    setPaying(true);
    setPaymentError(null);
    try {
      const payload = { payment_method: paymentMethod, simulate_failure: simulateFailure };
      if (paymentMethod === 'mock_card') payload.cvv = cvv;
      else if (paymentMethod === 'upi') payload.upi_vpa = upiVpa;
      else if (paymentMethod === 'razorpay') {
        payload.razorpay_order_id = pendingSession.intent?.razorpay_order_id || '';
        if (!simulateFailure) payload.sandbox_auto_sign = true;
      }

      const verified = await completeOrderPayment(
        pendingSession.order.publicId,
        payload,
        simulateFailure ? null : `verify-${pendingSession.idempotencyKey}-${Date.now()}`
      );
      setPendingSession(null);
      navigate('/orders', { state: { placedOrderId: verified.orderNumber } });
    } catch (err) {
      setPaymentError(err.message || 'Payment was declined by the gateway.');
    } finally {
      setPaying(false);
    }
  };

  return (
    <div className="space-y-8 pb-16">
      <div className="border-b border-slate-200 pb-4">
        <h1 className="text-3xl font-bold text-slate-900">Secure Checkout</h1>
        <p className="text-sm text-slate-500 mt-1">Step 1: Confirm delivery &rarr; Step 2: Complete payment.</p>
      </div>

      {error && <ErrorMessage title="Checkout Failed" message={error} />}

      {!pendingSession ? (
        <form onSubmit={handleProceed} className="grid grid-cols-1 lg:grid-cols-3 gap-8 items-start">
          <div className="lg:col-span-2 space-y-6">
            <div className="bg-white rounded-3xl border border-slate-200 p-6 space-y-4">
              <h2 className="text-lg font-bold text-slate-900">1. Shipping Address</h2>
              {savedAddresses.length > 0 && (
                <div className="flex flex-wrap gap-2">
                  {savedAddresses.map((a) => (
                    <button
                      key={a.public_id}
                      type="button"
                      onClick={() => selectAddress(a.public_id)}
                      className={`px-3 py-2 rounded-xl border text-xs font-medium ${
                        selectedAddressId === a.public_id ? 'border-blue-600 bg-blue-50 text-blue-800' : 'border-slate-200 text-slate-700'
                      }`}
                    >
                      {a.full_name} — {a.city}
                    </button>
                  ))}
                  <button
                    type="button"
                    onClick={() => selectAddress('new')}
                    className={`px-3 py-2 rounded-xl border text-xs font-medium ${
                      selectedAddressId === 'new' ? 'border-blue-600 bg-blue-50 text-blue-800' : 'border-slate-200 text-slate-700'
                    }`}
                  >
                    + New Address
                  </button>
                </div>
              )}

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <input name="full_name" value={form.full_name} onChange={onChange} placeholder="Full Name *" className={INPUT_CLS} />
                <input name="phone_number" value={form.phone_number} onChange={onChange} placeholder="Phone Number *" className={INPUT_CLS} />
                <input name="street_line_1" value={form.street_line_1} onChange={onChange} placeholder="Street Address *" className={`${INPUT_CLS} sm:col-span-2`} />
                <input name="city" value={form.city} onChange={onChange} placeholder="City *" className={INPUT_CLS} />
                <input name="state" value={form.state} onChange={onChange} placeholder="State *" className={INPUT_CLS} />
                <input name="postal_code" value={form.postal_code} onChange={onChange} placeholder="Postal Code / PIN *" className={INPUT_CLS} />
                <input name="country" value={form.country} disabled className={`${INPUT_CLS} bg-slate-100 text-slate-500 cursor-not-allowed`} />
              </div>
            </div>

            <div className="bg-white rounded-3xl border border-slate-200 p-6 space-y-4">
              <h2 className="text-lg font-bold text-slate-900">2. Payment Gateway</h2>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                {GATEWAYS.map((opt) => (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => setPaymentMethod(opt.id)}
                    className={`p-4 rounded-2xl border text-left transition-all ${
                      paymentMethod === opt.id ? 'border-blue-600 bg-blue-50 text-blue-950' : 'border-slate-200 text-slate-700'
                    }`}
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-sm">{opt.title}</span>
                      {paymentMethod === opt.id && <CheckCircle2 className="w-4 h-4 text-blue-600" />}
                    </div>
                    <span className="text-xs text-slate-500">{opt.sub}</span>
                  </button>
                ))}
              </div>
            </div>
          </div>

          <div className="bg-white rounded-3xl border border-slate-200 p-6 space-y-5 sticky top-24">
            <h3 className="text-lg font-bold text-slate-900 border-b border-slate-100 pb-3">Review Items ({cartItems.length})</h3>
            <div className="space-y-2 text-xs max-h-52 overflow-y-auto">
              {cartItems.map((item) => (
                <div key={item.public_id} className="flex justify-between text-slate-600">
                  <span className="truncate pr-2">{item.quantity}x {item.name}</span>
                  <span className="font-mono font-semibold">${(item.unitPrice * item.quantity).toFixed(2)}</span>
                </div>
              ))}
            </div>

            <div className="border-t border-slate-100 pt-3 space-y-1.5">
              <label className="flex items-center gap-1.5 text-xs font-semibold text-slate-600">
                <Tag className="w-3.5 h-3.5 text-blue-600" />
                <span>Coupon (WELCOME10 or SAVE20)</span>
              </label>
              <input value={couponCode} onChange={(e) => setCouponCode(e.target.value)} placeholder="WELCOME10" className={`${INPUT_CLS} text-xs uppercase font-mono`} />
            </div>

            <div className="border-t border-slate-100 pt-3 space-y-2 text-sm">
              <div className="flex justify-between text-slate-600"><span>Subtotal</span><span className="font-mono">${subtotal.toFixed(2)}</span></div>
              <div className="flex justify-between text-slate-600"><span>Shipping</span><span className="font-mono">{shippingFee === 0 ? 'FREE' : `$${shippingFee.toFixed(2)}`}</span></div>
              <div className="flex justify-between text-slate-600"><span>Tax (8%)</span><span className="font-mono">${estimatedTax.toFixed(2)}</span></div>
              <div className="border-t border-slate-200 pt-3 flex justify-between font-bold text-slate-950">
                <span>Order Total</span>
                <span className="font-mono text-xl text-blue-600">${grandTotal.toFixed(2)}</span>
              </div>
            </div>

            <button type="submit" disabled={processing} className="w-full flex items-center justify-center gap-2 py-3.5 rounded-xl bg-blue-600 hover:bg-blue-700 text-white font-semibold text-sm disabled:opacity-50">
              <Lock className="w-4 h-4" />
              <span>{processing ? 'Creating Order...' : 'Proceed to Payment'}</span>
            </button>

            <div className="flex items-center justify-center gap-1.5 text-xs text-slate-400">
              <ShieldCheck className="w-4 h-4 text-emerald-500" />
              <span>Server Payment Verification Required</span>
            </div>
          </div>
        </form>
      ) : (
        <div className="max-w-xl mx-auto bg-white rounded-3xl border border-slate-200 shadow-xl p-6 sm:p-8 space-y-5">
          <div className="flex items-center justify-between border-b border-slate-100 pb-4">
            <div>
              <h2 className="text-lg font-bold text-slate-900">Complete Payment</h2>
              <p className="text-xs text-slate-500">
                Order <span className="font-mono font-semibold">{pendingSession.order.orderNumber}</span> •{' '}
                <span className="text-amber-700 font-semibold">PENDING / UNPAID</span>
              </p>
            </div>
            <span className="font-mono text-xl font-bold text-blue-600">${pendingSession.order.grandTotal.toFixed(2)}</span>
          </div>

          {paymentError && <ErrorMessage title="Payment Declined" message={paymentError} />}

          <div className="p-4 bg-slate-50 rounded-2xl border border-slate-200 space-y-3 text-xs">
            <div className="flex justify-between"><span className="text-slate-500">Gateway</span><span className="font-semibold uppercase">{paymentMethod}</span></div>
            {pendingSession.intent?.session_id && (
              <div className="flex justify-between"><span className="text-slate-500">Session ID</span><span className="font-mono">{pendingSession.intent.session_id}</span></div>
            )}
            {pendingSession.intent?.razorpay_order_id && (
              <div className="flex justify-between"><span className="text-slate-500">Razorpay Order ID</span><span className="font-mono">{pendingSession.intent.razorpay_order_id}</span></div>
            )}
            {pendingSession.intent?.upi_uri && (
              <div>
                <span className="text-slate-500 block mb-1">UPI Intent URI</span>
                <code className="block p-2 bg-white border border-slate-200 rounded-lg text-[11px] break-all">{pendingSession.intent.upi_uri}</code>
              </div>
            )}
            {paymentMethod === 'mock_card' && (
              <div className="pt-2 border-t border-slate-200 flex items-center justify-between">
                <label className="text-slate-600 font-semibold">Card CVV (000 = decline)</label>
                <input maxLength={4} value={cvv} onChange={(e) => setCvv(e.target.value)} className="w-24 px-3 py-1.5 bg-white border border-slate-300 rounded-lg font-mono" />
              </div>
            )}
            {paymentMethod === 'upi' && (
              <div className="pt-2 border-t border-slate-200 space-y-1">
                <label className="text-slate-600 font-semibold block">UPI ID (VPA)</label>
                <input value={upiVpa} onChange={(e) => setUpiVpa(e.target.value)} placeholder="yourname@okaxis" className="w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-sm" />
              </div>
            )}
          </div>

          <div className="space-y-3">
            <button type="button" disabled={paying} onClick={() => handleConfirmPayment()} className="w-full flex items-center justify-center gap-2 py-3.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-semibold text-sm disabled:opacity-50">
              <CheckCircle2 className="w-4 h-4" />
              <span>{paying ? 'Verifying Payment...' : `Confirm & Pay $${pendingSession.order.grandTotal.toFixed(2)}`}</span>
            </button>
            <div className="grid grid-cols-2 gap-3">
              <button type="button" disabled={paying} onClick={() => handleConfirmPayment({ simulateFailure: true })} className="flex items-center justify-center gap-1.5 py-2.5 rounded-xl bg-rose-50 hover:bg-rose-100 border border-rose-200 text-rose-700 font-semibold text-xs">
                <AlertTriangle className="w-3.5 h-3.5" />
                <span>Simulate Decline</span>
              </button>
              <button type="button" disabled={paying} onClick={() => navigate('/orders')} className="py-2.5 rounded-xl bg-slate-100 hover:bg-slate-200 text-slate-700 font-semibold text-xs">
                Pay Later
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
