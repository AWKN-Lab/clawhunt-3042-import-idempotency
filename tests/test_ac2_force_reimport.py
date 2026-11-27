"""AC2：带 force 连续导入同一文件两次，第二次 created_count 与 updated_count 均为 0（测试断言）

平台验收标准（逐字）：
2. 带 force 连续导入同一文件两次，第二次 created_count 与 updated_count 均为 0（测试断言）
"""

from src.importer import import_rows, list_refs
from src.models import ImportBatch, MemberRecord
from tests.conftest import ORG_A, SITE_A, SOURCE_TYPE, make_csv, rows_copy

FORCE_REASON = "数据管理员复核后确认重导"


def _force_import(session, rows=None, reason=FORCE_REASON):
    rows = rows if rows is not None else rows_copy()
    return import_rows(
        session,
        org_id=ORG_A,
        site_id=SITE_A,
        source_type=SOURCE_TYPE,
        file_bytes=make_csv(rows),
        file_name="members.csv",
        rows=rows,
        force=True,
        force_reason=reason,
    )


def test_force_import_twice_second_all_unchanged(session):
    first = _force_import(session)
    assert (first.created_count, first.updated_count, first.unchanged_count) == (3, 0, 0)
    second = _force_import(session)
    assert second.created_count == 0
    assert second.updated_count == 0
    assert second.unchanged_count == 3
    assert second.actions == [
        ("M-001", "unchanged"),
        ("M-002", "unchanged"),
        ("M-003", "unchanged"),
    ]


def test_force_import_twice_registry_content_identical(session):
    _force_import(session)
    before = [
        (r.natural_key, r.last_row_hash, r.target_table)
        for r in list_refs(session, ORG_A, SOURCE_TYPE)
    ]
    members_before = [
        (m.member_code, m.name, m.email, m.phone, m.membership_type)
        for m in session.query(MemberRecord).order_by(MemberRecord.member_code).all()
    ]
    _force_import(session)
    after = [
        (r.natural_key, r.last_row_hash, r.target_table)
        for r in list_refs(session, ORG_A, SOURCE_TYPE)
    ]
    members_after = [
        (m.member_code, m.name, m.email, m.phone, m.membership_type)
        for m in session.query(MemberRecord).order_by(MemberRecord.member_code).all()
    ]
    assert after == before
    assert members_after == members_before
    assert session.query(ImportBatch).count() == 2


def test_force_without_reason_rejected(session):
    import pytest

    from src.importer import ForceReasonError

    with pytest.raises(ForceReasonError):
        _force_import(session, reason=None)
    with pytest.raises(ForceReasonError):
        _force_import(session, reason="重导")
    assert session.query(ImportBatch).count() == 0


def test_force_reason_recorded_on_batch(session):
    result = _force_import(session)
    batch = session.query(ImportBatch).filter(ImportBatch.id == result.batch_id).one()
    assert batch.force is True
    assert batch.force_reason == FORCE_REASON
