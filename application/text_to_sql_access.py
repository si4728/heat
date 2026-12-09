"""Read-only Text-to-SQL queries over the administrator's access audit events."""

import re
from datetime import date, datetime, timedelta, timezone
from itertools import groupby

from sqlalchemy import and_, func, literal_column, or_, select
from sqlalchemy.dialects import mysql

from . import access_audit, auth_service, query_period
from ..database import get_engine
from ..iris_v2_models import AppUser, UserScreenPermission
from ..llm_integration.text_to_sql import QueryRejected

KIND = "access_audit"
LIMIT = 100
INTENT = re.compile(r"로그\s*(?:인|온|아웃)|(?:화면|사용자)\s*접근|접속\s*(?:이력|기록|로그|횟수|건수)|사용자\s*로그", re.I)
PERMISSIONS = re.compile(r"권한\s*(?:조회|현황|목록)|(?:사용자|계정|@).*권한|권한.*(?:사용자|계정|@)")
MENU = re.compile(r"메뉴\s*별|메뉴.*(?:사용|이용|접근|조회|순위)|(?:사용|이용|접근|조회).*메뉴")
HOUR = re.compile(r"시간대")
USAGE_HOUR = re.compile(r"(?:사용|이용|접속|접근).*시간대|시간대.*(?:사용|이용|접속|접근|순위)")
USAGE_USER = re.compile(r"(?:사용자|계정).*(?:사용|이용)\s*(?:횟수|건수|순위)|(?:많이|많은|주로).*?(?:사용자|계정)|(?:사용|이용)\s*순위.*(?:사용자|계정)")
MENU_NAMES = {
    "dashboard": "대시보드", "exchangers": "열교환기 목록", "precision_analysis": "열교환기 분석",
    "inspection_history_yearly": "연도별 검사 이력", "inspection_history_process": "공정별 검사 이력",
    "inspection_plans": "검사계획", "text_to_sql": "Text-to-SQL 분석", "users_admin": "사용자·권한 관리",
    "access_logs": "로그온·화면 접근 이력", "organization_codes": "조직 코드 관리",
    "wall_loss_colors": "Wall Loss 색상", "system_theme_settings": "화면 테마 설정",
    "api510_settings": "API 510 계산", "exchanger_replacements": "열교환기 전체 교체 이력",
    "inspection_management": "검사 회차 관리", "database_monitor": "DB 상태 점검",
    "backup_manager": "백업 관리", "user_preferences": "내 기본 설정",
}
ACCOUNT = re.compile(r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9.-]+\.[a-z]{2,}", re.I)
AUTH_EVENTS = ("LOGIN_SUCCESS", "LOGIN_FAILURE")
QUESTION_PATTERN = "|".join(pattern.pattern for pattern in (INTENT, PERMISSIONS, MENU, USAGE_HOUR, USAGE_USER))
QUESTION_INTENT = re.compile(QUESTION_PATTERN, re.I)


def matches(question):
    return bool(QUESTION_INTENT.search(question))


