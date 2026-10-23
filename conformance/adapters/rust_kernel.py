"""适配器:Rust 内核二进制。

```bash
cargo build --release --manifest-path kernel-rs/Cargo.toml
python3 conformance/run.py --adapter rust_kernel
```

内核以 `--request <file> --envelope` 暴露**同一个信封**(见
[`../envelope.md`](../envelope.md));进程退出码 = 信封里的 `exit_code`。
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from typing import Any, Dict, List

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))

#: 内核二进制的位置(环境变量可覆盖)。
BINARY = os.environ.get(
    "SIMSPACE_KERNEL_BIN",
    os.path.join(ROOT, "kernel-rs", "target", "release", "simspace-kernel"),
)


class RustKernelAdapter:
    """把请求交给 Rust 内核进程。"""

    name = "rust_kernel"

    def available(self) -> bool:
        return os.path.exists(BINARY)

    def run(self, request: Dict[str, Any]) -> Dict[str, Any]:
        if not self.available():
            raise RuntimeError(
                "Rust 内核还没编出来:%s(先 cargo build --release --manifest-path kernel-rs/Cargo.toml)"
                % (BINARY,)
            )
        with tempfile.NamedTemporaryFile(
            "w", suffix=".json", delete=False, encoding="utf-8"
        ) as handle:
            json.dump(request, handle, ensure_ascii=False)
            path = handle.name
        try:
            completed = subprocess.run(
                [BINARY, "--request", path, "--envelope"],
                capture_output=True,
                text=True,
                timeout=600,
            )
        finally:
            os.unlink(path)
        stdout = completed.stdout.strip()
        if not stdout:
            raise RuntimeError(
                "Rust 内核没有输出(退出码 %d):%s" % (completed.returncode, completed.stderr)
            )
        envelope = json.loads(stdout)
        code = envelope.get("exit_code")
        if code is not None and int(code) != completed.returncode:
            raise RuntimeError(
                "Rust 内核的退出码(%d)与信封里的 exit_code(%s)不一致"
                % (completed.returncode, code)
            )
        return envelope
