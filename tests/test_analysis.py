from math import pi, sqrt
from uuid import uuid4

import pytest
from conftest import _register

from app.schemas.analysis import AnalyticalMember
from app.services.structural.combinations import DesignCode
from app.services.structural.concrete_checks import check_member
from app.services.structural.solver import MemberResult, Station

PRESETS = {'material_ref': 'preset:concrete-28', 'section_ref': 'preset:rect-30x50'}


def created(response):
    assert response.status_code == 201, response.text
    return response.json()


def project_path(actor, name='Concrete verification'):
    project = created(actor.signed_post('/api/projects', json={'name': name}))
    return f"/api/projects/{project['id']}"


def element(actor, path, kind, end, properties, start=(0, 0), **refs):
    return created(actor.signed_post(f'{path}/elements', json={
        'element_type': kind, 'x1': start[0], 'y1': start[1], 'x2': end[0], 'y2': end[1],
        'length': 1, 'properties': properties, **refs,
    }))


def load(actor, path, member, category, magnitude, *, direction='-Y', kind='distributed', unit='kN/m', position=None):
    case = created(actor.signed_post(f'{path}/load-cases', json={'name': category, 'category': category}))
    return created(actor.signed_post(f'{path}/loads', json={
        'load_case_id': case['id'], 'element_id': member['id'] if member else None, 'magnitude': magnitude,
        'direction': direction, 'load_type': kind, 'unit': unit, 'position': position or {},
    }))


def run_beam_example(actor):
    path = project_path(actor, '6 m concrete beam — UDL and self weight')
    response = actor.signed_put(path, json={'design_settings': {'unit': 'cm'}})
    assert response.status_code == 200, response.text
    beam = element(actor, path, 'beam', (600, 0), {**PRESETS, 'start_support': 'pinned', 'end_support': 'roller'})
    live = load(actor, path, beam, 'live', 12)
    run = created(actor.signed_post(f'{path}/analysis/run', json={}))
    model = run['analytical_model']
    member = model['members'][0]
    assert model['coordinate_unit'] == 'cm'
    assert member['element_id'] == beam['id']
    assert member['length_m'] == 6
    assert member['area_m2'] == pytest.approx(0.15)
    assert member['gross_inertia_m4'] == pytest.approx(0.3 * 0.5**3 / 12)
    assert {item['load_id'] for item in model['loads']} == {live['id'], None}
    by_id = {item['combination']['id']: item for item in run['results']['combinations']}
    w_dead = 2400 * 9.80665 * 0.15 / 1000
    w_u = 1.2 * w_dead + 1.6 * 12
    ultimate = by_id['U2']
    reaction = w_u * 6 / 2
    moment = w_u * 6**2 / 8
    assert [item['fy_kn'] for item in ultimate['reactions'].values()] == pytest.approx([reaction, reaction])
    station = ultimate['members'][0]['extrema']['max_moment']
    assert station['x_m'] == pytest.approx(3)
    assert station['moment_knm'] == pytest.approx(moment)
    assert all(abs(x) < 1e-9 for x in ultimate['equilibrium_residual'].values())
    check = run['results']['concrete_checks'][0]
    flexure = check['details']['flexure']['positive']
    fc, fy, b, d = 28, 420, 300, 450
    a = d - sqrt(d*d - 2 * moment * 1e6 / (0.9 * 0.85 * fc * b))
    assert flexure['as_req_mm2'] == pytest.approx(0.85 * fc * a * b / fy)
    assert flexure['as_min_mm2'] == pytest.approx(450)
    assert check['details']['shear']['vc_kn'] == pytest.approx(0.17 * sqrt(fc) * b * d / 1000)
    service = check['details']['service_deflection']
    ei = 24870 * 1000 * (0.3 * 0.5**3 / 12)
    assert service['immediate_live_mm'] == pytest.approx(1000 * 5 * 12 * 6**4 / (384 * ei))
    assert service['immediate_total_mm'] == pytest.approx(1000 * 5 * (12 + w_dead) * 6**4 / (384 * ei))
    assert service['live_limit_mm'] == pytest.approx(6000 / 360)
    assert service['total_limit_checked'] is False
    assert check['passed'] is True
    return path, beam, run


