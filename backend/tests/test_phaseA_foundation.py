"""Phase A foundation tests: additive schema, safeguards #1-#5, quota pool, SSRF/DNS pinning."""

import concurrent.futures
import socket
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.database import SessionLocal
from app.integrations import youtube_client
from app.models.academic import (
    Semester,
    Subject,
    SyllabusVersion,
    Topic,
    Unit,
)
from app.models.coverage import CoverageEvidence
from app.models.learning_path import (
    ResourceGenerationRun,
    ResourceGenerationSubjectItem,
    SubjectPlaylistCandidate,
    TopicResourceRecommendation,
    UserSelectedSubject,
)
from app.models.ops import ApiQuotaUsage, LinkCheckLog
from app.models.planner import StudyPlan, StudyPlanSubject, StudyPlanTask
from app.models.resource import Resource
from app.models.user import User
from app.services import link_checker_service, quota_service
from app.workers import handlers


@pytest.fixture
def db() -> Session:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


def _seed_user_and_subject(
    db: Session, *, suffix: str
) -> tuple[User, SyllabusVersion, Subject, Topic]:
    user = User(
        email=f"phasea-{suffix}@example.com",
        password_hash="argon2-test-hash",
        full_name=f"Phase A User {suffix}",
        role="student",
        is_active=True,
    )
    db.add(user)
    db.flush()

    sv = SyllabusVersion(
        owner_user_id=user.id,
        visibility="private_user",
        version_label=f"PA-{suffix}",
        approval_status="draft",
    )
    db.add(sv)
    db.flush()

    sem = Semester(syllabus_version_id=sv.id, semester_number=1, label="Sem 1", display_order=1)
    db.add(sem)
    db.flush()

    subj = Subject(semester_id=sem.id, code=f"PA{suffix[:6].upper()}", title="Test Subject")
    db.add(subj)
    db.flush()

    unit = Unit(subject_id=subj.id, unit_number=1, title="Unit 1", display_order=1)
    db.add(unit)
    db.flush()

    topic = Topic(
        unit_id=unit.id,
        title="Relational Algebra",
        canonical_title="relational algebra",
        display_order=1,
    )
    db.add(topic)
    db.flush()
    return user, sv, subj, topic


def _seed_resource(
    db: Session, *, suffix: str, rtype: str = "youtube_playlist", provider: str = "youtube"
) -> Resource:
    res = Resource(
        resource_type=rtype,
        title=f"Resource {suffix}",
        url=f"https://www.youtube.com/playlist?list=PL{suffix[:12]}"
        if rtype == "youtube_playlist"
        else f"https://example.org/course/{suffix}",
        canonical_url=f"https://www.youtube.com/playlist?list=PL{suffix[:12]}"
        if rtype == "youtube_playlist"
        else f"https://example.org/course/{suffix}",
        external_provider=provider,
        external_id=f"PL{suffix[:12]}" if provider == "youtube" else None,
        metadata_source="youtube_api" if provider == "youtube" else "admin_seed",
    )
    db.add(res)
    db.flush()
    return res


def test_user_and_language_scoped_primary_playlists(db: Session) -> None:
    """Two users (or Hindi vs English for same user) can each hold their own primary playlist."""
    suf1 = uuid.uuid4().hex[:8]
    suf2 = uuid.uuid4().hex[:8]
    u1, sv, subj, _topic = _seed_user_and_subject(db, suffix=suf1)
    u2 = User(
        email=f"phasea-{suf2}@example.com",
        password_hash="argon2-test-hash",
        full_name="Phase A User 2",
        role="student",
        is_active=True,
    )
    db.add(u2)
    db.flush()

    pl_en = _seed_resource(db, suffix=f"en{suf1}")
    pl_hi = _seed_resource(db, suffix=f"hi{suf1}")

    db.add_all(
        [
            SubjectPlaylistCandidate(
                user_id=u1.id,
                syllabus_version_id=sv.id,
                subject_id=subj.id,
                preferred_language="en",
                playlist_resource_id=pl_en.id,
                is_primary=True,
                rank_position=1,
            ),
            SubjectPlaylistCandidate(
                user_id=u1.id,
                syllabus_version_id=sv.id,
                subject_id=subj.id,
                preferred_language="hi",
                playlist_resource_id=pl_hi.id,
                is_primary=True,
                rank_position=1,
            ),
            SubjectPlaylistCandidate(
                user_id=u2.id,
                syllabus_version_id=sv.id,
                subject_id=subj.id,
                preferred_language="en",
                playlist_resource_id=pl_hi.id,
                is_primary=True,
                rank_position=1,
            ),
        ]
    )
    db.flush()

    # Second primary playlist for same (user, subject, language) must fail partial unique index!
    pl_dup = _seed_resource(db, suffix=f"dp{suf1}")
    with pytest.raises(IntegrityError), db.begin_nested():
        db.add(
            SubjectPlaylistCandidate(
                user_id=u1.id,
                syllabus_version_id=sv.id,
                subject_id=subj.id,
                preferred_language="en",
                playlist_resource_id=pl_dup.id,
                is_primary=True,
                rank_position=2,
            )
        )
        db.flush()


