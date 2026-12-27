import { Suspense, lazy } from "react";
import { Navigate, Route, BrowserRouter as Router, Routes } from "react-router-dom";
import LoadingSpinner from "./components/LoadingSpinner";
import { AuthProvider, useAuth } from "./contexts/AuthContext";
import { ToastProvider } from "./contexts/ToastContext";

const AuditLogs = lazy(() => import("./pages/AuditLogs"));
const Dashboard = lazy(() => import("./pages/Dashboard"));
const ISODetail = lazy(() => import("./pages/ISODetail"));
const ISOUpload = lazy(() => import("./pages/ISOUpload"));
const LineList = lazy(() => import("./pages/LineList"));
const Login = lazy(() => import("./pages/Login"));
const NotFound = lazy(() => import("./pages/NotFound"));
const PMSValidation = lazy(() => import("./pages/PMSValidation"));
const Settings = lazy(() => import("./pages/Settings"));
const UserManagement = lazy(() => import("./pages/UserManagement"));

function PageFallback() {
  return (
    <div className="flex items-center justify-center min-h-screen bg-gray-50">
      <LoadingSpinner message="Loading page…" />
    </div>
  );
}

function PrivateRoute({ children, adminOnly = false }) {
  const { user, loading } = useAuth();
  if (loading) return <PageFallback />;
  if (!user) return <Navigate to="/login" replace />;
  if (adminOnly && user.role !== "admin") return <Navigate to="/" replace />;
  return children;
}

export default function App() {
  return (
    <AuthProvider>
      <ToastProvider>
        <Router>
          <Suspense fallback={<PageFallback />}>
            <Routes>
              <Route path="/login" element={<Login />} />
              <Route
                path="/"
                element={
                  <PrivateRoute>
                    <Dashboard />
                  </PrivateRoute>
                }
              />
              <Route
                path="/iso"
                element={
                  <PrivateRoute>
                    <ISOUpload />
                  </PrivateRoute>
                }
              />
              <Route
                path="/iso/:id"
                element={
                  <PrivateRoute>
                    <ISODetail />
                  </PrivateRoute>
                }
              />
              <Route
                path="/linelist"
                element={
                  <PrivateRoute>
                    <LineList />
                  </PrivateRoute>
                }
              />
              <Route
                path="/pms"
                element={
                  <PrivateRoute>
                    <PMSValidation />
                  </PrivateRoute>
                }
              />
              <Route
                path="/users"
                element={
                  <PrivateRoute adminOnly>
                    <UserManagement />
                  </PrivateRoute>
                }
              />
              <Route
                path="/audit-logs"
                element={
                  <PrivateRoute adminOnly>
                    <AuditLogs />
                  </PrivateRoute>
                }
              />
              <Route
                path="/settings"
                element={
                  <PrivateRoute>
                    <Settings />
                  </PrivateRoute>
                }
              />
              <Route path="*" element={<NotFound />} />
            </Routes>
          </Suspense>
        </Router>
      </ToastProvider>
    </AuthProvider>
  );
}