def run_column_example(actor):
    path = project_path(actor, '3 m reinforced-concrete cantilever — wind and compression')
    material = created(actor.signed_post(f'{path}/materials', json={
        'name': 'Normalweight 28 MPa', 'category': 'concrete', 'properties': {'fc_mpa': 28},
    }))
    section = created(actor.signed_post(f'{path}/sections', json={
        'name': 'Tied 400 × 400 mm', 'shape': 'rectangular', 'material_id': material['id'],
        'dimensions': {'b': 0.4, 'h': 0.4}, 'properties': {
            'reinforcement_layers': [{'depth_mm': 50, 'area_mm2': 1000}, {'depth_mm': 350, 'area_mm2': 1000}],
        },
    }))
    column = element(actor, path, 'column', (0, 3), {}, section_id=section['id'])
    element(actor, path, 'footing', (0.5, 0), {}, start=(-0.5, 0))
    load(actor, path, column, 'dead', 120, kind='point', unit='kN', position={'endpoint': 'end'})
    load(actor, path, column, 'wind', 20, direction='+X', kind='point', unit='kN', position={'endpoint': 'end'})
    outcomes = {}
    for code, wind_factor in [('NSR-10', 1.6), ('ACI-318', 1.0)]:
        run = created(actor.signed_post(f'{path}/analysis/run', json={
            'include_self_weight': False, 'use_cracked_sections': True, 'design_code': code,
        }))
        model = run['analytical_model']
        member = model['members'][0]
        assert member['element_id'] == column['id']
        assert member['material_ref'] == material['id']
        assert member['ec_mpa'] == pytest.approx(4700 * sqrt(28))
        assert member['inertia_m4'] == pytest.approx(0.7 * 0.4**4 / 12)
        assert model['nodes'][0]['support'] == 'fixed'
        combination = next(result for result in run['results']['combinations'] if result['combination']['id'] == 'U4+')
        force = 20 * wind_factor
        assert combination['reactions']['N1'] == pytest.approx({'fx_kn': -force, 'fy_kn': 144, 'mz_knm': 3 * force})
        assert combination['displacements']['N2']['ux_m'] == pytest.approx(force*3**3/(3*member['ec_mpa']*1000*member['inertia_m4']))
        assert max(map(abs, combination['equilibrium_residual'].values())) < 1e-9
        check = run['results']['concrete_checks'][0]
        pm = check['details']['pm_interaction']
        assert pm['rho_g'] == pytest.approx(2000 / 160000)
        assert pm['phi_pn_max_kn'] == pytest.approx(0.65*0.80*(0.85*28*(160000-2000) + 2000*420)/1000)
        # Both signs give the same capacity with symmetric bars. At Pu=108 kN
        # the lower bar yields, the upper bar stays elastic and is in the block.
        assert pm['pu_kn'] == pytest.approx(108)
        assert abs(pm['mu_knm']) == pytest.approx(force * 3)
        a_coeff = 0.85 * 28 * 0.85 * 400
        b_coeff = (600 - 0.85*28 - 420)*1000 - 108_000/0.65
        c = (-b_coeff + sqrt(b_coeff**2 + 4*a_coeff*30_000_000)) / (2*a_coeff)
        compression = a_coeff*c
        top_bar = (600*(1-50/c) - 0.85*28)*1000
        moment_capacity = 0.65 * (compression*(200-0.85*c/2) + (top_bar + 420_000)*150) / 1e6
        assert pm['phi_mn_at_pu_knm'] == pytest.approx(moment_capacity)
        assert pm['pm_dcr'] == pytest.approx(force*3 / moment_capacity)
        assert check['passed'] is True
        outcomes[code] = run
    return path, outcomes


