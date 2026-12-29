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
        <label htmlFor={id} className="block text-xs font-medium uppercase tracking-wide text-ivory-dim">
          {label}
        </label>
      )}
      <input
        id={id}
        type={type}
        aria-invalid={Boolean(error)}
        aria-describedby={error ? `${id}-error` : hint ? `${id}-hint` : undefined}
        className={`w-full rounded-xl border ${
          error ? 'border-rose-400/70' : 'border-line-strong'
        } bg-surface px-3.5 py-2.5 text-sm text-ivory placeholder:text-muted/60 transition-colors focus:border-electric focus:bg-elevated/60 focus:outline-none disabled:cursor-not-allowed disabled:opacity-55 ${className}`}
        {...props}
      />
      {error && (
        <p id={`${id}-error`} className="text-xs text-rose-300">
          {error}
        </p>
      )}
      {!error && hint && (
        <p id={`${id}-hint`} className="text-xs text-muted">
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
        <label htmlFor={id} className="block text-xs font-medium uppercase tracking-wide text-ivory-dim">
          {label}
        </label>
      )}
      <select
        id={id}
        aria-invalid={Boolean(error)}
        className={`w-full rounded-xl border ${
          error ? 'border-rose-400/70' : 'border-line-strong'
        } bg-surface px-3.5 py-2.5 text-sm text-ivory transition-colors focus:border-electric focus:bg-elevated/60 focus:outline-none disabled:cursor-not-allowed disabled:opacity-55 ${className}`}
        {...props}
      >
        {children}
      </select>
      {error && <p className="text-xs text-rose-300">{error}</p>}
    </div>
  );
}
