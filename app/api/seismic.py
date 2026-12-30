from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.data.seismic_catalog import seismic_catalog
from app.dependencies.auth import get_current_user
from app.dependencies.device import require_device_proof
from app.models.device_session import DeviceSession
from app.models.user import User
from app.schemas.seismic import ProjectSeismicResponse, SeismicCatalogResponse, SeismicDesignConfig
from app.services.seismic_service import evaluate_config, get_project_seismic, update_project_seismic

router = APIRouter(prefix='/api', tags=['seismic'])


@router.get('/seismic/catalog', response_model=SeismicCatalogResponse)
def get_catalog(user: User = Depends(get_current_user)) -> SeismicCatalogResponse:
    return seismic_catalog()


@router.post('/seismic/evaluate', response_model=ProjectSeismicResponse)
def evaluate(payload: SeismicDesignConfig, user: User = Depends(get_current_user)) -> ProjectSeismicResponse:
    return evaluate_config(payload)


@router.get('/projects/{project_id}/seismic', response_model=ProjectSeismicResponse)
def get(project_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> ProjectSeismicResponse:
    return get_project_seismic(db, user, project_id)


@router.put('/projects/{project_id}/seismic', response_model=ProjectSeismicResponse)
def update(
    project_id: UUID,
    payload: SeismicDesignConfig,
    user: User = Depends(get_current_user),
    _: DeviceSession = Depends(require_device_proof),
    db: Session = Depends(get_db),
) -> ProjectSeismicResponse:
    return update_project_seismic(db, user, project_id, payload)
