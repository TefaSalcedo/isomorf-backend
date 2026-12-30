from bisect import bisect_left
from math import isfinite

from app.data.seismic_catalog import (
    ASCE_SYSTEMS,
    CITY_SOURCE_NOTES,
    COEFFICIENT_BANDS,
    FA,
    FV,
    HEIGHT_IRREGULARITIES,
    NSR_SYSTEMS,
    PLAN_IRREGULARITIES,
    RISK_CATEGORIES,
    USE_GROUPS,
    seismic_zone,
)
from app.schemas.seismic import (
    DissipationCapacity,
    DualCodeMapping,
    ElasticSpectrum,
    FrameClass,
    GuardrailsResult,
    NormativeMessage,
    SeismicDesignConfig,
    SeismicEvaluation,
    SiteClass,
    SoilProfile,
    SpectrumPoint,
)

NSR_TO_ASCE: dict[DissipationCapacity, FrameClass] = {'DMI': 'OMF', 'DMO': 'IMF', 'DES': 'SMF'}
ASCE_TO_NSR = {frame: capacity for capacity, frame in NSR_TO_ASCE.items()}
TRANSITIONAL_SOILS: dict[SiteClass, SoilProfile] = {'BC': 'C', 'CD': 'D', 'DE': 'E'}


def _interpolate(values: list[float], coefficient: float) -> float:
    i = bisect_left(COEFFICIENT_BANDS, coefficient)
    if i == 0:
        return values[0]
    if i == len(COEFFICIENT_BANDS):
        return values[-1]
    lower, upper = COEFFICIENT_BANDS[i - 1:i + 1]
    return values[i - 1] + (values[i] - values[i - 1]) * (coefficient - lower) / (upper - lower)


def _effective_r(r0: float, phi_p: float, phi_a: float, phi_r: float) -> tuple[float, bool]:
    raw = r0 * phi_p * phi_a * phi_r
    return max(1.0, raw), raw < 1.0


def _message(messages: list[NormativeMessage], code: str, reference: str, message: str) -> None:
    messages.append(NormativeMessage(code=code, reference=reference, message=message))


def _guardrails(errors: list[NormativeMessage], warnings: list[NormativeMessage]) -> GuardrailsResult:
    return GuardrailsResult(is_blocked=bool(errors), blocking_errors=errors, warnings=warnings)


def _spectrum(short: float, mid: float, tl: float, nsr: bool, errors: list[NormativeMessage]) -> ElasticSpectrum:
    reference = 'NSR-10 A.2.6.1' if nsr else 'ASCE 7 §11.4.5.2'
    tc = mid / short if short else float('inf')
    t0 = tc * (0.1 / 0.48 if nsr else 0.2)
    if not isfinite(tc) or t0 <= 0:
        _message(errors, 'INVALID_SPECTRAL_PERIODS', reference, 'Los parámetros no producen períodos espectrales positivos y finitos.')
        return ElasticSpectrum()
    if tl < tc:
        _message(errors, 'INVALID_PERIOD_ORDER', reference, f'TL no puede ser menor que {"TC" if nsr else "TS"}.')
        return ElasticSpectrum(t0=t0, tc_or_ts=tc, tl=tl, sa_max=short)

    def sa(t: float) -> float:
        if not nsr and t < t0:
            return short * (0.4 + 0.6 * t / t0)
        if t <= tc:
            return short
        if t <= tl:
            return mid / t
        return (mid / t) * (tl / t)

    end = max(tl * 1.15, tc * 1.3, 1.0)
    periods = sorted({*(end * i / 48 for i in range(49)), t0 / 2, t0, tc, tl})
    return ElasticSpectrum(available=True, t0=t0, tc_or_ts=tc, tl=tl, sa_max=short, points=[SpectrumPoint(t=t, sa=sa(t)) for t in periods])


