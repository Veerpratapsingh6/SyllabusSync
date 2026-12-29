# SyllabusSync — API & Frontend Page Inventory

**API Surface:** `130` unique paths, `148` HTTP operations under `/api/v1`.  
Interactive OpenAPI docs are available in non-production environments at `/docs` and `/redoc` (disabled when `APP_ENV=production`).

## Backend API Groups (`/api/v1`)

| Module | Prefix / Endpoints | Auth & Safeguards |
| :--- | :--- | :--- |
| Health & Ops | `/health`, `/health/ready` | Public liveness & DB/`pgvector` readiness |
| Module 1: Auth & Users | `/auth/*`, `/users/me*` | Argon2id, short-lived JWT, rotating refresh cookies, HMAC CSRF, lockout, export & delete |
| Module 2: Academic Hierarchy | `/universities*`, `/programmes*`, `/departments*`, `/academic-regulations*`, `/syllabus-versions*`, `/semesters*`, `/subjects*`, `/units*`, `/topics*` | Public official reads; private syllabus owner/admin isolation |
| Module 3: Syllabus Upload & AI | `/syllabi/uploads*`, `/jobs/{id}*` | Presigned R2 PUT + local fallback, PDF security checks, PyMuPDF + Tesseract `eng+hin`, Gemini `gemini-3.5-flash-lite` |
| Module 4 & 7: Resources & Books | `/resources*`, `/bookmarks*`, `/subjects/{id}/books`, `/books/search`, `/books/{id}/enrich` | Official YouTube v3 quotas/cache, NPTEL CSV import, Google Books & Open Library, piracy blocking, IDOR bookmarks |
| Module 5: Transcripts, Embeddings & Coverage | `/resources/{id}/transcripts*`, `/transcripts/{id}*`, `/coverage/*`, `/subjects/{id}/coverage*`, `/topics/{id}/coverage`, `/embeddings/*` | Compliant transcripts only, `gemini-embedding-001` 768d L2-norm profiles, immutable AI evidence + human plane |
| Module 6: Playlists & Evaluation | `/playlists*`, `/comparisons*`, `/resources/{id}/evaluation` | Official playlist sync, 2–6 playlist comparison, Combine Plan, Missing vs Unknown, IDOR saved comparisons |
| Module 8: Dashboard & Planner | `/dashboard`, `/progress`, `/study-plans*` | 3-plane dashboard, independent progress, real-syllabus scheduler + optional Gemini tips, owner IDOR |
| Module 9: Community & Notifications | `/resources/{id}/reviews`, `/reviews/{id}`, `/resources/{id}/reports`, `/submissions*`, `/notifications*` | HTML sanitization, dedup, self-review block, admin-only approval, owner-only notifications |
| Module 10: Admin Console | `/admin/*` | Strict `require_roles("admin")`, append-only `admin_activity_logs`, user role & session-revoking deactivation |

## Frontend Pages (All 21 Approved Pages + Support Screens)

| Page | Route | Component | Access |
| :--- | :--- | :--- | :--- |
| 1. Landing Page | `/` | `LandingPage.jsx` | Public |
| 2. Register | `/register` | `RegisterPage.jsx` | Public |
| 3. Login | `/login` | `LoginPage.jsx` | Public |
| Support: Forgot/Reset/Verify | `/forgot-password`, `/reset-password`, `/verify-email` | Auth support pages | Public |
| 4. Student Dashboard | `/dashboard` | `StudentDashboardPage.jsx` | Auth |
| 5. University Selection | `/universities` | `UniversitySelectionPage.jsx` | Public |
| 6. Syllabus Selection & Upload | `/syllabi` | `SyllabusSelectionUploadPage.jsx` | Auth |
| 7. Syllabus Analysis | `/syllabi/analysis/:uploadId` | `SyllabusAnalysisPage.jsx` | Auth |
| 8. Subject Details | `/subjects/:subjectId` | `SubjectDetailsPage.jsx` | Public |
| 9. Unit & Topic Details | `/subjects/:subjectId/topics/:topicId` | `UnitTopicDetailsPage.jsx` | Public (edit progress w/ Auth) |
| 10. Resource Discovery | `/resources` | `ResourceDiscoveryPage.jsx` | Public (discover/bookmark/review/report w/ Auth) |
| 11. Playlist Comparison | `/compare`, `/compare/:subjectId` | `PlaylistComparisonPage.jsx` | Public (sync/save w/ Auth) |
| 12. Coverage Intelligence | `/coverage/:subjectId` | `CoverageIntelligencePage.jsx` | Public (analyze/verify w/ Auth/RBAC) |
| 13. Standard Book Finder | `/books/:subjectId` | `BookRecommendationsPage.jsx` | Public (search/enrich w/ Auth/RBAC) |
| 14. Study Planner | `/planner` | `StudyPlannerPage.jsx` | Auth |
| 15. Study Plan Detail | `/planner/:planId` | `StudyPlanDetailPage.jsx` | Auth |
| 16. Student Profile | `/profile` | `StudentProfilePage.jsx` | Auth |
| 17. Contributor Dashboard | `/contribute` | `ContributorDashboardPage.jsx` | Auth |
| Support: Notifications | `/notifications` | `NotificationsPage.jsx` | Auth |
| 18. Admin Dashboard | `/admin` | `AdminDashboardPage.jsx` | Admin |
| 19. University Management | `/admin/universities` | `UniversityManagementPage.jsx` | Admin |
| 20. Syllabus Management | `/admin/syllabi` | `SyllabusManagementPage.jsx` | Admin |
| 21. Moderation & User Queue | `/admin/moderation` | `ModerationQueuePage.jsx` | Admin |
