from app.schemas.seismic import (
    AsceSystemInfo,
    HeightIrregularity,
    NsrSystemInfo,
    PlanIrregularity,
    SeismicCatalogResponse,
    SeismicCity,
    SeismicRegion,
    SeismicZone,
    SoilProfile,
    SoilProfileInfo,
    UseGroup,
)

CITY_SOURCE_NOTES = {
    'Cúcuta': 'Av = 0,25 en el Apéndice A-4 y 0,30 en la Tabla A.2.3-2. Verifica la fuente aplicable.',
    'Montería': 'Av = 0,15 en la Tabla A.2.3-2 y 0,20 en el Apéndice A-4. Verifica la fuente aplicable.',
    'Villavicencio': 'Aa = 0,35 en la Tabla A.2.3-2 y 0,25 en el Apéndice A-4. Verifica la fuente aplicable.',
}
COEFFICIENT_BANDS = [0.10, 0.20, 0.30, 0.40, 0.50]
FA: dict[SoilProfile, list[float]] = {
    'A': [0.8] * 5, 'B': [1.0] * 5, 'C': [1.2, 1.2, 1.1, 1.0, 1.0],
    'D': [1.6, 1.4, 1.2, 1.1, 1.0], 'E': [2.5, 1.7, 1.2, 0.9, 0.9],
}
FV: dict[SoilProfile, list[float]] = {
    'A': [0.8] * 5, 'B': [1.0] * 5, 'C': [1.7, 1.6, 1.5, 1.4, 1.3],
    'D': [2.4, 2.0, 1.8, 1.6, 1.5], 'E': [3.5, 3.2, 2.8, 2.4, 2.4],
}
USE_GROUPS: dict[UseGroup, float] = {'I': 1.0, 'II': 1.1, 'III': 1.25, 'IV': 1.5}
RISK_CATEGORIES: dict[UseGroup, float] = {**USE_GROUPS, 'II': 1.0}
PLAN_IRREGULARITIES: dict[PlanIrregularity, float] = {'1aP': 0.9, '1bP': 0.8, '2P': 0.9, '3P': 0.9, '4P': 0.8, '5P': 0.9}
HEIGHT_IRREGULARITIES: dict[HeightIrregularity, float] = {'1aA': 0.9, '1bA': 0.8, '2A': 0.9, '3A': 0.9, '4A': 0.8, '5aA': 0.9, '5bA': 0.8}

CITY_VALUES = (
    ('Bogotá D.C.', 'Bogotá D.C.', 0.15, 0.20),
    ('Medellín', 'Antioquia', 0.15, 0.20),
    ('Cali', 'Valle del Cauca', 0.25, 0.25),
    ('Barranquilla', 'Atlántico', 0.10, 0.10),
    ('Cartagena', 'Bolívar', 0.10, 0.10),
    ('Santa Marta', 'Magdalena', 0.15, 0.10),
    ('Bucaramanga', 'Santander', 0.25, 0.25),
    ('Cúcuta', 'Norte de Santander', 0.35, 0.25),
    ('Pereira', 'Risaralda', 0.25, 0.25),
    ('Manizales', 'Caldas', 0.25, 0.25),
    ('Armenia', 'Quindío', 0.25, 0.25),
    ('Pasto', 'Nariño', 0.25, 0.25),
    ('Popayán', 'Cauca', 0.25, 0.20),
    ('Ibagué', 'Tolima', 0.20, 0.20),
    ('Neiva', 'Huila', 0.25, 0.25),
    ('Villavicencio', 'Meta', 0.35, 0.30),
    ('Tunja', 'Boyacá', 0.20, 0.20),
    ('Montería', 'Córdoba', 0.10, 0.15),
)
SOIL_PROFILES = [
    SoilProfileInfo(profile='A', description='Roca competente', vs30_min_m_s=1500, vs30_max_m_s=None),
    SoilProfileInfo(profile='B', description='Roca de rigidez media', vs30_min_m_s=760, vs30_max_m_s=1500),
    SoilProfileInfo(profile='C', description='Suelos muy densos o roca blanda', vs30_min_m_s=360, vs30_max_m_s=760),
    SoilProfileInfo(profile='D', description='Suelos rígidos', vs30_min_m_s=180, vs30_max_m_s=360),
    SoilProfileInfo(profile='E', description='Suelos blandos', vs30_min_m_s=None, vs30_max_m_s=180),
    SoilProfileInfo(profile='F', description='Suelos con evaluación específica de sitio', vs30_min_m_s=None, vs30_max_m_s=None, requires_site_study=True),
]

