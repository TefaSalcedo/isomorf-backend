from datetime import datetime
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator, model_validator

from app.schemas.concrete_elements import (
    BeamProperties,
    ColumnProperties,
    ConcreteBaseProperties,
    FoundationProperties,
    JoistProperties,
    SlabProperties,
    StairProperties,
    WallProperties,
)
from app.schemas.geometry import (
    ArcProperties,
    CircleProperties,
    OpeningProperties,
    PolygonProperties,
    PolylineProperties,
    SplineProperties,
)


class ElementType(StrEnum):
    WALL = 'wall'
    DOOR = 'door'
    WINDOW = 'window'
    COLUMN = 'column'
    BEAM = 'beam'
    SLAB = 'slab'
    FOOTING = 'footing'
    MAT_FOUNDATION = 'mat_foundation'
    STAIR = 'stair'
    RAMP = 'ramp'
    OPENING = 'opening'
    JOIST = 'joist'
    GRADE_BEAM = 'grade_beam'
    BRACE = 'brace'
    PILE = 'pile'
    LINE = 'line'
    POLYLINE = 'polyline'
    ARC = 'arc'
    CIRCLE = 'circle'
    ELLIPSE = 'ellipse'
    RECTANGLE = 'rectangle'
    HATCH = 'hatch'
    BLOCK_REF = 'block_ref'
    DIMENSION = 'dimension'
    LEADER = 'leader'
    TEXT = 'text'
    TABLE = 'table'
    SPLINE = 'spline'
    POLYGON = 'polygon'


CONCRETE_PROPERTIES: dict[ElementType, type[ConcreteBaseProperties]] = {
    ElementType.SLAB: SlabProperties,
    ElementType.JOIST: JoistProperties,
    ElementType.BEAM: BeamProperties,
    ElementType.COLUMN: ColumnProperties,
    ElementType.WALL: WallProperties,
    ElementType.FOOTING: FoundationProperties,
    ElementType.GRADE_BEAM: FoundationProperties,
    ElementType.PILE: FoundationProperties,
    ElementType.MAT_FOUNDATION: FoundationProperties,
    ElementType.STAIR: StairProperties,
}

OPENING_TYPES = frozenset({ElementType.OPENING, ElementType.DOOR, ElementType.WINDOW})
GEOMETRY_PROPERTIES: dict[ElementType, type[BaseModel]] = {
    ElementType.CIRCLE: CircleProperties,
    ElementType.ARC: ArcProperties,
    ElementType.POLYLINE: PolylineProperties,
    ElementType.SPLINE: SplineProperties,
    ElementType.POLYGON: PolygonProperties,
    **dict.fromkeys(OPENING_TYPES, OpeningProperties),
}


def validate_element_properties(element_type: ElementType, properties: dict) -> dict:
    schema = GEOMETRY_PROPERTIES.get(element_type) or CONCRETE_PROPERTIES.get(element_type)
    if not properties or schema is None:
        return properties
    return schema.model_validate(properties).model_dump(mode='json', exclude_unset=True)


class ElementPayload(BaseModel):
    id: UUID | None = None
    element_type: ElementType
    x1: float
    y1: float
    x2: float
    y2: float
    length: float = Field(gt=0)
    rotation: float = 0
    material_id: UUID | None = None
    section_id: UUID | None = None
    properties: dict = {}

    @field_validator('properties')
    @classmethod
    def validate_properties(cls, properties: dict, info: ValidationInfo) -> dict:
        element_type = info.data.get('element_type')
        return validate_element_properties(element_type, properties) if element_type is not None else properties

    @model_validator(mode='after')
    def validate_coordinates(self):
        # Closed polylines legitimately share their first and last vertex;
        # a block_ref whose contents collapse to its insertion point is a
        # valid point-only reference.
        if self.element_type in (ElementType.POLYLINE, ElementType.SPLINE, ElementType.POLYGON, ElementType.BLOCK_REF, ElementType.TEXT):
            return self
        if self.x1 == self.x2 and self.y1 == self.y2:
            raise ValueError('Element endpoints must be different')
        return self


class ElementUpdate(BaseModel):
    element_type: ElementType | None = None
    x1: float | None = None
    y1: float | None = None
    x2: float | None = None
    y2: float | None = None
    length: float | None = Field(default=None, gt=0)
    rotation: float | None = None
    material_id: UUID | None = None
    section_id: UUID | None = None
    properties: dict | None = None


class ProjectElementPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    element_type: ElementType
    x1: float
    y1: float
    x2: float
    y2: float
    length: float
    rotation: float
    material_id: UUID | None
    section_id: UUID | None
    properties: dict
    created_at: datetime
    updated_at: datetime
