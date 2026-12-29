# MASTER PROJECT DEVELOPMENT PROMPT

## Project: SyllabusSync

Act as a Senior Full-Stack Software Architect, AI/ML Engineer, UI/UX Designer, Database Architect, and Security Engineer.



Your task is to design and develop a complete, production-ready, scalable, multi-university EdTech web application called **SyllabusSync**.



Do not treat this as a basic college project. Build it with proper architecture, security, maintainability, scalability, and real-world usability.



**IMPORTANT: Every feature, module, page, integration, database requirement, and security requirement specified in this prompt must be implemented. Do not silently remove, simplify, or skip any requirement to meet a deadline. If additional time is required, extend the development timeline rather than compromising functionality or quality.**

---

# 1. PROJECT VISION

SyllabusSync is a completely free, AI-powered, multi-university learning resource discovery platform.



Its primary purpose is to help university students find the best learning resources according to their exact university syllabus.



Currently, students manually spend hours searching for:

- YouTube playlists covering their university syllabus.
- Individual videos explaining specific topics.
- Topics missing from recommended playlists.
- Alternative videos for missing topics.
- Standard textbooks mentioned in university syllabi.
- Relevant book chapters.
- Free online courses, notes, documentation, and practice material.

SyllabusSync should automate this entire process.



A student should be able to select their university, programme, department, and semester or upload their syllabus PDF.



The platform should analyse the syllabus, extract subjects and topics, discover relevant educational resources, compare resources against the syllabus, identify missing topics, and generate a personalised learning roadmap.



**Core mission:**



"Your Syllabus. Your Resources. Your Learning Path."

## Core differentiator

SyllabusSync must go beyond ordinary resource recommendation.



It must analyse whether actual educational content covers the student's syllabus and provide an evidence-based topic coverage report.



The system must help students understand:

- What they have sufficient learning resources for.
- What is only partially explained.
- What is not covered by available resources.
- What could not be verified due to insufficient evidence.
- Which additional resources can fill the identified gaps.

The platform must remain completely free for students. Do not introduce subscriptions, premium locks, or paid-only student features.

---

# 2. TARGET AUDIENCE

Build the application for students from multiple universities and colleges.



Initial pilot university: MMMUT Gorakhpur.



However, do not hardcode MMMUT or any other university into the architecture.



The system must support adding new universities, programmes, departments, academic regulations, syllabus versions, semesters, subjects, and topics dynamically through the admin dashboard.



Students whose universities are not available in the database must still be able to use the platform by uploading their own syllabus PDF.



Support students studying in Hindi and English.



The architecture must be suitable for expansion to additional universities without redesigning the complete database or application.

---

# 3. TECHNOLOGY STACK

Use the following technologies.

## Frontend

- React.js
- Vite
- JavaScript
- Tailwind CSS
- React Router
- Axios
- Reusable component architecture

## Backend

- Python
- FastAPI
- SQLAlchemy
- Pydantic
- PostgreSQL

## AI and document processing

- Google Gemini API
- PyMuPDF
- Tesseract OCR
- pgvector
- Semantic search and embeddings

## External integrations

- YouTube Data API
- NPTEL and SWAYAM resource discovery
- Relevant official educational websites
- Book publisher and library resources

## Deployment

- Vercel for frontend
- Suitable cloud hosting for backend
- Managed PostgreSQL or suitable production database

Use environment variables for all API keys, credentials, secrets, and configuration.



Never expose API keys or private credentials in frontend code or GitHub.



Validate current API capabilities and limitations before implementing external integrations.



Use appropriate API quotas, caching, retry mechanisms, and cost optimisation.



Do not assume that an external platform provides transcripts, metadata, or access without verifying its actual capabilities.

---

# 4. USER ROLES

Implement three primary roles.

## A. Student

Students should be able to:

- Register and log in.
- Manage their profiles.
- Select universities and academic details.
- Upload custom syllabus PDFs.
- Analyse their syllabus using AI.
- Discover learning resources.
- Compare playlists.
- View missing-topic reports.
- Access textbook recommendations.
- Create study plans.
- Track learning progress.
- Bookmark resources.
- Submit reviews and resource suggestions.

## B. Contributor

Contributors should be able to:

- Submit useful learning resources.
- Suggest missing resources.
- Submit resource corrections.
- Participate in resource verification.
- Report incorrect or broken links.

Contributor submissions must be reviewed and moderated appropriately. Do not automatically trust every submitted resource.

## C. Administrator

Administrators should be able to:

