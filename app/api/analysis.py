from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from pydantic import FiniteFloat
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.dependencies.auth import get_current_user
from app.dependencies.device import require_device_proof
from app.models.analysis import AnalysisRun
from app.models.device_session import DeviceSession
from app.models.user import User
from app.schemas.analysis import (
    AnalysisRunPublic,
    AnalysisRunRequest,
    AnalysisRunSummary,
    AnalyticalModelPublic,
    CoordinateUnit,
    LoadCombinationPublic,
)
from app.services import analysis_service
from app.services.structural.combinations import DesignCode

router = APIRouter(prefix='/api/projects/{project_id}/analysis', tags=['analysis'])


@router.get('/combinations', response_model=list[LoadCombinationPublic])
def combinations(project_id: str, design_code: DesignCode = DesignCode.NSR_10, user: User = Depends(get_current_user),
                 db: Session = Depends(get_db)) -> list[LoadCombinationPublic]:
    return analysis_service.get_combinations(db, user, project_id, design_code)


@router.get('/model', response_model=AnalyticalModelPublic)
def model(
    project_id: str, design_code: DesignCode = DesignCode.NSR_10, coordinate_unit: CoordinateUnit | None = None,
    node_merge_tolerance_m: FiniteFloat = Query(default=0.01, ge=0), use_cracked_sections: bool = False,
    include_self_weight: bool = True, user: User = Depends(get_current_user), db: Session = Depends(get_db),
) -> AnalyticalModelPublic:
    options = AnalysisRunRequest(
        design_code=design_code, coordinate_unit=coordinate_unit, node_merge_tolerance_m=node_merge_tolerance_m,
        use_cracked_sections=use_cracked_sections, include_self_weight=include_self_weight,
    )
    return analysis_service.get_model(db, user, project_id, options)


@router.post('/run', response_model=AnalysisRunPublic, status_code=status.HTTP_201_CREATED)
def run(project_id: str, payload: AnalysisRunRequest, user: User = Depends(get_current_user),
        _: DeviceSession = Depends(require_device_proof), db: Session = Depends(get_db)) -> AnalysisRun:
    return analysis_service.create_run(db, user, project_id, payload)


@router.get('/runs', response_model=list[AnalysisRunSummary])
def runs(project_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[AnalysisRun]:
    return analysis_service.list_runs(db, user, project_id)


@router.get('/runs/{run_id}', response_model=AnalysisRunPublic)
def stored_run(project_id: str, run_id: UUID, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> AnalysisRun:
    return analysis_service.get_run(db, user, project_id, run_id)