def settings(question, today=None):
    today = today or datetime.now(access_audit.KST).date()
    accounts = {match.lower() for match in ACCOUNT.findall(question)}
    if len(accounts) > 1:
        raise QueryRejected("사용자 ID는 한 번에 하나만 지정하세요.")
    account = next(iter(accounts), "")
    if account and len(account) > 50:
        raise QueryRejected("사용자 ID 길이는 50자 이하여야 합니다.")
    if PERMISSIONS.search(question):
        return dict(mode="permissions", account=account)
    question = ACCOUNT.sub(" ", question)
    period, _ = query_period.parse(question, today=today)
    start = period["start"] if period else (today - timedelta(days=6)).isoformat()
    end = period["end"] if period else today.isoformat()
    recent_days = re.search(r"최근\s*(\d+)\s*일", question)
    if recent_days:
        start = (today - timedelta(days=int(recent_days[1]) - 1)).isoformat()
    if (date.fromisoformat(end) - date.fromisoformat(start)).days >= 366:
        raise QueryRejected("접근 이력은 한 번에 최대 366일을 조회할 수 있습니다.")
    dimensions = [mode for pattern, mode in ((MENU, "by_menu"), (HOUR, "by_hour"), (USAGE_USER, "usage_user"))
                  if pattern.search(question)]
    if len(dimensions) > 1:
        raise QueryRejected("메뉴·사용자·시간대 중 한 가지 집계 기준을 지정하세요.")
    if dimensions and not re.search(r"로그\s*(?:인|온|아웃)", question):
        return dict(start=start, end=end, account=account, events=["ACCESS"],
                    mode=dimensions[0], results=["ALLOWED"])
    if re.search(r"로그\s*아웃", question):
        events = ("LOGOUT",)
    elif re.search(r"로그\s*(?:인|온)", question):
        success, failure = "성공" in question, "실패" in question
        events = ((AUTH_EVENTS[0],) if success and not failure else
                  (AUTH_EVENTS[1],) if failure and not success else AUTH_EVENTS)
    elif re.search(r"접근|접속", question):
        events = ("ACCESS",)
    else:
        events = (*AUTH_EVENTS, "LOGOUT", "ACCESS")
    if dimensions == ["by_hour"]:
        mode = "by_hour"
    elif re.search(r"사용자\s*별|계정\s*별|가장\s*많|순위", question):
        mode = "by_user"
    elif re.search(r"건수|횟수|몇\s*(?:건|회|번)|집계|통계", question):
        mode = "count"
    else:
        mode = "details"
    results = []
    if events == ("ACCESS",):
        for phrase, value in (("거부", "DENIED"), ("오류", "ERROR"), ("허용", "ALLOWED")):
            if phrase in question:
                results.append(value)
        if "실패" in question and not results:
            results = ["DENIED", "ERROR"]
    return dict(start=start, end=end, account=account, events=list(events), mode=mode, results=results)


def describe(options):
    if options["mode"] == "permissions":
        return f'현재 사용자 권한 · {options["account"] or "전체 사용자"}'
    events = " / ".join(access_audit.EVENTS[event] for event in options["events"])
    mode = {"by_user": "사용자별 건수", "count": "전체 건수", "details": "이력 목록",
            "by_menu": "메뉴별 이용 순위", "by_hour": "시간대별 이용 순위",
            "usage_user": "사용자별 메뉴 이용 순위"}[options["mode"]]
    results = " / ".join(access_audit.RESULTS[result] for result in options["results"])
    return ' · '.join(filter(None, (f'{options["start"]} ~ {options["end"]} (한국시간)',
                                     events, results, options["account"] or "전체 사용자", mode)))


def statement(options):
    mode = options["mode"]
    if mode == "permissions":
        users = select(AppUser.user_id, AppUser.username, AppUser.is_admin, AppUser.is_active)
        if options["account"]:
            users = users.where(AppUser.username == options["account"])
        users = users.order_by(AppUser.username, AppUser.user_id).limit(LIMIT + 1).subquery()
        grants = UserScreenPermission
        return (select(users, grants.screen_key, grants.can_view, grants.can_edit)
                .outerjoin(grants, grants.user_id == users.c.user_id)
                .order_by(users.c.username, users.c.user_id, grants.screen_key))

    table = access_audit.AccessAuditEvent
    _, conditions = access_audit.parse_filters(options)
    events = options["events"]
    selected = table.event_type.in_(events)
    if "ACCESS" in events:
        selected = and_(selected, or_(table.event_type != "ACCESS", table.user_id.is_not(None)))
    conditions.append(selected)
    if options["results"]:
        conditions.append(table.result.in_(options["results"]))
    if options["account"]:
        conditions.append(func.lower(table.username) == options["account"])
    count = func.count().label("event_count")
    if mode == "count":
        return select(count).select_from(table).where(*conditions)
    if mode in ("by_menu", "usage_user") or (mode == "by_hour" and options["results"] == ["ALLOWED"]):
        conditions.extend((table.method == "GET", table.endpoint.in_(tuple(MENU_NAMES)), table.status_code.between(200, 299)))
    if mode in ("by_user", "usage_user", "by_menu", "by_hour"):
        if mode in ("by_user", "usage_user"):
            group = func.lower(table.username).label("username")
            conditions.append(table.username != "")
        elif mode == "by_menu":
            group = table.endpoint.label("menu")
        else:
            group = func.hour(func.timestampadd(literal_column("HOUR"), 9, table.created_at)).label("hour")
        return (select(group, count).where(*conditions)
                .group_by(group).order_by(count.desc(), group).limit(LIMIT))
    return (select(table.created_at.label("occurred_at"), table.username, table.event_type,
                   table.result, table.reason, table.endpoint, table.status_code)
            .where(*conditions).order_by(table.created_at.desc(), table.audit_event_id.desc()).limit(LIMIT))


