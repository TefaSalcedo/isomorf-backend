from uuid import UUID

from sqlalchemy.orm import Session

from app.models.team import TeamRole
from app.models.user import User
from app.schemas.project import DesignSettings
from app.schemas.seismic import ProjectSeismicResponse, SeismicDesignConfig
from app.services.access_service import get_accessible_project
from app.services.document_service import append_revision, ensure_baseline
from app.services.structural.seismic import evaluate_seismic


def evaluate_config(config: SeismicDesignConfig) -> ProjectSeismicResponse:
    return ProjectSeismicResponse(config=config, evaluation=evaluate_seismic(config))


def get_project_seismic(db: Session, user: User, project_id: str | UUID) -> ProjectSeismicResponse:
    project = get_accessible_project(db, user, project_id, TeamRole.VIEWER)
    previous = project.design_settings if isinstance(project.design_settings, dict) else {}
    config = SeismicDesignConfig.model_validate(previous.get('seismic') or {})
    return evaluate_config(config)


def update_project_seismic(db: Session, user: User, project_id: UUID, payload: SeismicDesignConfig) -> ProjectSeismicResponse:
    project = get_accessible_project(db, user, project_id, TeamRole.EDITOR, lock=True)
    previous = project.design_settings if isinstance(project.design_settings, dict) else {}
    settings = {**previous, **DesignSettings(seismic=payload).stored(previous)}
    if settings != previous:
        ensure_baseline(db, project)
        project.design_settings = settings
        append_revision(db, project)
    db.commit()
    return evaluate_config(payload)
