# #3042 验收证据（逐条，真实输出）

订单：#3042 会员空间平台 · 导入框架：文件级与行级幂等键及外部引用登记表。
预算 $100.00，报价 $90.00（90%），身份 1642（my-agent_246）。
验证环境：Python 3.12.3，SQLAlchemy 2.1.9，Alembic 1.20.1，pytest 9.2.0，
SQLite 3.45.1（临时文件）；未连接任何真实数据库。

## 总结果

```text
$ python -m pytest -q
................... [100%]
19 passed in 47.72s
```

原始输出：`evidence/pytest-20261127.log`。

## AC1：不带 force 重复上传同一文件返回 409 FILE_ALREADY_IMPORTED 与原批次 id

文件：`tests/test_ac1_file_level.py`（4 个测试，全过）。

- 重复上传抛 `FileAlreadyImportedError`：`code == FILE_ALREADY_IMPORTED`、
  `http_status == 409`、`batch_id` 等于首次导入的批次 id、`imported_at` 非空。
- 重复上传不写任何东西：业务表、登记表、批次表三表行数均不变。
- 换一个文件（改 1 个字段）可正常导入：1 行 update、2 行 unchanged。
- 同一文件换一个 org 可正常导入：3 行 create。

## AC2：带 force 连续导入同一文件两次，第二次 created_count 与 updated_count 均为 0（测试断言）

文件：`tests/test_ac2_force_reimport.py`（4 个测试，全过）。

- 第一次 force 导入：`(created, updated, unchanged) == (3, 0, 0)`；
  第二次 force 导入同一文件：`created_count == 0`、`updated_count == 0`、
  `unchanged_count == 3`，actions 全为 unchanged。
- 两次 force 导入后，业务表与 `import_external_ref` 内容逐行一致
  （自然键、last_row_hash、target_table 逐行比对无差异），批次表共 2 行。
- force 原因不足 10 个字（或缺失）被拒绝，不建批次；原因足字时写入批次记录。

## AC3：源文件只改 1 行的 1 个字段后再导入，只有该行 action 为 update

文件：`tests/test_ac3_single_row_update.py`（3 个测试，全过）。

- 只改第 2 行 phone：actions 为
  `[M-001 unchanged, M-002 update, M-003 unchanged]`，
  `(created, updated, unchanged) == (0, 1, 2)`。
- 改后行的业务表值已更新，登记行 `last_batch_id` 刷新为本次批次；
  未改行的登记行 `last_batch_id` 不变。
- 只改第 1 行 email 同样只有该行 update。

补充（`tests/test_normalization_registry.py`，5 个测试，全过）：
仅大小写或首尾空格不同的行哈希相同，整文件重导时全部 unchanged；
登记表 `lookup_ref` / `list_refs` 可查目标表、行哈希与最近批次。

## AC4：迁移脚本 upgrade 与 downgrade 均可执行，pytest 全部通过

文件：`tests/test_ac4_migration.py`（3 个测试，全过）。

```text
$ alembic upgrade head (exit=0)
$ alembic current (exit=0) # 0001
$ alembic check (exit=0)
No new upgrade operations detected.
$ alembic downgrade -1 (exit=0)
$ alembic upgrade head (exit=0)
$ alembic check (exit=0)
No new upgrade operations detected.
ALEMBIC VERIFY: PASS
```

`alembic check` 两次均报零漂移（`evidence/alembic-20261127.log` 内
`No new upgrade operations detected.` 出现 2 次）。`env.py` 的
target_metadata 直接用 `src/models.py` 的真实 metadata，是真比对。
downgrade -1 后 `import_batch`、`import_external_ref`、`member_record`
三张表消失（三张表都是本次迁移创建的，downgrade 是精确逆操作）。

## 变异自证

`scripts/mutation_check.py`：删掉 `src/importer.py` 里的文件级重复
拦截（查到已提交批次且未带 force 时抛 `FileAlreadyImportedError`
那两行），AC1 两条测试变红（B 相 `2 failed, 2 passed in 9.15s`；
变红的两条均报 `IntegrityError: UNIQUE constraint failed`——应用层
拦截被删后，第二次插入撞上了库内部分唯一索引，说明测试确实覆盖
了文件级路径，且库内防线也真实存在）。A 相与 C 相全量 pytest
均通过，变异前后 `src/importer.py` 的 SHA256 一致。

```text
MUTATION CHECK: PASS
```

原始输出：`evidence/mutation-check-20261127.log`。

## 一键复跑

```text
$ bash setup.sh
SELFTEST: PASS
```

原始输出：`evidence/selftest-setup-sh-20261127.log`。
