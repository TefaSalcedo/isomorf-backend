"""Load case and element load endpoints."""

import uuid

import pytest
from conftest import _register


@pytest.fixture()
def project(registered):
    response = registered.signed_post('/api/projects', json={'name': 'Loads project'})
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture()
def load_case(registered, project):
    response = registered.signed_post(f"/api/projects/{project['id']}/load-cases", json={'name': 'Dead', 'category': 'permanent'})
    assert response.status_code == 201, response.text
    return response.json()


def _load_payload(load_case, **overrides):
    return {'load_case_id': load_case['id'], 'load_type': 'distributed', 'magnitude': 25.5, 'unit': 'kN/m', 'direction': '-Y', 'position': {}, **overrides}


class TestLoadCases:
    def test_create_and_list(self, registered, project):
        created = registered.signed_post(f"/api/projects/{project['id']}/load-cases", json={'name': 'Live'})
        assert created.status_code == 201
        assert created.json()['category'] == 'service'

        response = registered.client.get(f"/api/projects/{project['id']}/load-cases")
        assert response.status_code == 200
        assert [item['name'] for item in response.json()] == ['Live']

    def test_requires_device_proof(self, registered, project):
        assert registered.client.post(f"/api/projects/{project['id']}/load-cases", json={'name': 'x'}).status_code == 401

    def test_update_and_delete_with_linked_load(self, registered, project, load_case):
        project_path = f"/api/projects/{project['id']}"
        case_path = f"{project_path}/load-cases/{load_case['id']}"
        document = registered.signed_put(
            f'{project_path}/document',
            json={'elements': [{'element_type': 'slab', 'x1': 0, 'y1': 0, 'x2': 500, 'y2': 0, 'length': 500}]},
        )
        assert document.status_code == 200, document.text
        element_id = document.json()['elements'][0]['id']
        load = registered.signed_post(f'{project_path}/loads', json=_load_payload(load_case, load_type='surface', element_id=element_id))
        assert load.status_code == 201, load.text

        assert registered.signed_put(case_path, json={'name': ''}).status_code == 422
        assert registered.signed_put(case_path, json={}).json() == load_case
        updated = registered.signed_put(case_path, json={'name': '  New name  ', 'category': 'live'})
        assert updated.status_code == 200, updated.text
        assert updated.json()['name'] == 'New name'
        assert updated.json()['category'] == 'live'
        assert registered.client.get(f'{project_path}/load-cases').json() == [updated.json()]

        assert registered.signed_delete(case_path).status_code == 204
        assert registered.client.get(f'{project_path}/load-cases').json() == []
        assert registered.client.get(f'{project_path}/loads').json() == []
        assert registered.signed_put(case_path, json={}).status_code == 404
        assert registered.signed_delete(case_path).status_code == 404

    def test_cannot_change_case_from_another_project(self, registered, project, load_case):
        other_project = registered.signed_post('/api/projects', json={'name': 'Other'}).json()
        path = f"/api/projects/{other_project['id']}/load-cases/{load_case['id']}"
        assert registered.signed_put(path, json={'name': 'Updated'}).status_code == 404
        assert registered.signed_delete(path).status_code == 404
        assert registered.client.get(f"/api/projects/{project['id']}/load-cases").json() == [load_case]

    def test_other_users_project_returns_404(self, make_client):
        owner = _register(make_client())
        intruder = _register(make_client())
        owner_project = owner.signed_post('/api/projects', json={'name': 'P'}).json()
        response = intruder.signed_post(f"/api/projects/{owner_project['id']}/load-cases", json={'name': 'x'})
        assert response.status_code == 404


