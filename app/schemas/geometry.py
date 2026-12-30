from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Point2D(BaseModel):
    model_config = ConfigDict(extra='allow', allow_inf_nan=False)

    x: float
    y: float
    bulge: float | None = None


class Point3D(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    x: float
    y: float
    z: float = 0.0


class Plane3D(BaseModel):
    origin: Point3D
    normal: Point3D


class DiscretizationConfig(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    max_sagitta_mm: float = Field(default=5.0, gt=0)
    max_angle_deg: float = Field(default=5.0, gt=0, le=45.0)
    min_segment_length_mm: float = Field(default=50.0, ge=50.0)


class LocatedGeometryProperties(BaseModel):
    model_config = ConfigDict(extra='allow', allow_inf_nan=False)

    level_id: str | None = Field(default=None, min_length=1, max_length=64)
    axis_id: str | None = None


class CircleProperties(LocatedGeometryProperties):
    center: Point2D | None = None
    radius: float | None = Field(default=None, gt=0)
    discretization: DiscretizationConfig | None = None


class ArcProperties(CircleProperties):
    start_angle_rad: float | None = None
    sweep_angle_rad: float | None = None
    through_point: Point2D | None = None
    bulge: float | None = None


class PolylineProperties(LocatedGeometryProperties):
    points: list[Point2D] | None = None
    closed: bool | None = None


class SplineProperties(LocatedGeometryProperties):
    curve_type: Literal['bezier', 'bspline', 'nurbs'] | None = None
    degree: int | None = Field(default=None, ge=1, le=5)
    control_points: list[Point2D] | None = Field(default=None, min_length=2)
    knots: list[float] | None = None
    weights: list[Annotated[float, Field(gt=0)]] | None = None
    closed: bool = False
    discretization: DiscretizationConfig | None = None

    @model_validator(mode='after')
    def validate_weight_count(self):
        if self.weights is not None and self.control_points is not None and len(self.weights) != len(self.control_points):
            raise ValueError('Spline weights must match the number of control points')
        return self


Ring = Annotated[list[Point2D], Field(min_length=3)]


class PolygonProperties(LocatedGeometryProperties):
    outer_ring: Ring | None = None
    inner_rings: list[Ring] | None = None
    plane_3d: Plane3D | None = None


class OpeningProperties(BaseModel):
    model_config = ConfigDict(extra='allow', allow_inf_nan=False)

    host_id: UUID | None = None
    host_type: Literal['wall', 'slab'] | None = None
    shape: Literal['rectangle', 'circle', 'polygon'] | None = None
    purpose: Literal['door', 'window', 'stair', 'elevator', 'duct', 'skylight', 'other'] | None = None
    width_bo: float | None = Field(default=None, gt=0)
    height_ho: float | None = Field(default=None, gt=0)
    sill_z: float | None = Field(default=None, ge=0)
    local_s: float | None = Field(default=None, ge=0)
    edge_framing_required: bool | None = None
    polygon: PolygonProperties | None = None
    level_id: str | None = Field(default=None, min_length=1, max_length=64)


class GridAxisLine(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    id: str = Field(min_length=1, max_length=64)
    label: str = Field(min_length=1, max_length=32)
    coordinate: float
    locked: bool = False
    bubble_jog: bool = False


class GridSystem(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=100)
    system_type: Literal['orthogonal', 'rotated', 'radial'] = 'orthogonal'
    origin_x: float = 0.0
    origin_y: float = 0.0
    rotation_deg: float = 0.0
    axes_u: list[GridAxisLine] = Field(default_factory=list)
    axes_v: list[GridAxisLine] = Field(default_factory=list)
    locked: bool = False


class GridConfig(BaseModel):
    grid_systems: list[GridSystem] = Field(default_factory=list)
    glue_elements: bool = True


class StoryLevel(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=100)
    elevation_z: float
    height: float = Field(gt=0)
    is_base: bool = False
    is_roof: bool = False


def validate_unique_stories(stories: list[StoryLevel]) -> None:
    if len({story.id for story in stories}) != len(stories):
        raise ValueError('Story IDs must be unique')
    if len({story.name for story in stories}) != len(stories):
        raise ValueError('Story names must be unique')


class LevelsPayload(BaseModel):
    stories: list[StoryLevel] = Field(default_factory=list)

    @model_validator(mode='after')
    def validate_stories(self):
        validate_unique_stories(self.stories)
        return self
