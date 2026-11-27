"""pytest 配置：仓根进 sys.path；Alembic 与临时 SQLite 夹具。

每个测试用全新的临时 SQLite 文件：先 ``alembic upgrade head`` 建库，
再用 SQLAlchemy 会话操作；结束时关闭连接并删除文件。
外键用 PRAGMA foreign_keys=ON 打开（SQLite 默认不强制外键），
否则 import_external_ref.last_batch_id 的外键测不到。

虚构数据：固定 UUID、编号、姓名、邮箱、电话，均为编造值，不含任何
真实客户信息与真实个人信息。源文件为 CSV 文本（UTF-8），文件级
幂等键取文件原始字节的 SHA-256。
"""

from __future__ import annotations

import csv
import io
import os
import subprocess
import sys
import uuid

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ALEMBIC_INI = os.path.join(ROOT, "migrations", "alembic.ini")

# 虚构数据：固定 UUID 与编号，不含任何真实客户信息。
ORG_A = uuid.UUID("11111111-1111-4111-8111-111111111111")
ORG_B = uuid.UUID("22222222-2222-4222-8222-222222222222")
SITE_A = uuid.UUID("33333333-3333-4333-8333-333333333333")

SOURCE_TYPE = "member_csv"

# 虚构会员行：3 行，member_code 为自然键。
ROWS = [
    {
        "member_code": "M-001",
        "name": "虚构甲",
        "email": "jia@example.test",
        "phone": "13800000001",
        "membership_type": "standard",
    },
    {
        "member_code": "M-002",
        "name": "虚构乙",
        "email": "yi@example.test",
        "phone": "13800000002",
        "membership_type": "premium",
    },
    {
        "member_code": "M-003",
        "name": "虚构丙",
        "email": "bing@example.test",
        "phone": "13800000003",
        "membership_type": "standard",
    },
]

CSV_HEADER = ["member_code", "name", "email", "phone", "membership_type"]


def make_csv(rows) -> bytes:
    """把行字典列表序列化为 CSV 文件字节（UTF-8，CRLF 行尾）。"""
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=CSV_HEADER)
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
    return buf.getvalue().encode("utf-8")


def rows_copy():
    """ROWS 的深拷贝（测试改行时不污染原始数据）。"""
    return [dict(row) for row in ROWS]


def run_alembic(*args: str, db_path: str) -> subprocess.CompletedProcess:
    """在仓根跑 alembic CLI，数据库指向临时 SQLite 文件。返回 CompletedProcess。"""
    env = dict(os.environ, ALEMBIC_SQL_URL=f"sqlite:///{db_path}")
    return subprocess.run(
        [sys.executable, "-m", "alembic", "-c", ALEMBIC_INI, *args],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
    )


@pytest.fixture()
def db_path(tmp_path):
    """全新临时 SQLite 文件路径（文件本身由 alembic 创建）。"""
    return str(tmp_path / "test-3042.db")


@pytest.fixture()
def upgraded_db(db_path):
    """upgrade head 后的数据库路径。"""
    proc = run_alembic("upgrade", "head", db_path=db_path)
    assert proc.returncode == 0, f"alembic upgrade head 失败：\n{proc.stdout}\n{proc.stderr}"
    yield db_path
    run_alembic("downgrade", "base", db_path=db_path)


@pytest.fixture()
def session(upgraded_db):
    """带外键强制的 SQLAlchemy 会话。"""
    engine = create_engine(f"sqlite:///{upgraded_db}")

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    sess = Session(engine)
    yield sess
    sess.close()
    engine.dispose()
