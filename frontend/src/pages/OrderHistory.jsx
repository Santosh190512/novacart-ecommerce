import { useState } from 'react';
import { useLocation, Link } from 'react-router-dom';
import {
  Package,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  ShoppingBag,
  ArrowRight,
  FileText,
  XCircle,
  CreditCard,
} from 'lucide-react';
import { useOrders } from '../context/OrderContext';
import ordersApi from '../api/orders';

const statusBadgeClass = (status) => {
  switch (status) {
    case 'PAID':
    case 'DELIVERED':
      return 'bg-emerald-100 text-emerald-800';
    case 'CANCELLED':
    case 'FAILED':
      return 'bg-rose-100 text-rose-800';
    default:
      return 'bg-amber-100 text-amber-800';
  }
};

export default function OrderHistory() {
  const { orders, fetchOrderDetail, cancelOrderById, completeOrderPayment } = useOrders();
  const location = useLocation();
  const placedOrderId = location.state?.placedOrderId;

  const [expandedOrder, setExpandedOrder] = useState(placedOrderId || (orders[0]?.id ?? null));
  const [invoiceModal, setInvoiceModal] = useState(null);
  const [payingOrderId, setPayingOrderId] = useState(null);
  const [actionError, setActionError] = useState(null);

  const handleToggleExpand = async (order) => {
    const isOpening = expandedOrder !== order.id;
    setExpandedOrder(isOpening ? order.id : null);
    if (isOpening && order.publicId && (!order.items || order.items.length === 0)) {
      await fetchOrderDetail(order.publicId);
    }
  };

  const handleViewInvoice = async (order) => {
    setActionError(null);
    try {
      const data = await ordersApi.getInvoice(order.publicId);
      setInvoiceModal(data);
    } catch (err) {
      setActionError(err.response?.data?.error || 'Could not fetch invoice.');
    }
  };

  const handleCancelOrder = async (order) => {
    setActionError(null);
    try {
      await cancelOrderById(order.publicId);
    } catch (err) {
      setActionError(err.response?.data?.error || 'Could not cancel order.');
    }
  };

  const handleRetryPayment = async (order) => {
    setActionError(null);
    setPayingOrderId(order.publicId);
    try {
      const method = order.paymentMethod || 'mock_card';
      const payload = { payment_method: method };
      if (method === 'razorpay') {
        payload.sandbox_auto_sign = true;
      } else if (method === 'upi') {
        payload.upi_vpa = 'customer@okaxis';
      }
      await completeOrderPayment(order.publicId, payload);
    } catch (err) {
      setActionError(err.message || 'Payment verification failed.');
    } finally {
      setPayingOrderId(null);
    }
  };

  return (
    <div className="space-y-8 pb-16 max-w-5xl mx-auto">
      {placedOrderId && (
        <div className="bg-emerald-50 border border-emerald-200 rounded-3xl p-6 sm:p-8 flex items-start gap-4 text-emerald-900 shadow-sm">
          <div className="p-3 bg-emerald-100 rounded-2xl text-emerald-600 flex-shrink-0">
            <CheckCircle2 className="w-8 h-8" />
          </div>
          <div className="space-y-1">
            <h2 className="text-xl font-bold text-emerald-950">Payment Confirmed! Your order is placed.</h2>
            <p className="text-sm text-emerald-800">
              Order <strong className="font-mono">{placedOrderId}</strong> has been verified and confirmed.
            </p>
          </div>
        </div>
      )}

      {actionError && (
        <div className="bg-rose-50 border border-rose-200 rounded-2xl p-4 text-sm text-rose-700">
          {actionError}
        </div>
      )}

      <div className="border-b border-slate-200 pb-5 flex items-center justify-between">
        <div>
          <h1 className="text-3xl font-bold tracking-tight text-slate-900">Order History</h1>
          <p className="text-sm text-slate-500 mt-1">
            Track purchases, payment status, unpaid retries, and tax invoices.
          </p>
        </div>
        <Link
          to="/products"
          className="hidden sm:inline-flex items-center gap-2 text-sm font-semibold text-blue-600 hover:text-blue-700"
        >
          <span>Continue Shopping</span>
          <ArrowRight className="w-4 h-4" />
        </Link>
      </div>

      {orders.length === 0 ? (
        <div className="bg-white rounded-3xl border border-slate-200 p-16 text-center space-y-4">
          <div className="w-16 h-16 bg-slate-100 rounded-full flex items-center justify-center mx-auto text-slate-400">
            <Package className="w-8 h-8" />
          </div>
          <h2 className="text-xl font-bold text-slate-900">No Orders Placed Yet</h2>
          <p className="text-sm text-slate-500 max-w-md mx-auto">
            Once you checkout, all your past orders, payment receipts, and invoices will appear here.
          </p>
          <Link
            to="/products"
            className="inline-flex items-center gap-2 px-5 py-2.5 bg-blue-600 text-white rounded-xl text-sm font-semibold hover:bg-blue-700 transition-colors"
          >
            <ShoppingBag className="w-4 h-4" />
            <span>Start Shopping</span>
          </Link>
        </div>
      ) : (
        <div className="space-y-4">
          {orders.map((order) => {
            const isExpanded = expandedOrder === order.id;
            const canCancel = ['PENDING', 'PAID', 'PROCESSING'].includes(order.status);
            const canRetryPayment =
              order.status === 'PENDING' && ['UNPAID', 'FAILED'].includes(order.paymentStatus);

            return (
              <div
                key={order.id}
                className="bg-white rounded-2xl border border-slate-200 overflow-hidden shadow-sm transition-all"
              >
                <div
                  onClick={() => handleToggleExpand(order)}
                  className="p-5 sm:p-6 flex flex-col sm:flex-row sm:items-center justify-between gap-4 cursor-pointer hover:bg-slate-50/80 transition-colors"
                >
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono font-bold text-slate-900 text-base">{order.id}</span>
                      <span
                        className={`inline-flex items-center text-xs font-semibold px-2.5 py-0.5 rounded-full ${statusBadgeClass(
                          order.status
                        )}`}
                      >
                        {order.status}
                      </span>
                      <span
                        className={`inline-flex items-center text-xs font-medium px-2.5 py-0.5 rounded-full ${statusBadgeClass(
                          order.paymentStatus
                        )}`}
                      >
                        Payment: {order.paymentStatus}
                      </span>
                    </div>
                    <p className="text-xs text-slate-500">
                      Placed on {new Date(order.createdAt).toLocaleDateString()} at{' '}
                      {new Date(order.createdAt).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
                    </p>
                  </div>

                  <div className="flex items-center justify-between sm:justify-end gap-6">
                    <div className="text-right">
                      <span className="text-xs text-slate-400 block">Total Amount</span>
                      <span className="font-mono font-bold text-slate-950 text-lg">
                        ${order.grandTotal.toFixed(2)}
                      </span>
                    </div>
                    <div className="p-1 rounded-lg text-slate-400 hover:text-slate-600">
                      {isExpanded ? <ChevronUp className="w-5 h-5" /> : <ChevronDown className="w-5 h-5" />}
                    </div>
                  </div>
                </div>

                {isExpanded && (
                  <div className="border-t border-slate-100 p-5 sm:p-6 bg-slate-50/50 space-y-6">
                    <div className="space-y-3">
                      <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                        Items Purchased ({order.items?.length || 0})
                      </h4>
                      <div className="divide-y divide-slate-200/60 bg-white rounded-xl border border-slate-200/80 overflow-hidden">
                        {order.items?.map((item, idx) => (
                          <div key={idx} className="p-3.5 flex items-center justify-between text-xs">
                            <div className="truncate">
                              <span className="font-semibold text-slate-900 block truncate">{item.name}</span>
                              <span className="text-slate-400 font-mono">
                                Qty: {item.quantity} × ${item.unitPrice.toFixed(2)}
                              </span>
                            </div>
                            <span className="font-mono font-bold text-slate-900">
                              ${(item.unitPrice * item.quantity).toFixed(2)}
                            </span>
                          </div>
                        ))}
                      </div>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs">
                      <div className="bg-white p-4 rounded-xl border border-slate-200/80 space-y-1">
                        <span className="font-semibold text-slate-500 uppercase tracking-wider text-[10px] block">
                          Delivery Destination
                        </span>
                        <p className="font-semibold text-slate-900">{order.shippingAddress?.fullName}</p>
                        <p className="text-slate-600">
                          {order.shippingAddress?.street1}, {order.shippingAddress?.city},{' '}
                          {order.shippingAddress?.state} - {order.shippingAddress?.postalCode}
                        </p>
                        <p className="text-slate-500">{order.shippingAddress?.phoneNumber}</p>
                      </div>

                      <div className="bg-white p-4 rounded-xl border border-slate-200/80 space-y-1">
                        <span className="font-semibold text-slate-500 uppercase tracking-wider text-[10px] block">
                          Payment Breakdown
                        </span>
                        <div className="flex justify-between text-slate-600">
                          <span>Subtotal:</span>
                          <span className="font-mono">${order.subtotal?.toFixed(2)}</span>
                        </div>
                        {order.discountAmount > 0 && (
                          <div className="flex justify-between text-emerald-700">
                            <span>Coupon ({order.couponCode}):</span>
                            <span className="font-mono">-${order.discountAmount.toFixed(2)}</span>
                          </div>
                        )}
                        <div className="flex justify-between text-slate-600">
                          <span>Shipping:</span>
                          <span className="font-mono">${order.shippingFee?.toFixed(2)}</span>
                        </div>
                        <div className="flex justify-between text-slate-600">
                          <span>Tax:</span>
                          <span className="font-mono">${order.estimatedTax?.toFixed(2)}</span>
                        </div>
                        <div className="flex justify-between font-bold text-slate-900 pt-1 border-t border-slate-100">
                          <span>Gateway:</span>
                          <span className="uppercase">{order.paymentMethod}</span>
                        </div>
                        {order.transactionId && (
                          <div className="flex justify-between text-slate-500 pt-0.5">
                            <span>Transaction ID:</span>
                            <span className="font-mono">{order.transactionId}</span>
                          </div>
                        )}
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-3 pt-1">
                      {canRetryPayment && (
                        <button
                          type="button"
                          disabled={payingOrderId === order.publicId}
                          onClick={() => handleRetryPayment(order)}
                          className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-emerald-600 text-white text-xs font-semibold hover:bg-emerald-700 disabled:opacity-50"
                        >
                          <CreditCard className="w-3.5 h-3.5" />
                          <span>
                            {payingOrderId === order.publicId ? 'Processing...' : 'Complete Payment Now'}
                          </span>
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => handleViewInvoice(order)}
                        className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-white border border-slate-300 text-xs font-semibold text-slate-700 hover:bg-slate-100"
                      >
                        <FileText className="w-3.5 h-3.5" />
                        <span>View Tax Invoice</span>
                      </button>
                      {canCancel && (
                        <button
                          type="button"
                          onClick={() => handleCancelOrder(order)}
                          className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-rose-50 border border-rose-200 text-xs font-semibold text-rose-700 hover:bg-rose-100"
                        >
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
              <button
                type="button"
                onClick={() => setInvoiceModal(null)}
                className="text-xs font-semibold text-slate-500 hover:text-slate-800"
              >
                Close
              </button>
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
