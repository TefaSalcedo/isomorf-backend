from dataclasses import dataclass
from math import acos, pi, sqrt
from typing import Literal, TypedDict
from uuid import UUID

from app.schemas.analysis import AnalyticalMember
from app.services.structural.combinations import DesignCode
from app.services.structural.model_builder import BEAM_TYPES
from app.services.structural.solver import MemberResult


class ConcreteCheck(TypedDict):
    element_id: UUID
    code_references: list[str]
    passed: bool
    governing_dcr: float
    details: dict
    notes: list[str]


def beta1(fc_mpa: float) -> float:
    return max(0.65, 0.85 - 0.05 * max(0.0, fc_mpa - 28.0) / 7.0)


def _ratio(demand: float, capacity: float) -> float:
    if demand <= 1e-9:
        return 0.0
    return demand / capacity if capacity > 0 else 1e12


@dataclass(frozen=True)
class _Section:
    b: float
    h: float
    d: float
    area: float
    fc: float
    beta: float
    circular: bool

    @classmethod
    def from_member(cls, member: AnalyticalMember) -> '_Section':
        return cls(member.b_m*1000, member.h_m*1000, member.effective_depth_mm, member.area_m2*1e6,
                   member.fc_mpa, beta1(member.fc_mpa), member.shape == 'circular')

    def block(self, depth: float) -> tuple[float, float]:
        """Whitney block area (mm²) and centroid from the compression face (mm)."""
        a = max(0.0, min(depth, self.h))
        if a <= 0:
            return 0.0, 0.0
        if a >= self.h:
            return self.area, self.h / 2
        if not self.circular:
            return self.b*a, a/2
        r = self.h / 2
        if a < 1e-6 * r:
            return 4/3 * sqrt(2*r) * a**1.5, 0.6*a
        offset = r - a
        chord_half = sqrt(a * (2*r - a))
        area = r*r * acos(offset / r) - offset * chord_half
        return min(area, pi*r*r), r - (2/3)*chord_half**3/area


class _Flexure(TypedDict):
    phi: float
    mu_knm: float
    as_req_mm2: float | None
    as_min_mm2: float
    as_design_mm2: float | None
    as_max_mm2: float
    as_tension_controlled_max_mm2: float
    phi_mn_max_knm: float
    flexure_dcr: float


def _flexure(section: _Section, fy: float, mu: float, nsr: bool) -> _Flexure:
    as_min = max(0.25 * sqrt(section.fc), 1.4) * section.b * section.d / fy
    c_tension_limit = section.d * 0.003 / (0.003 + (0.005 if nsr else fy/200_000 + 0.003))
    c_limit = min(0.375 * section.d, c_tension_limit)

    def capacity(c: float) -> tuple[float, float]:
        area, centroid = section.block(section.beta * c)
        compression = 0.85 * section.fc * area
        return compression / fy, 0.9 * compression * (section.d - centroid) / 1e6

    as_max, _ = capacity(0.375 * section.d)
    design_as_max, phi_mn_max = capacity(c_limit)
    dcr = _ratio(mu, phi_mn_max)
    lo, hi = 0.0, c_limit
    required: float | None
    if mu > phi_mn_max:
        required = None
    elif mu <= 1e-9:
        required = 0.0
    else:
        for _ in range(48):
            mid = (lo + hi) / 2
            if capacity(mid)[1] < mu:
                lo = mid
            else:
                hi = mid
        required = capacity((lo + hi) / 2)[0]
    return {
        'phi': 0.90, 'mu_knm': mu, 'as_req_mm2': required, 'as_min_mm2': as_min,
        'as_design_mm2': max(required, as_min) if required is not None and mu > 1e-9 else required,
        'as_max_mm2': as_max, 'as_tension_controlled_max_mm2': design_as_max,
        'phi_mn_max_knm': phi_mn_max, 'flexure_dcr': max(dcr, as_min / design_as_max if mu > 1e-9 else 0.0),
    }


def _shear(section: _Section, member: AnalyticalMember, vu: float, nu: float, nsr: bool) -> dict[str, float | str]:
    root_fc = min(sqrt(section.fc), 8.3)
    lambda_root_fc = member.lambda_factor * root_fc
    # For a circular member these are the one-way shear b_w and d.
    b = section.h if section.circular else section.b
    d = 0.8*section.h if section.circular else section.d
    axial_stress = nu * 1000 / section.area
    if nsr:
        coefficient = 0.17 * lambda_root_fc * (1 + axial_stress / 14) if nu >= -1e-8 else 0.0
        branch = 'NSR-10 C.11.2.1'
    else:
        coefficient = min(0.42 * lambda_root_fc, 0.17 * lambda_root_fc + min(axial_stress / 6, 0.05 * section.fc))
        branch = 'ACI 318-19 Table 22.5.5.1(a); assumes Av ≥ Av,min'
    vc = max(coefficient, 0.0) * b * d / 1000
    vs_max = 0.66 * root_fc * b * d / 1000
    phi = 0.75
    phi_vn_max = phi * (vc + vs_max)
    vs_req = max(0.0, vu / phi - vc)
    ratio_min = max(0.062 * root_fc, 0.35) * b / member.fyt_mpa
    minimum = ratio_min if not nsr or vu > phi * vc / 2 else 0.0
    return {
        'phi': phi, 'lambda_factor': member.lambda_factor, 'vu_kn': vu, 'nu_kn': nu, 'vc_kn': vc, 'vs_max_kn': vs_max, 'phi_vn_max_kn': phi_vn_max,
        'vs_req_kn': vs_req, 'av_over_s_req_mm2_per_mm': max(vs_req * 1000 / (member.fyt_mpa * d), minimum),
        'av_over_s_min_mm2_per_mm': minimum, 'shear_dcr': _ratio(vu, phi_vn_max), 'concrete_branch': branch,
    }


