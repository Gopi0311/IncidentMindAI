import type { ReactNode } from 'react';
import { Navigate, useLocation } from 'react-router-dom';
import { useAuth } from '../../hooks/useAuth';
import { LoadingState } from '../ui/Badges';

export function ProtectedRoute({ children }: { children: ReactNode }) {
  const { session, loading, isConfigured } = useAuth();
  const location = useLocation();

  if (loading) {
    return (
      <div className="min-h-screen bg-[#070d1a] flex items-center justify-center p-6">
        <div className="w-full max-w-md">
          <LoadingState message="Verifying authentication session..." />
        </div>
      </div>
    );
  }

  if (!isConfigured || !session) {
    return <Navigate to="/login" replace state={{ from: location }} />;
  }

  return <>{children}</>;
}