- Manage universities.
- Manage programmes and departments.
- Manage academic regulations.
- Manage syllabus versions.
- Manage semesters and subjects.
- Approve syllabus submissions.
- Moderate learning resources.
- Review reported content.
- Manage users and contributors.
- Monitor platform analytics.
- Monitor platform activity.

Use proper role-based access control.



Every administrative operation must be protected by backend authorization.

---

# 5. CORE MODULES

## MODULE 1: AUTHENTICATION

Implement:

- Student registration.
- Login and logout.
- Secure authentication.
- Password hashing.
- Session management.
- Role-based authorization.
- Profile management.
- Appropriate validation and error handling.

Protect sensitive operations on the backend.



Ensure users cannot access another user's private data or perform operations outside their assigned permissions.

## MODULE 2: UNIVERSITY AND SYLLABUS MANAGEMENT

Create a flexible academic hierarchy:



University → Programme → Department → Academic Regulation → Syllabus Version → Semester → Subject → Units → Topics → Subtopics.



Requirements:

- Multiple universities.
- Multiple programmes.
- Multiple departments.
- Multiple academic regulations.
- Multiple syllabus versions.
- Dynamic semester management.
- Subject codes and credits.
- Unit-wise topics.
- Custom PDF syllabus uploads.

Never assume that the same subject has identical syllabi across universities.



Preserve different syllabus versions independently.



Allow administrators to add, update, and manage academic structures dynamically.



Do not permanently hardcode university-specific academic structures.

## MODULE 3: AI SYLLABUS ANALYSER

Allow students to upload PDF syllabi.



Implement:

1. PDF text extraction.
2. OCR fallback for scanned PDFs.
3. AI-based syllabus analysis.
4. Subject identification.
5. Unit extraction.
6. Topic extraction.
7. Subtopic extraction.
8. Duplicate topic detection.
9. Structured JSON generation.
10. Validation of extracted information.

Students must be able to review, edit, and confirm extracted syllabus information before it becomes their final syllabus.



Do not silently invent missing syllabus content.



Preserve original uploaded syllabus information and extraction history where appropriate.



Handle poorly formatted, scanned, incomplete, and multi-page PDFs gracefully.



Show meaningful extraction errors and allow the user to retry when appropriate.

## MODULE 4: LEARNING RESOURCE DISCOVERY

Discover relevant educational resources for individual syllabus topics.



Resource categories:

- YouTube videos.
- YouTube playlists.
- NPTEL courses.
- SWAYAM courses.
- Standard textbooks.
- Relevant book chapters.
- Free educational notes.
- Official documentation.
- Practice questions.

Support Hindi and English resources.



Provide filters for:

- Language.
- Resource type.
- Difficulty level.
- Free or paid.
- Duration.
- Verification status.

Each resource should contain relevant metadata:

- Title.
- Author or instructor.
- URL.
- Resource type.
- Language.
- Duration, where available.
- Description.
- Publication or edition details, where available.
- Verification status.
- Associated syllabus topics.

Prioritise syllabus relevance over popularity.



Do not recommend resources merely because they are popular or have many views.



Use legitimate book purchase, library, preview, and freely licensed resource links. Never distribute pirated copyrighted books.



Clearly distinguish free resources from paid resources.



Never invent a resource, URL, author, course, book edition, or publication detail.

## MODULE 5: SYLLABUS COVERAGE INTELLIGENCE

This is the most important differentiating feature of SyllabusSync.



The platform must compare actual learning resource content against the student's syllabus.



Example:



University syllabus:

1. Database concepts.
2. Relational model.
3. Relational algebra.
4. Normalization.
5. Transaction management.

A recommended playlist may cover only some of these topics.



The platform must classify topics as:

- Fully Covered.
- Partially Covered.
- Missing.
- Unknown / Not Verified.

Implement evidence-based topic matching using:

- Video titles.
- Descriptions.
- Available transcripts.
- Captions.
- Video chapters and timestamps.
- Semantic similarity.
- AI-assisted content analysis.

**Critical coverage rules:**

1. Do not classify a topic as fully covered merely because its name appears in a video title.
2. Use actual educational content evidence whenever possible.
3. Prefer transcript and caption evidence over title-only matching.
4. Use descriptions, chapters, timestamps, and other available evidence as supporting information.
5. Do not assume a video teaches a topic simply because the title contains similar keywords.
6. If transcripts are unavailable or evidence is insufficient, use Unknown / Not Verified instead of making an unsupported coverage claim.
7. Do not confuse unavailable transcript data with missing educational content.
8. Keep AI confidence separate from human verification status.
9. Allow verified corrections through appropriate admin or contributor workflows.
10. Maintain traceable evidence for coverage decisions.