def _interaction(section: _Section, member: AnalyticalMember, pu: float, mu: float) -> dict[str, float]:
    phi, alpha = 0.65, 0.80
    layers = [(layer.depth_mm, layer.area_mm2) for layer in member.reinforcement_layers]
    steel_area = sum(area for _, area in layers)
    rho = steel_area / section.area
    fy = member.fy_mpa
    phi_pn_max = phi * alpha * (0.85 * section.fc * (section.area - steel_area) + steel_area * fy) / 1000
    phi_pn_tension = phi * steel_area * fy / 1000
    rho_dcr = max(_ratio(0.01, rho), rho / 0.08)
    if not 0 < rho < 1:
        return {'phi': phi, 'alpha': alpha, 'pu_kn': pu, 'mu_knm': mu, 'rho_g': rho,
                'phi_pn_max_kn': max(0.0, phi_pn_max), 'phi_pn_tension_kn': phi_pn_tension, 'phi_mn_at_pu_knm': 0.0,
                'rho_dcr': rho_dcr, 'pm_dcr': _ratio(abs(pu) + abs(mu), 0)}
    mirrored = [(section.h-depth if mu < 0 else depth, area) for depth, area in layers]

    def at_depth(c: float) -> tuple[float, float]:
        a = section.beta * c
        block_area, centroid = section.block(a)
        concrete = 0.85 * section.fc * block_area
        steel = [
            (depth, area * (max(-fy, min(fy, 600*(1-depth/c))) - (0.85 * section.fc if depth <= a else 0)))
            for depth, area in mirrored
        ]
        pn = phi * (concrete + sum(force for _, force in steel)) / 1000
        mn = phi * (concrete * (section.h/2-centroid) + sum(force*(section.h/2-depth) for depth, force in steel)) / 1e6
        return pn, max(0.0, mn)

    axial_ratio = max(_ratio(pu, phi_pn_max), _ratio(-pu, phi_pn_tension))
    phi_mn = 0.0
    if -phi_pn_tension < pu <= phi_pn_max:
        lo, hi = 1e-9, section.h * 2
        for _ in range(60):
            mid = (lo + hi) / 2
            if at_depth(mid)[0] < pu:
                lo = mid
            else:
                hi = mid
        phi_mn = min(at_depth(lo)[1], at_depth(hi)[1])
    return {
        'phi': phi, 'alpha': alpha, 'pu_kn': pu, 'mu_knm': mu, 'rho_g': rho,
        'phi_pn_max_kn': phi_pn_max, 'phi_pn_tension_kn': phi_pn_tension, 'phi_mn_at_pu_knm': phi_mn,
        'rho_dcr': rho_dcr, 'pm_dcr': max(axial_ratio, _ratio(abs(mu), phi_mn)),
    }


def _service_deflection(result: MemberResult | None, cantilever_tip: Literal['start', 'end'] | None) -> float:
    if result is None:
        return 0.0
    if cantilever_tip is None:
        return abs(result.extrema['max_chord_relative_deflection'].chord_relative_deflection_mm)
    root = result.critical_stations[0 if cantilever_tip == 'end' else -1].transverse_deflection_mm
    return max(abs(station.transverse_deflection_mm - root) for station in result.critical_stations)


