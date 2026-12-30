from collections.abc import Sequence
from math import hypot, isfinite, pi, sqrt
from typing import Literal, cast
from uuid import UUID

from pydantic import TypeAdapter

from app.data.presets import MATERIAL_PRESETS, SECTION_PRESETS
from app.models.catalog import Material, Section
from app.models.project import Project
from app.models.project_element import ProjectElement
from app.models.structural_load import ElementLoad, LoadCase
from app.schemas.analysis import (
    AnalysisRunRequest,
    AnalyticalLoad,
    AnalyticalMember,
    AnalyticalModelPublic,
    AnalyticalNode,
    CoordinateUnit,
    MemberType,
    ReinforcementLayer,
    Support,
)
from app.services.structural.combinations import Category, DesignCode

FRAME_TYPES = {'beam', 'column', 'grade_beam', 'joist', 'brace'}
BEAM_TYPES = {'beam', 'grade_beam', 'joist'}
UNIT_TO_M = {'m': 1.0, 'cm': 0.01, 'mm': 0.001}
MATERIAL_BY_KEY = {preset['key']: preset for preset in MATERIAL_PRESETS}
SECTION_BY_KEY = {preset['key']: preset for preset in SECTION_PRESETS}
CATEGORIES = {
    'd': Category.D, 'dead': Category.D, 'self_weight': Category.D,
    'l': Category.L, 'live': Category.L, 's': Category.S, 'snow': Category.S,
    'w': Category.W, 'wind': Category.W, 'e': Category.E, 'eh': Category.E,
    'seismic': Category.E, 'seismic_horizontal': Category.E,
    'ev': Category.EV, 'seismic_vertical': Category.EV,
}
DIRECTIONS = {'+X': (1, 0), '-X': (-1, 0), '+Y': (0, 1), '-Y': (0, -1), 'X': (1, 0), 'Y': (0, 1)}
LAYER_ADAPTER: TypeAdapter[list[ReinforcementLayer]] = TypeAdapter(list[ReinforcementLayer])


