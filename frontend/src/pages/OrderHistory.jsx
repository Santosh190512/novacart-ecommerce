import { useState } from 'react';
import { useLocation, Link } from 'react-router-dom';
import { Package, CheckCircle2, ChevronDown, ChevronUp, ShoppingBag, FileText, XCircle, CreditCard } from 'lucide-react';
import { useOrders } from '../context/OrderContext';
import ordersApi from '../api/orders';

const badgeClass = (status) => {
  if (status === 'PAID' || status === 'DELIVERED') return 'bg-emerald-100 text-emerald-800';
  if (status === 'CANCELLED' || status === 'FAILED') return 'bg-rose-100 text-rose-800';
  return 'bg-amber-100 text-amber-800';
};

export default function OrderHistory() {
  const { orders, fetchOrderDetail, cancelOrderById, completeOrderPayment } = useOrders();
  const placedOrderId = useLocation().state?.placedOrderId;

  const [expandedId, setExpandedId] = useState(placedOrderId || orders[0]?.id || null);
  const [invoiceModal, setInvoiceModal] = useState(null);
  const [payingId, setPayingId] = useState(null);
  const [error, setError] = useState(null);

  const toggleExpand = async (order) => {
    const opening = expandedId !== order.id;
    setExpandedId(opening ? order.id : null);
    if (opening && order.publicId && !order.items?.length) {
      await fetchOrderDetail(order.publicId);
    }
  };

  const viewInvoice = async (order) => {
    setError(null);
    try {
      setInvoiceModal(await ordersApi.getInvoice(order.publicId));
    } catch (err) {
      setError(err.response?.data?.error || 'Could not fetch invoice.');
    }
  };

  const handleCancel = async (order) => {
    setError(null);
    try {
      await cancelOrderById(order.publicId);
    } catch (err) {
      setError(err.response?.data?.error || 'Could not cancel order.');
    }
  };

  const handleRetryPayment = async (order) => {
    setError(null);
    setPayingId(order.publicId);
    try {
      const method = order.paymentMethod || 'mock_card';
      const payload = { payment_method: method };
      if (method === 'razorpay') payload.sandbox_auto_sign = true;
      else if (method === 'upi') payload.upi_vpa = 'customer@okaxis';
      await completeOrderPayment(order.publicId, payload);
    } catch (err) {
      setError(err.message || 'Payment verification failed.');
    } finally {
      setPayingId(null);
    }
  };

  return (
    <div className="space-y-8 pb-16 max-w-4xl mx-auto">
      {placedOrderId && (
        <div className="bg-emerald-50 border border-emerald-200 rounded-2xl p-5 flex items-center gap-3 text-emerald-900">
          <CheckCircle2 className="w-7 h-7 text-emerald-600 flex-shrink-0" />
          <div>
            <h2 className="font-bold">Payment Confirmed! Your order is placed.</h2>
            <p className="text-sm text-emerald-800">Order <strong className="font-mono">{placedOrderId}</strong> is confirmed.</p>
          </div>
        </div>
      )}

      {error && <div className="bg-rose-50 border border-rose-200 rounded-2xl p-4 text-sm text-rose-700">{error}</div>}

      <div className="border-b border-slate-200 pb-4 flex items-center justify-between">
        <div>
          <h1 className="text-3xl font-bold text-slate-900">Order History</h1>
          <p className="text-sm text-slate-500 mt-1">Track orders, retry unpaid orders, and view tax invoices.</p>
        </div>
        <Link to="/products" className="text-sm font-semibold text-blue-600 hover:underline">Continue Shopping</Link>
      </div>

      {orders.length === 0 ? (
        <div className="bg-white rounded-3xl border border-slate-200 p-14 text-center space-y-4">
          <Package className="w-10 h-10 text-slate-400 mx-auto" />
          <h2 className="text-xl font-bold text-slate-900">No Orders Yet</h2>
          <Link to="/products" className="inline-flex items-center gap-2 px-5 py-2.5 bg-blue-600 text-white rounded-xl text-sm font-semibold">
            <ShoppingBag className="w-4 h-4" />
            <span>Start Shopping</span>
          </Link>
        </div>
      ) : (
        <div className="space-y-4">
          {orders.map((order) => {
            const isOpen = expandedId === order.id;
            const addr = order.shippingAddress || {};
            const canCancel = ['PENDING', 'PAID', 'PROCESSING'].includes(order.status);
            const canPay = order.status === 'PENDING' && ['UNPAID', 'FAILED'].includes(order.paymentStatus);

            return (
              <div key={order.id} className="bg-white rounded-2xl border border-slate-200 overflow-hidden">
                <div onClick={() => toggleExpand(order)} className="p-5 flex items-center justify-between gap-4 cursor-pointer hover:bg-slate-50">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono font-bold text-slate-900">{order.id}</span>
                      <span className={`text-xs font-semibold px-2.5 py-0.5 rounded-full ${badgeClass(order.status)}`}>{order.status}</span>
                      <span className={`text-xs font-medium px-2.5 py-0.5 rounded-full ${badgeClass(order.paymentStatus)}`}>Payment: {order.paymentStatus}</span>
                    </div>
                    <p className="text-xs text-slate-500 mt-1">{new Date(order.createdAt).toLocaleString()}</p>
                  </div>
                  <div className="flex items-center gap-4">
                    <span className="font-mono font-bold text-lg text-slate-950">${order.grandTotal.toFixed(2)}</span>
                    {isOpen ? <ChevronUp className="w-5 h-5 text-slate-400" /> : <ChevronDown className="w-5 h-5 text-slate-400" />}
                  </div>
                </div>

                {isOpen && (
                  <div className="border-t border-slate-100 p-5 bg-slate-50/50 space-y-4 text-xs">
                    {order.items?.length > 0 && (
                      <div className="bg-white rounded-xl border border-slate-200 divide-y divide-slate-100">
                        {order.items.map((item, idx) => (
                          <div key={idx} className="p-3 flex justify-between">
                            <span className="font-medium text-slate-900">{item.quantity}x {item.name}</span>
                            <span className="font-mono font-bold">${(item.unitPrice * item.quantity).toFixed(2)}</span>
                          </div>
                        ))}
                      </div>
                    )}

                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                      <div className="bg-white p-4 rounded-xl border border-slate-200 space-y-1">
                        <span className="font-semibold text-slate-500 uppercase text-[10px]">Delivery Address</span>
                        <p className="font-semibold text-slate-900">{addr.fullName || addr.full_name || 'N/A'}</p>
                        <p className="text-slate-600">{[addr.street1 || addr.street_line_1, addr.city, addr.state, addr.postalCode || addr.postal_code].filter(Boolean).join(', ')}</p>
                        <p className="text-slate-500">{addr.phoneNumber || addr.phone_number}</p>
                      </div>
                      <div className="bg-white p-4 rounded-xl border border-slate-200 space-y-1">
                        <span className="font-semibold text-slate-500 uppercase text-[10px]">Payment</span>
                        <div className="flex justify-between"><span>Subtotal</span><span className="font-mono">${order.subtotal?.toFixed(2)}</span></div>
                        {order.discountAmount > 0 && (
                          <div className="flex justify-between text-emerald-700"><span>Coupon ({order.couponCode})</span><span className="font-mono">-${order.discountAmount.toFixed(2)}</span></div>
                        )}
                        <div className="flex justify-between"><span>Shipping</span><span className="font-mono">${order.shippingFee?.toFixed(2)}</span></div>
                        <div className="flex justify-between"><span>Tax</span><span className="font-mono">${order.estimatedTax?.toFixed(2)}</span></div>
                        <div className="flex justify-between font-bold pt-1 border-t border-slate-100">
                          <span>Gateway</span><span className="uppercase">{order.paymentMethod}</span>
                        </div>
                        {order.transactionId && (
                          <div className="flex justify-between text-slate-500"><span>Txn ID</span><span className="font-mono">{order.transactionId}</span></div>
                        )}
                      </div>
                    </div>

                    <div className="flex flex-wrap gap-2">
                      {canPay && (
                        <button type="button" disabled={payingId === order.publicId} onClick={() => handleRetryPayment(order)} className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-emerald-600 text-white font-semibold hover:bg-emerald-700 disabled:opacity-50">
                          <CreditCard className="w-3.5 h-3.5" />
                          <span>{payingId === order.publicId ? 'Processing...' : 'Complete Payment Now'}</span>
                        </button>
                      )}
                      <button type="button" onClick={() => viewInvoice(order)} className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-white border border-slate-300 font-semibold text-slate-700 hover:bg-slate-100">
                        <FileText className="w-3.5 h-3.5" />
                        <span>View Tax Invoice</span>
                      </button>
                      {canCancel && (
                        <button type="button" onClick={() => handleCancel(order)} className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-rose-50 border border-rose-200 font-semibold text-rose-700 hover:bg-rose-100">
                          <XCircle className="w-3.5 h-3.5" />
                          <span>Cancel Order</span>
                        </button>
                      )}
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      {invoiceModal && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 flex items-center justify-center p-4">
          <div className="bg-white rounded-3xl max-w-2xl w-full p-6 space-y-4 shadow-xl">
            <div className="flex items-center justify-between border-b border-slate-100 pb-3">
              <h3 className="font-bold text-slate-900">Invoice {invoiceModal.invoice_number}</h3>
              <button type="button" onClick={() => setInvoiceModal(null)} className="text-xs font-semibold text-slate-500 hover:text-slate-800">Close</button>
            </div>
            <pre className="text-xs font-mono bg-slate-50 p-4 rounded-2xl overflow-x-auto text-slate-800 whitespace-pre-wrap">
              {invoiceModal.invoice_content}
            </pre>
          </div>
        </div>
      )}
    </div>
  );
}
