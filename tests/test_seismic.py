from uuid import UUID

import pytest
from conftest import _register

from app.data.seismic_catalog import seismic_catalog
from app.models.project import Project
from app.schemas.seismic import SeismicDesignConfig
from app.services.structural.seismic import _effective_r, evaluate_seismic


def _evaluate(**values):
    return evaluate_seismic(SeismicDesignConfig(**values))


def _blocks(result):
    return {error.code for error in result.guardrails.blocking_errors}


def test_nsr_catalog():
    catalog = seismic_catalog()
    assert len(catalog.cities) == 18
    assert len(catalog.regions) == 10
    assert [region.seismic_zone for region in catalog.regions] == ['Baja'] * 2 + ['Intermedia'] * 2 + ['Alta'] * 6
    cities = {city.city: city for city in catalog.cities}
    assert (cities['Bogotá D.C.'].aa, cities['Bogotá D.C.'].av) == (0.15, 0.20)
    assert (cities['Cúcuta'].av, cities['Cúcuta'].seismic_zone) == (0.25, 'Alta')
    assert '0,30' in cities['Cúcuta'].note
    assert '0,25' in cities['Villavicencio'].note
    assert '0,20' in cities['Montería'].note
    assert catalog.soil_profiles[-1].requires_site_study
    assert 'F' not in catalog.fa and 'F' not in catalog.fv
    assert {warning.code for warning in _evaluate(city='Cúcuta').guardrails.warnings} >= {'CUCUTA_AV_SOURCE_DIFFERS'}
    systems = {(row.structural_system, row.dissipation_capacity): row for row in catalog.nsr_systems}
    assert systems['combined', 'DMI'].r0 == 2.5
    assert systems['combined', 'DES'].r0 == 7.0
    assert systems['combined', 'DES'].height_limits_m == {'Alta': 72}
    assert systems['dual', 'DMO'].r0 == 6.0
    assert systems['dual', 'DES'].r0 == 8.0


def test_nsr_spectrum_and_interpolation():
    result = _evaluate()
    assert (result.fa, result.fv) == pytest.approx((1.5, 2.0))
    assert result.seismic_zone == 'Intermedia'
    assert result.r0 == result.r_effective == 5
    assert not result.guardrails.is_blocked
    curve = result.spectrum
    assert curve.available
    assert curve.t0 == pytest.approx(0.1 * 0.2 * 2 / (0.15 * 1.5))
    assert curve.tc_or_ts == pytest.approx(0.48 * 0.2 * 2 / (0.15 * 1.5))
    assert curve.tl == pytest.approx(4.8)
    periods = [point.t for point in curve.points]
    assert periods == sorted(set(periods))
    assert {0, curve.t0, curve.tc_or_ts, curve.tl} <= set(periods)
    assert 40 <= len(periods) <= 60
    for point in curve.points:
        if point.t <= curve.tc_or_ts:
            expected = 2.5 * 0.15 * 1.5
        elif point.t <= curve.tl:
            expected = 1.2 * 0.2 * 2 / point.t
        else:
            expected = 1.2 * 0.2 * 2 * curve.tl / point.t**2
        assert point.sa == pytest.approx(expected)
    assert (_evaluate(aa=0.05).fa, _evaluate(av=0.50).fv) == pytest.approx((1.6, 1.5))


def test_nsr_irregularities_redundancy_and_r_floor():
    result = _evaluate(plan_irregularities=['1aP', '1bP'], height_irregularities=['1aA', '5bA'], non_redundant=True)
    assert (result.phi_p, result.phi_a, result.phi_r, result.r_effective) == pytest.approx((0.8, 0.8, 0.75, 2.4))
    assert _evaluate(aa=0.1, av=0.1, non_redundant=True).phi_r == 1.0
    assert _evaluate(dissipation_capacity='DMI', non_redundant=True).phi_r == 1.0
    assert _effective_r(2.0, 0.8, 0.8, 0.75) == (1.0, True)


