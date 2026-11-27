"""导入幂等逻辑：文件级与行级两层保护（#3042，任务编码 S2-IMP-006）。

规则（与平台本单范围逐字对应）：
- 文件级：同一 org_id、source_type 下 file_sha256 已有 committed
  批次时，再次上传返回 409 FILE_ALREADY_IMPORTED，并附原批次 id
  与导入时间；数据管理员可带 force=true 与 force_reason（不少于
  10 个字）强制重导，原因写入批次记录。
- 行级：row_hash 为清洗后字段按键名排序、序列化为规范 JSON 后的
  SHA-256，忽略仅大小写或首尾空格不同的差异。自然键不存在 →
  create 并登记；存在且 row_hash 相同 → unchanged，不写业务表；
  存在但 row_hash 不同 → update 并刷新 last_row_hash 与
  last_batch_id。

只用虚构测试数据；不连接任何真实数据库。
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy.orm import Session

from src.models import ImportBatch, ImportExternalRef, MemberRecord

# 行级哈希覆盖的业务字段（按键名排序后进规范 JSON）。
HASH_FIELDS = ("name", "email", "phone", "membership_type")

# 样品目标业务表固定为 member_record。
TARGET_TABLE = "member_record"

# force_reason 最少字数（平台要求：不少于 10 个字）。
MIN_FORCE_REASON_LEN = 10


def _clean(value):
    """清洗单个字段值：字符串去首尾空格并统一小写，其余原样。"""
    if isinstance(value, str):
        return value.strip().casefold()
    return value


def canonical_row_hash(fields: dict) -> str:
    """清洗后字段按键名排序、序列化为规范 JSON 后的 SHA-256。

    仅大小写或首尾空格不同的两个字段集，哈希相同。
    """
    cleaned = {key: _clean(value) for key, value in fields.items()}
    canonical = json.dumps(
        cleaned, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def file_sha256_of(data: bytes) -> str:
    """文件级幂等键：文件原始字节的 SHA-256。"""
    return hashlib.sha256(data).hexdigest()


class FileAlreadyImportedError(Exception):
    """文件级幂等拦截：409 FILE_ALREADY_IMPORTED。

    属性：原批次 id（batch_id）与原批次导入时间（imported_at）。
    """

    code = "FILE_ALREADY_IMPORTED"
    http_status = 409

    def __init__(self, batch_id: uuid.UUID, imported_at: datetime):
        super().__init__(f"FILE_ALREADY_IMPORTED batch_id={batch_id}")
        self.batch_id = batch_id
        self.imported_at = imported_at


class ForceReasonError(ValueError):
    """强制重导原因不合格：须不少于 10 个字。"""


@dataclass
class ImportResult:
    """一次导入的结果汇总。"""

    batch_id: uuid.UUID
    file_sha256: str
    actions: list[tuple[str, str]] = field(default_factory=list)

    @property
    def created_count(self) -> int:
        return sum(1 for _, action in self.actions if action == "create")

    @property
    def updated_count(self) -> int:
        return sum(1 for _, action in self.actions if action == "update")

    @property
    def unchanged_count(self) -> int:
        return sum(1 for _, action in self.actions if action == "unchanged")


def lookup_ref(
    session: Session, org_id: uuid.UUID, source_type: str, natural_key: str
) -> ImportExternalRef | None:
    """登记表查询：按 (org_id, source_type, natural_key) 查未删除登记行。"""
    return (
        session.query(ImportExternalRef)
        .filter(
            ImportExternalRef.org_id == org_id,
            ImportExternalRef.source_type == source_type,
            ImportExternalRef.natural_key == natural_key,
            ImportExternalRef.deleted_at.is_(None),
        )
        .one_or_none()
    )


def list_refs(
    session: Session, org_id: uuid.UUID, source_type: str
) -> list[ImportExternalRef]:
    """登记表查询：列出某 org、某来源的全部未删除登记行（按自然键排序）。"""
    return (
        session.query(ImportExternalRef)
        .filter(
            ImportExternalRef.org_id == org_id,
            ImportExternalRef.source_type == source_type,
            ImportExternalRef.deleted_at.is_(None),
        )
        .order_by(ImportExternalRef.natural_key)
        .all()
    )


def import_rows(
    session: Session,
    *,
    org_id: uuid.UUID,
    site_id: uuid.UUID,
    source_type: str,
    file_bytes: bytes,
    file_name: str,
    rows: list[dict],
    force: bool = False,
    force_reason: str | None = None,
    actor: str = "importer",
) -> ImportResult:
    """导入一批行（rows 为已解析的行字典，每行含 member_code 与 HASH_FIELDS）。

    文件级先拦、行级再分流；全程一个事务提交。
    """
    file_hash = file_sha256_of(file_bytes)

    existing = (
        session.query(ImportBatch)
        .filter(
            ImportBatch.org_id == org_id,
            ImportBatch.source_type == source_type,
            ImportBatch.file_sha256 == file_hash,
            ImportBatch.status == "committed",
            ImportBatch.deleted_at.is_(None),
        )
        .order_by(ImportBatch.created_at)
        .first()
    )
    if existing is not None and not force:
        raise FileAlreadyImportedError(existing.id, existing.created_at)
    if force:
        reason = (force_reason or "").strip()
        if len(reason) < MIN_FORCE_REASON_LEN:
            raise ForceReasonError(
                "force_reason 不少于 10 个字，当前 %d 个字" % len(reason)
            )

    batch = ImportBatch(
        org_id=org_id,
        site_id=site_id,
        source_type=source_type,
        file_name=file_name,
        file_sha256=file_hash,
        status="committed",
        force=force,
        force_reason=(force_reason.strip() if force else None),
        created_by=actor,
    )
    session.add(batch)
    session.flush()  # 取 batch.id，供登记表 last_batch_id 引用。

    result = ImportResult(batch_id=batch.id, file_sha256=file_hash)
    for row in rows:
        natural_key = row["member_code"]
        hash_fields = {name: row[name] for name in HASH_FIELDS}
        row_hash = canonical_row_hash(hash_fields)
        ref = lookup_ref(session, org_id, source_type, natural_key)
        if ref is None:
            target = MemberRecord(
                org_id=org_id,
                site_id=site_id,
                member_code=natural_key,
                name=row["name"],
                email=row["email"],
                phone=row["phone"],
                membership_type=row["membership_type"],
                created_by=actor,
            )
            session.add(target)
            session.flush()
            session.add(
                ImportExternalRef(
                    org_id=org_id,
                    site_id=site_id,
                    source_type=source_type,
                    natural_key=natural_key,
                    target_table=TARGET_TABLE,
                    target_id=target.id,
                    last_row_hash=row_hash,
                    last_batch_id=batch.id,
                    created_by=actor,
                )
            )
            result.actions.append((natural_key, "create"))
        elif ref.last_row_hash == row_hash:
            result.actions.append((natural_key, "unchanged"))
        else:
            target = (
                session.query(MemberRecord)
                .filter(MemberRecord.id == ref.target_id)
                .one()
            )
            target.name = row["name"]
            target.email = row["email"]
            target.phone = row["phone"]
            target.membership_type = row["membership_type"]
            ref.last_row_hash = row_hash
            ref.last_batch_id = batch.id
            result.actions.append((natural_key, "update"))
    session.commit()
    return result