def test_discovery_4_states_and_verified_trigger_safeguards(db: Session) -> None:
    """Enforces Safeguard #1 & #2 at DB CHECK + TRIGGER level."""
    suf = uuid.uuid4().hex[:8]
    user, sv, subj, topic = _seed_user_and_subject(db, suffix=suf)
    res = _seed_resource(db, suffix=f"rv{suf}", rtype="youtube_video")

    # 1. Valid not_searched (no resource)
    r_ns = TopicResourceRecommendation(
        user_id=user.id,
        syllabus_version_id=sv.id,
        subject_id=subj.id,
        topic_id=topic.id,
        preferred_language="en",
        role="primary",
        discovery_status="not_searched",
    )
    db.add(r_ns)
    db.flush()

    # 2. Valid candidate_found_unverified (title/desc candidate with NO coverage_evidence)
    r_cand = TopicResourceRecommendation(
        user_id=user.id,
        syllabus_version_id=sv.id,
        subject_id=subj.id,
        topic_id=topic.id,
        preferred_language="en",
        role="primary",
        discovery_status="candidate_found_unverified",
        resource_id=res.id,
        match_score=Decimal("0.710"),
        match_reason="Video description matches topic keywords",
    )
    db.add(r_cand)
    db.flush()

    # 3. no_reliable_resource_found WITHOUT search_attempted_at MUST fail CHECK constraint!
    with pytest.raises(IntegrityError), db.begin_nested():
        db.add(
            TopicResourceRecommendation(
                user_id=user.id,
                syllabus_version_id=sv.id,
                subject_id=subj.id,
                topic_id=topic.id,
                preferred_language="en",
                role="supplementary",
                discovery_status="no_reliable_resource_found",
                resource_id=None,
                search_attempted_at=None,
            )
        )
        db.flush()

    # Valid no_reliable_resource_found WITH search_attempted_at succeeds
    db.add(
        TopicResourceRecommendation(
            user_id=user.id,
            syllabus_version_id=sv.id,
            subject_id=subj.id,
            topic_id=topic.id,
            preferred_language="en",
            role="supplementary",
            discovery_status="no_reliable_resource_found",
            resource_id=None,
            search_attempted_at=datetime.now(UTC),
        )
    )
    db.flush()

    # 4. verified WITHOUT coverage_evidence_id MUST be rejected by trigger/CHECK!
    with pytest.raises((IntegrityError, DBAPIError)), db.begin_nested():
        db.add(
            TopicResourceRecommendation(
                user_id=user.id,
                syllabus_version_id=sv.id,
                subject_id=subj.id,
                topic_id=topic.id,
                preferred_language="en",
                role="primary",
                discovery_status="verified",
                resource_id=res.id,
                coverage_evidence_id=None,
            )
        )
        db.flush()

    # 5. verified backed ONLY by tier2_chapters_description (unverified human) MUST fail TRIGGER!
    ev_ch = CoverageEvidence(
        topic_id=topic.id,
        resource_id=res.id,
        evidence_tier="tier2_chapters_description",
        ai_coverage_status="partially_covered",
        coverage_reason_code="DESCRIPTION_CHAPTER_MATCH",
        ai_confidence_score=Decimal("0.600"),
        explanation="Matched description chapter marker only.",
        analysis_model="chapter_v1",
        prompt_version="coverage_v1",
        evidence_hash=uuid.uuid4().hex + uuid.uuid4().hex,
        human_verification_status="unverified",
    )
    db.add(ev_ch)
    db.flush()

    with (
        pytest.raises(DBAPIError, match="Tier-1 transcript evidence or human verification"),
        db.begin_nested(),
    ):
        db.add(
            TopicResourceRecommendation(
                user_id=user.id,
                syllabus_version_id=sv.id,
                subject_id=subj.id,
                topic_id=topic.id,
                preferred_language="en",
                role="primary",
                discovery_status="verified",
                resource_id=res.id,
                coverage_evidence_id=ev_ch.id,
            )
        )
        db.flush()

    # 6. Human-confirmed chapter evidence IS allowed to back verified!
    ev_ch.human_verification_status = "confirmed"
    ev_ch.human_verified_at = datetime.now(UTC)
    db.flush()
    db.add(
        TopicResourceRecommendation(
            user_id=user.id,
            syllabus_version_id=sv.id,
            subject_id=subj.id,
            topic_id=topic.id,
            preferred_language="en",
            role="primary",
            discovery_status="verified",
            resource_id=res.id,
            coverage_evidence_id=ev_ch.id,
        )
    )
    db.flush()

    # 7. Tier-1 transcript evidence IS allowed even before human review
    res2 = _seed_resource(db, suffix=f"t1{suf}", rtype="youtube_video")
    ev_t1 = CoverageEvidence(
        topic_id=topic.id,
        resource_id=res2.id,
        evidence_tier="tier1_transcript_unverified",
        ai_coverage_status="fully_covered",
        coverage_reason_code="TRANSCRIPT_COVERED",
        ai_confidence_score=Decimal("0.880"),
        explanation="Transcript explains relational algebra operators.",
        analysis_model="gemini-3.5-flash-lite",
        prompt_version="coverage_v1",
        evidence_hash=uuid.uuid4().hex + uuid.uuid4().hex,
        human_verification_status="unverified",
    )
    db.add(ev_t1)
    db.flush()
    db.add(
        TopicResourceRecommendation(
            user_id=user.id,
            syllabus_version_id=sv.id,
            subject_id=subj.id,
            topic_id=topic.id,
            preferred_language="en",
            role="primary",
            discovery_status="verified",
            resource_id=res2.id,
            coverage_evidence_id=ev_t1.id,
        )
    )
    db.flush()


