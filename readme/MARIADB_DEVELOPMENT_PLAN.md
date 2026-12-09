# IRIS2 MariaDB development and migration plan

Original plan date: 2026-10-17. Original scope: VCM1 and VCM2.
Current review scope (user instruction effective 2026-11-24): PE, VCM1 and VCM2, including uninspected equipment. VCM3/VCM4 remain excluded. Earlier scope statements below are historical; runtime/query changes and data corrections remain separate task actions.
Original iris remains unchanged. iris2 is a separate application, not a production replacement yet.

1. Foundation: isolated source/package/environment/config/ports/schema/accounts; no fallback or shared secrets.
2. Schema: inventory actual baseline schema and triggers; convert types and conditional uniqueness, revision overlap rules, indexes and constraints. Generate versioned DDL and test against MariaDB.
3. Data access: replace SQLite PRAGMA, ON CONFLICT, INSERT OR IGNORE, date SQL, direct sqlite3 usage, and SQLite exception handling. Port all administration/AI/ML stores.
4. Business routes: register only after authorization, transactions, query parity and concurrency tests pass. Port master data, inspections, Tube Map, calculations, maintenance and reporting in that order.
5. Operations: database revision counter for Excel cache; consistent export snapshot; account-enforced ML read-only access; extraction fingerprints; mariadb-dump backup and independent restore drill.
6. Migration: accept an iris2-local snapshot only; preserve IDs and history; copy in FK order; compare normalized field values and counts; preserve file evidence with copied local assets.
7. Acceptance: regression and MariaDB integration tests, VCM1/VCM2 UAT, concurrency, outages, permission and restore tests.
8. Cutover: stop all writes and jobs; final snapshot, migrate and reconcile; switch endpoints; verify read-only; resume writes. After writes resume, do not restore stale SQLite without reconciling new data.

## Current status

Technical transition complete: MariaDB business routes enabled after 57 automated tests, 48 authenticated GET checks, four-schema restore parity and full original-data reconciliation. See MARIADB_TRANSITION_RESULT.md for current status. Field-user acceptance and engineering/model approvals remain separate.

## Independence rules

Local .venv, config, data, uploads, backups, reports, logs, model paths, scripts and docs.
No iris imports, junctions, hard links, shared DB files, parent virtual environment or inherited IRIS_* configuration.
Historical references can retain old concepts, but must not be interpreted as active runtime configuration.

## Acceptance gates

Original source manifest unchanged; active app imports no iris modules.
MariaDB unavailable: health/readiness indicate failure safely; no database created implicitly.
All schema constraints and computed-column replacements verified on MariaDB.
All field comparisons and ID relationships match; no unapproved data loss or numeric changes.
Final operational approval requires working business routes, live DB tests and UAT.

Full existing database content must be migrated without filtering rows by production line. VCM3/VCM4 exclusion concerns new development/UAT only.

## 검사 회차 및 전체 교체 이력 배포

검사 회차 제외는 `iris_inspection.excluded_at`과 `active_iris_inspection` 뷰를 사용합니다. 전체 교체 이력은 `heat_exchanger`의 교체일·횟수 컬럼과 교체 이력 테이블을 사용합니다. 새 웹 소스를 시작하기 전에 백업을 확보하고, 승인된 대상 스키마에 두 마이그레이션을 적용합니다.

PowerShell에서 IRIS2 폴더를 현재 작업 디렉터리로 유지합니다. 아래의 스키마 이름은 격리 검증 예시입니다.

```powershell
$env:PYTHONPATH = Split-Path -Parent (Get-Location).Path
.\.venv\Scripts\python.exe -m iris2.migration.inspection_management --schema iris2_test_recheck
.\.venv\Scripts\python.exe -m iris2.migration.exchanger_replacement --schema iris2_test_recheck
```

기존 Text-to-SQL 전용 계정은 뷰를 생성한 뒤 `tools/provision_text_to_sql_account.py`의 신규 계정 설치 대신 기존 계정용 권한 명령을 사용합니다. 이 명령의 대상은 로컬 애플리케이션 설정에 지정된 스키마와 전용 계정입니다.

```powershell
.\.venv\Scripts\python.exe tools/grant_text_to_sql_tube_history.py --apply --active-inspections
```

전용 계정으로 새 뷰 조회와 Text-to-SQL 실행을 확인합니다. 뷰는 `SQL SECURITY INVOKER`이므로 기존 `iris_inspection` 읽기 권한도 필요합니다.


2026-10-17 update: active source databases migrated to MariaDB (62 tables, 78,120 rows); full field comparison passed. See docs/DATA_MIGRATION_RESULT.md for authoritative current status. Earlier empty-database statements are historical. Business cutover and linked-file relocation remain pending.
