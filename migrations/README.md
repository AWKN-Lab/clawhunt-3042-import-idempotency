# 迁移说明

- 一条迁移：`versions/0001_create_import_idempotency.py`，建
  `import_batch`、`import_external_ref`、`member_record` 三张表。
- `alembic.ini` 的默认 URL 只占位；验证时一律用环境变量
  `ALEMBIC_SQL_URL` 指向临时 SQLite 文件，不连接任何真实数据库。
- PostgreSQL 16 落库时同一份迁移可直接跑：部分唯一索引的
  `postgresql_where` 与 `sqlite_where` 条件逐字一致。
