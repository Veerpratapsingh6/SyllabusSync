export function Input({
  id,
  label,
  error,
  hint,
  type = 'text',
  className = '',
  ...props
}) {
  return (
    <div className="space-y-1.5">
      {label && (
        <label htmlFor={id} className="block text-xs font-medium text-[#333333]">
          {label}
        </label>
      )}
      <input
        id={id}
        type={type}
        aria-invalid={Boolean(error)}
        aria-describedby={error ? `${id}-error` : hint ? `${id}-hint` : undefined}
        className={`w-full rounded-lg border ${
          error ? 'border-red-400' : 'border-[#E5E5E5]'
        } bg-white px-3.5 py-2.5 text-sm text-[#111111] placeholder:text-[#999999] transition-colors focus:border-black focus:outline-none disabled:cursor-not-allowed disabled:bg-[#F7F7F7] disabled:opacity-60 ${className}`}
        {...props}
      />
      {error && (
        <p id={`${id}-error`} className="text-xs text-red-700">
          {error}
        </p>
      )}
      {!error && hint && (
        <p id={`${id}-hint`} className="text-xs text-[#666666]">
          {hint}
        </p>
      )}
    </div>
  );
}

export function Select({ id, label, error, children, className = '', ...props }) {
  return (
    <div className="space-y-1.5">
      {label && (
        <label htmlFor={id} className="block text-xs font-medium text-[#333333]">
          {label}
        </label>
      )}
      <select
        id={id}
        aria-invalid={Boolean(error)}
        className={`w-full rounded-lg border ${
          error ? 'border-red-400' : 'border-[#E5E5E5]'
        } bg-white px-3.5 py-2.5 text-sm text-[#111111] transition-colors focus:border-black focus:outline-none disabled:cursor-not-allowed disabled:bg-[#F7F7F7] disabled:opacity-60 ${className}`}
        {...props}
      >
        {children}
      </select>
      {error && <p className="text-xs text-red-700">{error}</p>}
    </div>
  );
}