def test_beam_run_persists_derived_snapshot(registered):
    path, beam, run = run_beam_example(registered)
    run_id = run['id']
    listing = registered.client.get(f'{path}/analysis/runs')
    assert listing.status_code == 200
    assert listing.json()[0]['id'] == run_id
    assert 'analytical_model' not in listing.json()[0]
    response = registered.signed_put(f"{path}/elements/{beam['id']}", json={'x2': 500})
    assert response.status_code == 200, response.text
    live = registered.client.get(f'{path}/analysis/model?use_cracked_sections=true').json()['members'][0]
    assert live['length_m'] == 5
    assert live['inertia_m4'] == pytest.approx(0.35 * live['gross_inertia_m4'])
    assert registered.client.get(f'{path}/analysis/runs/{run_id}').json() == run
    another = project_path(registered)
    assert registered.client.get(f'{another}/analysis/runs/{run_id}').status_code == 404


@pytest.mark.parametrize('fixed_end', ['start', 'end'])
def test_cantilever_service_uses_free_tip_deflection(registered, fixed_end):
    path = project_path(registered)
    beam = element(registered, path, 'beam', (6, 0), {**PRESETS, f'{fixed_end}_support': 'fixed'})
    load(registered, path, beam, 'live', 12)
    run = created(registered.signed_post(f'{path}/analysis/run', json={'include_self_weight': False}))
    service = run['results']['concrete_checks'][0]['details']['service_deflection']
    ei = 24870 * 1000 * (0.3 * 0.5**3 / 12)
    tip_mm = 1000 * 12 * 6**4 / (8 * ei)
    assert service['immediate_live_mm'] == pytest.approx(tip_mm)
    assert service['immediate_total_mm'] == pytest.approx(tip_mm)
    assert service['live_dcr'] > 1


def test_column_wind_and_axial_hand_case(registered):
    run_column_example(registered)


def test_column_shear_and_transverse_reinforcement_govern_in_different_combinations():
    member = AnalyticalMember(
        element_id=uuid4(), element_type='column', start_node_id='N1', end_node_id='N2', length_m=3,
        shape='rectangular', b_m=0.4, h_m=0.4, area_m2=0.16, gross_inertia_m4=0.4**4/12,
        inertia_m4=0.4**4/12, fc_mpa=28, ec_mpa=24870, density_kg_m3=2400, fy_mpa=420,
        fyt_mpa=420, effective_depth_mm=360, reinforcement_layers=[], material_ref='concrete', section_ref='rect',
    )
    combinations = {}
    for combination, axial, shear in (('high compression', -1500, 260), ('low compression', 1, 180)):
        station = Station(0, 'right', axial, shear, 0, 0, 0)
        combinations[combination] = MemberResult(member.element_id, {}, {'max_shear': station, 'max_tension': station}, [station])
    result = check_member(DesignCode.NSR_10, member, combinations, None, None)['details']['shear']
    assert result['combination'] == 'high compression'
    assert result['reinforcement_combination'] == result['vs_req_combination'] == 'low compression'
    assert result['vs_req_kn'] == pytest.approx(180 / 0.75)
    assert result['av_over_s_req_mm2_per_mm'] == pytest.approx(180 / 0.75 * 1000 / (420 * 360))


def test_exact_off_center_point_on_inclined_member(registered):
    path = project_path(registered)
    beam = element(registered, path, 'beam', (4, 3), {**PRESETS, 'start_support': 'pinned', 'end_support': 'roller'})
    load(registered, path, beam, 'live', 10, kind='point', unit='kN', position={'a_m': 2})
    run = created(registered.signed_post(f'{path}/analysis/run', json={'include_self_weight': False}))
    result = next(item for item in run['results']['combinations'] if item['combination']['id'] == 'S-L')
    assert result['reactions']['N1']['fy_kn'] == pytest.approx(6)
    assert result['reactions']['N2']['fy_kn'] == pytest.approx(4)
    along = result['members'][0]
    assert along['extrema']['max_moment']['moment_knm'] == pytest.approx(0.8 * 10 * 2 * 3 / 5)
    stations = [station for station in along['critical_stations'] if station['x_m'] == 2]
    assert [station['shear_kn'] for station in stations] == pytest.approx([4.8, -3.2])
    assert max(map(abs, result['equilibrium_residual'].values())) < 1e-9