def number(value: object, name: str, *, positive: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ValueError(f'{name} must be a finite number')
    try:
        result = float(value)
    except (ValueError, OverflowError) as exc:
        raise ValueError(f'{name} must be a finite number') from exc
    if not isfinite(result) or (positive and result <= 0):
        raise ValueError(f'{name} must be finite{" and positive" if positive else ""}')
    return result


def _preset(properties: dict, field: str, presets: dict[str, dict]) -> tuple[str, dict] | None:
    reference = properties.get(f'{field}_preset', properties.get(f'{field}_ref', properties.get(f'{field}_id')))
    if reference is None:
        return None
    key = str(reference).removeprefix('preset:')
    if key not in presets:
        raise ValueError(f'Unknown {field} preset: {reference}')
    return f'preset:{key}', presets[key]


def _member(
    element: ProjectElement, start: AnalyticalNode, end: AnalyticalNode,
    materials: dict[UUID, Material], sections: dict[UUID, Section], cracked: bool,
) -> AnalyticalMember:
    properties = element.properties
    section = sections.get(element.section_id) if element.section_id else None
    if element.section_id and section is None:
        raise ValueError('Section is not in the project catalog')
    material_id = element.material_id or (section.material_id if section else None)
    material = materials.get(material_id) if material_id else None
    if material_id and material is None:
        raise ValueError('Material is not in the project catalog')
    material_preset = _preset(properties, 'material', MATERIAL_BY_KEY) if material is None else None
    if material is not None:
        material_ref, category, mat = str(material.id), material.category, material.properties
    elif material_preset:
        material_ref, preset = material_preset
        category, mat = preset['category'], preset['properties']
    else:
        raise ValueError('A concrete material or material preset is required')
    if category != 'concrete':
        raise ValueError(f'Concrete-only analysis does not support {category}')

    section_preset = _preset(properties, 'section', SECTION_BY_KEY) if section is None else None
    if section is not None:
        section_ref, raw_shape, dimensions = str(section.id), section.shape, section.dimensions
    elif section_preset:
        section_ref, preset = section_preset
        raw_shape, dimensions = preset['shape'], preset['dimensions']
    else:
        raise ValueError('A catalog section or section preset is required')
    shape: Literal['rectangular', 'circular']
    if raw_shape == 'rectangular':
        shape = 'rectangular'
        b = number(dimensions.get('b'), 'section b (m)', positive=True)
        h = number(dimensions.get('h'), 'section h (m)', positive=True)
        area, inertia = b * h, b * h**3 / 12
    elif raw_shape == 'circular':
        shape = 'circular'
        b = h = number(dimensions.get('diameter'), 'section diameter (m)', positive=True)
        area, inertia = pi * h**2 / 4, pi * h**4 / 64
    else:
        raise ValueError(f'Unsupported section shape: {raw_shape}')

    fc = number(mat.get('fc_mpa', mat.get('compressive_strength')), "f'c (MPa)", positive=True)
    density = number(mat.get('density_kg_m3', mat.get('density', 2400)), 'density (kg/m³)', positive=True)
    lightweight = density < 2150
    default_ec = (0.043 * density**1.5 if lightweight else 4700) * sqrt(fc)
    ec = number(mat.get('elastic_modulus_mpa', mat.get('elastic_modulus', default_ec)), 'Ec (MPa)', positive=True)
    lambda_factor = number(mat.get('lambda_factor', 0.75 if lightweight else 1.0), 'lightweight concrete λ')
    detailing = {**(section.properties if section else {}), **properties}
    d = number(detailing.get('effective_depth_mm', 0.9 * h * 1000), 'effective depth (mm)', positive=True)
    if d >= 1000 * h:
        raise ValueError('Effective depth must be smaller than the section depth')
    fy = number(detailing.get('fy_mpa', 420), 'fy (MPa)', positive=True)
    fyt = number(detailing.get('fyt_mpa', min(fy, 420)), 'fyt (MPa)', positive=True)
    layers = LAYER_ADAPTER.validate_python(detailing.get('reinforcement_layers', []))
    if any(layer.depth_mm >= h * 1000 for layer in layers):
        raise ValueError('Reinforcement layer depths must lie within the section')
    is_beam = element.element_type in BEAM_TYPES
    return AnalyticalMember(
        element_id=element.id, element_type=cast(MemberType, element.element_type.value),
        start_node_id=start.id, end_node_id=end.id, length_m=hypot(end.x_m - start.x_m, end.y_m - start.y_m),
        material_ref=material_ref, section_ref=section_ref, shape=shape, b_m=b, h_m=h,
        area_m2=area, gross_inertia_m4=inertia, inertia_m4=inertia * ((0.35 if is_beam else 0.70) if cracked else 1),
        fc_mpa=fc, ec_mpa=ec, density_kg_m3=density, lambda_factor=lambda_factor, fy_mpa=fy, fyt_mpa=fyt,
        effective_depth_mm=d, reinforcement_layers=layers,
    )


def _load(
    row: ElementLoad, case: LoadCase, members: dict[UUID, AnalyticalMember],
    nodes: dict[str, AnalyticalNode], scale: float, tolerance: float, code: DesignCode,
) -> AnalyticalLoad:
    raw_type = str(row.load_type).lower()
    category = CATEGORIES.get(case.category.strip().lower())
    if category is None and case.category.strip().lower() in {'', 'service'}:
        category = CATEGORIES.get(raw_type) or CATEGORIES.get(case.name.strip().lower())
    if not category:
        raise ValueError(f'Unrecognized load-case category: {case.category!r}; specify dead, live, snow, wind or seismic')
    if category == Category.EV and code != DesignCode.ACI_318:
        raise ValueError('Separate Ev load cases are only supported for the ASCE 7-22 profile')
    direction = DIRECTIONS.get(row.direction.strip().upper())
    unit = row.unit.strip().casefold().replace(' ', '')
    position = row.position
    moment = number(position.get('moment_knm', 0), 'nodal moment (kN·m)')
    magnitude = number(row.magnitude, 'load magnitude')
    if direction is None:
        raise ValueError('Only global ±X and ±Y force directions are supported')
    x, y = (component * magnitude for component in direction)
    if raw_type == 'surface':
        raise ValueError('Surface loads require tributary-load conversion before frame analysis')
    node_id = position.get('node_id')
    if 'x' in position or 'y' in position:
        if 'x' not in position or 'y' not in position:
            raise ValueError('Nodal load coordinates require both x and y')
        px, py = (number(position[axis], f'nodal load {axis} coordinate') * scale for axis in ('x', 'y'))
        nearest = min((hypot(px - node.x_m, py - node.y_m), node.id) for node in nodes.values())
        if nearest[0] > tolerance:
            raise ValueError('No analytical node matches the nodal load coordinates within the merge tolerance')
        node_id = nearest[1]
    elif 'endpoint' in position:
        member = members.get(row.element_id) if row.element_id else None
        if not member or position['endpoint'] not in ('start', 'end'):
            raise ValueError('Nodal endpoint must be start or end of an analytical member')
        node_id = member.start_node_id if position['endpoint'] == 'start' else member.end_node_id
    if node_id is not None:
        if not isinstance(node_id, str) or node_id not in nodes or unit != 'kn' or raw_type == 'distributed':
            raise ValueError('Nodal loads require an existing node_id and kN units')
        if row.element_id is not None:
            linked = members.get(row.element_id)
            if linked is None or node_id not in (linked.start_node_id, linked.end_node_id):
                raise ValueError('Nodal load node_id is not an endpoint of its linked member')
        return AnalyticalLoad(load_id=row.id, load_case_id=case.id, category=category, kind='nodal',
                              element_id=row.element_id, node_id=node_id, x=x, y=y, moment_knm=moment)

    linked_member = members.get(row.element_id) if row.element_id else None
    if linked_member is None:
        raise ValueError('Load is not linked to a supported frame member or an explicit analytical node')
    if moment:
        raise ValueError('Applied moments are supported only at nodes')
    if raw_type == 'point' or (raw_type != 'distributed' and unit == 'kn'):
        if unit != 'kn':
            raise ValueError('Point loads must use kN units')
        positions = set(position).intersection({'a_m', 'a', 'fraction'})
        if len(positions) != 1:
            raise ValueError('Point loads require one of a_m, a (coordinate unit), or fraction from the start')
        key = positions.pop()
        a = number(position[key], 'point-load station') * {'a_m': 1, 'a': scale, 'fraction': linked_member.length_m}[key]
        if not 0 <= a <= linked_member.length_m:
            raise ValueError('Point load lies outside its member')
        return AnalyticalLoad(load_id=row.id, load_case_id=case.id, category=category, kind='point',
                              element_id=row.element_id, x=x, y=y, position_m=a)
    if unit != 'kn/m' or set(position) - {'moment_knm'}:
        raise ValueError('Uniform loads require kN/m units and no position; partial distributed loads are unsupported')
    return AnalyticalLoad(load_id=row.id, load_case_id=case.id, category=category, kind='distributed',
                          element_id=row.element_id, x=x, y=y)


def build_model(
    project: Project, elements: Sequence[ProjectElement], materials: Sequence[Material], sections: Sequence[Section],
    cases: Sequence[LoadCase], loads: Sequence[ElementLoad], options: AnalysisRunRequest,
) -> AnalyticalModelPublic:
    nodes: dict[str, AnalyticalNode] = {}
    members: dict[UUID, AnalyticalMember] = {}
    coordinates = options.coordinate_unit or project.design_settings.get('unit')
    unit = cast(CoordinateUnit, coordinates) if isinstance(coordinates, str) and coordinates in UNIT_TO_M else 'm'
    scale = UNIT_TO_M[unit]
    tolerance = options.node_merge_tolerance_m
    material_index = {material.id: material for material in materials}
    section_index = {section.id: section for section in sections}
    explicit_supports: dict[str, set[Support]] = {}

    def point(x: float, y: float) -> tuple[float, float]:
        return number(x, 'x coordinate') * scale, number(y, 'y coordinate') * scale

    def node_at(x: float, y: float) -> AnalyticalNode:
        nearby = [(hypot(x - node.x_m, y - node.y_m), i, node) for i, node in enumerate(nodes.values())]
        if nearby:
            distance, _, nearest = min(nearby)
            if distance <= tolerance:
                return nearest
        if len(nodes) >= 200:
            raise ValueError('Dense frame analysis is limited to 200 nodes')
        node = AnalyticalNode(id=f'N{len(nodes) + 1}', x_m=x, y_m=y)
        nodes[node.id] = node
        return node

    frames = sorted((element for element in elements if element.element_type in FRAME_TYPES), key=lambda item: (item.created_at, item.id))
    for element in frames:
        try:
            start = node_at(*point(element.x1, element.y1))
            end = node_at(*point(element.x2, element.y2))
            if start.id == end.id:
                raise ValueError('Endpoints collapse at the requested merge tolerance')
            supports = element.properties.get('support')
            default_start, default_end = (supports.get('start'), supports.get('end')) if isinstance(supports, dict) else (supports, None)
            for node, key, default in ((start, 'start_support', default_start), (end, 'end_support', default_end)):
                value = element.properties.get(key, default)
                if value is not None:
                    explicit_supports.setdefault(node.id, set()).add(Support(value))
            members[element.id] = _member(element, start, end, material_index, section_index, options.use_cracked_sections)
        except (ValueError, OverflowError) as exc:
            raise ValueError(f'Element {element.id}: {exc}') from exc

    for element in elements:
        if element.element_type not in {'footing', 'pile'}:
            continue
        x1, y1 = point(element.x1, element.y1)
        x2, y2 = point(element.x2, element.y2)
        locations = ((x1, y1), (x2, y2), (x1 / 2 + x2 / 2, y1 / 2 + y2 / 2))
        for node in nodes.values():
            if any(hypot(node.x_m - x, node.y_m - y) <= tolerance for x, y in locations):
                node.support = Support.FIXED

    overrides: dict[str, Support] = {}
    for override in options.support_overrides:
        if override.node_id not in nodes or override.node_id in overrides:
            raise ValueError(f'Unknown or duplicate support override: {override.node_id}')
        overrides[override.node_id] = override.support
    for node_id, supports_at_node in explicit_supports.items():
        if node_id in overrides:
            continue
        if len(supports_at_node) > 1:
            raise ValueError(f'Conflicting supports at {node_id}; supply a support override')
        nodes[node_id].support = next(iter(supports_at_node))
    for node_id, support in overrides.items():
        nodes[node_id].support = support

    case_index = {case.id: case for case in cases}
    analytical_loads = []
    warnings = []
    for load in loads if members else ():
        try:
            derived = _load(load, case_index[load.load_case_id], members, nodes, scale, tolerance, options.design_code)
            analytical_loads.append(derived)
            if derived.kind == 'nodal' and load.element_id is None and 'node_id' in load.position and 'x' not in load.position:
                warnings.append(
                    f'Load {load.id}: node_id {derived.node_id} is a positional binding and may shift if elements are deleted. '
                    'Use nodal x/y coordinates or an element endpoint instead.'
                )
        except ValueError as exc:
            raise ValueError(f'Load {load.id}: {exc}') from exc
    if options.include_self_weight:
        manually_weighted = {load.element_id for load in loads if load.load_type == 'self_weight'}
        for member in members.values():
            if member.element_id not in manually_weighted:
                analytical_loads.append(AnalyticalLoad(
                    category=Category.D, kind='distributed', element_id=member.element_id, x=0,
                    y=-member.density_kg_m3 * 9.80665 * member.area_m2 / 1000,
                ))

    notes = [
        '2D centerline frame: x/y are the stored endpoints; only coincident endpoints are connected. '
        'This does not infer elevations, connect member crossings, or convert slab/wall loads into tributary loads.',
        'Section dimensions are stored in metres, independently of coordinate_unit.',
    ]
    if options.design_code == DesignCode.ACI_318 and not any(load.category == Category.EV for load in analytical_loads):
        notes.append('ASCE 7-22: Ev = 0 because no vertical seismic load case was supplied.')
    if options.design_code == DesignCode.NSR_10:
        notes.append('In the NSR-10 subset, S is the input slot for the governing applicable roof live, hail or ponding action (B.2.4.2), not an NSR snow provision.')
    return AnalyticalModelPublic(project_id=project.id, document_revision=project.current_revision, coordinate_unit=unit,
                                 nodes=list(nodes.values()), members=list(members.values()), loads=analytical_loads,
                                 notes=notes, warnings=warnings)