class TestLoads:
    @pytest.mark.parametrize(
        ('load_type', 'position', 'invalid'),
        [
            ('surface', {'distribution': 'area', 'patch_polygon': [{'x': 0, 'y': 0}, {'x': 300, 'y': 0}, {'x': 0, 'y': 200}], 'gradient': {'x': 0.25},
                         'direction_mode': 'normal'}, {'distribution': 'volume'}),
            ('seismic', {'method': 'modal_spectral', 'direction_axis': 'X+0.3Y', 'accidental_eccentricity': 0.05}, {'accidental_eccentricity': 0.51}),
            ('wind', {'basic_wind_speed_ms': 40, 'exposure_category': 'C', 'pressure_zone': 'roof_suction', 'cp': -0.8}, {'basic_wind_speed_ms': 0}),
            ('earth_pressure', {'pressure_state': 'active', 'k_coefficient': 0.33, 'soil_unit_weight': 18, 'retained_height': 3}, {'retained_height': -1}),
            ('superimposed_dead', {'distribution': 'line', 'w_start': 2, 'w_end': 3, 'projection': 'projected'}, {'projection': 'invalid'}),
            ('roof_live', {'distribution': 'area', 'direction_mode': 'gravity'}, {'direction_mode': 'local'}),
            ('hail', {'distribution': 'point', 'fz': -5, 'coord_system': 'local'}, {'coord_system': 'invalid'}),
        ],
    )
    def test_extended_load_crud(self, registered, project, load_case, load_type, position, invalid):
        path = f"/api/projects/{project['id']}/loads"
        position = {**position, 'legacy': None}
        payload = _load_payload(load_case, load_type=load_type, position=position)
        rejected = registered.signed_post(path, json={**payload, 'position': {**position, **invalid}})
        assert rejected.status_code == 422, rejected.text
        assert rejected.json()['detail'][0]['loc'] == ['body', 'position', next(iter(invalid))]

        created = registered.signed_post(path, json=payload)
        assert created.status_code == 201, created.text
        load = created.json()
        assert load['position'] == position
        assert load['load_type'] == load_type
        load_path = f"{path}/{load['id']}"

        rejected = registered.signed_put(load_path, json={'position': {**position, **invalid}})
        assert rejected.status_code == 422, rejected.text
        assert rejected.json()['detail'][0]['loc'] == ['body', 'position', next(iter(invalid))]
        assert registered.client.get(path).json() == [load]

        replacement = {**position, 'legacy': {'label': 'edited'}}
        updated = registered.signed_put(load_path, json={'position': replacement})
        assert updated.status_code == 200, updated.text
        assert updated.json()['position'] == replacement
        assert registered.client.get(path).json() == [updated.json()]
        cleared = registered.signed_put(load_path, json={'position': {}})
        assert cleared.status_code == 200, cleared.text
        assert cleared.json()['position'] == {}
        assert registered.signed_delete(load_path).status_code == 204
        assert registered.client.get(path).json() == []

    def test_create_list_update_delete(self, registered, project, load_case):
        element = registered.signed_post(
            f"/api/projects/{project['id']}/elements",
            json={'element_type': 'beam', 'x1': 0, 'y1': 0, 'x2': 500, 'y2': 0, 'length': 500, 'rotation': 0, 'properties': {}},
        ).json()

        created = registered.signed_post(
            f"/api/projects/{project['id']}/loads",
            json=_load_payload(load_case, element_id=element['id']),
        )
        assert created.status_code == 201, created.text
        load = created.json()
        assert load['element_id'] == element['id']
        assert load['load_type'] == 'distributed'

        loads = registered.client.get(f"/api/projects/{project['id']}/loads").json()
        assert len(loads) == 1

        updated = registered.signed_put(
            f"/api/projects/{project['id']}/loads/{load['id']}",
            json={'magnitude': 30.0},
        )
        assert updated.status_code == 200
        assert updated.json()['magnitude'] == 30.0

        assert registered.signed_delete(f"/api/projects/{project['id']}/loads/{load['id']}").status_code == 204
        assert registered.client.get(f"/api/projects/{project['id']}/loads").json() == []

    @pytest.mark.parametrize('field', ['load_type', 'magnitude', 'unit', 'direction', 'position'])
    def test_update_rejects_null_for_required_fields(self, registered, project, load_case, field):
        path = f"/api/projects/{project['id']}/loads"
        created = registered.signed_post(path, json=_load_payload(load_case))
        assert created.status_code == 201, created.text

        response = registered.signed_put(f"{path}/{created.json()['id']}", json={field: None})
        assert response.status_code == 422, response.text
        assert response.json()['detail'][0]['loc'] == ['body', field]
        assert registered.client.get(path).json() == [created.json()]

    def test_update_can_clear_element_link(self, registered, project, load_case):
        project_path = f"/api/projects/{project['id']}"
        element = registered.signed_post(
            f'{project_path}/elements',
            json={'element_type': 'beam', 'x1': 0, 'y1': 0, 'x2': 500, 'y2': 0, 'length': 500, 'rotation': 0, 'properties': {}},
        )
        assert element.status_code == 201, element.text
        created = registered.signed_post(f'{project_path}/loads', json=_load_payload(load_case, element_id=element.json()['id']))
        assert created.status_code == 201, created.text

        response = registered.signed_put(f"{project_path}/loads/{created.json()['id']}", json={'element_id': None})
        assert response.status_code == 200, response.text
        assert response.json() == {**created.json(), 'element_id': None}

    def test_load_case_from_other_project_returns_404(self, registered, project):
        other_project = registered.signed_post('/api/projects', json={'name': 'Other'}).json()
        other_case = registered.signed_post(f"/api/projects/{other_project['id']}/load-cases", json={'name': 'Dead'}).json()

        response = registered.signed_post(f"/api/projects/{project['id']}/loads", json=_load_payload(other_case))
        assert response.status_code == 404

    def test_element_from_other_project_returns_400(self, registered, project, load_case):
        other_project = registered.signed_post('/api/projects', json={'name': 'Other'}).json()
        element = registered.signed_post(
            f"/api/projects/{other_project['id']}/elements",
            json={'element_type': 'wall', 'x1': 0, 'y1': 0, 'x2': 100, 'y2': 0, 'length': 100, 'rotation': 0, 'properties': {}},
        ).json()

        response = registered.signed_post(
            f"/api/projects/{project['id']}/loads",
            json=_load_payload(load_case, element_id=element['id']),
        )
        assert response.status_code == 400
        assert response.json()['detail'] == 'Element does not belong to project'

    def test_unknown_load_returns_404(self, registered, project):
        assert registered.signed_put(f"/api/projects/{project['id']}/loads/{uuid.uuid4()}", json={'magnitude': 1}).status_code == 404
        assert registered.signed_delete(f"/api/projects/{project['id']}/loads/{uuid.uuid4()}").status_code == 404
