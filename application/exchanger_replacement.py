"""Maintain whole-exchanger replacements as append-only revisions."""
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select

from ..hx_configuration import DB_PATH
from ..iris_v2_database import session_scope
from ..iris_v2_models import (
    Equipment, ExchangerReplacementRevision, HeatExchanger, HeatExchangerSpecRevision, ProcessUnit,
)

UNITS = ("PE", "VCM1", "VCM2")


def _equipment_query():
    return (
        select(HeatExchanger, Equipment, ProcessUnit.unit_code, HeatExchangerSpecRevision.exchanger_code)
        .join(Equipment, Equipment.equipment_id == HeatExchanger.equipment_id)
        .join(ProcessUnit, ProcessUnit.unit_id == Equipment.unit_id)
        .outerjoin(HeatExchangerSpecRevision, (HeatExchangerSpecRevision.heat_exchanger_id == HeatExchanger.heat_exchanger_id)
                   & HeatExchangerSpecRevision.is_current.is_(True))
        .where(ProcessUnit.unit_code.in_(UNITS))
    )


def _revisions(session, exchanger_id):
    return session.scalars(
        select(ExchangerReplacementRevision).where(ExchangerReplacementRevision.heat_exchanger_id == exchanger_id)
        .order_by(ExchangerReplacementRevision.revision_id)
    ).all()


def _history(revision):
    return revision.history_id or revision.revision_id


def effective_date(session, exchanger, as_of):
    if exchanger.latest_replacement_date is None or exchanger.latest_replacement_date <= as_of:
        return exchanger.latest_replacement_date
    latest = {_history(row): row for row in _revisions(session, exchanger.heat_exchanger_id)}
    return max((row.replacement_date for row in latest.values()
                if row.action != "DELETE" and row.replacement_date <= as_of), default=None)


def management_data(identifier, search=""):
    with session_scope(DB_PATH) as session:
        options = session.execute(_equipment_query().order_by(ProcessUnit.unit_code, Equipment.equipment_code)).all()
        selected = next((row for row in options if row[0].heat_exchanger_id == identifier), None)
        if identifier is not None and selected is None:
            raise LookupError("관리할 열교환기를 찾을 수 없습니다.")
        revisions = _revisions(session, identifier) if selected else []
        latest = {_history(row): row for row in revisions}
        term = search.strip().casefold()
        if term:
            options = [row for row in options if row == selected or any(
                term in str(value or "").casefold()
                for value in (row[1].equipment_code, row[1].equipment_name, row[2], row[3])
            )]
        return {"options": options, "selected": selected, "revisions": list(reversed(revisions)),
                "latest": list(reversed(latest.values())), "latest_by_history": latest, "search": search}


def parse_replacement_date(value):
    raw = str(value or "").strip()
    year_only = len(raw) == 4 and raw.isascii() and raw.isdigit()
    try:
        parsed = date(int(raw), 1, 1) if year_only else date.fromisoformat(raw)
        if not year_only and raw != parsed.isoformat():
            raise ValueError
    except ValueError:
        raise ValueError("교체일을 YYYY-MM-DD 또는 YYYY 형식으로 입력하세요.") from None
    if parsed > datetime.now(timezone(timedelta(hours=9))).date():
        raise ValueError("미래 일자는 전체 교체 이력으로 등록할 수 없습니다.")
    return parsed, year_only


def apply(identifier, form, actor):
    action = form.get("action")
    reason = str(form.get("reason") or "").strip()
    if action not in {"ADD", "EDIT", "DELETE", "RESTORE"} or not 1 <= len(reason) <= 1000:
        raise ValueError("처리 구분과 사유를 확인하세요.")
    with session_scope(DB_PATH) as session:
        # Serialize all revisions and master summary updates for the same exchanger.
        exchanger = session.scalar(select(HeatExchanger).where(HeatExchanger.heat_exchanger_id == identifier).with_for_update())
        if exchanger is None or session.execute(_equipment_query().where(HeatExchanger.heat_exchanger_id == identifier)).first() is None:
            raise LookupError("관리할 열교환기를 찾을 수 없습니다.")
        revisions = _revisions(session, identifier)
        latest = {_history(row): row for row in revisions}
        history_id = restored = None
        if action != "ADD":
            try:
                history_id = int(form.get("history_id", ""))
                expected = int(form.get("expected_revision", ""))
            except (TypeError, ValueError):
                raise ValueError("대상 이력을 다시 선택하세요.") from None
            current = latest.get(history_id)
            if current is None or current.revision_id != expected:
                raise ValueError("이력이 변경되었습니다. 새로 조회한 뒤 다시 처리하세요.")
            if current.action == "DELETE" and action != "RESTORE":
                raise ValueError("삭제된 이력은 복원 후 수정할 수 있습니다.")
        if action in {"ADD", "EDIT"}:
            day, year_only = parse_replacement_date(form.get("replacement_date"))
        elif action == "DELETE":
            day, year_only = current.replacement_date, current.year_only
        else:
            restore_id = str(form.get("restore_id") or "")
            restored = next((r for r in revisions if str(r.revision_id) == restore_id
                             and _history(r) == history_id and r.action != "DELETE"), None)
            if restored is None:
                raise ValueError("복원할 이전 버전을 다시 선택하세요.")
            day, year_only = restored.replacement_date, restored.year_only
        if action != "DELETE" and any(r.action != "DELETE" and r.replacement_date == day
                                      for key, r in latest.items() if key != history_id):
            raise ValueError("같은 교체일이 이미 등록되어 있습니다.")
        revision = ExchangerReplacementRevision(
            heat_exchanger_id=identifier, history_id=history_id,
            restored_from_id=restored.revision_id if restored else None, replacement_date=day,
            year_only=year_only, action=action, actor_id=actor["user_id"],
            actor_name=actor["username"], reason=reason,
        )
        session.add(revision)
        session.flush()
        latest[_history(revision)] = revision
        effective = [row.replacement_date for row in latest.values() if row.action != "DELETE"]
        exchanger.latest_replacement_date = max(effective, default=None)
        exchanger.replacement_count = len(effective)
