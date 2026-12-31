import { AlertCircle, CheckCircle2, Info } from 'lucide-react';

const BADGE_STYLES = {
  lime: 'border-emerald-200 bg-emerald-50 text-emerald-800',
  violet: 'border-[#E5E5E5] bg-[#F5F5F5] text-[#111111]',
  ivory: 'border-[#E5E5E5] bg-white text-[#111111]',
  neutral: 'border-[#E5E5E5] bg-[#F7F7F7] text-[#555555]',
  dashed: 'border-dashed border-[#CCCCCC] bg-white text-[#666666]',
  danger: 'border-red-200 bg-red-50 text-red-700',
  warning: 'border-amber-200 bg-amber-50 text-amber-800',
};

export function Badge({ children, variant = 'neutral', className = '' }) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-medium tracking-tight ${BADGE_STYLES[variant] || BADGE_STYLES.neutral} ${className}`}
    >
      {children}
    </span>
  );
}

export function Alert({ children, variant = 'info', className = '' }) {
  const styles = {
    info: 'border-[#E5E5E5] bg-[#F7F7F7] text-[#333333]',
    success: 'border-emerald-200 bg-emerald-50 text-emerald-900',
    warning: 'border-amber-200 bg-amber-50 text-amber-900',
    error: 'border-red-200 bg-red-50 text-red-900',
  };
  const Icon =
    variant === 'success' ? CheckCircle2 : variant === 'error' ? AlertCircle : Info;
  const iconColor =
    variant === 'success'
      ? 'text-emerald-700'
      : variant === 'error'
        ? 'text-red-700'
        : variant === 'warning'
          ? 'text-amber-700'
          : 'text-[#666666]';

  return (
    <div
      role={variant === 'error' ? 'alert' : 'status'}
      className={`flex items-start gap-2.5 rounded-lg border px-4 py-3 text-sm ${styles[variant] || styles.info} ${className}`}
    >
      <Icon className={`mt-0.5 h-4 w-4 shrink-0 ${iconColor}`} aria-hidden="true" />
      <div className="min-w-0 flex-1 leading-relaxed">{children}</div>
    </div>
  );
}

export function Skeleton({ className = 'h-4 w-full' }) {
  return <div className={`skeleton-shimmer rounded-lg ${className}`} aria-hidden="true" />;
}