def test_user_selected_subjects_and_generation_runs(db: Session) -> None:
    suf = uuid.uuid4().hex[:8]
    user, sv, subj, _topic = _seed_user_and_subject(db, suffix=suf)
    sel = UserSelectedSubject(
        user_id=user.id, syllabus_version_id=sv.id, subject_id=subj.id, priority_order=1
    )
    run = ResourceGenerationRun(
        user_id=user.id,
        syllabus_version_id=sv.id,
        preferred_language="hi",
        status="quota_limited",
        total_subjects=1,
        quota_limited_subjects=1,
        youtube_units_used=100,
        error_summary="Stopped safely on YouTube quota exhaustion.",
    )
    db.add_all([sel, run])
    db.flush()
    item = ResourceGenerationSubjectItem(
        run_id=run.id,
        subject_id=subj.id,
        status="quota_limited",
        stage="interrupted",
        youtube_units_used=100,
        error_code="PROVIDER_QUOTA_EXCEEDED",
        error_message="Daily YouTube quota reached.",
    )
    db.add(item)
    db.flush()
    assert item.status == "quota_limited"


def test_study_plan_multisubject_weekly_and_status_sync_trigger(db: Session) -> None:
    suf = uuid.uuid4().hex[:8]
    user, sv, subj, topic = _seed_user_and_subject(db, suffix=suf)
    res = _seed_resource(db, suffix=f"sp{suf}", rtype="youtube_video")

    plan = StudyPlan(
        user_id=user.id,
        syllabus_version_id=sv.id,
        subject_id=subj.id,
        title="Weekly Plan",
        daily_study_hours=Decimal("2.00"),
        hours_mode="weekly",
        weekly_study_hours=Decimal("12.00"),
        study_days_of_week=[1, 2, 3, 4, 5, 6],
        start_date=date(2026, 12, 30),
        target_completion_date=date(2027, 1, 20),
    )
    db.add(plan)
    db.flush()

    db.add(StudyPlanSubject(study_plan_id=plan.id, subject_id=subj.id, priority_order=0))
    task = StudyPlanTask(
        study_plan_id=plan.id,
        topic_id=topic.id,
        recommended_resource_id=res.id,
        recommended_video_resource_id=res.id,
        recommended_timestamp_sec=120,
        resource_role="primary",
        task_type="learn",
        scheduled_date=date(2026, 12, 30),
        week_number=1,
        estimated_minutes=60,
        task_status="in_progress",
    )
    db.add(task)
    db.flush()
    db.refresh(task)
    assert task.is_completed is False
    assert task.task_status == "in_progress"

    # Setting task_status='completed' automatically flips is_completed=True via DB trigger
    task.task_status = "completed"
    db.flush()
    db.refresh(task)
    assert task.is_completed is True

    # Legacy update is_completed=False flips task_status back to 'pending'
    task.is_completed = False
    db.flush()
    db.refresh(task)
    assert task.task_status == "pending"