def proposal(options):
    query = statement(options).compile(dialect=mysql.dialect(paramstyle="qmark"),
                                       compile_kwargs={"render_postcompile": True})
    values = [query.params[key] for key in query.positiontup]
    return dict(sql=str(query), parameters=[value.isoformat(sep=" ") if isinstance(value, datetime)
                                            else value for value in values])


def permission_rows(rows):
    screens = {key: label for key, label, _ in auth_service.SCREEN_DEFINITIONS}
    screens.update(PDF_OCR_REVIEW="PDF·OCR 검토")
    result = []
    for _, matched in groupby(rows, key=lambda row: row["user_id"]):
        grants = list(matched)
        user = grants[0]
        profile = dict(is_admin=bool(user["is_admin"]), is_active=bool(user["is_active"]),
                       permissions={row["screen_key"]: row for row in grants if row["screen_key"]})
        allowed = {}
        for edit, column in ((False, "view_screens"), (True, "edit_screens")):
            labels = [label for key, label in screens.items() if profile["is_active"]
                      and auth_service.user_can(profile, key, edit=edit)
                      and (key != "TEXT_TO_SQL" or auth_service.user_can(profile, "INSPECTIONS"))]
            allowed[column] = ", ".join(labels) or None
        result.append(dict(username=user["username"], account_role="관리자" if user["is_admin"] else "일반 사용자",
                           account_status="활성" if user["is_active"] else "비활성", **allowed))
    return result


def execute(options):
    with get_engine().connect() as connection:
        sql = statement(options).compile(dialect=connection.dialect,
                                         compile_kwargs={"render_postcompile": True})
        parameters = tuple(sql.params[key] for key in sql.positiontup) if sql.positiontup else sql.params
        connection.exec_driver_sql("SET TRANSACTION READ ONLY")
        query = connection.exec_driver_sql("SET STATEMENT max_statement_time=5 FOR " + str(sql),
                                           parameters).mappings()
        columns, rows = list(query.keys()), [dict(row) for row in query]
    if options["mode"] == "permissions":
        columns = ["username", "account_role", "account_status", "view_screens", "edit_screens"]
        rows = permission_rows(rows)
    limit_reached = len(rows) >= LIMIT
    rows = rows[:LIMIT]
    for row in rows:
        if "menu" in row:
            row["menu"] = MENU_NAMES[row["menu"]]
        if "hour" in row:
            row["hour"] = f'{row["hour"]:02d}:00–{row["hour"]:02d}:59'
        if "occurred_at" in row:
            row["occurred_at"] = row["occurred_at"].replace(tzinfo=timezone.utc).astimezone(
                access_audit.KST).isoformat(sep=" ", timespec="seconds")
            for key, labels in (("event_type", access_audit.EVENTS), ("result", access_audit.RESULTS),
                                ("reason", access_audit.REASONS)):
                row[key] = labels.get(row[key], row[key])
    return dict(query_kind=KIND, columns=columns, rows=rows, result_count=len(rows),
                limit_reached=limit_reached, filter_description=describe(options),
                generated_at=datetime.now(access_audit.KST).isoformat(timespec="seconds"))
