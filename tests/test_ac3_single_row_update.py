"""AC3：源文件只改 1 行的 1 个字段后再导入，只有该行 action 为 update

平台验收标准（逐字）：
3. 源文件只改 1 行的 1 个字段后再导入，只有该行 action 为 update
"""

from src.importer import import_rows, lookup_ref
from src.models import MemberRecord
from tests.conftest import ORG_A, SITE_A, SOURCE_TYPE, make_csv, rows_copy

FORCE_REASON = "数据管理员复核后确认重导"


def _force_import(session, rows):
    return import_rows(
        session,
        org_id=ORG_A,
        site_id=SITE_A,
        source_type=SOURCE_TYPE,
        file_bytes=make_csv(rows),
        file_name="members.csv",
        rows=rows,
        force=True,
        force_reason=FORCE_REASON,
    )


def test_only_changed_row_is_update(session):
    first = _force_import(session, rows_copy())
    assert first.created_count == 3
    rows = rows_copy()
    rows[1]["phone"] = "13800000022"  # 只改第 2 行的 1 个字段。
    second = _force_import(session, rows)
    assert second.actions == [
        ("M-001", "unchanged"),
        ("M-002", "update"),
        ("M-003", "unchanged"),
    ]
    assert (second.created_count, second.updated_count, second.unchanged_count) == (0, 1, 2)


def test_updated_row_value_and_registry_refreshed(session):
    _force_import(session, rows_copy())
    rows = rows_copy()
    rows[1]["phone"] = "13800000022"
    second = _force_import(session, rows)
    member = (
        session.query(MemberRecord)
        .filter(MemberRecord.member_code == "M-002")
        .one()
    )
    assert member.phone == "13800000022"
    ref_changed = lookup_ref(session, ORG_A, SOURCE_TYPE, "M-002")
    ref_unchanged = lookup_ref(session, ORG_A, SOURCE_TYPE, "M-001")
    assert ref_changed.last_batch_id == second.batch_id
    assert ref_unchanged.last_batch_id != second.batch_id


def test_changed_email_also_single_update(session):
    _force_import(session, rows_copy())
    rows = rows_copy()
    rows[0]["email"] = "jia-new@example.test"  # 只改第 1 行的 1 个字段。
    second = _force_import(session, rows)
    assert second.actions == [
        ("M-001", "update"),
        ("M-002", "unchanged"),
        ("M-003", "unchanged"),
    ]
