"""create import_batch + import_external_ref + member_record

Revision ID: 0001
Revises:
Create Date: 2026-11-27

任务编码：S2-IMP-006。对应平台验收标准（#3042，逐字）：
1. 不带 force 重复上传同一文件返回 409 FILE_ALREADY_IMPORTED 与原批次 id
2. 带 force 连续导入同一文件两次，第二次 created_count 与 updated_count 均为 0（测试断言）
3. 源文件只改 1 行的 1 个字段后再导入，只有该行 action 为 update
4. 迁移脚本 upgrade 与 downgrade 均可执行，pytest 全部通过

DDL 与 src/models.py 的定义逐字一致，alembic check 用模型 metadata
做真比对。部分唯一索引在 SQLite 与 PostgreSQL 用同一 WHERE 条件。
"""

from alembic import op
import sqlalchemy as sa

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


_COMMON_COLUMNS = [
    sa.Column("id", sa.Uuid(), nullable=False),
    sa.Column("org_id", sa.Uuid(), nullable=False),
    sa.Column("site_id", sa.Uuid(), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("created_by", sa.String(length=64), nullable=False),
    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
]


def upgrade() -> None:
    op.create_table("import_batch", *(_COMMON_COLUMNS + [
        sa.Column("source_type", sa.String(length=64), nullable=False),
        sa.Column("file_name", sa.String(length=256), nullable=False),
        sa.Column("file_sha256", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("force", sa.Boolean(), nullable=False),
        sa.Column("force_reason", sa.String(length=512), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    ]))
    # AC1（文件级）：同一 org、同一来源下，未带 force 的已提交同一文件
    # 哈希只允许一个批次；应用层先拦，此索引是库内防线。force 重导的
    # 批次不在索引谓词内（平台要求带 force 必须能重复导入同一文件）。
    op.create_index(
        "uq_batch_org_source_sha_committed",
        "import_batch",
        ["org_id", "source_type", "file_sha256"],
        unique=True,
        sqlite_where=sa.text("deleted_at IS NULL AND status = 'committed' AND force = 0"),
        postgresql_where=sa.text("deleted_at IS NULL AND status = 'committed' AND force IS FALSE"),
    )
    op.create_table("import_external_ref", *(_COMMON_COLUMNS + [
        sa.Column("source_type", sa.String(length=64), nullable=False),
        sa.Column("natural_key", sa.String(length=128), nullable=False),
        sa.Column("target_table", sa.String(length=64), nullable=False),
        sa.Column("target_id", sa.Uuid(), nullable=False),
        sa.Column("last_row_hash", sa.String(length=64), nullable=False),
        sa.Column("last_batch_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["last_batch_id"], ["import_batch.id"]),
        sa.PrimaryKeyConstraint("id"),
    ]))
    # AC2/AC3（行级）：同一 org、同一来源下，一个自然键只登记一行。
    op.create_index(
        "uq_ref_org_source_key_alive",
        "import_external_ref",
        ["org_id", "source_type", "natural_key"],
        unique=True,
        sqlite_where=sa.text("deleted_at IS NULL"),
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_table("member_record", *(_COMMON_COLUMNS + [
        sa.Column("member_code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("email", sa.String(length=256), nullable=False),
        sa.Column("phone", sa.String(length=32), nullable=False),
        sa.Column("membership_type", sa.String(length=32), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    ]))
    op.create_index(
        "uq_member_org_code_alive",
        "member_record",
        ["org_id", "member_code"],
        unique=True,
        sqlite_where=sa.text("deleted_at IS NULL"),
        postgresql_where=sa.text("deleted_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_member_org_code_alive", table_name="member_record")
    op.drop_table("member_record")
    op.drop_index("uq_ref_org_source_key_alive", table_name="import_external_ref")
    op.drop_table("import_external_ref")
    op.drop_index("uq_batch_org_source_sha_committed", table_name="import_batch")
    op.drop_table("import_batch")
