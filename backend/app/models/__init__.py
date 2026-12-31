"""Export all 40 SQLAlchemy ORM models so Alembic and tests discover complete metadata."""

from app.models.academic import (
    AcademicRegulation,
    Department,
    Programme,
    Semester,
    Subject,
    Subtopic,
    SyllabusTextbook,
    SyllabusVersion,
    Topic,
    Unit,
    University,
)
from app.models.admin import AdminActivityLog
from app.models.community import (
    ContributorSubmission,
    Notification,
    ResourceReport,
    ResourceReview,
)
from app.models.coverage import CoverageEvidence
from app.models.embedding import ContentEmbedding, EmbeddingProfile
from app.models.learning_path import (
    ResourceGenerationRun,
    ResourceGenerationSubjectItem,
    SubjectPlaylistCandidate,
    TopicResourceRecommendation,
    UserSelectedSubject,
)
from app.models.learning_practice import (
    PracticeAttempt,
    PracticeQuestion,
    TopicStudyAid,
)
from app.models.ops import ApiCache, ApiQuotaUsage, BackgroundJob, LinkCheckLog
from app.models.planner import (
    Bookmark,
    SavedPlaylistComparison,
    StudyPlan,
    StudyPlanSubject,
    StudyPlanTask,
    UserProgress,
)
from app.models.resource import (
    Playlist,
    PlaylistVideo,
    Resource,
    ResourceTopic,
    ResourceTranscript,
)
from app.models.syllabus_upload import SyllabusExtractionRun, SyllabusUpload
from app.models.user import (
    EmailVerificationToken,
    PasswordResetToken,
    User,
    UserAcademicProfile,
    UserSession,
)

__all__ = [
    # Identity (5)
    "User",
    "UserSession",
    "PasswordResetToken",
    "EmailVerificationToken",
    "UserAcademicProfile",
    # Academic hierarchy (11)
    "University",
    "Programme",
    "Department",
    "AcademicRegulation",
    "SyllabusVersion",
    "Semester",
    "Subject",
    "Unit",
    "Topic",
    "Subtopic",
    "SyllabusTextbook",
    # Syllabus uploads & extraction (2)
    "SyllabusUpload",
    "SyllabusExtractionRun",
    # Resources, playlists, transcripts, mappings (5)
    "Resource",
    "Playlist",
    "PlaylistVideo",
    "ResourceTranscript",
    "ResourceTopic",
    # Embeddings (2)
    "EmbeddingProfile",
    "ContentEmbedding",
    # Coverage intelligence (1)
    "CoverageEvidence",
    # Student plane (6)
    "UserProgress",
    "StudyPlan",
    "StudyPlanSubject",
    "StudyPlanTask",
    "Bookmark",
    "SavedPlaylistComparison",
    # User-scoped learning paths & recommendations (5)
    "UserSelectedSubject",
    "ResourceGenerationRun",
    "ResourceGenerationSubjectItem",
    "SubjectPlaylistCandidate",
    "TopicResourceRecommendation",
    # Phase G smart learning & practice (3)
    "TopicStudyAid",
    "PracticeQuestion",
    "PracticeAttempt",
    # Community & notifications (4)
    "ResourceReview",
    "ResourceReport",
    "ContributorSubmission",
    "Notification",
    # Admin audit (1)
    "AdminActivityLog",
    # Operations (4)
    "BackgroundJob",
    "ApiCache",
    "ApiQuotaUsage",
    "LinkCheckLog",
]
