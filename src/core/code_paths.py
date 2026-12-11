"""
2_CODE 하위 모듈(doc_pipeline, classification, core, vectordb)을
실행 위치(CWD)와 무관하게 import할 수 있도록 sys.path를 통일합니다.

사용:
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
    from code_paths import setup_project_paths
    REPO_ROOT, CODE_ROOT = setup_project_paths(...)
"""
from __future__ import annotations

import sys
from pathlib import Path

# 이 파일: 2_CODE/core/code_paths.py → 2_CODE 루트
_CODE_ROOT = Path(__file__).resolve().parent.parent


def setup_project_paths(
    *,
    include_classification_extras: bool = False,
    include_vectordb: bool = False,
) -> tuple[Path, Path]:
    """
    (REPO_ROOT, CODE_ROOT) 반환.
    검색 우선순위(앞에서 먼저): doc_pipeline → classification → core → 2_CODE 루트
    (+ 선택 시 vectordb, classification/common)
    """
    code_root = _CODE_ROOT
    repo_root = code_root.parent

    ordered: list[Path] = [
        code_root,
        code_root / "core",
        code_root / "classification",
        code_root / "doc_pipeline",
    ]
    if include_vectordb:
        ordered.append(code_root / "vectordb")

    for p in ordered:
        s = str(p.resolve())
        if s not in sys.path:
            sys.path.insert(0, s)

    if include_classification_extras:
        ic = code_root / "classification"
        common = ic / "common"
        # insert(0)를 나중에 할수록 앞에 옴 → [common, classification, ...] 가 되도록 ic 먼저, common 나중
        for p in (ic, common):
            s = str(p.resolve())
            if s not in sys.path:
                sys.path.insert(0, s)

    return repo_root, code_root
