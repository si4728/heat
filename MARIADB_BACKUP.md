# MariaDB 자동 백업

자동 백업은 PC별 로컬 설정 파일 `backups/config/backup_settings.json`에서 지정합니다. 현재 설정은 매일 새벽 2시(한국시간)에 실행하고 최근 자동 백업 30개를 보관합니다. 웹 서버의 스케줄러는 30초마다 실행 시각을 확인합니다.

| 항목 | 설정 방법 |
|---|---|
| `enabled` | `true`로 활성화하고 `false`로 중지합니다. |
| `frequency` | `"daily"`는 매일, `"weekly"`는 매주 실행합니다. 허용 값은 이 두 가지입니다. |
| `scheduled_time` | 한국시간 기준 24시간제 `HH:MM`으로 지정합니다. |
| `weekday` | 주간 실행 요일입니다. 월요일 `0`, 화요일 `1`, 수요일 `2`, 목요일 `3`, 금요일 `4`, 토요일 `5`, 일요일 `6`입니다. |
| `retention_count` | 보관할 최근 백업 개수입니다. |

`retention_count`가 `30`이면 관리 대상 백업이 30개인 상태에서 새 백업이 성공할 때 가장 오래된 백업 1개를 삭제합니다. 이미 한도를 넘긴 경우에는 새 백업을 포함해 최근 30개를 남기고 초과분을 삭제합니다. 정리 대상은 `backups/files/iris2_mariadb_*.zip`이며, 이 패턴과 다른 이름으로 저장한 수동 백업은 자동 삭제에서 제외됩니다.

매주 일요일 새벽 2시에 실행하려면 기존 JSON에서 아래 네 항목을 설정합니다.

~~~json
{
  "enabled": true,
  "frequency": "weekly",
  "weekday": 6,
  "scheduled_time": "02:00"
}
~~~