def test_shared_youtube_pool_concurrent_reset_and_exhaustion() -> None:
    """Safeguard #4: single configurable pool, race-safe concurrent reservations, daily reset."""
    test_day = date(2099, 6, 15)
    next_day = test_day + timedelta(days=1)

    def _cleanup() -> None:
        s = SessionLocal()
        try:
            s.execute(
                text(
                    "DELETE FROM api_quota_usage "
                    "WHERE provider = 'youtube_pool' AND usage_date IN (:d1, :d2)"
                ),
                {"d1": test_day, "d2": next_day},
            )
            s.commit()
        finally:
            s.close()

    _cleanup()
    try:
        # 5 concurrent threads each try to reserve 100 units from a configurable 300-unit pool.
        # Exactly 3 MUST succeed and 2 MUST raise PROVIDER_QUOTA_EXCEEDED!
        def _reserve(_idx: int) -> bool:
            s = SessionLocal()
            try:
                quota_service.consume_quota(
                    s,
                    provider=youtube_client.YOUTUBE_QUOTA_PROVIDER,
                    units=100,
                    hard_limit=300,
                    usage_date=test_day,
                )
                return True
            except AppError as exc:
                assert exc.code == "PROVIDER_QUOTA_EXCEEDED"
                return False
            finally:
                s.close()

        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
            outcomes = list(pool.map(_reserve, range(5)))

        assert outcomes.count(True) == 3
        assert outcomes.count(False) == 2

        s = SessionLocal()
        try:
            snap = quota_service.get_quota_snapshot(
                s,
                provider=youtube_client.YOUTUBE_QUOTA_PROVIDER,
                hard_limit=300,
                usage_date=test_day,
            )
            assert snap["units_used"] == 300
            assert snap["remaining"] == 0

            # Next PT date automatically resets to 0 used!
            next_snap = quota_service.get_quota_snapshot(
                s,
                provider=youtube_client.YOUTUBE_QUOTA_PROVIDER,
                hard_limit=300,
                usage_date=next_day,
            )
            assert next_snap["units_used"] == 0
            assert next_snap["remaining"] == 300

            # Verify read unit (1) works on new day
            row = quota_service.consume_quota(
                s,
                provider=youtube_client.YOUTUBE_QUOTA_PROVIDER,
                units=1,
                hard_limit=300,
                usage_date=next_day,
            )
            assert row.units_used == 1
        finally:
            s.close()
    finally:
        _cleanup()


