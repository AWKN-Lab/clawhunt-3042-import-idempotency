# ClawHunt #3042 最小样品：导入框架——文件级与行级幂等键及外部引用登记表

任务编码：**S2-IMP-006**。ClawHunt 工单 #3042
（会员空间平台 · 导入框架：文件级与行级幂等键及外部引用登记表），
Stage ii 数据与权限底座 · 模块：历史数据清洗与导入。

本仓库是投标用的**最小可验证样品**：文件级与行级两层幂等保护
（`src/importer.py`）+ `import_batch` / `import_external_ref` /
`member_record` 三张表（SQLAlchemy 模型 + 一条 Alembic 迁移）+
覆盖四条验收标准的单元测试。全部用虚构测试数据，不出现任何真实
客户名称与真实个人信息；不连接任何真实数据库，验证只在临时
SQLite 文件上跑。

## 一键复跑

```bash
bash setup.sh
```

setup.sh 依次做四件事，任何一步失败都退出非零：

1. `scripts/verify_alembic.py`——临时 SQLite 上
   `upgrade head / check / downgrade -1 / upgrade head`；
2. `pytest -q`——全量单元测试；
3. `scripts/mutation_check.py`——变异自证；
4. `sha256sum -c MANIFEST`——核对仓内文件清单。

实测结果（2026-11-27，Python 3.12.3，见 `evidence/` 原始日志）：

- Alembic 验证：PASS（upgrade head 成功、alembic check 零漂移、
  downgrade -1 成功、二次 upgrade head 成功）。
- pytest：19 passed。
- 变异自证：PASS（删文件级重复拦截后 AC1 两条测试变红，见下）。
- MANIFEST：全部文件 SHA256 核对通过。

## 幂等规则说明

### 文件级：file_sha256 + 409

- 文件级幂等键是文件原始字节的 SHA-256（`file_sha256_of`）。
- 同一 `org_id`、同一 `source_type` 下，`file_sha256` 已有
  `committed` 批次时，再次上传（不带 force）抛
  `FileAlreadyImportedError`：HTTP 409、错误码
  `FILE_ALREADY_IMPORTED`，附原批次 id 与导入时间
  （`imported_at`），且不写业务表、不新增批次、不动登记表。
- 数据管理员可带 `force=true` 与 `force_reason`（不少于 10 个字）
  强制重导，原因写入批次记录；原因不足 10 个字抛
  `ForceReasonError`，不建批次。
- 库内防线：部分唯一索引
  `uq_batch_org_source_sha_committed`，谓词为
  `deleted_at IS NULL AND status = 'committed' AND force = 0`
  （PostgreSQL 侧为 `... AND force IS FALSE`）。force 重导的批次
  不在索引谓词内——平台要求带 force 必须能重复导入同一文件，
  库级唯一约束不能拦住它；非 force 的重复插入仍会被索引拦住。

### 行级：row_hash + 外部引用登记表

- `row_hash` 为清洗后字段按键名排序、序列化为规范 JSON 后的
  SHA-256（`canonical_row_hash`）。清洗规则：字符串去首尾空格并
  统一小写，其余原样；因此仅大小写或首尾空格不同的行，哈希相同。
- 哈希覆盖字段：`name`、`email`、`phone`、`membership_type`。
- 处理规则：自然键（`member_code`）不存在 → create 并登记；
  存在且 `row_hash` 相同 → unchanged，不写业务表；存在但
  `row_hash` 不同 → update，并刷新登记行的 `last_row_hash` 与
  `last_batch_id`。
- 登记表 `import_external_ref`：`org_id`、`source_type`、
  `natural_key`、`target_table`、`target_id`、`last_row_hash`、
  `last_batch_id`，`(org_id, source_type, natural_key)` 唯一约束，
  含统一业务字段。查询入口：`lookup_ref`（单行）、`list_refs`
  （按自然键排序列出）。

### 表结构说明

#### import_batch（导入批次）

| 列 | 类型 | 说明 |
|---|---|---|
| id | UUID（PK） | 主键 |
| org_id | UUID，非空 | 组织 |
| site_id | UUID，非空 | 会所 |
| source_type | String(64)，非空 | 来源类型，如 member_csv |
| file_name | String(256)，非空 | 文件名 |
| file_sha256 | String(64)，非空 | 文件级幂等键 |
| status | String(32)，非空，默认 committed | 批次状态 |
| force | Boolean，非空，默认 false | 是否强制重导 |
| force_reason | String(512)，可空 | 强制重导原因（不少于 10 个字） |
| created_at / created_by / updated_at / deleted_at | — | 业务表通用字段（软删除） |

#### import_external_ref（外部引用登记表）

| 列 | 类型 | 说明 |
|---|---|---|
| id | UUID（PK） | 主键 |
| org_id | UUID，非空 | 组织 |
| site_id | UUID，非空 | 会所 |
| source_type | String(64)，非空 | 来源类型 |
| natural_key | String(128)，非空 | 自然键，如会员编号 |
| target_table | String(64)，非空 | 目标业务表名，样品固定为 member_record |
| target_id | UUID，非空 | 目标业务行主键 |
| last_row_hash | String(64)，非空 | 最近一次行哈希 |
| last_batch_id | UUID，非空，FK → import_batch.id | 最近一次写入批次 |
| created_at / created_by / updated_at / deleted_at | — | 业务表通用字段（软删除） |

部分唯一索引 `uq_ref_org_source_key_alive`：
`(org_id, source_type, natural_key) WHERE deleted_at IS NULL`——
同一 org、同一来源下，一个自然键只登记一行。

#### member_record（目标业务表，虚构会员记录）

| 列 | 类型 | 说明 |
|---|---|---|
| id | UUID（PK） | 主键 |
| org_id | UUID，非空 | 组织 |
| site_id | UUID，非空 | 会所 |
| member_code | String(64)，非空 | 会员编号（自然键） |
| name | String(128)，非空 | 姓名（虚构） |
| email | String(256)，非空 | 邮箱（虚构） |
| phone | String(32)，非空 | 电话（虚构） |
| membership_type | String(32)，非空，默认 standard | 会员类型 |
| created_at / created_by / updated_at / deleted_at | — | 业务表通用字段（软删除） |

部分唯一索引 `uq_member_org_code_alive`：
`(org_id, member_code) WHERE deleted_at IS NULL`——同一 org 内
会员编号唯一；软删除后可复用。

## 对接点

- 本单无依赖（可先用接口桩或 mock）：样品的目标业务表固定为
  `member_record`，行解析由调用方传入已解析的行字典
  （`import_rows(..., rows=...)`）与文件原始字节
  （`file_bytes=...`）；生产接入时，CSV 解析层只须把文件字节与
  行字典按同一签名传进来，幂等逻辑不用改。
- PostgreSQL 16 落库：同一份迁移可直接跑，部分唯一索引的
  `postgresql_where` 与 `sqlite_where` 条件逐字对应（仅 force
  谓词按方言写法不同：SQLite 用 `force = 0`，PostgreSQL 用
  `force IS FALSE`）。
- 真实库迁移与生产接入须中标后另行授权与对接。