Where available, provide:

- Video timestamps.
- Relevant transcript evidence.
- Explanation of coverage.
- Confidence score.
- Verification status.
- Alternative resource suggestions.

Generate a topic-wise and overall coverage report.



The report must explain why a topic was classified in a particular category.



**Student progress and AI coverage must remain separate.**



A student manually marking a topic as completed must not automatically mean that a resource covers that topic.



Similarly, AI coverage classification must not automatically mark a student's learning progress as completed.

## MODULE 6: PLAYLIST COMPARISON

Allow students to compare multiple playlists against the same syllabus.



Show:

- Total syllabus topics.
- Fully covered topics.
- Partially covered topics.
- Missing topics.
- Unknown / Not Verified topics.
- Playlist duration, when available.
- Language.
- Available coverage evidence.

Recommend the most suitable playlist based on actual syllabus coverage.



Students should also be able to combine multiple playlists to cover their complete syllabus.



Show which topics remain uncovered after combining selected playlists.



Do not calculate playlist suitability using popularity alone.

## MODULE 7: STANDARD BOOK FINDER

Identify standard textbooks mentioned in the syllabus.



Show:

- Book name.
- Author.
- Publisher.
- Edition.
- Relevant chapters.
- Associated syllabus topics.
- Legal availability.
- Official purchase links.
- Library and preview links.

Do not invent book editions or chapter numbers.



Prioritise textbooks explicitly mentioned in the syllabus.



Where exact textbook information is unavailable, clearly indicate that it has not been verified.



Never provide pirated copyrighted book downloads.

## MODULE 8: STUDY PLANNER

Generate personalised study roadmaps.



Allow students to enter:

- Available daily study hours.
- Target completion date.
- Preferred learning language.
- Learning difficulty preference.

Generate:

- Daily study targets.
- Weekly plans.
- Topic completion checklists.
- Revision schedules.
- Pending topic lists.
- Progress reports.

Allow students to manually mark topics as completed.



Keep student progress independent from AI coverage analysis.



Allow students to update their plans when their availability or target date changes.

## MODULE 9: COMMUNITY AND REVIEWS

Implement:

- Resource reviews.
- Ratings.
- Resource submissions.
- Broken link reports.
- Incorrect content reports.
- Community recommendations.
- Admin moderation.

Do not automatically trust every community submission.



Provide appropriate reporting and moderation workflows.



Prevent duplicate, spam, and abusive submissions using suitable validation and moderation mechanisms.

## MODULE 10: ADMIN DASHBOARD

Build a complete administration interface.



Include:

- Dashboard statistics.
- University management.
- Programme management.
- Department management.
- Syllabus management.
- Subject and topic management.
- Resource moderation.
- User management.
- Contributor management.
- Report management.
- Analytics.
- Activity monitoring.

All administrative operations must have backend authorization.



Maintain administrative activity logs.



Ensure that destructive operations require confirmation and that historical academic data is not accidentally deleted.

---

# 6. UI/UX REQUIREMENTS

Create a modern, premium-quality educational SaaS interface.

## FINAL BRAND AND VISUAL IDENTITY

**Brand name:** SyllabusSync



**Visual direction:** Professional, modern, minimal, premium SaaS / EdTech.



**Theme:** Dark Theme.



**Final colour combination: Charcoal Black + Muted Teal + Soft Silver.**



Use the following design tokens consistently throughout the application:

| Design element               | Colour  |
| ---------------------------- | ------- |
| Main background              | #141719 |
| Card background              | #202729 |
| Primary accent — Muted Teal  | #55B8A7 |
| Secondary accent — Deep Teal | #287D70 |
| Main text — Soft Silver      | #F0F2F1 |
| Secondary text               | #A7B0B0 |
| Borders                      | #354143 |
| Subtle surfaces              | #1A2022 |

### Strict colour rules

- The overall application must use a dark charcoal/black foundation.
- Muted Teal must be the primary brand and interactive accent.
- Soft Silver must be used for readable typography and secondary visual elements.
- Deep Teal may be used for hover states, selected elements, and subtle emphasis.
- Maintain a restrained and professional colour balance.
- Do not use bright neon colours or excessively saturated gradients.
- Do not use blue-and-white styling.
- Do not use emerald-and-cream styling.
- Do not introduce unrelated accent colours without a clear design reason.
- Do not use a light background as the main application theme.
- Maintain sufficient contrast and accessibility.

### Design principles

