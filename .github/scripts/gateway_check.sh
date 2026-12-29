#!/usr/bin/env bash
# 배포한 새 gateway가 응답하는지 확인한다.
#
#   gateway_check.sh before <파일>   배포 전에 떠 있는 컨테이너 번호를 적어 둔다.
#   gateway_check.sh after <파일>    그 컨테이너가 모두 내려간 뒤 gateway를 호출한다.
#
# 배포 직후에는 예전 컨테이너가 잠시 더 응답한다. 기다리지 않으면 새 버전이 뜨지 못해도 통과한다.
set -euo pipefail

URL="https://benelog--hermes-telegram-gateway-gateway.modal.run/cron-wake"
APP="hermes-telegram-gateway"
WAIT="${CHECK_WAIT:-10}"

containers() {
  modal container list --json | python3 -c '
import json, sys
for c in json.load(sys.stdin):
    if c["app_name"] == sys.argv[1]:
        print(c["container_id"])' "$APP" | sort
}

case "$1" in
before)
  containers > "$2"
  echo "배포 전 컨테이너 $(wc -l < "$2")개"
  ;;
after)
  for i in $(seq 18); do
    now="$(containers)"
    old="$(comm -12 "$2" <(printf '%s\n' "$now"))"
    [[ -z "$old" ]] && break
    echo "예전 컨테이너가 내려가기를 기다립니다($i)"
    sleep "$WAIT"
  done
  if [[ -n "$old" ]]; then
    echo "::warning::예전 컨테이너가 아직 작업 중이라 새 gateway를 확인하지 못했습니다."
    exit 0
  fi
  # 없는 경로라서 gateway가 떠 있으면 404를 준다(cron_tick의 핑과 같은 주소).
  # Modal이 함수까지 넘기지 못한 404와 구별하려고 modal-function-call-id 헤더도 본다.
  headers="$(mktemp)"
  for i in 1 2 3; do
    status="$(curl -sL -m 180 -o /dev/null -D "$headers" -w '%{http_code}' "$URL" || true)"
    echo "시도 $i: HTTP $status"
    if [[ "$status" == 404 ]] && grep -qi '^modal-function-call-id:' "$headers"; then
      exit 0
    fi
    sleep "$WAIT"
  done
  echo "::error::배포한 gateway가 응답하지 않습니다. Modal 로그를 확인하세요."
  exit 1
  ;;
esac
