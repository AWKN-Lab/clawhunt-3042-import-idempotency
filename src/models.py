"""SQLAlchemy 模型：#3042 导入框架——文件级与行级幂等键及外部引用登记表。

任务编码：S2-IMP-006。平台验收标准逐字见各测试文件头。

表：
- ``import_batch``：导入批次。org_id、site_id、source_type、file_name、
  file_sha256、status（committed）、force、force_reason；业务表通用字段
  id（UUID）、org_id、site_id、created_at、created_by、updated_at、
  deleted_at（软删除）。
- ``import_external_ref``：外部引用登记表。org_id、source_type、
  natural_key、target_table、target_id、last_row_hash、last_batch_id
  （FK → import_batch.id）；业务表通用字段同上。
- ``member_record``：目标业务表（虚构会员记录，仅供样品演示行级
  幂等写入）。org_id、site_id、member_code（自然键）、name、email、
  phone、membership_type；业务表通用字段同上。

约束（与 migrations/versions/0001_create_import_idempotency.py 的 DDL
逐字一致，``alembic check`` 用这份 metadata 做零漂移比对）：
- ``uq_batch_org_source_sha_committed``：部分唯一索引
  ``(org_id, source_type, file_sha256) WHERE deleted_at IS NULL
  AND status = 'committed' AND force = 0`` —— 同一 org、同一来源下，
  未带 force 的已提交同一文件哈希只允许一个批次；文件级幂等的库内
  防线。force 重导的批次（force = 1）不在索引谓词内，因为平台要求
  带 force 必须能重复导入同一文件，库级唯一约束不能拦住它。
- ``uq_ref_org_source_key_alive``：部分唯一索引
  ``(org_id, source_type, natural_key) WHERE deleted_at IS NULL``
  —— 同一 org、同一来源下，一个自然键只登记一行。
- ``uq_member_org_code_alive``：部分唯一索引
  ``(org_id, member_code) WHERE deleted_at IS NULL`` —— 同一 org
  内会员编号唯一；软删除后可复用。
- ``import_external_ref.last_batch_id`` 外键指向 ``import_batch.id``；
  ``import_external_ref.target_id`` 指向目标业务表主键
  （样品里目标表固定为 member_record，target_table = 'member_record'）。

测试数据全部虚构，不出现任何真实客户名称与真实个人信息。
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

import sqlalchemy as sa
from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    MetaData,
    String,
    Uuid,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    metadata = MetaData()


def _now() -> datetime:
    return datetime.now(timezone.utc)


class CommonMixin:
    """业务表通用字段（统一技术约定）。"""

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    site_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_now
    )
    created_by: Mapped[str] = mapped_column(String(64), nullable=False, default="importer")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_now, onupdate=_now
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )


class ImportBatch(Base, CommonMixin):
    """导入批次：文件级幂等键的载体。"""

    __tablename__ = "import_batch"
    __table_args__ = (
        Index(
            "uq_batch_org_source_sha_committed",
            "org_id",
            "source_type",
            "file_sha256",
            unique=True,
            sqlite_where=sa.text("deleted_at IS NULL AND status = 'committed' AND force = 0"),
            postgresql_where=sa.text("deleted_at IS NULL AND status = 'committed' AND force IS FALSE"),
        ),
    )

    source_type: Mapped[str] = mapped_column(String(64), nullable=False)
    file_name: Mapped[str] = mapped_column(String(256), nullable=False)
    file_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="committed")
    force: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    force_reason: Mapped[str | None] = mapped_column(String(512), nullable=True)


class ImportExternalRef(Base, CommonMixin):
    """外部引用登记表 import_external_ref。"""

    __tablename__ = "import_external_ref"
    __table_args__ = (
        Index(
            "uq_ref_org_source_key_alive",
            "org_id",
            "source_type",
            "natural_key",
            unique=True,
            sqlite_where=sa.text("deleted_at IS NULL"),
            postgresql_where=sa.text("deleted_at IS NULL"),
        ),
    )

    source_type: Mapped[str] = mapped_column(String(64), nullable=False)
    natural_key: Mapped[str] = mapped_column(String(128), nullable=False)
    target_table: Mapped[str] = mapped_column(String(64), nullable=False)
    target_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    last_row_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    last_batch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("import_batch.id"), nullable=False
    )


class MemberRecord(Base, CommonMixin):
    """目标业务表：虚构会员记录（样品演示用）。"""

    __tablename__ = "member_record"
    __table_args__ = (
        Index(
            "uq_member_org_code_alive",
            "org_id",
            "member_code",
            unique=True,
            sqlite_where=sa.text("deleted_at IS NULL"),
            postgresql_where=sa.text("deleted_at IS NULL"),
        ),
    )

    member_code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    email: Mapped[str] = mapped_column(String(256), nullable=False)
    phone: Mapped[str] = mapped_column(String(32), nullable=False)
    membership_type: Mapped[str] = mapped_column(String(32), nullable=False, default="standard")
