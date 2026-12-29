import { Navigate, Route, Routes } from 'react-router-dom';
import { ProtectedRoute } from '../components/ProtectedRoute.jsx';
import { AdminDashboardPage } from '../pages/admin/AdminDashboardPage.jsx';
import { ModerationQueuePage } from '../pages/admin/ModerationQueuePage.jsx';
import { SyllabusManagementPage } from '../pages/admin/SyllabusManagementPage.jsx';
import { UniversityManagementPage } from '../pages/admin/UniversityManagementPage.jsx';
import { BookRecommendationsPage } from '../pages/BookRecommendationsPage.jsx';
import { ContributorDashboardPage } from '../pages/ContributorDashboardPage.jsx';
import { CoverageIntelligencePage } from '../pages/CoverageIntelligencePage.jsx';
import { ForgotPasswordPage } from '../pages/ForgotPasswordPage.jsx';
import { LandingPage } from '../pages/LandingPage.jsx';
import { LoginPage } from '../pages/LoginPage.jsx';
import { NotificationsPage } from '../pages/NotificationsPage.jsx';
import { PlaylistComparisonPage } from '../pages/PlaylistComparisonPage.jsx';
import { RegisterPage } from '../pages/RegisterPage.jsx';
import { ResetPasswordPage } from '../pages/ResetPasswordPage.jsx';
import { ResourceDiscoveryPage } from '../pages/ResourceDiscoveryPage.jsx';
import { StudentDashboardPage } from '../pages/StudentDashboardPage.jsx';
import { StudentProfilePage } from '../pages/StudentProfilePage.jsx';
import { StudyPlanDetailPage } from '../pages/StudyPlanDetailPage.jsx';
import { StudyPlannerPage } from '../pages/StudyPlannerPage.jsx';
import { SubjectDetailsPage } from '../pages/SubjectDetailsPage.jsx';
import { SyllabusAnalysisPage } from '../pages/SyllabusAnalysisPage.jsx';
import { SyllabusSelectionUploadPage } from '../pages/SyllabusSelectionUploadPage.jsx';
import { UnitTopicDetailsPage } from '../pages/UnitTopicDetailsPage.jsx';
import { UniversitySelectionPage } from '../pages/UniversitySelectionPage.jsx';
import { VerifyEmailPage } from '../pages/VerifyEmailPage.jsx';

export function AppRoutes() {
  return (
    <Routes>
      {/* Page 1: Landing Page */}
      <Route path="/" element={<LandingPage />} />

      {/* Page 2: Registration Page */}
      <Route path="/register" element={<RegisterPage />} />

      {/* Page 3: Login Page */}
      <Route path="/login" element={<LoginPage />} />

      {/* Auth support screens */}
      <Route path="/forgot-password" element={<ForgotPasswordPage />} />
      <Route path="/reset-password" element={<ResetPasswordPage />} />
      <Route path="/verify-email" element={<VerifyEmailPage />} />

      {/* Page 4: Student Dashboard */}
      <Route
        path="/dashboard"
        element={
          <ProtectedRoute>
            <StudentDashboardPage />
          </ProtectedRoute>
        }
      />

      {/* Page 5: University Selection */}
      <Route path="/universities" element={<UniversitySelectionPage />} />

      {/* Page 6: Syllabus Selection and Upload */}
      <Route
        path="/syllabi"
        element={
          <ProtectedRoute>
            <SyllabusSelectionUploadPage />
          </ProtectedRoute>
        }
      />

      {/* Page 7: Syllabus Analysis */}
      <Route
        path="/syllabi/analysis/:uploadId"
        element={
          <ProtectedRoute>
            <SyllabusAnalysisPage />
          </ProtectedRoute>
        }
      />

      {/* Page 8: Subject Details */}
      <Route path="/subjects/:subjectId" element={<SubjectDetailsPage />} />

      {/* Page 9: Unit and Topic Details */}
      <Route path="/subjects/:subjectId/topics/:topicId" element={<UnitTopicDetailsPage />} />

      {/* Page 10: Resource Discovery */}
      <Route path="/resources" element={<ResourceDiscoveryPage />} />

      {/* Page 11: Playlist Comparison */}
      <Route path="/compare" element={<PlaylistComparisonPage />} />
      <Route path="/compare/:subjectId" element={<PlaylistComparisonPage />} />

      {/* Page 12: Coverage Intelligence */}
      <Route path="/coverage/:subjectId" element={<CoverageIntelligencePage />} />

      {/* Page 13: Standard Book Finder */}
      <Route path="/books/:subjectId" element={<BookRecommendationsPage />} />

      {/* Page 14: Personalised Study Planner */}
      <Route
        path="/planner"
        element={
          <ProtectedRoute>
            <StudyPlannerPage />
          </ProtectedRoute>
        }
      />

      {/* Page 15: Study Plan Detail */}
      <Route
        path="/planner/:planId"
        element={
          <ProtectedRoute>
            <StudyPlanDetailPage />
          </ProtectedRoute>
        }
      />

      {/* Page 16: Student Profile */}
      <Route
        path="/profile"
        element={
          <ProtectedRoute>
            <StudentProfilePage />
          </ProtectedRoute>
        }
      />

      {/* Page 17: Contributor Dashboard */}
      <Route
        path="/contribute"
        element={
          <ProtectedRoute>
            <ContributorDashboardPage />
          </ProtectedRoute>
        }
      />

      {/* Notifications Center */}
      <Route
        path="/notifications"
        element={
          <ProtectedRoute>
            <NotificationsPage />
          </ProtectedRoute>
        }
      />

      {/* Page 18 (base): Admin Dashboard */}
      <Route
        path="/admin"
        element={
          <ProtectedRoute allowedRoles={['admin']}>
            <AdminDashboardPage />
          </ProtectedRoute>
        }
      />

      {/* Page 19: University Management */}
      <Route
        path="/admin/universities"
        element={
          <ProtectedRoute allowedRoles={['admin']}>
            <UniversityManagementPage />
          </ProtectedRoute>
        }
      />

      {/* Page 20: Syllabus Management */}
      <Route
        path="/admin/syllabi"
        element={
          <ProtectedRoute allowedRoles={['admin']}>
            <SyllabusManagementPage />
          </ProtectedRoute>
        }
      />

      {/* Page 21: Resource Moderation & User Queue */}
      <Route
        path="/admin/moderation"
        element={
          <ProtectedRoute allowedRoles={['admin']}>
            <ModerationQueuePage />
          </ProtectedRoute>
        }
      />

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