def test_nodal_load_coordinates_survive_node_renumbering(registered):
    path = project_path(registered)
    first_id, second_id = sorted((uuid4(), uuid4()))
    first = element(registered, path, 'beam', (200, 0), PRESETS, id=str(first_id))
    element(registered, path, 'beam', (600, 0), {**PRESETS, 'start_support': 'fixed'}, start=(400, 0), id=str(second_id))
    coordinates = load(registered, path, None, 'live', 10, kind='point', unit='kN', position={'x': 600.5, 'y': 0})
    sequential = load(registered, path, None, 'live', 5, kind='point', unit='kN', position={'node_id': 'N2'})
    model_url = f'{path}/analysis/model?coordinate_unit=cm'
    before = registered.client.get(model_url).json()
    assert {item['load_id']: item['node_id'] for item in before['loads'] if item['load_id']} == {
        coordinates['id']: 'N4', sequential['id']: 'N2',
    }
    assert len(before['warnings']) == 1
    assert sequential['id'] in before['warnings'][0] and 'may shift' in before['warnings'][0]
    assert registered.signed_delete(f"{path}/elements/{first['id']}").status_code == 204
    after = registered.client.get(model_url).json()
    assert {item['node_id'] for item in after['loads'] if item['load_id']} == {'N2'}
    run = created(registered.signed_post(f'{path}/analysis/run', json={'coordinate_unit': 'cm', 'include_self_weight': False}))
    assert run['analytical_model']['warnings'] == after['warnings']
    service = next(item for item in run['results']['combinations'] if item['combination']['id'] == 'S-L')
    assert service['reactions']['N1']['fy_kn'] == pytest.approx(15)
    load(registered, path, None, 'live', 10, kind='point', unit='kN', position={'x': 610, 'y': 0})
    response = registered.client.get(model_url)
    assert response.status_code == 422 and 'within the merge tolerance' in response.json()['detail']


def test_circular_members_merge_and_apply_override(registered):
    path = project_path(registered)
    props = {**PRESETS, 'section_ref': 'preset:circle-30'}
    column_id, beam_id = sorted((uuid4(), uuid4()))
    column = element(registered, path, 'column', (0, 3), props, id=str(column_id))
    beam = element(registered, path, 'beam', (4, 3), props, start=(0.007, 3), id=str(beam_id))
    run = created(registered.signed_post(f'{path}/analysis/run', json={
        'support_overrides': [{'node_id': 'N1', 'support': 'fixed'}],
    }))
    assert run['summary']['node_count'] == 3
    members = {item['element_id']: item for item in run['analytical_model']['members']}
    assert members[column['id']]['end_node_id'] == members[beam['id']]['start_node_id']
    assert members[beam['id']]['area_m2'] == pytest.approx(pi * 0.3**2 / 4)
    assert members[beam['id']]['inertia_m4'] == pytest.approx(pi * 0.3**4 / 64)
    assert run['summary']['passed'] is False  # no column reinforcement input


@pytest.mark.parametrize('design_code', ['NSR-10', 'ACI-318'])
def test_lightweight_material_modulus_and_shear_factor(registered, design_code):
    path = project_path(registered)
    properties = {'fc_mpa': 28, 'density_kg_m3': 1800}
    material = created(registered.signed_post(f'{path}/materials', json={
        'name': 'Lightweight concrete', 'category': 'concrete', 'properties': properties,
    }))
    beam = element(registered, path, 'beam', (6, 0), {**PRESETS, 'start_support': 'pinned', 'end_support': 'roller'}, material_id=material['id'])
    load(registered, path, beam, 'live', 12)
    run = created(registered.signed_post(f'{path}/analysis/run', json={'design_code': design_code, 'include_self_weight': False}))
    member = run['analytical_model']['members'][0]
    assert member['ec_mpa'] == pytest.approx(0.043 * 1800**1.5 * sqrt(28))
    assert member['lambda_factor'] == 0.75
    shear = run['results']['concrete_checks'][0]['details']['shear']
    assert shear['vc_kn'] == pytest.approx(0.17 * 0.75 * sqrt(28) * 300 * 450 / 1000)

    response = registered.signed_put(f"{path}/materials/{material['id']}", json={
        'properties': {**properties, 'elastic_modulus_mpa': 20000, 'lambda_factor': 0.85},
    })
    assert response.status_code == 200, response.text
    model = registered.client.get(f'{path}/analysis/model').json()['members'][0]
    assert model['ec_mpa'] == 20000
    assert model['lambda_factor'] == 0.85


