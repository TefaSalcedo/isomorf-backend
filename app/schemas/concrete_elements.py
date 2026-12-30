from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ConcreteBaseProperties(BaseModel):
    model_config = ConfigDict(extra='allow', allow_inf_nan=False)

    cover_mm: float | None = Field(default=None, gt=0)
    cracked_inertia_factor: float | None = Field(default=None, gt=0, le=1)
    fc_mpa: float | None = Field(default=None, gt=0)
    fy_mpa: float | None = Field(default=None, gt=0)


class SlabProperties(ConcreteBaseProperties):
    slab_subtype: Literal['solid_one_way', 'solid_two_way', 'ribbed_one_way', 'waffle_two_way'] | None = None
    thickness_h: float | None = Field(default=None, gt=0)
    span_direction: Literal['one_way', 'two_way'] | None = None
    span_angle_deg: float | None = None
    vertical_alignment: Literal['top_flush', 'center', 'bottom_flush', 'z_offset'] | None = None
    z_offset: float | None = None
    diaphragm_type: Literal['rigid', 'semi_rigid', 'flexible', 'none'] | None = None
    edge_releases: Literal['continuous', 'pinned', 'free'] | dict[str, str] | None = None
    contour: dict | None = None
    top_slab_thickness: float | None = Field(default=None, gt=0)
    bottom_slab_thickness: float | None = Field(default=None, ge=0)
    filler_type: Literal['eps_polystyrene', 'removable_formwork', 'clay_block', 'void'] | None = None
    filler_unit_weight: float | None = Field(default=None, ge=0)
    drop_panels: list[dict] | None = None
    solid_zones: list[dict] | None = None


class JoistProperties(ConcreteBaseProperties):
    width_bw: float | None = Field(default=None, ge=100)
    height_h: float | None = Field(default=None, gt=0)
    clear_spacing_sn: float | None = Field(default=None, gt=0)
    direction_angle: float | None = None
    bridging_ribs: dict | list[dict] | None = None


class BeamProperties(ConcreteBaseProperties):
    section_type: Literal['rectangular', 'T', 'L'] | None = None
    elevation_type: Literal['dropped', 'embedded', 'inverted'] | None = None
    width_b: float | None = Field(default=None, gt=0)
    width_bw: float | None = Field(default=None, gt=0)
    height_h: float | None = Field(default=None, gt=0)
    flange_width_bf: float | None = Field(default=None, gt=0)
    flange_thickness_hf: float | None = Field(default=None, gt=0)
    flange_side: Literal['left', 'right', 'both'] | None = None
    cardinal_point: str | None = None
    eccentricity: dict[str, float] | None = None
    effective_flange_width: float | None = Field(default=None, gt=0)
    rigid_zone_factor: float | None = Field(default=None, ge=0, le=1)
    end_releases: dict[str, bool] | None = None


class ColumnProperties(ConcreteBaseProperties):
    section_type: Literal['rectangular', 'circular', 'L', 'T', 'polygon'] | None = None
    width_b: float | None = Field(default=None, gt=0)
    depth_h: float | None = Field(default=None, gt=0)
    diameter_d: float | None = Field(default=None, gt=0)
    flange_width_bf: float | None = Field(default=None, gt=0)
    flange_thickness_hf: float | None = Field(default=None, gt=0)
    web_thickness_bw: float | None = Field(default=None, gt=0)
    polygon_points: list[dict[str, float]] | None = None
    base_point: dict[str, float] | None = None
    top_point: dict[str, float] | None = None
    rotation_deg: float | None = None
    insertion_point: str | None = None
    unbraced_length_lu: float | None = Field(default=None, gt=0)
    effective_length_k: dict[str, float] | None = None
    base_fixity: Literal['fixed', 'pinned', 'free'] | None = None
    top_fixity: Literal['fixed', 'pinned', 'free'] | None = None


class WallProperties(ConcreteBaseProperties):
    thickness_tw: float | None = Field(default=None, ge=100)
    height_hw: float | None = Field(default=None, gt=0)
    length_lw: float | None = Field(default=None, gt=0)
    alignment: Literal['center', 'left', 'right'] | None = None
    boundary_elements: dict | None = None
    coupling_beams: list[dict] | None = None
    openings: list[dict] | None = None
    pier_label: str | None = None
    spandrel_label: str | None = None


class FoundationProperties(ConcreteBaseProperties):
    foundation_subtype: Literal['isolated_footing', 'combined_footing', 'strip_footing', 'tie_beam', 'mat_foundation', 'pile_cap'] | None = None
    bx: float | None = Field(default=None, gt=0)
    by: float | None = Field(default=None, gt=0)
    b1: float | None = Field(default=None, gt=0)
    b2: float | None = Field(default=None, gt=0)
    width_b: float | None = Field(default=None, gt=0)
    length_l: float | None = Field(default=None, gt=0)
    height_h: float | None = Field(default=None, gt=0)
    depth_df: float | None = Field(default=None, ge=0)
    eccentricity: dict[str, float] | None = None
    pedestal: dict[str, float] | None = None
    combined_shape: Literal['rectangular', 'trapezoidal'] | None = None
    column_ids: list[str] | None = None
    subgrade_modulus_ks: float | None = Field(default=None, gt=0)
    q_adm: float | None = Field(default=None, gt=0)
    q_ult: float | None = Field(default=None, gt=0)
    water_table_depth: float | None = Field(default=None, ge=0)
    soil_unit_weight: float | None = Field(default=None, gt=0)
    piles: list[dict] | None = None
    contour: dict | None = None


class StairProperties(ConcreteBaseProperties):
    stair_subtype: Literal['straight_single', 'u_shaped_two_flight', 'l_shaped', 'curved_helical'] | None = None
    width: float | None = Field(default=None, gt=0)
    riser_c: float | None = Field(default=None, gt=0)
    tread_h: float | None = Field(default=None, gt=0)
    num_steps: int | None = Field(default=None, ge=1)
    throat_thickness_tg: float | None = Field(default=None, ge=120)
    landings: list[dict] | None = None
    flights: list[dict] | None = None
    support_condition: Literal['longitudinal_beams', 'transverse_wall', 'isolated_seismic_joint'] | None = None
