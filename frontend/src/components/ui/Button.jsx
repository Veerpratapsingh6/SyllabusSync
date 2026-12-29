import { Loader2 } from 'lucide-react';

const VARIANTS = {
  primary:
    'bg-electric text-obsidian font-semibold shadow-glow-violet hover:bg-electric-hover active:scale-[0.99]',
  lime:
    'bg-lime text-obsidian font-semibold shadow-glow-lime hover:bg-lime-hover active:scale-[0.99]',
  ivory:
    'bg-ivory text-obsidian font-semibold hover:bg-ivory-dim active:scale-[0.99]',
  secondary:
    'border border-electric/40 bg-electric/15 text-electric-soft hover:bg-electric/25 hover:text-ivory',
  outline:
    'border border-line-strong bg-surface/80 text-ivory hover:border-electric/60 hover:bg-elevated hover:text-ivory',
  ghost:
    'text-muted hover:bg-elevated hover:text-ivory',
  danger:
    'border border-rose-400/40 bg-rose-950/45 text-rose-200 hover:border-rose-400/70 hover:bg-rose-900/50',
};

const SIZES = {
  sm: 'px-3 py-1.5 text-xs',
  md: 'px-4 py-2 text-sm',
  lg: 'px-5 py-2.5 text-sm',
};

export function Button({
  children,
  variant = 'primary',
  size = 'md',
  loading = false,
  disabled = false,
  type = 'button',
  className = '',
  ...props
}) {
  return (
    <button
      type={type}
      disabled={disabled || loading}
      className={`inline-flex shrink-0 items-center justify-center gap-2 whitespace-nowrap rounded-xl font-medium transition-all duration-150 disabled:cursor-not-allowed disabled:opacity-55 disabled:shadow-none ${VARIANTS[variant] || VARIANTS.primary} ${SIZES[size] || SIZES.md} ${className}`}
      {...props}
    >
      {loading && <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />}
      {children}
    </button>
  );
}
