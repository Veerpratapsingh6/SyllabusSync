import { Navigate, Route, Routes } from 'react-router-dom';
import { ProtectedRoute } from '../components/ProtectedRoute.jsx';
import { BookRecommendationsPage } from '../pages/BookRecommendationsPage.jsx';
import { CoverageIntelligencePage } from '../pages/CoverageIntelligencePage.jsx';
import { ForgotPasswordPage } from '../pages/ForgotPasswordPage.jsx';
import { LandingPage } from '../pages/LandingPage.jsx';
import { LearningPathRunPage } from '../pages/LearningPathRunPage.jsx';
import { LoginPage } from '../pages/LoginPage.jsx';
import { NotificationsPage } from '../pages/NotificationsPage.jsx';
import { AdminUsersPage } from '../pages/admin/AdminUsersPage.jsx';
import { RegisterPage } from '../pages/RegisterPage.jsx';
import { ResetPasswordPage } from '../pages/ResetPasswordPage.jsx';
import { StudentDashboardPage } from '../pages/StudentDashboardPage.jsx';
import { StudentProfilePage } from '../pages/StudentProfilePage.jsx';
import { StudyPlanDetailPage } from '../pages/StudyPlanDetailPage.jsx';
import { StudyPlannerPage } from '../pages/StudyPlannerPage.jsx';
import { SubjectDetailsPage } from '../pages/SubjectDetailsPage.jsx';
import { SubjectLearningPathPage } from '../pages/SubjectLearningPathPage.jsx';
import { SyllabusAnalysisPage } from '../pages/SyllabusAnalysisPage.jsx';
import { SyllabusSelectionUploadPage } from '../pages/SyllabusSelectionUploadPage.jsx';
import { UnitTopicDetailsPage } from '../pages/UnitTopicDetailsPage.jsx';
import { VerifyEmailPage } from '../pages/VerifyEmailPage.jsx';

export function AppRoutes() {
  return (
    <Routes>
      {/* Landing & Authentication */}
      <Route path="/" element={<LandingPage />} />
      <Route path="/register" element={<RegisterPage />} />
      <Route path="/login" element={<LoginPage />} />
      <Route path="/forgot-password" element={<ForgotPasswordPage />} />
      <Route path="/reset-password" element={<ResetPasswordPage />} />
      <Route path="/verify-email" element={<VerifyEmailPage />} />

      {/* Student Dashboard */}
      <Route
        path="/dashboard"
        element={
          <ProtectedRoute>
            <StudentDashboardPage />
          </ProtectedRoute>
        }
      />

      {/* Syllabus Upload & Analysis */}
      <Route
        path="/syllabi"
        element={
          <ProtectedRoute>
            <SyllabusSelectionUploadPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/syllabi/analysis/:uploadId"
        element={
          <ProtectedRoute>
            <SyllabusAnalysisPage />
          </ProtectedRoute>
        }
      />

      {/* Subject Learning Paths & Topic Hub */}
      <Route
        path="/learning-paths/:runId"
        element={
          <ProtectedRoute>
            <LearningPathRunPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/learning-paths/subjects/:subjectId"
        element={
          <ProtectedRoute>
            <SubjectLearningPathPage />
          </ProtectedRoute>
        }
      />
      <Route path="/subjects/:subjectId" element={<SubjectDetailsPage />} />
      <Route path="/subjects/:subjectId/topics/:topicId" element={<UnitTopicDetailsPage />} />

      {/* Coverage & Books (subject-scoped) */}
      <Route path="/coverage/:subjectId" element={<CoverageIntelligencePage />} />
      <Route path="/books/:subjectId" element={<BookRecommendationsPage />} />

      {/* Admin User Management */}
      <Route
        path="/admin"
        element={
          <ProtectedRoute allowedRoles={['admin']}>
            <AdminUsersPage />
          </ProtectedRoute>
        }
      />

      {/* Study Planner */}
      <Route
        path="/planner"
        element={
          <ProtectedRoute>
            <StudyPlannerPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/planner/:planId"
        element={
          <ProtectedRoute>
            <StudyPlanDetailPage />
          </ProtectedRoute>
        }
      />

      {/* Account & Notifications */}
      <Route
        path="/profile"
        element={
          <ProtectedRoute>
            <StudentProfilePage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/notifications"
        element={
          <ProtectedRoute>
            <NotificationsPage />
          </ProtectedRoute>
        }
      />

      {/* Catch-all redirects cleanly to home */}
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
