"""명시적 소유자 실행: Private Blob 최신 논리 백업을 새 로컬 폴더로 복구."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from rag_studio.application.recovery import recover_local
from rag_studio.storage.files import BlobFileStore


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("target", type=Path, help="아직 없는 복구 폴더")
    args = parser.parse_args()
    print(json.dumps(recover_local(BlobFileStore(), args.target), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
