#!/usr/bin/env bash
# 운영 배포 — main을 release 브랜치에 push하면 GitHub Actions(.github/workflows/deploy.yml)가
# 테스트한 뒤 Modal에 배포한다. 라이브 Telegram 봇이 교체된다.
#
# 사용법:
#   ./release.sh       # 배포할 커밋 표시 → 확인 프롬프트 → release에 push
#   ./release.sh -y    # 확인 프롬프트 생략(정말 의도한 경우만)
set -euo pipefail
cd "$(dirname "$0")"

git fetch -q origin
if [[ -n "$(git status --porcelain)" ]]; then
  echo "커밋하지 않은 변경이 있습니다." >&2
  exit 1
fi
head="$(git rev-parse HEAD)"
if [[ "$head" != "$(git rev-parse origin/main)" ]]; then
  echo "HEAD가 origin/main과 다릅니다. main에서 pull하거나 push한 뒤 다시 실행하세요." >&2
  exit 1
fi

if git rev-parse -q --verify origin/release >/dev/null; then
  if [[ "$head" == "$(git rev-parse origin/release)" ]]; then
    echo "배포할 커밋이 없습니다."
    exit 0
  fi
  echo "▶ 배포할 커밋"
  git --no-pager log --oneline origin/release..HEAD
else
  echo "▶ 첫 배포: $(git --no-pager log --oneline -1)"
fi

if [[ "${1:-}" != "-y" ]]; then
  echo
  echo "⚠ 프로덕션 배포입니다 — 라이브 Telegram 봇이 새 코드로 교체됩니다."
  read -r -p "계속할까요? [y/N] " answer
  if [[ "$answer" != "y" && "$answer" != "Y" ]]; then
    echo "중단했습니다."
    exit 1
  fi
fi

git push origin "$head:refs/heads/release"
echo "진행 상황: https://github.com/benelog/hermes-modal/actions"
