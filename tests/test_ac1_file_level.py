"""AC1：不带 force 重复上传同一文件返回 409 FILE_ALREADY_IMPORTED 与原批次 id

平台验收标准（逐字）：
1. 不带 force 重复上传同一文件返回 409 FILE_ALREADY_IMPORTED 与原批次 id
"""

import pytest

from src.importer import (
    FileAlreadyImportedError,
    import_rows,
    list_refs,
)
from src.models import ImportBatch, MemberRecord
from tests.conftest import ORG_A, ORG_B, SITE_A, SOURCE_TYPE, make_csv, rows_copy


def _import(session, rows=None, file_name="members.csv", **kwargs):
    rows = rows if rows is not None else rows_copy()
    return import_rows(
        session,
        org_id=ORG_A,
        site_id=SITE_A,
        source_type=SOURCE_TYPE,
        file_bytes=make_csv(rows),
        file_name=file_name,
        rows=rows,
        **kwargs,
    )


def test_duplicate_upload_returns_409_with_original_batch_id(session):
    first = _import(session)
    with pytest.raises(FileAlreadyImportedError) as excinfo:
        _import(session)
    err = excinfo.value
    assert err.code == "FILE_ALREADY_IMPORTED"
    assert err.http_status == 409
    assert err.batch_id == first.batch_id
    assert err.imported_at is not None


def test_duplicate_upload_writes_nothing(session):
    _import(session)
    members_before = session.query(MemberRecord).count()
    refs_before = len(list_refs(session, ORG_A, SOURCE_TYPE))
    batches_before = session.query(ImportBatch).count()
    with pytest.raises(FileAlreadyImportedError):
        _import(session)
    assert session.query(MemberRecord).count() == members_before
    assert len(list_refs(session, ORG_A, SOURCE_TYPE)) == refs_before
    assert session.query(ImportBatch).count() == batches_before


def test_different_file_uploads_fine(session):
    _import(session)
    rows = rows_copy()
    rows[0]["phone"] = "13800000009"
    result = _import(session, rows=rows)
    assert result.created_count == 0
    assert result.updated_count == 1
    assert result.unchanged_count == 2


def test_same_file_different_org_uploads_fine(session):
    first = _import(session)
    rows = rows_copy()
    result = import_rows(
        session,
        org_id=ORG_B,
        site_id=SITE_A,
        source_type=SOURCE_TYPE,
        file_bytes=make_csv(rows),
        file_name="members.csv",
        rows=rows,
    )
    assert result.created_count == 3
    assert result.batch_id != first.batch_id
