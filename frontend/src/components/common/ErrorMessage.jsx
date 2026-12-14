import { AlertCircle, RefreshCw } from 'lucide-react';

export default function ErrorMessage({ title = 'Something went wrong', message, onRetry }) {
  return (
    <div className="rounded-xl border border-rose-200 bg-rose-50/80 p-6 text-rose-900 my-6 max-w-2xl mx-auto shadow-sm">
      <div className="flex items-start gap-4">
        <div className="p-2 bg-rose-100 rounded-lg text-rose-600 flex-shrink-0">
          <AlertCircle className="w-6 h-6" />
        </div>
        <div className="flex-1">
          <h3 className="font-semibold text-rose-950 text-base">{title}</h3>
          <p className="mt-1 text-sm text-rose-800 leading-relaxed">
            {message || 'An unexpected error occurred while communicating with the server. Please try again.'}
          </p>
          {onRetry && (
            <button
              onClick={onRetry}
              className="mt-4 inline-flex items-center gap-2 px-4 py-2 bg-rose-600 hover:bg-rose-700 text-white rounded-lg text-sm font-medium transition-colors shadow-sm focus:outline-none focus:ring-2 focus:ring-rose-500 focus:ring-offset-2"
            >
              <RefreshCw className="w-4 h-4" />
              Retry Request
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
