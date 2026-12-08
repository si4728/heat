"""Transactional administrator correction and reversible exclusion of loaded rounds."""
from configparser import ConfigParser
from datetime import date, datetime, timedelta
import json

from sqlalchemy import func, or_, select

from ..hx_configuration import APP_DIR, DB_PATH
from ..iris_v2_database import session_scope
from ..iris_v2_models import (
    Equipment, HeatExchanger, HeatExchangerSpecRevision, InspectionManagementEvent,
    IrisInspection, IrisTubeResult, ProcessUnit, utcnow,
)

UNITS = ("PE", "VCM1", "VCM2")
FIELDS = ("inspection_date", "report_date", "report_number", "excluded_at")


def restore_days():
    config = ConfigParser(interpolation=None)
    config.read(APP_DIR / "hx_configuration.conf", encoding="utf-8-sig")
    return max(1, config.getint("inspection_management", "restore_days", fallback=30))


def _rounds():
    return (
        select(IrisInspection, Equipment.equipment_code, Equipment.equipment_name,
               ProcessUnit.unit_code, HeatExchangerSpecRevision.exchanger_code)
        .join(HeatExchanger, HeatExchanger.heat_exchanger_id == IrisInspection.heat_exchanger_id)
        .join(Equipment, Equipment.equipment_id == HeatExchanger.equipment_id)
        .join(ProcessUnit, ProcessUnit.unit_id == Equipment.unit_id)
        .outerjoin(HeatExchangerSpecRevision, (HeatExchangerSpecRevision.heat_exchanger_id == HeatExchanger.heat_exchanger_id)
                   & HeatExchangerSpecRevision.is_current.is_(True))
        .where(ProcessUnit.unit_code.in_(UNITS))
    )


def _events(session, identifier, *, lock=False):
    query = select(InspectionManagementEvent)
    query = (query
        .where(InspectionManagementEvent.iris_inspection_id == identifier)
        .order_by(InspectionManagementEvent.event_id.desc()))
    return session.scalars(query.with_for_update() if lock else query).all()


def _snapshot(inspection):
    return {field: value.isoformat() if isinstance(value, datetime) else value
            for field in FIELDS for value in [getattr(inspection, field)]}


def _available(inspection, days, now):
    return inspection.excluded_at is not None and now < inspection.excluded_at + timedelta(days=days)


def management_data(identifier, search="", status=""):
    days = restore_days()
    with session_scope(DB_PATH, include_excluded_inspections=True) as session:
        query = _rounds()
        if search:
            predicate = f"%{search}%"
            query = query.where(or_(Equipment.equipment_code.like(predicate), Equipment.equipment_name.like(predicate),
                HeatExchangerSpecRevision.exchanger_code.like(predicate), IrisInspection.report_number.like(predicate)))
        if status == "excluded":
            query = query.where(IrisInspection.excluded_at.is_not(None))
        # Scope the selector to the 200 most recent matches; searching can reach older rounds.
        rounds = session.execute(query.order_by(
            func.coalesce(IrisInspection.inspection_date, IrisInspection.report_date).desc(),
            IrisInspection.iris_inspection_id.desc()).limit(200)).all()
        selected = None
        events = []
        result_count = 0
        available = False
        if identifier is not None:
            selected = session.execute(_rounds().where(IrisInspection.iris_inspection_id == identifier)).first()
            if selected is None:
                raise LookupError("검사 회차를 찾을 수 없습니다.")
            events = _events(session, identifier)
            result_count = session.scalar(select(func.count()).select_from(IrisTubeResult)
                                          .where(IrisTubeResult.iris_inspection_id == identifier))
            available = _available(selected[0], days, utcnow())
        history = [(event, json.loads(event.before_json), json.loads(event.after_json)) for event in events]
        return dict(rounds=rounds, selected=selected, history=history, result_count=result_count,
                    restore_days=days, restore_available=available,
                    revision=events[0].event_id if events else 0, search=search, status=status)


def _parse_day(raw, previous):
    if not raw:
        return None
    try:
        day = date.fromisoformat(raw)
        if raw != day.isoformat():
            raise ValueError
    except ValueError:
        raise ValueError("날짜는 YYYY-MM-DD 형식으로 입력하세요.") from None
    if previous is not None and previous.date() == day:
        return previous
    return datetime.combine(day, datetime.min.time())


def apply(identifier, form, actor):
    action = form.get("action")
    reason = str(form.get("reason") or "").strip()
    if action not in {"EDIT", "EXCLUDE", "RESTORE", "RESTORE_VERSION"} or not 1 <= len(reason) <= 1000:
        raise ValueError("처리 구분과 사유를 확인하세요.")
    try:
        expected = int(form.get("expected_revision", ""))
    except (TypeError, ValueError):
        raise ValueError("회차를 다시 조회하세요.") from None
    with session_scope(DB_PATH, include_excluded_inspections=True) as session:
        round_id = IrisInspection.iris_inspection_id == identifier
        if session.execute(_rounds().where(round_id)).first() is None:
            raise LookupError("검사 회차를 찾을 수 없습니다.")
        inspection = session.scalar(select(IrisInspection).where(round_id).with_for_update()
                                    .execution_options(populate_existing=True))
        events = _events(session, identifier, lock=True)
        if expected != (events[0].event_id if events else 0):
            raise ValueError("다른 변경이 반영됐습니다. 다시 조회하세요.")
        before = _snapshot(inspection)
        restored_id = None
        now = utcnow()
        if action == "RESTORE":
            if not _available(inspection, restore_days(), now):
                raise ValueError("제외 상태와 복원 가능 기간을 확인하세요.")
            inspection.excluded_at = None
        elif inspection.excluded_at is not None:
            raise ValueError("제외된 회차를 복원한 뒤 수정할 수 있습니다.")
        elif action == "EXCLUDE":
            inspection.excluded_at = now
        elif action == "EDIT":
            number = str(form.get("report_number") or "").strip()
            if len(number) > 200:
                raise ValueError("보고서 번호는 200자 이하여야 합니다.")
            inspection.inspection_date = _parse_day(form.get("inspection_date"), inspection.inspection_date)
            inspection.report_date = _parse_day(form.get("report_date"), inspection.report_date)
            if inspection.inspection_date is None and inspection.report_date is None:
                raise ValueError("검사일 또는 보고일을 입력하세요.")
            inspection.report_number = number or None
        else:
            revision = next((item for item in events if item.action in {"EDIT", "RESTORE_VERSION"}
                             and str(item.event_id) == form.get("event_id")), None)
            if revision is None:
                raise ValueError("복원할 버전을 선택하세요.")
            snapshot = json.loads(revision.before_json)
            for field in ("inspection_date", "report_date"):
                setattr(inspection, field, datetime.fromisoformat(snapshot[field]) if snapshot[field] else None)
            inspection.report_number = snapshot["report_number"]
            restored_id = revision.event_id
        after = _snapshot(inspection)
        if before == after:
            raise ValueError("변경된 값이 없습니다.")
        session.add(InspectionManagementEvent(
            iris_inspection_id=identifier, action=action, reason=reason,
            actor_id=actor["user_id"], actor_name=actor["username"], recorded_at=now,
            before_json=json.dumps(before), after_json=json.dumps(after), restored_from_id=restored_id,
        ))
