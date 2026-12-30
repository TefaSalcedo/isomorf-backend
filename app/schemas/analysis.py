from datetime import datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat

from app.services.structural.combinations import Category, DesignCode

CoordinateUnit = Literal['m', 'cm', 'mm']
MemberType = Literal['beam', 'column', 'grade_beam', 'joist', 'brace']


class Support(StrEnum):
    FIXED = 'fixed'
    PINNED = 'pinned'
    ROLLER = 'roller'
    ROLLER_X = 'roller_x'
    FREE = 'free'


class SupportOverride(BaseModel):
    node_id: str = Field(pattern=r'^N[1-9][0-9]*$')
    support: Support


class AnalysisRunRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')

    design_code: DesignCode = DesignCode.NSR_10
    coordinate_unit: CoordinateUnit | None = None
    node_merge_tolerance_m: FiniteFloat = Field(default=0.01, ge=0)
    support_overrides: list[SupportOverride] = Field(default_factory=list, max_length=200)
    use_cracked_sections: bool = False
    include_self_weight: bool = True


class AnalyticalNode(BaseModel):
    id: str
    x_m: FiniteFloat
    y_m: FiniteFloat
    support: Support = Support.FREE


class ReinforcementLayer(BaseModel):
    depth_mm: FiniteFloat = Field(gt=0)
    area_mm2: FiniteFloat = Field(gt=0)


class AnalyticalMember(BaseModel):
    element_id: UUID
    element_type: MemberType
    start_node_id: str
    end_node_id: str
    length_m: FiniteFloat
    material_ref: str
    section_ref: str
    shape: Literal['rectangular', 'circular']
    b_m: FiniteFloat
    h_m: FiniteFloat
    area_m2: FiniteFloat
    gross_inertia_m4: FiniteFloat
    inertia_m4: FiniteFloat
    fc_mpa: FiniteFloat
    ec_mpa: FiniteFloat
    density_kg_m3: FiniteFloat
    lambda_factor: FiniteFloat = Field(default=1.0, ge=0.75, le=1.0)
    fy_mpa: FiniteFloat
    fyt_mpa: FiniteFloat
    effective_depth_mm: FiniteFloat
    reinforcement_layers: list[ReinforcementLayer]


class AnalyticalLoad(BaseModel):
    load_id: UUID | None = None
    load_case_id: UUID | None = None
    category: Category
    kind: Literal['distributed', 'point', 'nodal']
    element_id: UUID | None = None
    node_id: str | None = None
    x: FiniteFloat
    y: FiniteFloat
    moment_knm: FiniteFloat = 0.0
    position_m: FiniteFloat | None = None


class AnalyticalModelPublic(BaseModel):
    project_id: UUID
    document_revision: int
    coordinate_unit: CoordinateUnit
    nodes: list[AnalyticalNode]
    members: list[AnalyticalMember]
    loads: list[AnalyticalLoad]
    notes: list[str]
    warnings: list[str] = Field(default_factory=list)


class LoadCombinationPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    kind: Literal['ultimate', 'service']
    factors: dict[Category, float]
    reference: str


class AnalysisRunSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    document_revision: int
    design_code: DesignCode
    status: str
    summary: dict
    created_at: datetime


class AnalysisRunPublic(AnalysisRunSummary):
    analytical_model: AnalyticalModelPublic
    results: dict
