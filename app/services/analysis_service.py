from collections import Counter
from dataclasses import asdict
from json import dumps
from uuid import UUID

from fastapi import HTTPException, status
from fastapi.encoders import jsonable_encoder
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.analysis import AnalysisRun
from app.models.catalog import Material, Section
from app.models.project import Project
from app.models.project_element import ProjectElement
from app.models.structural_load import ElementLoad, LoadCase
from app.models.team import TeamRole
from app.models.user import User
from app.schemas.analysis import AnalysisRunRequest, AnalyticalModelPublic, LoadCombinationPublic, Support
from app.services.access_service import get_accessible_project
from app.services.structural.combinations import DesignCode, active_combinations, list_combinations
from app.services.structural.concrete_checks import check_member
from app.services.structural.model_builder import build_model
from app.services.structural.solver import FrameSolver


def _model(db: Session, project: Project, options: AnalysisRunRequest) -> AnalyticalModelPublic:
    project_id = project.id
    elements = db.scalars(select(ProjectElement).where(ProjectElement.project_id == project_id)).all()
    materials = db.scalars(select(Material).where(Material.project_id == project_id)).all()
    sections = db.scalars(select(Section).where(Section.project_id == project_id)).all()
    load_rows = db.execute(
        select(ElementLoad, LoadCase).join(LoadCase).where(LoadCase.project_id == project_id)
        .order_by(ElementLoad.created_at, ElementLoad.id)
    ).tuples().all()
    return build_model(project, elements, materials, sections, [case for _, case in load_rows],
                       [load for load, _ in load_rows], options)


def get_model(db: Session, user: User, project_id: str, options: AnalysisRunRequest) -> AnalyticalModelPublic:
    project = get_accessible_project(db, user, project_id)
    try:
        return _model(db, project, options)
    except (ValueError, ArithmeticError) as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


def get_combinations(db: Session, user: User, project_id: str, design_code: DesignCode) -> list[LoadCombinationPublic]:
    get_accessible_project(db, user, project_id)
    return [LoadCombinationPublic.model_validate(combination) for combination in list_combinations(design_code)]


def create_run(db: Session, user: User, project_id: str, options: AnalysisRunRequest) -> AnalysisRun:
    project = get_accessible_project(db, user, project_id, TeamRole.EDITOR, lock=True)
    try:
        model = _model(db, project, options)
        solver = FrameSolver(model)
        active = active_combinations(options.design_code, {load.category for load in model.loads if load.x or load.y or load.moment_knm})
        solved = {combination.id: solver.solve(combination.factors) for combination in active}
        by_combination = {key: {member.element_id: member for member in result.members} for key, result in solved.items()}
        live = by_combination.get('S-L', {})
        total = by_combination.get('S-DL', {})
        degrees = Counter(node_id for member in model.members for node_id in (member.start_node_id, member.end_node_id))
        free_tips = {node.id for node in model.nodes if node.support == Support.FREE and degrees[node.id] == 1}
        checks = [
            check_member(
                options.design_code, member,
                {combo.id: by_combination[combo.id][member.element_id] for combo in active if combo.kind == 'ultimate'},
                live.get(member.element_id), total.get(member.element_id),
                cantilever_tip=('start' if member.start_node_id in free_tips else
                                'end' if member.end_node_id in free_tips else None),
            )
            for member in model.members
        ]
        results = jsonable_encoder({
            'combinations': [
                {'combination': LoadCombinationPublic.model_validate(combo).model_dump(mode='json'), **asdict(solved[combo.id])}
                for combo in active
            ],
            'concrete_checks': checks,
            'sign_conventions': {
                'end_forces': 'Local nodal actions on the member in local DOF order.',
                'stations': 'Axial force is positive in tension; bending moment is positive in sagging.',
            },
        })
        dumps(results, allow_nan=False)
    except (ValueError, ArithmeticError) as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    run = AnalysisRun(
        project_id=project.id,
        document_revision=model.document_revision,
        design_code=options.design_code,
        status='completed',
        summary={
            'node_count': len(model.nodes), 'member_count': len(model.members),
            'combination_count': len(active), 'passed': all(check['passed'] for check in checks) if active else False,
            'governing_dcr': max(check['governing_dcr'] for check in checks),
            'notes': [
                'Results are linear-elastic 2D frame and sectional screening calculations, not a code compliance certification.',
                *([] if active else ['No nonzero load combinations were available.']),
            ],
        },
        analytical_model=model.model_dump(mode='json'),
        results=results,
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def list_runs(db: Session, user: User, project_id: str) -> list[AnalysisRun]:
    project = get_accessible_project(db, user, project_id)
    return list(db.scalars(
        select(AnalysisRun).where(AnalysisRun.project_id == project.id).order_by(AnalysisRun.created_at.desc(), AnalysisRun.id.desc())
    ))


def get_run(db: Session, user: User, project_id: str, run_id: UUID) -> AnalysisRun:
    project = get_accessible_project(db, user, project_id)
    run = db.scalar(select(AnalysisRun).where(AnalysisRun.id == run_id, AnalysisRun.project_id == project.id))
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail='Analysis run not found')
    return run
