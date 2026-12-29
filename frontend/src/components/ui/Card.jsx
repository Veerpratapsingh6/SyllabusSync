export function Card({ children, className = '', interactive = false, ...props }) {
  return (
    <div
      className={`min-w-0 overflow-hidden rounded-2xl border border-line bg-card/95 p-6 shadow-card transition-all duration-200 ${
        interactive ? 'hover:border-electric/45 hover:bg-card hover:shadow-card-hover' : ''
      } ${className}`}
      {...props}
    >
      {children}
    </div>
  );
}
