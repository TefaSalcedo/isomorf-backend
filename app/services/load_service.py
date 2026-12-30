from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.project_element import ProjectElement
from app.models.structural_load import ElementLoad, LoadCase
from app.models.team import TeamRole
from app.models.user import User
from app.schemas.structural_load import ElementLoadCreate, ElementLoadUpdate, LoadCaseCreate, LoadCaseUpdate
from app.services.access_service import get_accessible_project
from app.services.document_service import refresh_current_snapshot_links


def get_case(db: Session, user: User, project_id: UUID, case_id: UUID, minimum: TeamRole = TeamRole.VIEWER) -> LoadCase:
    get_accessible_project(db, user, project_id, minimum)
    load_case = db.scalar(select(LoadCase).where(LoadCase.id == case_id, LoadCase.project_id == project_id))
    if not load_case:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Load case not found')
    return load_case


def list_cases(db: Session, user: User, project_id: UUID) -> list[LoadCase]:
    get_accessible_project(db, user, project_id)
    return list(db.scalars(select(LoadCase).where(LoadCase.project_id == project_id).order_by(LoadCase.created_at)).all())


def create_case(db: Session, user: User, project_id: UUID, payload: LoadCaseCreate) -> LoadCase:
    get_accessible_project(db, user, project_id, TeamRole.EDITOR)
    load_case = LoadCase(project_id=project_id, name=payload.name.strip(), category=payload.category)
    db.add(load_case)
    db.commit()
    db.refresh(load_case)
    return load_case


def update_case(db: Session, user: User, project_id: UUID, case_id: UUID, payload: LoadCaseUpdate) -> LoadCase:
    load_case = get_case(db, user, project_id, case_id, TeamRole.EDITOR)
    if payload.name is not None:
        load_case.name = payload.name.strip()
    if payload.category is not None:
        load_case.category = payload.category
    db.commit()
    db.refresh(load_case)
    return load_case


def delete_case(db: Session, user: User, project_id: UUID, case_id: UUID) -> None:
    load_case = get_case(db, user, project_id, case_id, TeamRole.EDITOR)
    db.delete(load_case)
    db.flush()
    refresh_current_snapshot_links(db, project_id)
    db.commit()


def list_loads(db: Session, user: User, project_id: UUID) -> list[ElementLoad]:
    get_accessible_project(db, user, project_id)
    return list(db.scalars(select(ElementLoad).join(LoadCase).where(LoadCase.project_id == project_id).order_by(ElementLoad.created_at)).all())


def validate_element(db: Session, project_id: UUID, element_id: UUID | None) -> None:
    if element_id is not None and not db.scalar(select(ProjectElement).where(ProjectElement.id == element_id, ProjectElement.project_id == project_id)):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail='Element does not belong to project')


def create_load(db: Session, user: User, project_id: UUID, payload: ElementLoadCreate) -> ElementLoad:
    load_case = get_case(db, user, project_id, payload.load_case_id, TeamRole.EDITOR)
    validate_element(db, load_case.project_id, payload.element_id)
    load = ElementLoad(**payload.model_dump(exclude={'position'}), position=payload.position.model_dump(exclude_unset=True))
    db.add(load)
    db.flush()
    refresh_current_snapshot_links(db, project_id)
    db.commit()
    db.refresh(load)
    return load


def update_load(db: Session, user: User, project_id: UUID, load_id: UUID, payload: ElementLoadUpdate) -> ElementLoad:
    get_accessible_project(db, user, project_id, TeamRole.EDITOR)
    load = db.scalar(select(ElementLoad).join(LoadCase).where(ElementLoad.id == load_id, LoadCase.project_id == project_id))
    if not load:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Load not found')
    validate_element(db, project_id, payload.get('element_id', load.element_id))
    changes: dict = dict(payload)
    if 'position' in payload:
        changes['position'] = payload['position'].model_dump(exclude_unset=True)
    for key, value in changes.items():
        setattr(load, key, value)
    db.flush()
    refresh_current_snapshot_links(db, project_id)
    db.commit()
    db.refresh(load)
    return load


def delete_load(db: Session, user: User, project_id: UUID, load_id: UUID) -> None:
    get_accessible_project(db, user, project_id, TeamRole.EDITOR)
    load = db.scalar(select(ElementLoad).join(LoadCase).where(ElementLoad.id == load_id, LoadCase.project_id == project_id))
    if not load:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Load not found')
    db.delete(load)
    db.flush()
    refresh_current_snapshot_links(db, project_id)
    db.commit()
