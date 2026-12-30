from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat

DesignCode = Literal['NSR-10', 'ASCE 7 / ACI 318']
StructuralSystem = Literal['moment_frame', 'bearing_wall', 'combined', 'dual']
SoilProfile = Literal['A', 'B', 'C', 'D', 'E', 'F']
SiteClass = Literal['A', 'B', 'BC', 'C', 'CD', 'D', 'DE', 'E', 'F']
SeismicZone = Literal['Baja', 'Intermedia', 'Alta']
UseGroup = Literal['I', 'II', 'III', 'IV']
DissipationCapacity = Literal['DMI', 'DMO', 'DES']
FrameClass = Literal['OMF', 'IMF', 'SMF']
PlanIrregularity = Literal['1aP', '1bP', '2P', '3P', '4P', '5P']
HeightIrregularity = Literal['1aA', '1bA', '2A', '3A', '4A', '5aA', '5bA']


class SeismicDesignConfig(BaseModel):
    model_config = ConfigDict(extra='forbid')

    design_code: DesignCode = 'NSR-10'
    structural_system: StructuralSystem = 'moment_frame'
    fc_mpa: FiniteFloat = Field(default=21.0, ge=17.0, le=100.0)

    city: str | None = Field(default='Bogotá D.C.', max_length=120)
    department: str | None = Field(default='Bogotá D.C.', max_length=120)
    aa: FiniteFloat = Field(default=0.15, ge=0.05, le=0.50)
    av: FiniteFloat = Field(default=0.20, ge=0.05, le=0.50)
    soil_profile: SoilProfile = 'D'
    fa_override: FiniteFloat | None = Field(default=None, gt=0, le=5.0)
    fv_override: FiniteFloat | None = Field(default=None, gt=0, le=5.0)
    use_group: UseGroup = 'I'
    dissipation_capacity: DissipationCapacity = 'DMO'
    plan_irregularities: list[PlanIrregularity] = Field(default_factory=list)
    height_irregularities: list[HeightIrregularity] = Field(default_factory=list)
    non_redundant: bool = False

    sds: FiniteFloat | None = Field(default=0.60, gt=0, le=5.0)
    sd1: FiniteFloat | None = Field(default=0.40, gt=0, le=5.0)
    tl_asce: FiniteFloat | None = Field(default=8.0, gt=0, le=30.0)
    sdc: SoilProfile = 'C'
    site_class: SiteClass = 'D'
    risk_category: UseGroup = 'II'
    asce_frame_class: FrameClass = 'IMF'
    redundancy_rho: FiniteFloat = Field(default=1.0, ge=1.0, le=1.3)


class SpectrumPoint(BaseModel):
    t: float
    sa: float


class ElasticSpectrum(BaseModel):
    available: bool = False
    t0: float | None = None
    tc_or_ts: float | None = None
    tl: float | None = None
    sa_max: float | None = None
    points: list[SpectrumPoint] = Field(default_factory=list)


class NormativeMessage(BaseModel):
    code: str
    reference: str
    message: str


class GuardrailsResult(BaseModel):
    is_blocked: bool
    blocking_errors: list[NormativeMessage]
    warnings: list[NormativeMessage]


class DualCodeMapping(BaseModel):
    equivalent_code: DesignCode
    use_group_or_risk_category: UseGroup
    soil_or_site_class: SiteClass
    dissipation_or_frame_class: DissipationCapacity | FrameClass
    importance_factor_delta: float


class SeismicEvaluation(BaseModel):
    design_code: DesignCode
    edition: str
    seismic_zone: SeismicZone | None = None
    sdc: SoilProfile | None = None
    importance_factor: float
    fa: float | None = None
    fv: float | None = None
    r0: float | None
    phi_p: float | None = None
    phi_a: float | None = None
    phi_r: float | None = None
    r_effective: float | None
    r_floor_applied: bool = False
    omega_0: float | None
    cd: float | None = None
    spectrum: ElasticSpectrum
    guardrails: GuardrailsResult
    dual_mapping: DualCodeMapping


class ProjectSeismicResponse(BaseModel):
    config: SeismicDesignConfig
    evaluation: SeismicEvaluation


class SeismicRegion(BaseModel):
    number: int
    coefficient: float
    seismic_zone: SeismicZone


class SeismicCity(BaseModel):
    city: str
    department: str
    aa: float
    av: float
    seismic_zone: SeismicZone
    note: str | None = None


class SoilProfileInfo(BaseModel):
    profile: SoilProfile
    description: str
    vs30_min_m_s: float | None
    vs30_max_m_s: float | None
    requires_site_study: bool = False


class NsrSystemInfo(BaseModel):
    structural_system: StructuralSystem
    dissipation_capacity: DissipationCapacity
    r0: float
    omega_0: float
    allowed_zones: list[SeismicZone]
    height_limits_m: dict[SeismicZone, float]
    reference: str


class AsceSystemInfo(BaseModel):
    structural_system: StructuralSystem
    asce_frame_class: FrameClass
    r: float
    cd: float
    omega_0: float
    allowed_sdc: list[SoilProfile] | None = None


class SeismicCatalogResponse(BaseModel):
    regions: list[SeismicRegion]
    cities: list[SeismicCity]
    soil_profiles: list[SoilProfileInfo]
    coefficient_bands: list[float]
    fa: dict[SoilProfile, list[float]]
    fv: dict[SoilProfile, list[float]]
    use_groups: dict[UseGroup, float]
    risk_categories: dict[UseGroup, float]
    nsr_systems: list[NsrSystemInfo]
    asce_systems: list[AsceSystemInfo]
    plan_irregularities: dict[PlanIrregularity, float]
    height_irregularities: dict[HeightIrregularity, float]
