"""AC4：迁移脚本 upgrade 与 downgrade 均可执行，pytest 全部通过

平台验收标准（逐字）：
4. 迁移脚本 upgrade 与 downgrade 均可执行，pytest 全部通过
"""

from sqlalchemy import inspect

from src.models import Base
from tests.conftest import run_alembic


def test_upgrade_head_creates_three_tables(db_path):
    proc = run_alembic("upgrade", "head", db_path=db_path)
    assert proc.returncode == 0, f"{proc.stdout}\n{proc.stderr}"
    from sqlalchemy import create_engine

    engine = create_engine(f"sqlite:///{db_path}")
    names = set(inspect(engine).get_table_names())
    assert {"import_batch", "import_external_ref", "member_record"} <= names
    assert "0001" in run_alembic("current", db_path=db_path).stdout
    engine.dispose()


def test_downgrade_removes_tables(db_path):
    run_alembic("upgrade", "head", db_path=db_path)
    proc = run_alembic("downgrade", "-1", db_path=db_path)
    assert proc.returncode == 0, f"{proc.stdout}\n{proc.stderr}"
    from sqlalchemy import create_engine

    engine = create_engine(f"sqlite:///{db_path}")
    names = set(inspect(engine).get_table_names())
    assert not {"import_batch", "import_external_ref", "member_record"} & names
    engine.dispose()


def test_alembic_check_zero_drift(db_path):
    run_alembic("upgrade", "head", db_path=db_path)
    proc = run_alembic("check", db_path=db_path)
    assert proc.returncode == 0, f"{proc.stdout}\n{proc.stderr}"
    assert "No new upgrade operations detected." in proc.stdout
    # 模型 metadata 与迁移 DDL 逐字一致：三张表、全部列都在 metadata 里。
    assert set(Base.metadata.tables) == {
        "import_batch",
        "import_external_ref",
        "member_record",
    }
