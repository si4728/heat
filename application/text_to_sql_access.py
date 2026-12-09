"""Read-only Text-to-SQL queries over the administrator's access audit events."""

import re
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import and_, func, or_, select
from sqlalchemy.dialects import mysql

from . import access_audit, query_period
from ..database import get_engine
from ..llm_integration.text_to_sql import QueryRejected

KIND = "access_audit"
LIMIT = 100
INTENT = re.compile(r"로그\s*(?:인|온|아웃)|(?:화면|사용자)\s*접근|접속\s*(?:이력|기록|로그|횟수|건수)|사용자\s*로그", re.I)
ACCOUNT = re.compile(r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9.-]+\.[a-z]{2,}", re.I)
AUTH_EVENTS = ("LOGIN_SUCCESS", "LOGIN_FAILURE")


def matches(question):
    return bool(INTENT.search(question))


def settings(question, today=None):
    today = today or datetime.now(access_audit.KST).date()
    accounts = {match.lower() for match in ACCOUNT.findall(question)}
    if len(accounts) > 1:
        raise QueryRejected("사용자 ID는 한 번에 하나만 지정하세요.")
    account = next(iter(accounts), "")
    if account and len(account) > 50:
        raise QueryRejected("사용자 ID 길이는 50자 이하여야 합니다.")
    question = ACCOUNT.sub(" ", question)
    period, _ = query_period.parse(question, today=today)
    start = period["start"] if period else (today - timedelta(days=6)).isoformat()
    end = period["end"] if period else today.isoformat()
    recent_days = re.search(r"최근\s*(\d+)\s*일", question)
    if recent_days:
        start = (today - timedelta(days=int(recent_days[1]) - 1)).isoformat()
    if (date.fromisoformat(end) - date.fromisoformat(start)).days >= 366:
        raise QueryRejected("접근 이력은 한 번에 최대 366일을 조회할 수 있습니다.")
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
    if re.search(r"사용자\s*별|계정\s*별|가장\s*많|순위", question):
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
    events = " / ".join(access_audit.EVENTS[event] for event in options["events"])
    mode = {"by_user": "사용자별 건수", "count": "전체 건수", "details": "이력 목록"}[options["mode"]]
    results = " / ".join(access_audit.RESULTS[result] for result in options["results"])
    return ' · '.join(filter(None, (f'{options["start"]} ~ {options["end"]} (한국시간)',
                                     events, results, options["account"] or "전체 사용자", mode)))


def statement(options):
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
    if options["mode"] == "count":
        return select(count).select_from(table).where(*conditions)
    if options["mode"] == "by_user":
        account = func.lower(table.username).label("username")
        return (select(account, count).where(*conditions, table.username != "")
                .group_by(account).order_by(count.desc(), account).limit(LIMIT))
    return (select(table.created_at.label("occurred_at"), table.username, table.event_type,
                   table.result, table.reason, table.endpoint, table.status_code)
            .where(*conditions).order_by(table.created_at.desc(), table.audit_event_id.desc()).limit(LIMIT))


def proposal(options):
    query = statement(options).compile(dialect=mysql.dialect(paramstyle="qmark"),
                                       compile_kwargs={"render_postcompile": True})
    values = [query.params[key] for key in query.positiontup]
    return dict(sql=str(query), parameters=[value.isoformat(sep=" ") if isinstance(value, datetime)
                                            else value for value in values])


def execute(options):
    with get_engine().connect() as connection:
        sql = statement(options).compile(dialect=connection.dialect,
                                         compile_kwargs={"render_postcompile": True})
        parameters = tuple(sql.params[key] for key in sql.positiontup) if sql.positiontup else sql.params
        connection.exec_driver_sql("SET TRANSACTION READ ONLY")
        query = connection.exec_driver_sql("SET STATEMENT max_statement_time=5 FOR " + str(sql),
                                           parameters).mappings()
        columns, rows = list(query.keys()), [dict(row) for row in query]
    for row in rows:
        if "occurred_at" in row:
            row["occurred_at"] = row["occurred_at"].replace(tzinfo=timezone.utc).astimezone(
                access_audit.KST).isoformat(sep=" ", timespec="seconds")
            for key, labels in (("event_type", access_audit.EVENTS), ("result", access_audit.RESULTS),
                                ("reason", access_audit.REASONS)):
                row[key] = labels.get(row[key], row[key])
    return dict(query_kind=KIND, columns=columns, rows=rows, result_count=len(rows),
                limit_reached=len(rows) == LIMIT, filter_description=describe(options),
                generated_at=datetime.now(access_audit.KST).isoformat(timespec="seconds"))
