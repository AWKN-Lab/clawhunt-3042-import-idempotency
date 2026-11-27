#!/usr/bin/env python3
"""变异自证：删掉 importer 里的文件级重复拦截，AC1 断言必须变红。

- A 相：原代码跑全量 pytest，期望 exit 0。
- B 相：复制整仓到临时目录，只删 src/importer.py 里文件级拦截那两行
  （查到已提交批次且未带 force 时抛 FileAlreadyImportedError），用
  复制仓跑 tests/test_ac1_file_level.py，期望 exit != 0（重复上传应
  被拒绝的断言会失败，因为文件级拦截已不存在）。
- C 相：原代码重跑全量 pytest，期望 exit 0。
- 全程不改仓库内的 importer.py：前后各算一次 SHA256 并打印。
- 本脚本只打印结果；调用方把原始 stdout 存入 evidence/mutation-check-20261127.log。
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IMPORTER = os.path.join(ROOT, "src", "importer.py")

REMOVED_BLOCK = """    if existing is not None and not force:
        raise FileAlreadyImportedError(existing.id, existing.created_at)
"""


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read())
    return h.hexdigest()


def run(cmd: list[str], cwd: str) -> tuple[int, str]:
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    return proc.returncode, proc.stdout + proc.stderr


def main() -> int:
    before = sha256(IMPORTER)
    print(f"importer sha256 before: {before}")

    print("=== PHASE A: 原代码全量 pytest ===")
    code_a, out_a = run([sys.executable, "-m", "pytest", "-q"], cwd=ROOT)
    print(out_a, end="")
    print(f"PHASE A exit={code_a}")

    print("=== PHASE B: 变异代码（删文件级重复拦截）跑 test_ac1_file_level.py ===")
    code_b, out_b = -1, ""
    with tempfile.TemporaryDirectory(prefix="3042-mutation-") as tmp:
        copy_root = os.path.join(tmp, "repo")
        shutil.copytree(
            ROOT,
            copy_root,
            ignore=shutil.ignore_patterns(
                ".venv", ".git", "__pycache__", ".pytest_cache", "evidence"
            ),
        )
        mutated = os.path.join(copy_root, "src", "importer.py")
        with open(mutated, encoding="utf-8") as f:
            text = f.read()
        assert REMOVED_BLOCK in text, "变异目标行在复制仓里找不到，变异未生效"
        with open(mutated, "w", encoding="utf-8") as f:
            f.write(text.replace(REMOVED_BLOCK, ""))
        code_b, out_b = run(
            [sys.executable, "-m", "pytest", "tests/test_ac1_file_level.py", "-q"],
            cwd=copy_root,
        )
        print(out_b, end="")
        print(f"PHASE B exit={code_b}")

    after = sha256(IMPORTER)
    print(f"importer sha256 after: {after}")
    print(f"importer unchanged: {before == after}")

    print("=== PHASE C: 恢复原代码，全量 pytest ===")
    code_c, out_c = run([sys.executable, "-m", "pytest", "-q"], cwd=ROOT)
    print(out_c, end="")
    print(f"PHASE C exit={code_c}")

    ok = code_a == 0 and code_b != 0 and code_c == 0 and before == after
    print(f"MUTATION CHECK: {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
