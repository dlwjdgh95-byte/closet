"""옷장 데이터를 바꾼 뒤 한 번에: python3 scripts/sync.py

validate -> build_presets -> build_check -> build_page --standalone 을 차례로 실행하고, 하나라도 실패하면 거기서 멈춥니다.
끝나면 다시 게시해야 할 페이지를 안내합니다.
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
STEPS = (
    ("데이터 검증", ["validate.py"]),
    ("날씨별 코디 프리셋 만들기", ["build_presets.py"]),
    ("착용 체크 페이지 만들기", ["build_check.py"]),
    ("추천 페이지 만들기", ["build_page.py", "--standalone"]),
)
PUBLISH_HINT = ("다시 게시할 페이지: web/dist/closet.html(옷장·추천), web/dist/check.html(착용 체크). "
                "게시한 페이지를 새 파일로 바꿔 올려 주십시오.")


def run_steps(steps=STEPS, runner=subprocess.run):
    """각 단계를 실행해 종료코드를 돌려줍니다. 실패하면 뒤 단계는 실행하지 않습니다."""
    for label, cmd in steps:
        print(f"== {label}")
        result = runner([sys.executable, str(SCRIPTS / cmd[0]), *cmd[1:]], cwd=ROOT)
        if result.returncode != 0:
            print(f"'{label}' 단계에서 실패했습니다(종료코드 {result.returncode}). 뒤 단계는 실행하지 않았습니다.")
            return result.returncode or 1
    print(PUBLISH_HINT)
    return 0


if __name__ == "__main__":
    sys.exit(run_steps())
