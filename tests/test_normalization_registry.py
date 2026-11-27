"""行级哈希清洗规则与登记表查询（本单范围的补充断言）。

规则：row_hash 为清洗后字段按键名排序、序列化为规范 JSON 后的
SHA-256，忽略仅大小写或首尾空格不同的差异。
"""

from src.importer import canonical_row_hash, import_rows, list_refs, lookup_ref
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


def test_case_only_change_is_unchanged():
    assert canonical_row_hash({"name": "虚构甲", "email": "JIA@example.test"}) == canonical_row_hash(
        {"email": "jia@example.test", "name": "虚构甲"}
    )


def test_whitespace_only_change_is_unchanged():
    assert canonical_row_hash({"name": "  虚构甲 ", "email": "jia@example.test"}) == canonical_row_hash(
        {"name": "虚构甲", "email": "jia@example.test"}
    )


def test_case_change_in_file_is_unchanged_not_update(session):
    _force_import(session, rows_copy())
    rows = rows_copy()
    rows[0]["email"] = "  JIA@EXAMPLE.TEST  "  # 仅大小写与首尾空格不同。
    second = _force_import(session, rows)
    assert second.actions == [
        ("M-001", "unchanged"),
        ("M-002", "unchanged"),
        ("M-003", "unchanged"),
    ]
    assert second.updated_count == 0


def test_registry_lookup_returns_row_hash_and_batch(session):
    first = _force_import(session, rows_copy())
    ref = lookup_ref(session, ORG_A, SOURCE_TYPE, "M-001")
    assert ref is not None
    assert ref.target_table == "member_record"
    assert ref.last_batch_id == first.batch_id
    assert len(ref.last_row_hash) == 64
    assert lookup_ref(session, ORG_A, SOURCE_TYPE, "M-999") is None


def test_registry_lists_all_rows_sorted(session):
    _force_import(session, rows_copy())
    refs = list_refs(session, ORG_A, SOURCE_TYPE)
    assert [r.natural_key for r in refs] == ["M-001", "M-002", "M-003"]
    assert all(r.target_table == "member_record" for r in refs)