def check_member(
    code: DesignCode, member: AnalyticalMember, ultimate: dict[str, MemberResult],
    live: MemberResult | None, total: MemberResult | None, *,
    cantilever_tip: Literal['start', 'end'] | None = None,
) -> ConcreteCheck:
    section = _Section.from_member(member)
    nsr = code == DesignCode.NSR_10
    is_beam = member.element_type in BEAM_TYPES
    references = (
        ['NSR-10 C.8.5.1', 'NSR-10 C.10.2.7.3', 'NSR-10 C.9.3.2', 'NSR-10 C.11.2/C.11.4']
        if nsr else ['ACI 318-19 §19.2.2', 'ACI 318-19 Table 22.2.2.4.3', 'ACI 318-19 §21.2', 'ACI 318-19 Table 22.5.5.1']
    )
    details: dict = {'fc_mpa': member.fc_mpa, 'ec_mpa': member.ec_mpa, 'beta1': section.beta}
    notes = ['Sectional screening only; reinforcement spacing, bar fit, anchorage, second-order effects and seismic detailing are not verified.']
    ratios: list[float] = []
    sufficient_inputs = True
    if is_beam:
        references.extend(['NSR-10 C.10.3/C.10.5', 'NSR-10 Table C.9.5(b)'] if nsr else ['ACI 318-19 §9.3.3/§9.6.1', 'ACI 318-19 Table 24.2.2'])
        positive_id, positive = max(((key, result.extrema['max_moment'].moment_knm) for key, result in ultimate.items()), key=lambda item: item[1], default=(None, 0.0))
        negative_id, negative = min(((key, result.extrema['min_moment'].moment_knm) for key, result in ultimate.items()), key=lambda item: item[1], default=(None, 0.0))
        pos = _flexure(section, member.fy_mpa, max(positive, 0.0), nsr)
        neg = _flexure(section, member.fy_mpa, max(-negative, 0.0), nsr)
        details['flexure'] = {'positive': {'combination': positive_id, **pos}, 'negative': {'combination': negative_id, **neg}}
        ratios.extend((pos['flexure_dcr'], neg['flexure_dcr']))
        significant_axial = any(abs(result.extrema['max_axial'].axial_kn)*1000 >= 0.10 * section.fc*section.area
                                for result in ultimate.values())
        if significant_axial:
            sufficient_inputs = False
            notes.append('Beam axial demand exceeds the scope of the singly reinforced flexure screen; use a P-M assessment.')
        immediate_live = _service_deflection(live, cantilever_tip)
        immediate_total = _service_deflection(total, cantilever_tip)
        limit = member.length_m*1000/360
        live_dcr = _ratio(immediate_live, limit)
        details['service_deflection'] = {
            'immediate_live_mm': immediate_live, 'live_limit_mm': limit, 'live_dcr': live_dcr,
            'immediate_total_mm': immediate_total, 'total_limit_checked': False,
            'note': 'Immediate D+L is informational; the long-term multiplier λ_Δ for creep/shrinkage is deferred.',
        }
        ratios.append(live_dcr)
    else:
        references.append('NSR-10 C.10.3/C.10.9' if nsr else 'ACI 318-19 §10.6.1/§22.4')
        notes.append('The tied-column interaction envelope uses a conservative constant φ=0.65.')
        if not member.reinforcement_layers:
            sufficient_inputs = False
            notes.append('Column P-M resistance requires reinforcement_layers; no bars were assumed.')
            details['pm_interaction'] = {'verified': False}
        else:
            pm: list[tuple[str | None, dict[str, float]]] = []
            for key, result in ultimate.items():
                compressions = [-result.extrema[name].axial_kn for name in ('max_tension', 'max_compression')]
                moments = [result.extrema[name].moment_knm for name in ('max_moment', 'min_moment')]
                # The rectangular demand envelope bounds concurrent axial force and moment within this combination.
                for pu in compressions:
                    for mu in moments:
                        pm.append((key, _interaction(section, member, pu, mu)))
            if not pm:
                pm.append((None, _interaction(section, member, 0.0, 0.0)))
            governing_pm_id, governing = max(pm, key=lambda item: item[1]['pm_dcr'])
            details['pm_interaction'] = {'verified': True, 'combination': governing_pm_id, **governing}
            ratios.extend((governing['pm_dcr'], governing['rho_dcr']))
    shear: list[tuple[str | None, dict[str, float | str]]] = [
        (key, _shear(section, member, abs(result.extrema['max_shear'].shear_kn),
                     -result.extrema['max_tension'].axial_kn, nsr))
        for key, result in ultimate.items()
    ]
    if not shear:
        shear.append((None, _shear(section, member, 0.0, 0.0, nsr)))
    governing_shear_id, governing_shear = max(shear, key=lambda item: float(item[1]['shear_dcr']))
    reinforcement_id, reinforcement = max(shear, key=lambda item: float(item[1]['av_over_s_req_mm2_per_mm']))
    vs_id, vs = max(shear, key=lambda item: float(item[1]['vs_req_kn']))
    details['shear'] = {
        'combination': governing_shear_id, **governing_shear,
        'av_over_s_req_mm2_per_mm': reinforcement['av_over_s_req_mm2_per_mm'],
        'reinforcement_combination': reinforcement_id,
        'vs_req_kn': vs['vs_req_kn'], 'vs_req_combination': vs_id,
    }
    ratios.append(float(governing_shear['shear_dcr']))
    governing_dcr = max(ratios, default=0.0)
    return {'element_id': member.element_id, 'code_references': references, 'passed': sufficient_inputs and governing_dcr <= 1.0,
            'governing_dcr': governing_dcr, 'details': details, 'notes': notes}
