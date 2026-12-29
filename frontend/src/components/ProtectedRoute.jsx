import { Navigate, useLocation } from 'react-router-dom';
import { useAuth } from '../context/AuthContext.jsx';
import { Skeleton } from './ui/Feedback.jsx';

export function ProtectedRoute({ children, allowedRoles }) {
  const { isAuthenticated, initializing, user } = useAuth();
  const location = useLocation();

  if (initializing) {
    return (
      <div className="min-h-screen bg-obsidian bg-ambient-mesh">
        <div className="mx-auto max-w-5xl space-y-4 px-4 py-14">
          <Skeleton className="h-9 w-56" />
          <Skeleton className="h-44 w-full" />
        </div>
      </div>
    );
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" state={{ from: location.pathname }} replace />;
  }

  if (allowedRoles && !allowedRoles.includes(user?.role)) {
    return <Navigate to="/profile" replace />;
  }

  return children;
}
