from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from typing_extensions import TypedDict


class LoadType(StrEnum):
    DEAD = 'dead'
    LIVE = 'live'
    POINT = 'point'
    DISTRIBUTED = 'distributed'
    SURFACE = 'surface'
    WIND = 'wind'
    SNOW = 'snow'
    SEISMIC = 'seismic'
    SELF_WEIGHT = 'self_weight'
    EARTH_PRESSURE = 'earth_pressure'
    SUPERIMPOSED_DEAD = 'superimposed_dead'
    ROOF_LIVE = 'roof_live'
    HAIL = 'hail'


class LoadCaseCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    category: str = Field(default='service', max_length=50)


class LoadCaseUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    category: str | None = Field(default=None, max_length=50)


class LoadCasePublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    name: str
    category: str
    created_at: datetime
    updated_at: datetime


class LoadPositionSchema(BaseModel):
    model_config = ConfigDict(extra='allow', allow_inf_nan=False)

    distribution: Literal['point', 'line', 'area'] | None = None
    patch_polygon: list[dict[str, float]] | None = None
    gradient: dict[str, float] | None = None
    direction_mode: Literal['gravity', 'normal', 'global'] | None = None
    method: Literal['equivalent_lateral_force', 'modal_spectral'] | None = None
    direction_axis: Literal['X', 'Y', 'X+0.3Y', 'Y+0.3X'] | None = None
    accidental_eccentricity: float | None = Field(default=None, ge=0, le=0.5)
    basic_wind_speed_ms: float | None = Field(default=None, gt=0)
    exposure_category: Literal['B', 'C', 'D'] | None = None
    pressure_zone: Literal['windward', 'leeward', 'sidewall', 'roof_suction'] | None = None
    cp: float | None = None
    pressure_state: Literal['active', 'at_rest', 'passive'] | None = None
    k_coefficient: float | None = Field(default=None, gt=0)
    soil_unit_weight: float | None = Field(default=None, gt=0)
    surcharge_qs: float | None = Field(default=None, ge=0)
    water_table_depth: float | None = Field(default=None, ge=0)
    retained_height: float | None = Field(default=None, gt=0)
    w_start: float | None = None
    w_end: float | None = None
    projection: Literal['true_length', 'projected'] | None = None
    fx: float | None = None
    fy: float | None = None
    fz: float | None = None
    mx: float | None = None
    my: float | None = None
    mz: float | None = None
    coord_system: Literal['global', 'local'] | None = None


class ElementLoadCreate(BaseModel):
    load_case_id: UUID
    element_id: UUID | None = None
    load_type: LoadType
    magnitude: float
    unit: str = Field(default='kN/m', max_length=30)
    direction: str = Field(default='-Y', max_length=20)
    position: LoadPositionSchema = Field(default_factory=LoadPositionSchema)


class ElementLoadUpdate(TypedDict, total=False):
    element_id: UUID | None
    load_type: LoadType
    magnitude: float
    unit: Annotated[str, Field(max_length=30)]
    direction: Annotated[str, Field(max_length=20)]
    position: LoadPositionSchema


class ElementLoadPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    load_case_id: UUID
    element_id: UUID | None
    load_type: LoadType
    magnitude: float
    unit: str
    direction: str
    position: dict
    created_at: datetime