def _evaluate_nsr(config: SeismicDesignConfig) -> SeismicEvaluation:
    errors: list[NormativeMessage] = []
    warnings: list[NormativeMessage] = []
    zone = seismic_zone(config.aa, config.av)
    capacity = config.dissipation_capacity
    system = next((item for item in NSR_SYSTEMS if (item.structural_system, item.dissipation_capacity) == (config.structural_system, capacity)), None)
    if (zone == 'Alta' and capacity != 'DES') or (zone == 'Intermedia' and capacity == 'DMI'):
        _message(errors, 'ZONE_DISSIPATION_NOT_ALLOWED', 'NSR-10 A.3-1 a A.3-4', f'La amenaza {zone} no admite {capacity} para el sistema de concreto seleccionado.')
    if system is None:
        _message(errors, 'UNSUPPORTED_SYSTEM_COMBINATION', 'NSR-10 A.3-1 a A.3-4', 'No hay coeficientes para esta combinación de sistema y disipación.')
    if capacity != 'DMI' and config.fc_mpa < 21.0:
        _message(errors, 'CONCRETE_STRENGTH_BELOW_MINIMUM', 'NSR-10 C.21.1.4.2', 'DMO/DES requiere f′c ≥ 21 MPa.')

    soil = config.soil_profile
    fa, fv = config.fa_override, config.fv_override
    if soil == 'F':
        if fa is None or fv is None:
            _message(errors, 'SITE_STUDY_REQUIRED', 'NSR-10 A.2.10', 'El perfil F requiere Fa y Fv obtenidos de un estudio de respuesta de sitio.')
            fa = fv = None
    else:
        fa = fa if fa is not None else _interpolate(FA[soil], config.aa)
        fv = fv if fv is not None else _interpolate(FV[soil], config.av)

    group = config.use_group
    importance = USE_GROUPS[group]
    if group == 'II':
        _message(warnings, 'IMPORTANCE_FACTOR_DIFFERS', 'NSR-10 A.2.5 / ASCE 7 Tabla 1.5-2', 'Grupo II: I = 1,10 en NSR-10; Ie = 1,00 en ASCE 7 (Risk Category II).')
    _message(warnings, 'DRIFT_METHODOLOGY', 'NSR-10 A.6', 'Derivas con fuerzas elásticas sin reducir (R = 1), sin Cd. Límite de referencia de 1,0 % en concreto.')
    city = (config.city or '').strip().casefold()
    for name, note in CITY_SOURCE_NOTES.items():
        if city == name.casefold() or (city == 'cucuta' and name == 'Cúcuta'):
            code = 'CUCUTA_AV_SOURCE_DIFFERS' if name == 'Cúcuta' else 'CITY_HAZARD_SOURCE_DIFFERS'
            _message(warnings, code, 'NSR-10 Tabla A.2.3-2 / Apéndice A-4', f'{name}: {note}')

    spectrum = ElasticSpectrum()
    if fa is not None and fv is not None:
        spectrum = _spectrum(2.5 * config.aa * fa * importance, 1.2 * config.av * fv * importance, 2.4 * fv, True, errors)
    phi_p = min((PLAN_IRREGULARITIES[i] for i in config.plan_irregularities), default=1.0)
    phi_a = min((HEIGHT_IRREGULARITIES[i] for i in config.height_irregularities), default=1.0)
    phi_r = 0.75 if zone != 'Baja' and capacity != 'DMI' and config.non_redundant else 1.0
    r0 = system.r0 if system is not None else None
    r, floor = _effective_r(r0, phi_p, phi_a, phi_r) if r0 is not None else (None, False)
    equivalent_soil = config.site_class if TRANSITIONAL_SOILS.get(config.site_class) == soil else soil
    return SeismicEvaluation(
        design_code='NSR-10', edition='NSR-10 · Decreto 926/2010 y modificaciones', seismic_zone=zone,
        importance_factor=importance, fa=fa, fv=fv, r0=r0, phi_p=phi_p, phi_a=phi_a, phi_r=phi_r,
        r_effective=r, r_floor_applied=floor, omega_0=system.omega_0 if system is not None else None,
        spectrum=spectrum, guardrails=_guardrails(errors, warnings),
        dual_mapping=DualCodeMapping(
            equivalent_code='ASCE 7 / ACI 318', use_group_or_risk_category=group, soil_or_site_class=equivalent_soil,
            dissipation_or_frame_class=NSR_TO_ASCE[capacity], importance_factor_delta=round(RISK_CATEGORIES[group] - importance, 2),
        ),
    )


