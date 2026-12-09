# IRIS2 시작·종료 안내

2026-12-04 기준 Windows 운영 절차입니다. 작업 폴더는 `C:\access\heat\iris2`입니다. 프로젝트가 다른 위치에 설치돼 있다면 설치 경로에서 명령을 실행합니다.

## 1. 서버 시작

PowerShell에서 IRIS2 폴더로 이동해 실행합니다.

~~~powershell
Set-Location -LiteralPath 'C:\access\heat\iris2'
.\run.cmd
~~~

`run.cmd`는 이 폴더의 전용 Python을 사용합니다. 설정된 IRIS2 MariaDB가 필요한 경우 먼저 시작하고, 이어서 웹 서버를 시작합니다. 같은 주소와 포트에서 IRIS2가 정상 실행 중이면 기존 서버 주소를 알리고 종료합니다.

서버 창에 표시된 포트를 확인하고 동일 PC의 브라우저에서 `http://127.0.0.1:4824/`를 열어 로그인합니다. 현재 운영 폴더의 설정은 `0.0.0.0:4824`이고, 새 배포 ZIP의 기본 주소는 `127.0.0.1:4824`입니다. 다른 PC에서 접속할 때는 고객 네트워크에 허용된 서버 주소를 사용합니다.

| 할 일 | PowerShell 명령 |
| --- | --- |
| 시작 옵션 확인 | `./run.cmd ?` |
| 설정 파일 값으로 시작 | `./run.cmd` |
| 콘솔 사용량 출력을 켜고 시작 | `./run.cmd -UsageMonitor on` |
| 콘솔 사용량 출력을 끄고 시작 | `./run.cmd -UsageMonitor off` |
| 이 PC에서만 접속하도록 시작 | `./run.cmd -ListenHost 127.0.0.1 -Port 4824` |
| MariaDB 준비 상태만 확인 | `./run.cmd -HealthCheck` |

실행 옵션을 생략하면 `hx_configuration.conf`의 `[server]`에서 `host`, `port`, `health_check`, `usage_monitor`를 읽습니다. 일반 기동에는 `health_check = false`를 사용합니다. 콘솔 모니터링이 켜져 있으면 화면 이름과 엔드포인트, 요청 결과와 처리 시간이 서버 창에 표시됩니다.

## 2. 실행 상태 확인

~~~powershell
curl.exe -fsS http://127.0.0.1:4824/api/health
~~~

정상이면 `status`가 `ok`인 JSON을 반환합니다. 이 주소는 **현재 실행 중인 웹 서버와 MariaDB**를 함께 확인합니다. `./run.cmd -HealthCheck`는 웹 서버가 꺼져 있어도 **MariaDB 준비 상태**를 확인할 수 있습니다.

상태가 비정상이면 처음 실행한 콘솔의 메시지, `logs/mariadb-error.log`, `config/database.conf`의 연결 설정을 확인합니다. 다른 서비스가 포트를 사용 중이라는 메시지가 나오면 해당 서비스를 종료하기 전에 담당 서비스와 포트를 확인합니다.

## 3. 웹 서버 종료

1. 사용자에게 종료를 알리고, 저장·내보내기·백업 등 진행 중인 작업이 끝날 때까지 기다립니다.
2. `run.cmd`를 실행한 **서버 콘솔**에서 `Ctrl+C`를 누릅니다. 배치 작업 종료 확인이 나타나면 응답합니다. 작업 스케줄러나 서비스로 시작했다면 자동 재시작 여부를 확인하고, 해당 IRIS2 작업이나 서비스에서 중지합니다.
3. 웹 포트를 점유한 프로세스가 사라졌는지 확인합니다. 포트를 바꿔 실행했다면 아래 숫자를 실제 값으로 바꿉니다.

~~~powershell
Get-NetTCPConnection -LocalPort 4824 -State Listen -ErrorAction SilentlyContinue
~~~

브라우저 탭을 닫거나 로그아웃해도 웹 서버는 계속 동작합니다. 웹 서버만 재시작할 때는 MariaDB를 실행 상태로 두고, 웹 서버 종료를 확인한 뒤 `./run.cmd`를 다시 실행합니다.

## 4. MariaDB까지 종료하는 경우

PC 인도·점검처럼 DB도 내려야 하는 작업에서는 **웹 서버와 진행 중인 작업을 먼저 종료**합니다.

- MariaDB를 Windows 서비스로 운영한다면 해당 IRIS2 MariaDB 서비스가 맞는지 확인하고 서비스 관리 화면에서 중지합니다.
- 로컬 번들 MariaDB를 직접 운영한다면, DB 관리 담당자가 종료 권한이 있는 계정으로 다음 명령을 실행합니다. `ADMIN_USER`는 승인된 계정명으로 바꿉니다. 비밀번호는 프롬프트에서 입력합니다.

~~~powershell
.\runtime\mariadb-11.4.12-winx64\bin\mariadb-admin.exe --host=127.0.0.1 --port=3307 --user=ADMIN_USER --password shutdown
Get-NetTCPConnection -LocalPort 3307 -State Listen -ErrorAction SilentlyContinue
~~~

종료 완료 후 포트 3307의 LISTEN 결과가 없는지 확인합니다. 데이터 폴더는 정상 종료 후에도 운영 데이터로 보존합니다.
