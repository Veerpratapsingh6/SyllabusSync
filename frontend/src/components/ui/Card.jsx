export function Card({ children, className = '', interactive = false, ...props }) {
  return (
    <div
      className={`min-w-0 overflow-hidden rounded-xl border border-line bg-white p-6 shadow-card transition-all duration-150 ${
        interactive ? 'hover:border-[#CCCCCC] hover:shadow-card-hover' : ''
      } ${className}`}
      {...props}
    >
      {children}
    </div>
  );
}