@pytest.mark.parametrize(('values', 'code'), [
    ({'aa': 0.25}, 'ZONE_DISSIPATION_NOT_ALLOWED'),
    ({'dissipation_capacity': 'DMI'}, 'ZONE_DISSIPATION_NOT_ALLOWED'),
    ({'soil_profile': 'F', 'fa_override': 1.4}, 'SITE_STUDY_REQUIRED'),
    ({'fc_mpa': 20.9}, 'CONCRETE_STRENGTH_BELOW_MINIMUM'),
    ({'fc_mpa': 20.9, 'dissipation_capacity': 'DES'}, 'CONCRETE_STRENGTH_BELOW_MINIMUM'),
    ({'structural_system': 'dual', 'dissipation_capacity': 'DMI'}, 'UNSUPPORTED_SYSTEM_COMBINATION'),
    ({'aa': 0.05, 'av': 0.5}, 'INVALID_PERIOD_ORDER'),
])
def test_nsr_guardrails(values, code):
    result = _evaluate(**values)
    assert result.guardrails.is_blocked
    assert code in _blocks(result)


def test_nsr_f_uses_both_site_overrides():
    result = _evaluate(soil_profile='F', fa_override=1.4)
    assert (result.fa, result.fv, result.spectrum.available, result.spectrum.points) == (None, None, False, [])
    result = _evaluate(soil_profile='F', fa_override=1.4, fv_override=2.1, use_group='II')
    assert not result.guardrails.is_blocked
    assert (result.fa, result.fv) == (1.4, 2.1)
    assert result.spectrum.available
    assert result.importance_factor == 1.1
    assert result.dual_mapping.importance_factor_delta == -0.1


def test_asce_spectrum_and_mapping():
    result = _evaluate(design_code='ASCE 7 / ACI 318', sds=0.6, sd1=0.72, tl_asce=4.0, site_class='CD')
    assert not result.guardrails.is_blocked
    assert (result.r0, result.r_effective, result.omega_0, result.cd) == (5.0, 5.0, 3.0, 4.5)
    assert result.seismic_zone is None and result.sdc == 'C'
    assert result.importance_factor == 1.0
    assert result.dual_mapping.model_dump() == {
        'equivalent_code': 'NSR-10',
        'use_group_or_risk_category': 'II',
        'soil_or_site_class': 'D',
        'dissipation_or_frame_class': 'DMO',
        'importance_factor_delta': 0.1,
    }
    assert {warning.code for warning in result.guardrails.warnings} == {'IMPORTANCE_FACTOR_DIFFERS', 'DRIFT_METHODOLOGY', 'ASCE_HAZARD_SOURCE_REQUIRED'}
    curve = result.spectrum
    assert curve.available
    assert (curve.t0, curve.tc_or_ts, curve.tl) == pytest.approx((0.24, 1.2, 4.0))
    assert curve.points[0].sa == pytest.approx(0.4 * 0.6)
    for point in curve.points:
        if point.t < curve.t0:
            expected = 0.6 * (0.4 + 0.6 * point.t / curve.t0)
        elif point.t <= curve.tc_or_ts:
            expected = 0.6
        elif point.t <= curve.tl:
            expected = 0.72 / point.t
        else:
            expected = 0.72 * curve.tl / point.t**2
        assert point.sa == pytest.approx(expected)


@pytest.mark.parametrize(('values', 'code'), [
    ({'asce_frame_class': 'OMF', 'sdc': 'C'}, 'SDC_SYSTEM_NOT_ALLOWED'),
    ({'asce_frame_class': 'IMF', 'sdc': 'D'}, 'SDC_SYSTEM_NOT_ALLOWED'),
    ({'asce_frame_class': 'SMF', 'fc_mpa': 20}, 'CONCRETE_STRENGTH_BELOW_MINIMUM'),
    ({'structural_system': 'combined'}, 'UNSUPPORTED_SYSTEM_COMBINATION'),
    ({'structural_system': 'bearing_wall'}, 'UNSUPPORTED_SYSTEM_COMBINATION'),
    ({'site_class': 'F'}, 'SITE_STUDY_REQUIRED'),
    ({'sds': None}, 'ASCE_SPECTRAL_INPUTS_REQUIRED'),
    ({'tl_asce': 0.1}, 'INVALID_PERIOD_ORDER'),
    ({'sds': 5e-324, 'sd1': 5.0}, 'INVALID_SPECTRAL_PERIODS'),
])
def test_asce_guardrails(values, code):
    result = _evaluate(design_code='ASCE 7 / ACI 318', **values)
    assert result.guardrails.is_blocked
    assert code in _blocks(result)
    if code not in {'SDC_SYSTEM_NOT_ALLOWED', 'CONCRETE_STRENGTH_BELOW_MINIMUM', 'UNSUPPORTED_SYSTEM_COMBINATION'}:
        assert not result.spectrum.available
        assert result.spectrum.points == []


