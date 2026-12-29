import { AlertCircle, CheckCircle2, Info } from 'lucide-react';

const BADGE_STYLES = {
  lime: 'border-lime/40 bg-lime/12 text-lime',
  violet: 'border-electric/40 bg-electric/15 text-electric-soft',
  ivory: 'border-ivory/35 bg-ivory/10 text-ivory',
  neutral: 'border-line-strong bg-elevated/80 text-ivory-dim',
  dashed: 'border-dashed border-line-strong bg-surface/80 text-muted',
  danger: 'border-rose-400/40 bg-rose-950/40 text-rose-200',
};

export function Badge({ children, variant = 'neutral', className = '' }) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium tracking-tight ${BADGE_STYLES[variant] || BADGE_STYLES.neutral} ${className}`}
    >
      {children}
    </span>
  );
}

export function Alert({ children, variant = 'info', className = '' }) {
  const styles = {
    info: 'border-electric/30 bg-electric/10 text-ivory',
    success: 'border-lime/35 bg-lime/10 text-ivory',
    error: 'border-rose-400/40 bg-rose-950/40 text-rose-100',
  };
  const Icon =
    variant === 'success' ? CheckCircle2 : variant === 'error' ? AlertCircle : Info;
  const iconColor =
    variant === 'success'
      ? 'text-lime'
      : variant === 'error'
        ? 'text-rose-300'
        : 'text-electric-soft';

  return (
    <div
      role={variant === 'error' ? 'alert' : 'status'}
      className={`flex items-start gap-2.5 rounded-xl border px-4 py-3 text-sm ${styles[variant] || styles.info} ${className}`}
    >
      <Icon className={`mt-0.5 h-4 w-4 shrink-0 ${iconColor}`} aria-hidden="true" />
      <div className="min-w-0 flex-1 leading-relaxed">{children}</div>
    </div>
  );
}

export function Skeleton({ className = 'h-4 w-full' }) {
  return <div className={`skeleton-shimmer rounded-xl ${className}`} aria-hidden="true" />;
}