LOW: list[SeismicZone] = ['Baja']
LOW_MEDIUM: list[SeismicZone] = ['Baja', 'Intermedia']
ALL_ZONES: list[SeismicZone] = ['Baja', 'Intermedia', 'Alta']
NSR_SYSTEMS = [
    NsrSystemInfo(structural_system='bearing_wall', dissipation_capacity='DMI', r0=2.5, omega_0=2.5, allowed_zones=LOW, height_limits_m={'Baja': 50}, reference='A.3-1'),
    NsrSystemInfo(structural_system='bearing_wall', dissipation_capacity='DMO', r0=4.0, omega_0=2.5, allowed_zones=LOW_MEDIUM, height_limits_m={'Intermedia': 50}, reference='A.3-1'),
    NsrSystemInfo(structural_system='bearing_wall', dissipation_capacity='DES', r0=5.0, omega_0=2.5, allowed_zones=ALL_ZONES, height_limits_m={'Alta': 50}, reference='A.3-1'),
    NsrSystemInfo(structural_system='combined', dissipation_capacity='DMI', r0=2.5, omega_0=2.5, allowed_zones=LOW, height_limits_m={'Baja': 72}, reference='A.3-2'),
    NsrSystemInfo(structural_system='combined', dissipation_capacity='DMO', r0=5.0, omega_0=2.5, allowed_zones=LOW_MEDIUM, height_limits_m={'Intermedia': 72}, reference='A.3-2'),
    NsrSystemInfo(structural_system='combined', dissipation_capacity='DES', r0=7.0, omega_0=2.5, allowed_zones=ALL_ZONES, height_limits_m={'Alta': 72}, reference='A.3-2'),
    NsrSystemInfo(structural_system='moment_frame', dissipation_capacity='DMI', r0=2.5, omega_0=3.0, allowed_zones=LOW, height_limits_m={}, reference='A.3-3'),
    NsrSystemInfo(structural_system='moment_frame', dissipation_capacity='DMO', r0=5.0, omega_0=3.0, allowed_zones=LOW_MEDIUM, height_limits_m={}, reference='A.3-3'),
    NsrSystemInfo(structural_system='moment_frame', dissipation_capacity='DES', r0=7.0, omega_0=3.0, allowed_zones=ALL_ZONES, height_limits_m={}, reference='A.3-3'),
    NsrSystemInfo(structural_system='dual', dissipation_capacity='DMO', r0=6.0, omega_0=2.5, allowed_zones=LOW_MEDIUM, height_limits_m={}, reference='A.3-4'),
    NsrSystemInfo(structural_system='dual', dissipation_capacity='DES', r0=8.0, omega_0=2.5, allowed_zones=ALL_ZONES, height_limits_m={}, reference='A.3-4'),
]
ASCE_SYSTEMS = [
    AsceSystemInfo(structural_system='moment_frame', asce_frame_class='OMF', r=3.0, cd=2.5, omega_0=3.0, allowed_sdc=['A', 'B']),
    AsceSystemInfo(structural_system='moment_frame', asce_frame_class='IMF', r=5.0, cd=4.5, omega_0=3.0, allowed_sdc=['A', 'B', 'C']),
    AsceSystemInfo(structural_system='moment_frame', asce_frame_class='SMF', r=8.0, cd=5.5, omega_0=3.0),
    AsceSystemInfo(structural_system='bearing_wall', asce_frame_class='OMF', r=4.0, cd=4.0, omega_0=2.5, allowed_sdc=['A', 'B', 'C']),
    AsceSystemInfo(structural_system='bearing_wall', asce_frame_class='SMF', r=5.0, cd=5.0, omega_0=2.5),
    AsceSystemInfo(structural_system='dual', asce_frame_class='SMF', r=7.0, cd=5.5, omega_0=2.5),
]


def seismic_zone(aa: float, av: float) -> SeismicZone:
    value = max(aa, av)
    if value <= 0.10:
        return 'Baja'
    if value <= 0.20:
        return 'Intermedia'
    return 'Alta'


def seismic_catalog() -> SeismicCatalogResponse:
    return SeismicCatalogResponse(
        regions=[SeismicRegion(number=i, coefficient=i / 20, seismic_zone=seismic_zone(i / 20, i / 20)) for i in range(1, 11)],
        cities=[
            SeismicCity(city=city, department=department, aa=aa, av=av, seismic_zone=seismic_zone(aa, av), note=CITY_SOURCE_NOTES.get(city))
            for city, department, aa, av in CITY_VALUES
        ],
        soil_profiles=SOIL_PROFILES, coefficient_bands=COEFFICIENT_BANDS, fa=FA, fv=FV,
        use_groups=USE_GROUPS, risk_categories=RISK_CATEGORIES, nsr_systems=NSR_SYSTEMS, asce_systems=ASCE_SYSTEMS,
        plan_irregularities=PLAN_IRREGULARITIES, height_irregularities=HEIGHT_IRREGULARITIES,
    )
