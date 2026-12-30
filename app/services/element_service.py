from uuid import UUID, uuid4

from fastapi import HTTPException, status
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.project_element import ProjectElement
from app.models.team import TeamRole
from app.models.user import User
from app.schemas.element import OPENING_TYPES, ElementPayload, ElementType, ElementUpdate, validate_element_properties
from app.services.access_service import get_accessible_project
from app.services.opening_service import HOST_TYPES, opening_host_id, validate_opening_host


def _validate_host(db: Session, project_id: UUID, element_type: ElementType, properties: dict, element_id: UUID) -> None:
    host_id = opening_host_id(element_type, properties)
    if host_id is not None:
        host_type = db.scalar(select(ProjectElement.element_type).where(ProjectElement.project_id == project_id, ProjectElement.id == host_id))
        validate_opening_host(ElementType(host_type) if host_type is not None and host_id != element_id else None)


def _detach_openings(db: Session, host: ProjectElement) -> None:
    openings = db.scalars(select(ProjectElement).where(
        ProjectElement.project_id == host.project_id,
        ProjectElement.element_type.in_(OPENING_TYPES),
        ProjectElement.properties['host_id'].astext == str(host.id),
    ))
    for opening in openings:
        opening.properties = {key: value for key, value in opening.properties.items() if key != 'host_id'}


def list_elements(db: Session, user: User, project_id: UUID) -> list[ProjectElement]:
    get_accessible_project(db, user, project_id)
    return list(db.scalars(select(ProjectElement).where(ProjectElement.project_id == project_id).order_by(ProjectElement.created_at)).all())


def get_element(db: Session, user: User, project_id: UUID, element_id: UUID, minimum: TeamRole = TeamRole.VIEWER) -> ProjectElement:
    get_accessible_project(db, user, project_id, minimum)
    element = db.scalar(select(ProjectElement).where(ProjectElement.id == element_id, ProjectElement.project_id == project_id))
    if not element:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail='Element not found')
    return element


def create_element(db: Session, user: User, project_id: UUID, payload: ElementPayload) -> ProjectElement:
    get_accessible_project(db, user, project_id, TeamRole.EDITOR)
    data = payload.model_dump(exclude={'id'})
    data['id'] = payload.id if payload.id is not None else uuid4()
    _validate_host(db, project_id, payload.element_type, payload.properties, data['id'])
    element = ProjectElement(project_id=project_id, **data)
    db.add(element)
    db.commit()
    db.refresh(element)
    return element


def update_element(db: Session, user: User, project_id: UUID, element_id: UUID, payload: ElementUpdate) -> ProjectElement:
    element = get_element(db, user, project_id, element_id, TeamRole.EDITOR)
    changes = payload.model_dump(exclude_unset=True)
    element_type = changes.get('element_type', element.element_type)
    properties = changes.get('properties', element.properties)
    for field, value in (('element_type', element_type), ('properties', properties)):
        if value is None:
            raise RequestValidationError([{'loc': ('body', field), 'msg': 'Field cannot be null', 'type': 'value_error'}])
    if 'properties' in changes or element_type != element.element_type:
        try:
            changes['properties'] = validate_element_properties(ElementType(element_type), properties)
        except ValidationError as exc:
            raise RequestValidationError([{**error, 'loc': ('body', 'properties', *error['loc'])} for error in exc.errors()]) from exc
    _validate_host(db, project_id, ElementType(element_type), changes.get('properties', properties), element_id)
    if element.element_type in HOST_TYPES and element_type not in HOST_TYPES:
        _detach_openings(db, element)
    for key, value in changes.items():
        setattr(element, key, value)
    db.commit()
    db.refresh(element)
    return element


def delete_element(db: Session, user: User, project_id: UUID, element_id: UUID) -> None:
    element = get_element(db, user, project_id, element_id, TeamRole.EDITOR)
    if element.element_type in HOST_TYPES:
        _detach_openings(db, element)
    db.delete(element)
    db.commit()