def _evaluate_asce(config: SeismicDesignConfig) -> SeismicEvaluation:
    errors: list[NormativeMessage] = []
    warnings: list[NormativeMessage] = []
    frame, sdc = config.asce_frame_class, config.sdc
    system = next((item for item in ASCE_SYSTEMS if (item.structural_system, item.asce_frame_class) == (config.structural_system, frame)), None)
    if system is None:
        _message(errors, 'UNSUPPORTED_SYSTEM_COMBINATION', 'ASCE 7 Tabla 12.2-1', 'No hay coeficientes para esta combinación de sistema y detallado.')
    elif system.allowed_sdc is not None and sdc not in system.allowed_sdc:
        _message(errors, 'SDC_SYSTEM_NOT_ALLOWED', 'ASCE 7 Tabla 12.2-1', f'El detallado {frame} no se admite para este sistema en SDC {sdc}.')
    if frame == 'SMF' and config.fc_mpa < 21.0:
        _message(errors, 'CONCRETE_STRENGTH_BELOW_MINIMUM', 'ACI 318-19 §18.2.5.1', 'El detallado especial requiere f′c ≥ 21 MPa.')

    sds, sd1, tl = config.sds, config.sd1, config.tl_asce
    spectrum = ElasticSpectrum()
    if config.site_class == 'F':
        _message(errors, 'SITE_STUDY_REQUIRED', 'ASCE 7 §11.4.7 / §20.3.1 / Cap. 21', 'Site Class F requiere un estudio de respuesta de sitio; el espectro de dos períodos no lo sustituye.')
    elif sds is None or sd1 is None or tl is None:
        _message(errors, 'ASCE_SPECTRAL_INPUTS_REQUIRED', 'ASCE 7 §11.4.5.2', 'Se requieren SDS, SD1 y TL de una fuente ASCE aplicable.')
    else:
        spectrum = _spectrum(sds, sd1, tl, False, errors)

    category = config.risk_category
    importance = RISK_CATEGORIES[category]
    if category == 'II':
        _message(warnings, 'IMPORTANCE_FACTOR_DIFFERS', 'ASCE 7 Tabla 1.5-2 / NSR-10 A.2.5', 'Risk Category II: Ie = 1,00 en ASCE 7; I = 1,10 en NSR-10 (Grupo II).')
    _message(warnings, 'DRIFT_METHODOLOGY', 'ASCE 7 §12.12', 'Amplificar desplazamientos con Cd/Ie; el límite depende de la ocupación y del sistema.')
    _message(
        warnings, 'ASCE_HAZARD_SOURCE_REQUIRED', 'ASCE 7 §11.4.5.2 y §11.6',
        'Verifica SDS, SD1, TL y SDC en una fuente ASCE; no se calculan a partir de Aa/Av. La curva de dos períodos no sustituye la multiperíodo donde esta se exige.',
    )

    r = system.r if system is not None else None
    return SeismicEvaluation(
        design_code='ASCE 7 / ACI 318', edition='ASCE 7-22 / ACI 318-19', sdc=sdc, importance_factor=importance,
        r0=r, r_effective=r, omega_0=system.omega_0 if system is not None else None, cd=system.cd if system is not None else None,
        spectrum=spectrum, guardrails=_guardrails(errors, warnings),
        dual_mapping=DualCodeMapping(
            equivalent_code='NSR-10', use_group_or_risk_category=category,
            soil_or_site_class=TRANSITIONAL_SOILS.get(config.site_class, config.site_class),
            dissipation_or_frame_class=ASCE_TO_NSR[frame], importance_factor_delta=round(USE_GROUPS[category] - importance, 2),
        ),
    )


def evaluate_seismic(config: SeismicDesignConfig) -> SeismicEvaluation:
    return _evaluate_nsr(config) if config.design_code == 'NSR-10' else _evaluate_asce(config)
