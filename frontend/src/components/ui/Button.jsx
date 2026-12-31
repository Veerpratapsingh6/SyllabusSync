import { Loader2 } from 'lucide-react';

const VARIANTS = {
  primary:
    'bg-black text-white font-medium hover:bg-[#333333] active:scale-[0.985]',
  lime:
    'bg-black text-white font-medium hover:bg-[#333333] active:scale-[0.985]',
  ivory:
    'bg-black text-white font-medium hover:bg-[#333333] active:scale-[0.985]',
  secondary:
    'border border-[#D4D4D4] bg-[#F7F7F7] text-[#111111] hover:bg-[#ECECEC] active:scale-[0.985]',
  outline:
    'border border-[#E5E5E5] bg-white text-[#111111] hover:border-[#999999] hover:bg-[#F7F7F7] active:scale-[0.985]',
  ghost:
    'text-[#666666] hover:bg-[#F2F2F2] hover:text-[#111111]',
  danger:
    'border border-red-200 bg-red-50 text-red-700 hover:border-red-300 hover:bg-red-100 active:scale-[0.985]',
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
      className={`inline-flex shrink-0 items-center justify-center gap-2 whitespace-nowrap rounded-lg font-medium transition-all duration-150 disabled:cursor-not-allowed disabled:opacity-45 ${VARIANTS[variant] || VARIANTS.primary} ${SIZES[size] || SIZES.md} ${className}`}
      {...props}
    >
      {loading && <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />}
      {children}
    </button>
  );
}