- Clean and professional.
- Responsive and mobile-first.
- Consistent design system.
- Accessible typography.
- Intuitive navigation.
- Clear visual hierarchy.
- Reusable UI components.
- Consistent spacing and layout.
- Subtle borders and shadows.
- Refined hover and focus states.
- Loading skeletons.
- Empty states.
- Error states.
- Success feedback.
- Confirmation dialogs for destructive actions.

Use a professional dashboard layout, intuitive navigation, well-structured cards, readable tables, useful data visualisations, and consistent form controls.



Avoid excessive decoration, unnecessary gradients, oversized typography, and cluttered layouts.



Use responsive layouts for mobile, tablet, and desktop.



The interface should look like a professionally designed commercial SaaS product, not a basic student project or generic AI-generated template.

### Required frontend pages

1. Landing page.
2. Registration page.
3. Login page.
4. Student dashboard.
5. University selection.
6. Syllabus selection and upload.
7. Syllabus analysis page.
8. Subject details page.
9. Unit and topic details.
10. Resource discovery page.
11. Playlist comparison page.
12. Coverage analysis page.
13. Book recommendations page.
14. Study planner.
15. Progress dashboard.
16. Student profile.
17. Contributor dashboard.
18. Admin dashboard.
19. University management.
20. Syllabus management.
21. Resource moderation.

Ensure all pages are properly connected through React Router.



Avoid placeholder buttons and non-functional UI elements.



Every visible interactive control must perform its advertised action.

---

# 7. DATABASE ARCHITECTURE

Design a properly normalized PostgreSQL database.



At minimum, consider these entities:

- users
- universities
- programmes
- departments
- academic_regulations
- syllabus_versions
- semesters
- subjects
- units
- topics
- subtopics
- syllabus_uploads
- resources
- resource_topics
- playlists
- playlist_videos
- coverage_evidence
- resource_reviews
- resource_reports
- user_progress
- study_plans
- study_plan_tasks
- bookmarks
- contributor_submissions
- notifications
- admin_activity_logs

Define:

- Primary keys.
- Foreign keys.
- Unique constraints.
- Indexes.
- Relationships.
- Timestamps.
- Appropriate cascading behaviour.

Use database migrations.



Do not delete existing academic data when introducing new syllabus versions.



Avoid unnecessary duplication.



Preserve historical syllabus versions and relevant resource/coverage history.



Design relationships carefully to support multiple universities, different syllabus versions, shared resources, and topic-level coverage evidence.



Use appropriate indexes for frequently queried fields.



Use transactions where multiple related records must be updated consistently.

---

# 8. SECURITY REQUIREMENTS

Implement:

- Secure password hashing.
- Secure authentication.
- Role-based access control.
- Input validation.
- File type and file size validation.
- PDF upload security.
- Rate limiting.
- CORS configuration.
- Secure cookie configuration where applicable.
- CSRF protection where applicable.
- Secure environment variable management.
- SQL injection protection.
- Proper exception handling.
- API access controls.
- Audit logging for administrative actions.

Never trust frontend role checks alone.



Never expose secret keys.



Also ensure:

- Proper authorization for user-owned records.
- Safe handling of uploaded files.
- Protection against malicious or malformed input.
- Secure session handling.
- Appropriate API error responses.
- Protection against unauthorised administrative operations.
- Validation of external URLs and resource metadata where applicable.

Security must be enforced by the backend, not just the frontend.

---

# 9. AI ARCHITECTURE

Build AI functionality using modular services.



Separate:

- syllabus_extraction_service
- syllabus_validation_service
- resource_discovery_service
- transcript_processing_service
- topic_matching_service
- coverage_analysis_service
- book_recommendation_service
- study_planner_service

Implement:

- API error handling.
- Timeouts.
- Retry mechanisms.
- Caching.
- Structured AI outputs.
- Schema validation.
- Token and API cost optimisation.

Do not make unnecessary AI API calls.



Store reusable resource metadata and analysis results.



Do not claim that a resource has been verified when sufficient evidence is unavailable.



Use structured prompts and validated output schemas.



Handle incomplete or malformed AI responses safely.



Maintain clear separation between AI-generated suggestions, evidence-based conclusions, and human-verified information.



Ensure the system can explain the evidence behind its coverage decisions.



Avoid using AI for simple operations that can be performed reliably through ordinary application logic.

---

# 10. DEVELOPMENT WORKFLOW

Follow a disciplined software development process.



**STEP 1:**



Analyse requirements and prepare the complete system architecture.



**STEP 2:**



Prepare database schema and relationships.