def test_combinations_are_code_specific(registered):
    path = project_path(registered)
    nsr_response = registered.client.get(f'{path}/analysis/combinations')
    aci_response = registered.client.get(f'{path}/analysis/combinations?design_code=ACI-318')
    assert nsr_response.status_code == aci_response.status_code == 200
    nsr = {item['id']: item['factors'] for item in nsr_response.json()}
    aci = {item['id']: item['factors'] for item in aci_response.json()}
    assert nsr['U4+'] == {'D': 1.2, 'L': 1, 'W': 1.6, 'S': 0.5}
    assert nsr['U6-'] == {'D': 0.9, 'W': -1.6}
    assert nsr['U5-'] == {'D': 1.2, 'L': 1, 'E': -1}
    assert aci['U2'] == {'D': 1.2, 'L': 1.6, 'S': 0.3}
    assert aci['U3'] == {'D': 1.2, 'S': 1.0, 'L': 1.0}
    assert aci['U6-'] == {'D': 1.2, 'L': 1, 'E': -1, 'Ev': 1, 'S': 0.15}
    assert aci['U7+'] == {'D': 0.9, 'E': 1, 'Ev': -1}


def test_empty_singular_and_unsupported_runs_are_not_persisted(registered):
    path = project_path(registered)
    empty = registered.client.get(f'{path}/analysis/model')
    assert empty.status_code == 200 and empty.json()['members'] == []
    error = registered.signed_post(f'{path}/analysis/run', json={})
    assert error.status_code == 422 and 'No supported frame members' in error.json()['detail']
    element(registered, path, 'beam', (6, 0), PRESETS)
    error = registered.signed_post(f'{path}/analysis/run', json={})
    assert error.status_code == 422 and 'Unstable' in error.json()['detail']
    steel = created(registered.signed_post(f'{path}/materials', json={'name': 'Steel', 'category': 'steel'}))
    element(registered, path, 'beam', (9, 0), PRESETS, start=(6, 0), material_id=steel['id'])
    error = registered.client.get(f'{path}/analysis/model')
    assert error.status_code == 422 and 'Concrete-only' in error.json()['detail']
    assert registered.client.get(f'{path}/analysis/runs').json() == []


def test_analysis_role_and_device_proof(registered, make_client):
    path = project_path(registered)
    invited = _register(make_client())
    team = created(registered.signed_post('/api/teams', json={'name': 'Review team'}))
    team_path = f"/api/teams/{team['id']}"
    created(registered.signed_post(f'{team_path}/projects', json={'project_id': path.rsplit('/', 1)[-1]}))
    assert invited.client.get(f'{path}/analysis/model').status_code == 404
    created_token = created(registered.signed_post(f'{team_path}/invites', json={'role': 'viewer'}))
    accepted = invited.signed_post('/api/teams/invites/accept', json={'token': created_token['token']})
    assert accepted.status_code == 200, accepted.text
    for read in ('model', 'combinations', 'runs'):
        assert invited.client.get(f'{path}/analysis/{read}').status_code == 200
    assert invited.client.get(f'{path}/analysis/runs/{uuid4()}').status_code == 404
    assert invited.signed_post(f'{path}/analysis/run', json={}).status_code == 403
    assert registered.client.post(f'{path}/analysis/run', json={}).status_code == 401