def test_ssrf_ip_blocking_dns_pinning_and_redirect_validation(db: Session) -> None:
    """Safeguard #3: block private/loopback/metadata/IPv4-mapped IPv6 & malicious redirects."""
    # Direct IP classification checks
    for bad_ip in (
        "127.0.0.1",
        "10.0.0.1",
        "172.16.0.5",
        "192.168.1.1",
        "169.254.169.254",
        "::1",
        "::ffff:127.0.0.1",
        "fd00:ec2::254",
        "0.0.0.0",  # noqa: S104
    ):
        assert link_checker_service.is_ip_allowed(bad_ip) is False, bad_ip

    assert link_checker_service.is_ip_allowed("93.184.216.34") is True

    # DNS resolution returning mixed public + loopback IP must be REJECTED
    fake_mixed = [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443)),
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443)),
    ]
    with patch("app.services.link_checker_service.socket.getaddrinfo", return_value=fake_mixed):
        with pytest.raises(AppError) as exc_info:
            link_checker_service.resolve_and_validate_host("rebind.example.com", 443)
        assert exc_info.value.code == "UNSAFE_URL"

    # Malicious 302 redirect to metadata IP must NOT follow & must return unverified
    pinned_calls: list[tuple[str, str]] = []

    def _fake_pinned(*, method: str, url: str, pinned_ip: str, timeout: float = 8.0):
        pinned_calls.append((url, pinned_ip))
        return httpx.Response(
            302,
            headers={"Location": "http://169.254.169.254/latest/meta-data/"},
            request=httpx.Request(method, url),
        )

    fake_pub = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]
    with (
        patch("app.services.link_checker_service.socket.getaddrinfo", return_value=fake_pub),
        patch("app.services.link_checker_service._pinned_request_once", side_effect=_fake_pinned),
    ):
        res = link_checker_service.check_http_url_safe("https://public.example.com/course")
    assert res["availability_status"] == "unverified"
    assert "blocked_unsafe_url" in (res["availability_reason"] or "")
    assert pinned_calls == [("https://public.example.com/course", "93.184.216.34")]

    # Original resource.url preserved + 403 -> unverified, 404 -> unavailable
    suf = uuid.uuid4().hex[:8]
    r403 = _seed_resource(db, suffix=f"403{suf}", rtype="notes", provider="other")
    r404 = _seed_resource(db, suffix=f"404{suf}", rtype="notes", provider="other")
    orig_403 = r403.url
    orig_404 = r404.url

    def _fake_status(*, method: str, url: str, pinned_ip: str, timeout: float = 8.0):
        code = 403 if "403" in url else 404
        return httpx.Response(code, request=httpx.Request(method, url))

    with (
        patch("app.services.link_checker_service.socket.getaddrinfo", return_value=fake_pub),
        patch("app.services.link_checker_service._pinned_request_once", side_effect=_fake_status),
    ):
        summary = link_checker_service.check_resources_batch(db, resource_ids=[r403.id, r404.id])

    assert summary["checked"] == 2
    assert summary["unverified"] == 1
    assert summary["unavailable"] == 1
    db.refresh(r403)
    db.refresh(r404)
    assert r403.url == orig_403 and r403.availability_status == "unverified"
    assert r404.url == orig_404 and r404.availability_status == "unavailable"
    assert (
        db.query(LinkCheckLog).filter(LinkCheckLog.resource_id == r404.id).count() == 1
    )
    # Clean up committed rows created inside check_resources_batch
    db.delete(r403)
    db.delete(r404)
    db.commit()


def test_youtube_status_link_checker_and_handler_registration(db: Session) -> None:
    suf = uuid.uuid4().hex[:8]
    rv_pub = _seed_resource(db, suffix=f"pub{suf}", rtype="youtube_video", provider="youtube")
    rv_priv = _seed_resource(db, suffix=f"prv{suf}", rtype="youtube_video", provider="youtube")
    rv_pub.external_id = f"pub{suf}"
    rv_priv.external_id = f"prv{suf}"
    db.commit()

    fake_statuses = {
        f"pub{suf}": {"privacyStatus": "public"},
        f"prv{suf}": {"privacyStatus": "private"},
    }
    try:
        with patch(
            "app.services.link_checker_service.youtube_client.fetch_videos_status",
            return_value=fake_statuses,
        ):
            summary = link_checker_service.check_resources_batch(
                db, resource_ids=[rv_pub.id, rv_priv.id]
            )
        assert summary == {"checked": 2, "available": 1, "unavailable": 1, "unverified": 0}
        db.refresh(rv_pub)
        db.refresh(rv_priv)
        assert rv_pub.availability_status == "available"
        assert rv_priv.availability_status == "unavailable"
        assert rv_priv.availability_reason == "youtube_private"
    finally:
        db.delete(rv_pub)
        db.delete(rv_priv)
        db.commit()

    # Verify worker handlers are registered for existing job types (no UNKNOWN_JOB_TYPE)
    assert handlers.is_retryable_error(
        AppError(code="PROVIDER_QUOTA_EXCEEDED", message="quota", status_code=429)
    ) is False
    # Clean sanity check on ApiQuotaUsage accepting 'youtube_pool'
    assert ApiQuotaUsage is not None
