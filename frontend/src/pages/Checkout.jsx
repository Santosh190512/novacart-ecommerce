import { useState, useEffect } from 'react';
import { useNavigate, Link } from 'react-router-dom';
import {
  ShieldCheck,
  CreditCard,
  Truck,
  CheckCircle2,
  ArrowRight,
  Tag,
  Lock,
  AlertTriangle,
} from 'lucide-react';
import { useCart } from '../context/CartContext';
import { useAuth } from '../context/AuthContext';
import { useOrders } from '../context/OrderContext';
import addressApi from '../api/addresses';
import ErrorMessage from '../components/common/ErrorMessage';

export default function Checkout() {
  const navigate = useNavigate();
  const { cartItems, subtotal, shippingFee, estimatedTax, grandTotal, clearCart } = useCart();
  const { isAuthenticated, user } = useAuth();
  const { createOrderAndPaymentIntent, completeOrderPayment } = useOrders();

  const [savedAddresses, setSavedAddresses] = useState([]);
  const [selectedAddressId, setSelectedAddressId] = useState('new');

  const [shippingForm, setShippingForm] = useState({
    fullName: '',
    phoneNumber: '',
    street1: '',
    street2: '',
    city: '',
    state: '',
    postalCode: '',
    country: 'India',
  });

  const [paymentMethod, setPaymentMethod] = useState('mock_card');
  const [cardDetails, setCardDetails] = useState({
    cardNumber: '•••• •••• •••• 4242',
    expiry: '12/28',
    cvv: '999',
  });
  const [upiVpa, setUpiVpa] = useState('customer@okaxis');
  const [couponCode, setCouponCode] = useState('');

  const [errors, setErrors] = useState({});
  const [processing, setProcessing] = useState(false);
  const [serverError, setServerError] = useState(null);

  // Step 2: Explicit Payment Gateway Modal state (order is created PENDING/UNPAID first)
  const [pendingSession, setPendingSession] = useState(null);
  const [paymentProcessing, setPaymentProcessing] = useState(false);
  const [paymentError, setPaymentError] = useState(null);

  useEffect(() => {
    let isMounted = true;
    if (isAuthenticated) {
      addressApi
        .getAddresses()
        .then((res) => {
          const list = Array.isArray(res) ? res : res.results || [];
          if (isMounted && list.length > 0) {
            setSavedAddresses(list);
            const defaultAddr = list.find((a) => a.is_default) || list[0];
            setSelectedAddressId(defaultAddr.public_id);
            setShippingForm({
              fullName: defaultAddr.full_name,
              phoneNumber: defaultAddr.phone_number,
              street1: defaultAddr.street_line_1,
              street2: defaultAddr.street_line_2 || '',
              city: defaultAddr.city,
              state: defaultAddr.state,
              postalCode: defaultAddr.postal_code,
              country: defaultAddr.country || 'India',
            });
          }
        })
        .catch(() => {});
    }
    return () => {
      isMounted = false;
    };
  }, [isAuthenticated]);

  if (cartItems.length === 0 && !pendingSession) {
    return (
      <div className="py-16 text-center space-y-4">
        <h2 className="text-2xl font-bold text-slate-900">Your cart is empty</h2>
        <p className="text-sm text-slate-500">Please add items to your cart before proceeding to checkout.</p>
        <Link
          to="/products"
          className="inline-flex items-center gap-2 px-5 py-2.5 bg-blue-600 text-white rounded-xl text-sm font-semibold"
        >
          <span>Browse Products</span>
          <ArrowRight className="w-4 h-4" />
        </Link>
      </div>
    );
  }

  const handleSavedAddressChange = (publicId) => {
    setSelectedAddressId(publicId);
    if (publicId === 'new') {
      setShippingForm({
        fullName: user?.profile?.full_name || '',
        phoneNumber: user?.profile?.phone_number || '',
        street1: '',
        street2: '',
        city: '',
        state: '',
        postalCode: '',
        country: 'India',
      });
    } else {
      const chosen = savedAddresses.find((a) => a.public_id === publicId);
      if (chosen) {
        setShippingForm({
          fullName: chosen.full_name,
          phoneNumber: chosen.phone_number,
          street1: chosen.street_line_1,
          street2: chosen.street_line_2 || '',
          city: chosen.city,
          state: chosen.state,
          postalCode: chosen.postal_code,
          country: chosen.country || 'India',
        });
      }
    }
  };

  const validate = () => {
    const errs = {};
    if (!shippingForm.fullName.trim()) errs.fullName = 'Full name is required.';
    if (!shippingForm.phoneNumber.trim()) errs.phoneNumber = 'Phone number is required.';
    if (!shippingForm.street1.trim()) errs.street1 = 'Street address is required.';
    if (!shippingForm.city.trim()) errs.city = 'City is required.';
    if (!shippingForm.state.trim()) errs.state = 'State is required.';
    if (!shippingForm.postalCode.trim()) errs.postalCode = 'Postal code is required.';
    if (paymentMethod === 'upi' && !upiVpa.includes('@')) {
      errs.upiVpa = 'Enter a valid UPI ID (e.g., name@okaxis).';
    }
    setErrors(errs);
    return Object.keys(errs).length === 0;
  };

  // Step 1: Create PENDING/UNPAID Order + Payment Intent, then open Gateway Modal
  const handleProceedToPayment = async (e) => {
    e.preventDefault();
    setServerError(null);
    if (!validate()) return;

    setProcessing(true);
    try {
      if (isAuthenticated && selectedAddressId === 'new') {
        try {
          await addressApi.createAddress({
            full_name: shippingForm.fullName,
            phone_number: shippingForm.phoneNumber,
            street_line_1: shippingForm.street1,
            street_line_2: shippingForm.street2,
            city: shippingForm.city,
            state: shippingForm.state,
            postal_code: shippingForm.postalCode,
            country: shippingForm.country,
            address_type: 'HOME',
            is_default: savedAddresses.length === 0,
          });
        } catch {
          // non-blocking address save
        }
      }

      const backendAddressData = {
        full_name: shippingForm.fullName,
        phone_number: shippingForm.phoneNumber,
        street_line_1: shippingForm.street1,
        street_line_2: shippingForm.street2,
        city: shippingForm.city,
        state: shippingForm.state,
        postal_code: shippingForm.postalCode,
        country: shippingForm.country,
      };

      const session = await createOrderAndPaymentIntent({
        shippingAddressId: selectedAddressId !== 'new' ? selectedAddressId : null,
        shippingAddress: backendAddressData,
        paymentMethodKey: paymentMethod,
        couponCode: couponCode.trim().toUpperCase(),
      });

      await clearCart();
      setPaymentError(null);
      setPendingSession(session);
    } catch (err) {
      setServerError(err.message || 'Could not initiate checkout.');
    } finally {
      setProcessing(false);
    }
  };

  // Step 2: Explicit User Confirmation on Payment Gateway Modal
  const handleConfirmPayment = async ({ simulateFailure = false } = {}) => {
    if (!pendingSession?.order) return;
    setPaymentProcessing(true);
    setPaymentError(null);

    try {
      const payload = {
        payment_method: paymentMethod,
        simulate_failure: simulateFailure,
      };
      if (paymentMethod === 'mock_card') {
        payload.cvv = cardDetails.cvv;
      } else if (paymentMethod === 'upi') {
        payload.upi_vpa = upiVpa;
      } else if (paymentMethod === 'razorpay') {
        payload.razorpay_order_id = pendingSession.intent?.razorpay_order_id || '';
        if (!simulateFailure) {
          payload.sandbox_auto_sign = true;
        }
      }

      const verifiedOrder = await completeOrderPayment(
        pendingSession.order.publicId,
        payload,
        simulateFailure ? null : `verify-${pendingSession.idempotencyKey}-${Date.now()}`
      );
      setPendingSession(null);
      navigate('/orders', { state: { placedOrderId: verifiedOrder.orderNumber } });
    } catch (err) {
      setPaymentError(err.message || 'Payment was declined by the gateway.');
    } finally {
      setPaymentProcessing(false);
    }
  };

  return (
    <div className="space-y-8 pb-16">
      <div className="border-b border-slate-200 pb-5">
        <h1 className="text-3xl font-bold tracking-tight text-slate-900">Secure Checkout</h1>
        <p className="text-sm text-slate-500 mt-1">
          Step 1: Confirm delivery &amp; create order &rarr; Step 2: Complete payment authorization.
        </p>
      </div>

      {serverError && <ErrorMessage title="Checkout Failed" message={serverError} />}

      {!pendingSession && (
        <form onSubmit={handleProceedToPayment} className="grid grid-cols-1 lg:grid-cols-3 gap-10 items-start">
          <div className="lg:col-span-2 space-y-8">
            {/* 1. Shipping Address */}
            <div className="bg-white rounded-3xl border border-slate-200 p-6 sm:p-8 space-y-6 shadow-sm">
              <div className="flex items-center gap-3 border-b border-slate-100 pb-4">
                <div className="p-2.5 bg-blue-50 text-blue-600 rounded-xl">
                  <Truck className="w-5 h-5" />
                </div>
                <div>
                  <h2 className="text-lg font-bold text-slate-900">1. Shipping Address</h2>
                  <p className="text-xs text-slate-500">Where should we deliver your order?</p>
                </div>
              </div>

              {savedAddresses.length > 0 && (
                <div className="space-y-2">
                  <label className="block text-xs font-semibold uppercase tracking-wider text-slate-500">
                    Select Saved Address
                  </label>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    {savedAddresses.map((addr) => (
                      <div
                        key={addr.public_id}
                        onClick={() => handleSavedAddressChange(addr.public_id)}
                        className={`p-3.5 rounded-xl border text-xs cursor-pointer transition-all ${
                          selectedAddressId === addr.public_id
                            ? 'border-blue-600 bg-blue-50/50 shadow-sm'
                            : 'border-slate-200 hover:border-slate-300'
                        }`}
                      >
                        <div className="font-semibold text-slate-900 flex items-center justify-between">
                          <span>{addr.full_name}</span>
                          {addr.is_default && (
                            <span className="text-[10px] bg-blue-100 text-blue-800 px-1.5 py-0.5 rounded">
                              Default
                            </span>
                          )}
                        </div>
                        <p className="text-slate-600 mt-1">
                          {addr.street_line_1}, {addr.city}, {addr.state} - {addr.postal_code}
                        </p>
                        <p className="text-slate-500 mt-0.5">{addr.phone_number}</p>
                      </div>
                    ))}
                    <div
                      onClick={() => handleSavedAddressChange('new')}
                      className={`p-3.5 rounded-xl border text-xs cursor-pointer transition-all flex items-center justify-center ${
                        selectedAddressId === 'new'
                          ? 'border-blue-600 bg-blue-50/50'
                          : 'border-dashed border-slate-300 hover:border-slate-400'
                      }`}
                    >
                      <span className="font-semibold text-blue-600">+ Add New Address</span>
                    </div>
                  </div>
                </div>
              )}

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label className="block text-xs font-semibold uppercase tracking-wider text-slate-600 mb-1.5">
                    Full Name <span className="text-rose-500">*</span>
                  </label>
                  <input
                    type="text"
                    value={shippingForm.fullName}
                    onChange={(e) => setShippingForm({ ...shippingForm, fullName: e.target.value })}
                    placeholder="Recipient Name"
                    className="w-full px-4 py-2.5 text-sm bg-slate-50 rounded-xl border border-slate-200 focus:outline-none focus:border-blue-500 focus:bg-white"
                  />
                  {errors.fullName && <p className="text-xs text-rose-600 mt-1">{errors.fullName}</p>}
                </div>

                <div>
                  <label className="block text-xs font-semibold uppercase tracking-wider text-slate-600 mb-1.5">
                    Phone Number <span className="text-rose-500">*</span>
                  </label>
                  <input
                    type="text"
                    value={shippingForm.phoneNumber}
                    onChange={(e) => setShippingForm({ ...shippingForm, phoneNumber: e.target.value })}
                    placeholder="+91 9876543210"
                    className="w-full px-4 py-2.5 text-sm bg-slate-50 rounded-xl border border-slate-200 focus:outline-none focus:border-blue-500 focus:bg-white"
                  />
                  {errors.phoneNumber && <p className="text-xs text-rose-600 mt-1">{errors.phoneNumber}</p>}
                </div>

                <div className="sm:col-span-2">
                  <label className="block text-xs font-semibold uppercase tracking-wider text-slate-600 mb-1.5">
                    Street Address <span className="text-rose-500">*</span>
                  </label>
                  <input
                    type="text"
                    value={shippingForm.street1}
                    onChange={(e) => setShippingForm({ ...shippingForm, street1: e.target.value })}
                    placeholder="House / Flat No., Street, Area"
                    className="w-full px-4 py-2.5 text-sm bg-slate-50 rounded-xl border border-slate-200 focus:outline-none focus:border-blue-500 focus:bg-white"
                  />
                  {errors.street1 && <p className="text-xs text-rose-600 mt-1">{errors.street1}</p>}
                </div>

                <div>
                  <label className="block text-xs font-semibold uppercase tracking-wider text-slate-600 mb-1.5">
                    City <span className="text-rose-500">*</span>
                  </label>
                  <input
                    type="text"
                    value={shippingForm.city}
                    onChange={(e) => setShippingForm({ ...shippingForm, city: e.target.value })}
                    placeholder="City"
                    className="w-full px-4 py-2.5 text-sm bg-slate-50 rounded-xl border border-slate-200 focus:outline-none focus:border-blue-500 focus:bg-white"
                  />
                  {errors.city && <p className="text-xs text-rose-600 mt-1">{errors.city}</p>}
                </div>

                <div>
                  <label className="block text-xs font-semibold uppercase tracking-wider text-slate-600 mb-1.5">
                    State / Province <span className="text-rose-500">*</span>
                  </label>
                  <input
                    type="text"
                    value={shippingForm.state}
                    onChange={(e) => setShippingForm({ ...shippingForm, state: e.target.value })}
                    placeholder="State"
                    className="w-full px-4 py-2.5 text-sm bg-slate-50 rounded-xl border border-slate-200 focus:outline-none focus:border-blue-500 focus:bg-white"
                  />
                  {errors.state && <p className="text-xs text-rose-600 mt-1">{errors.state}</p>}
                </div>

                <div>
                  <label className="block text-xs font-semibold uppercase tracking-wider text-slate-600 mb-1.5">
                    Postal Code / PIN <span className="text-rose-500">*</span>
                  </label>
                  <input
                    type="text"
                    value={shippingForm.postalCode}
                    onChange={(e) => setShippingForm({ ...shippingForm, postalCode: e.target.value })}
                    placeholder="560001"
                    className="w-full px-4 py-2.5 text-sm bg-slate-50 rounded-xl border border-slate-200 focus:outline-none focus:border-blue-500 focus:bg-white"
                  />
                  {errors.postalCode && <p className="text-xs text-rose-600 mt-1">{errors.postalCode}</p>}
                </div>

                <div>
                  <label className="block text-xs font-semibold uppercase tracking-wider text-slate-600 mb-1.5">
                    Country
                  </label>
                  <input
                    type="text"
                    value={shippingForm.country}
                    disabled
                    className="w-full px-4 py-2.5 text-sm bg-slate-100 rounded-xl border border-slate-200 text-slate-500 cursor-not-allowed"
                  />
                </div>
              </div>
            </div>

            {/* 2. Payment Gateway Selection */}
            <div className="bg-white rounded-3xl border border-slate-200 p-6 sm:p-8 space-y-6 shadow-sm">
              <div className="flex items-center gap-3 border-b border-slate-100 pb-4">
                <div className="p-2.5 bg-blue-50 text-blue-600 rounded-xl">
                  <CreditCard className="w-5 h-5" />
                </div>
                <div>
                  <h2 className="text-lg font-bold text-slate-900">2. Select Payment Gateway</h2>
                  <p className="text-xs text-slate-500">Order stays UNPAID until gateway authorization succeeds</p>
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                {[
                  { id: 'mock_card', title: 'Credit / Debit Card', sub: 'Visa / Mastercard Sandbox' },
                  { id: 'upi', title: 'UPI / Instant QR', sub: 'GPay, PhonePe, Paytm' },
                  { id: 'razorpay', title: 'Razorpay Sandbox', sub: 'HMAC-SHA256 Verified' },
                ].map((opt) => (
                  <label
                    key={opt.id}
                    className={`p-4 rounded-2xl border cursor-pointer flex items-start gap-3 transition-all ${
                      paymentMethod === opt.id
                        ? 'border-blue-600 bg-blue-50/40 ring-1 ring-blue-500/20'
                        : 'border-slate-200 hover:border-slate-300'
                    }`}
                  >
                    <input
                      type="radio"
                      name="payment"
                      checked={paymentMethod === opt.id}
                      onChange={() => setPaymentMethod(opt.id)}
                      className="mt-1 text-blue-600"
                    />
                    <div>
                      <span className="font-semibold text-slate-900 text-sm block">{opt.title}</span>
                      <span className="text-xs text-slate-500">{opt.sub}</span>
                    </div>
                  </label>
                ))}
              </div>
            </div>
          </div>

          {/* Order Summary & Coupon */}
          <div className="lg:col-span-1 bg-white rounded-3xl border border-slate-200 p-6 space-y-6 shadow-sm sticky top-24">
            <h3 className="text-lg font-bold text-slate-900 border-b border-slate-100 pb-3">
              Review Items ({cartItems.length})
            </h3>

            <div className="space-y-3 max-h-60 overflow-y-auto pr-1">
              {cartItems.map((item) => (
                <div key={item.public_id} className="flex items-center justify-between text-xs">
                  <div className="truncate pr-2">
                    <span className="font-semibold text-slate-900">{item.name}</span>
                    <span className="text-slate-400 block font-mono">Qty: {item.quantity}</span>
                  </div>
                  <span className="font-mono font-semibold text-slate-900 flex-shrink-0">
                    ${(item.unitPrice * item.quantity).toFixed(2)}
                  </span>
                </div>
              ))}
            </div>

            <div className="border-t border-slate-100 pt-3 space-y-1.5">
              <label className="flex items-center gap-1.5 text-xs font-semibold text-slate-600">
                <Tag className="w-3.5 h-3.5 text-blue-600" />
                <span>Coupon Code (WELCOME10 or SAVE20)</span>
              </label>
              <input
                type="text"
                value={couponCode}
                onChange={(e) => setCouponCode(e.target.value)}
                placeholder="WELCOME10"
                className="w-full px-3.5 py-2 text-xs uppercase font-mono bg-slate-50 rounded-xl border border-slate-200 focus:outline-none focus:border-blue-500 focus:bg-white"
              />
            </div>

            <div className="space-y-2 border-t border-slate-100 pt-3 text-sm">
              <div className="flex justify-between text-slate-600">
                <span>Subtotal</span>
                <span className="font-mono font-semibold">${subtotal.toFixed(2)}</span>
              </div>
              <div className="flex justify-between text-slate-600">
                <span>Shipping</span>
                <span className="font-mono font-semibold">
                  {shippingFee === 0 ? 'FREE' : `$${shippingFee.toFixed(2)}`}
                </span>
              </div>
              <div className="flex justify-between text-slate-600">
                <span>Estimated Tax (8%)</span>
                <span className="font-mono font-semibold">${estimatedTax.toFixed(2)}</span>
              </div>
              <div className="border-t border-slate-200 pt-3 flex justify-between text-base font-bold text-slate-950">
                <span>Order Total</span>
                <span className="font-mono text-xl text-blue-600">${grandTotal.toFixed(2)}</span>
              </div>
            </div>

            <button
              type="submit"
              disabled={processing}
              className="w-full inline-flex items-center justify-center gap-2 py-3.5 px-6 rounded-xl bg-blue-600 hover:bg-blue-700 text-white font-semibold text-sm shadow-md shadow-blue-500/25 transition-all disabled:opacity-50"
            >
              {processing ? (
                <span className="inline-block w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin" />
              ) : (
                <>
                  <Lock className="w-4 h-4" />
                  <span>Proceed to Payment</span>
                </>
              )}
            </button>

            <div className="flex items-center justify-center gap-2 text-xs text-slate-400 pt-1">
              <ShieldCheck className="w-4 h-4 text-emerald-500" />
              <span>Login &amp; Server Payment Verification Required</span>
            </div>
          </div>
        </form>
      )}

      {/* Step 2: Explicit Payment Gateway Authorization Screen */}
      {pendingSession && (
        <div className="max-w-xl mx-auto bg-white rounded-3xl border border-slate-200 shadow-xl p-6 sm:p-8 space-y-6">
          <div className="flex items-center justify-between border-b border-slate-100 pb-4">
            <div className="flex items-center gap-3">
              <div className="p-2.5 bg-blue-50 text-blue-600 rounded-xl">
                <Lock className="w-5 h-5" />
              </div>
              <div>
                <h2 className="text-lg font-bold text-slate-900">Complete Payment Authorization</h2>
                <p className="text-xs text-slate-500">
                  Order <span className="font-mono font-semibold">{pendingSession.order.orderNumber}</span> is{' '}
                  <span className="text-amber-700 font-semibold">PENDING / UNPAID</span>
                </p>
              </div>
            </div>
            <span className="font-mono text-xl font-bold text-blue-600">
              ${pendingSession.order.grandTotal.toFixed(2)}
            </span>
          </div>

          {paymentError && <ErrorMessage title="Payment Declined" message={paymentError} />}

          {/* Gateway-Specific Details */}
          <div className="p-4 bg-slate-50 rounded-2xl border border-slate-200 space-y-3 text-xs">
            <div className="flex justify-between">
              <span className="text-slate-500">Gateway</span>
              <span className="font-semibold uppercase text-slate-900">{paymentMethod}</span>
            </div>
            {pendingSession.intent?.session_id && (
              <div className="flex justify-between">
                <span className="text-slate-500">Session ID</span>
                <span className="font-mono text-slate-800">{pendingSession.intent.session_id}</span>
              </div>
            )}
            {pendingSession.intent?.razorpay_order_id && (
              <div className="flex justify-between">
                <span className="text-slate-500">Razorpay Order ID</span>
                <span className="font-mono text-slate-800">{pendingSession.intent.razorpay_order_id}</span>
              </div>
            )}
            {pendingSession.intent?.upi_uri && (
              <div>
                <span className="text-slate-500 block mb-1">UPI Intent URI</span>
                <code className="block p-2 bg-white border border-slate-200 rounded-lg text-[11px] break-all">
                  {pendingSession.intent.upi_uri}
                </code>
              </div>
            )}

            {paymentMethod === 'mock_card' && (
              <div className="pt-2 border-t border-slate-200 flex items-center justify-between">
                <label className="text-slate-600 font-semibold">Card CVV (Enter 000 to test decline)</label>
                <input
                  type="text"
                  maxLength={4}
                  value={cardDetails.cvv}
                  onChange={(e) => setCardDetails({ ...cardDetails, cvv: e.target.value })}
                  className="w-24 px-3 py-1.5 bg-white border border-slate-300 rounded-lg font-mono text-slate-900"
                />
              </div>
            )}

            {paymentMethod === 'upi' && (
              <div className="pt-2 border-t border-slate-200 space-y-1.5">
                <label className="text-slate-600 font-semibold block">Enter UPI ID (VPA)</label>
                <input
                  type="text"
                  value={upiVpa}
                  onChange={(e) => setUpiVpa(e.target.value)}
                  placeholder="yourname@okaxis"
                  className="w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-sm"
                />
              </div>
            )}
          </div>

          <div className="space-y-3">
            <button
              type="button"
              disabled={paymentProcessing}
              onClick={() => handleConfirmPayment({ simulateFailure: false })}
              className="w-full inline-flex items-center justify-center gap-2 py-3.5 px-6 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white font-semibold text-sm shadow-md transition-all disabled:opacity-50"
            >
              <CheckCircle2 className="w-4 h-4" />
              <span>
                {paymentProcessing
                  ? 'Verifying with Payment Gateway...'
                  : `Confirm & Pay $${pendingSession.order.grandTotal.toFixed(2)}`}
              </span>
            </button>

            <div className="grid grid-cols-2 gap-3">
              <button
                type="button"
                disabled={paymentProcessing}
                onClick={() => handleConfirmPayment({ simulateFailure: true })}
                className="inline-flex items-center justify-center gap-1.5 py-2.5 px-4 rounded-xl bg-rose-50 hover:bg-rose-100 border border-rose-200 text-rose-700 font-semibold text-xs disabled:opacity-50"
              >
                <AlertTriangle className="w-3.5 h-3.5" />
                <span>Simulate Decline</span>
              </button>

              <button
                type="button"
                disabled={paymentProcessing}
                onClick={() => navigate('/orders')}
                className="py-2.5 px-4 rounded-xl bg-slate-100 hover:bg-slate-200 text-slate-700 font-semibold text-xs"
              >
                Pay Later (Keep Unpaid)
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
