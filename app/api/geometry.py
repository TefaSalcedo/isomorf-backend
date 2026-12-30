from collections.abc import Callable
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.dependencies.auth import get_current_user
from app.dependencies.device import require_device_proof
from app.models.device_session import DeviceSession
from app.models.team import TeamRole
from app.models.user import User
from app.schemas.geometry import GridConfig, LevelsPayload
from app.services.access_service import get_accessible_project
from app.services.document_service import append_revision, ensure_baseline

router = APIRouter(prefix='/api/projects/{project_id}', tags=['geometry'])


def _update_settings(
    db: Session, user: User, project_id: UUID, payload: GridConfig | LevelsPayload,
    effective: Callable[[dict], GridConfig | LevelsPayload],
) -> None:
    project = get_accessible_project(db, user, project_id, TeamRole.EDITOR, lock=True)
    if payload != effective(project.design_settings):
        ensure_baseline(db, project)
        project.design_settings = {**project.design_settings, **payload.model_dump(mode='json')}
        append_revision(db, project)
    db.commit()


def _grid_config(settings: dict) -> GridConfig:
    return GridConfig.model_validate({key: settings[key] for key in GridConfig.model_fields if settings.get(key) is not None})


@router.get('/grids')
def get_grids(project_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> GridConfig:
    return _grid_config(get_accessible_project(db, user, project_id).design_settings)


@router.put('/grids')
def update_grids(
    project_id: UUID,
    payload: GridConfig,
    user: User = Depends(get_current_user),
    _: DeviceSession = Depends(require_device_proof),
    db: Session = Depends(get_db),
) -> GridConfig:
    _update_settings(db, user, project_id, payload, _grid_config)
    return payload


def _sorted_levels(payload: LevelsPayload) -> LevelsPayload:
    return LevelsPayload(stories=sorted(payload.stories, key=lambda story: story.elevation_z))


def _levels_config(settings: dict) -> LevelsPayload:
    return _sorted_levels(LevelsPayload.model_validate({'stories': settings.get('stories') or []}))


@router.get('/levels')
def get_levels(project_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> LevelsPayload:
    return _levels_config(get_accessible_project(db, user, project_id).design_settings)


@router.put('/levels')
def update_levels(
    project_id: UUID,
    payload: LevelsPayload,
    user: User = Depends(get_current_user),
    _: DeviceSession = Depends(require_device_proof),
    db: Session = Depends(get_db),
) -> LevelsPayload:
    levels = _sorted_levels(payload)
    _update_settings(db, user, project_id, levels, _levels_config)
    return levels