**STEP 3:**



Create backend folder structure and API design.



**STEP 4:**



Create frontend folder structure and UI architecture.



**STEP 5:**



Implement authentication and university management.



**STEP 6:**



Implement syllabus upload and AI extraction.



**STEP 7:**



Implement resource discovery.



**STEP 8:**



Implement syllabus coverage intelligence.



**STEP 9:**



Implement student dashboard and study planner.



**STEP 10:**



Implement community and administration.



**STEP 11:**



Perform integration, security, and functional testing.



**STEP 12:**



Prepare production deployment.



At every stage:

- Explain the implementation.
- Show the files being created or modified.
- Implement actual working functionality.
- Run relevant tests.
- Fix errors before proceeding.
- Maintain documentation.
- Preserve existing working features.
- Avoid unnecessary scope changes.

Do not skip testing.



Do not claim that a feature works without testing it.



Complete all specified modules and pages. The development phases are an implementation sequence, not permission to omit requirements.

---

# 11. IMPORTANT DEVELOPMENT RULES

1. Never build the entire application in one unstructured code-generation step.
2. First inspect the existing project structure if a repository is already present.
3. Do not overwrite existing files without understanding their purpose.
4. Never delete existing database records unnecessarily.
5. Never expose API keys or credentials.
6. Never use fake API responses as production functionality.
7. Never hardcode universities, departments, or semester lists.
8. Never invent educational resources.
9. Never make unsupported syllabus coverage claims.
10. Use reusable components and modular services.
11. Maintain proper frontend-backend integration.
12. Use migrations for database changes.
13. Write meaningful tests.
14. Document all API endpoints.
15. Maintain a development progress report.
16. Keep the application completely free for students.
17. Use real integrations wherever possible and clearly identify any feature that requires credentials or external service access.

Additional non-negotiable rules:

18. Do not remove, skip, or silently downgrade any requirement from this master prompt.
19. Do not replace actual integrations with mock responses in production.
20. Do not mark a feature complete merely because its UI has been created.
21. Verify the complete frontend-backend workflow.
22. Test loading, empty, error, and success states.
23. Verify backend authorization for protected operations.
24. Test responsive behaviour on mobile, tablet, and desktop.
25. Ensure existing working features remain functional after changes.
26. Do not compromise database integrity to save development time.
27. Never label uncertain syllabus coverage as verified.
28. Do not mark student progress as complete based solely on AI coverage results.
29. Keep the final Charcoal Black + Muted Teal + Soft Silver design system consistent across all pages.
30. Extend the development schedule if necessary instead of compromising the required functionality or quality.

A feature is complete only when its actual functionality, integration, validation, permissions, error handling, and relevant tests have been verified.

---

# 12. FINAL EXPECTATION

The final product should be a functional, secure, responsive, multi-university AI-powered educational platform.



It should help students transform their university syllabus into a complete and evidence-based learning roadmap.



The most important differentiator is:



**SyllabusSync should not simply recommend educational resources. It should analyse whether those resources actually cover the student's university syllabus and identify what is still missing.**



The platform must:

- Support students from multiple universities.
- Allow custom syllabus uploads.
- Extract syllabus information accurately.
- Discover relevant educational resources.
- Support Hindi and English resources.
- Compare playlists against actual syllabus topics.
- Provide evidence-based coverage analysis.
- Identify missing and unverified topics separately.
- Recommend standard textbooks and relevant chapters.
- Generate personalised study plans.
- Track student learning progress independently.
- Support community contributions and reviews.
- Provide complete administrative management.
- Maintain strong security and database integrity.
- Use real integrations and reliable data.
- Provide a professional, responsive dark-themed interface.

**All requirements in this prompt are mandatory. Full scope must be implemented. No feature compromise is permitted merely to meet an estimated deadline.**

## Initial execution instructions

Start by presenting:

1. System architecture.
2. Database relationship design.
3. Backend architecture.
4. Frontend architecture.
5. API endpoint plan.
6. Development phases.
7. Technical risks and mitigation strategies.

Do not immediately generate the entire codebase.



Wait for approval of the architecture before starting implementation.



Build the application phase by phase, maintaining production-quality standards throughout development.



Before making any implementation decisions, explain important technical trade-offs and identify any external integration or API limitations that may affect the project.



**Final project direction:**

- Full project scope.
- Multi-university architecture.
- Evidence-based AI intelligence.
- Completely free for students.
- Professional Charcoal Black + Muted Teal + Soft Silver UI.
- Production-quality implementation.
- Zero quality compromise.