def test_catalog_and_evaluate_endpoints(registered, make_client):
    catalog = registered.client.get('/api/seismic/catalog')
    assert catalog.status_code == 200, catalog.text
    assert len(catalog.json()['cities']) == 18
    result = registered.client.post('/api/seismic/evaluate', json={'soil_profile': 'F'})
    assert result.status_code == 200, result.text
    assert result.json()['evaluation']['guardrails']['blocking_errors'][0]['code'] == 'SITE_STUDY_REQUIRED'
    assert registered.client.post('/api/seismic/evaluate', json={'aa': 0.51}).status_code == 422
    anonymous = make_client()
    assert anonymous.get('/api/seismic/catalog').status_code == 401
    assert anonymous.post('/api/seismic/evaluate', json={}).status_code == 401


def test_project_seismic_write_read_and_history(registered, make_client):
    project = registered.signed_post('/api/projects', json={'name': 'Dual seismic'}).json()
    path = f"/api/projects/{project['id']}"
    seismic_path = f'{path}/seismic'
    initial = registered.client.get(seismic_path)
    assert initial.status_code == 200
    assert initial.json()['config']['design_code'] == 'NSR-10'
    assert registered.client.get(path).json()['design_settings'] == {}
    assert registered.signed_put(path, json={'design_settings': {'unit': 'm'}}).status_code == 200
    history_before = registered.client.get(f'{path}/history').json()
    payload = {'design_code': 'ASCE 7 / ACI 318', 'sdc': 'D', 'asce_frame_class': 'SMF'}
    assert registered.client.put(seismic_path, json=payload).status_code == 401
    saved = registered.signed_put(seismic_path, json=payload)
    assert saved.status_code == 200, saved.text
    assert not saved.json()['evaluation']['guardrails']['is_blocked']
    assert registered.client.get(f"/api/projects/{project['public_id']}/seismic").json() == saved.json()
    assert _register(make_client()).client.get(seismic_path).status_code == 404
    settings = registered.client.get(path).json()['design_settings']
    assert settings == {'unit': 'm', 'building_code': 'ASCE 7 / ACI 318', 'seismic_zone': 'D', 'seismic': saved.json()['config']}
    assert registered.client.get(f'{path}/history').json() == history_before
    assert registered.signed_post(f'{path}/history/undo').status_code == 409
    assert registered.client.get(path).json()['design_settings'] == settings


def test_project_and_document_settings_keep_seismic_consistent(registered):
    project = registered.signed_post('/api/projects', json={'name': 'Settings'}).json()
    path = f"/api/projects/{project['id']}"
    response = registered.signed_put(path, json={'design_settings': {'seismic': {'aa': 0.35}, 'building_code': 'legacy'}})
    assert response.status_code == 200, response.text
    config = registered.client.get(f'{path}/seismic').json()
    assert config['config']['aa'] == 0.35
    assert config['evaluation']['guardrails']['is_blocked']
    assert response.json()['design_settings']['seismic_zone'] == 'Alta'
    document = registered.signed_put(f'{path}/document', json={'elements': [], 'design_settings': {'unit': 'm', 'seismic_zone': 'legacy'}})
    assert document.status_code == 200, document.text
    settings = document.json()['design_settings']
    assert (settings['seismic_zone'], settings['building_code'], settings['seismic']) == ('Alta', 'NSR-10', config['config'])
    cleared = registered.signed_put(path, json={'design_settings': {'seismic': None}})
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()['design_settings'] == {}


@pytest.mark.parametrize('legacy_settings', [None, ['legacy']])
@pytest.mark.parametrize('write_via_project', [False, True])
def test_legacy_project_settings_fall_back_to_an_empty_dict(registered, db_session, legacy_settings, write_via_project):
    created = registered.signed_post('/api/projects', json={'name': 'Legacy settings'}).json()
    project = db_session.get(Project, UUID(created['id']))
    project.design_settings = legacy_settings
    db_session.commit()
    assert project.design_settings == legacy_settings

    path = f"/api/projects/{created['id']}"
    seismic_path = f'{path}/seismic'
    initial = registered.client.get(seismic_path)
    assert initial.status_code == 200, initial.text
    assert initial.json()['config']['aa'] == 0.15

    config = {'aa': 0.20}
    if write_via_project:
        saved = registered.signed_put(path, json={'design_settings': {'seismic': config}})
    else:
        saved = registered.signed_put(seismic_path, json=config)
    assert saved.status_code == 200, saved.text
    assert registered.client.get(path).json()['design_settings']['seismic']['aa'] == 0.20
