from uuid import uuid4

import pytest
from conftest import _register

TRIANGLE = [{'x': 0, 'y': 0}, {'x': 300, 'y': 0}, {'x': 0, 'y': 300}]
HOLE = [{'x': 20, 'y': 20}, {'x': 20, 'y': 40}, {'x': 40, 'y': 20}]


def _element(element_type, properties, *, closed=False):
    return {
        'element_type': element_type,
        'x1': 0,
        'y1': 0,
        'x2': 0 if closed else 300,
        'y2': 0,
        'length': 300,
        'properties': properties,
    }


@pytest.fixture()
def project_path(registered):
    response = registered.signed_post('/api/projects', json={'name': 'Architectural geometry'})
    assert response.status_code == 201, response.text
    return f"/api/projects/{response.json()['id']}"


@pytest.mark.parametrize(('element_type', 'properties', 'closed'), [
    ('circle', {'center': {'x': 20, 'y': 30}, 'radius': 25, 'discretization': {'max_sagitta_mm': 6}}, False),
    ('arc', {'center': {'x': 0, 'y': 0}, 'radius': 50, 'start_angle_rad': 0.2, 'sweep_angle_rad': -1, 'through_point': TRIANGLE[0]}, False),
    ('polyline', {'points': [{**TRIANGLE[0], 'bulge': 0.2}, *TRIANGLE[1:]], 'closed': True}, True),
    ('spline', {'curve_type': 'bezier', 'degree': 2, 'control_points': TRIANGLE}, True),
    ('spline', {'curve_type': 'nurbs', 'degree': 2, 'control_points': TRIANGLE, 'weights': [1, 2, 1], 'knots': [0, 0, 0, 1, 1, 1]}, True),
    ('polygon', {'outer_ring': TRIANGLE, 'inner_rings': [HOLE],
                 'plane_3d': {'origin': {'x': 0, 'y': 0}, 'normal': {'x': 0, 'y': 0, 'z': 1}}}, True),
])
def test_geometry_create_update_and_read(registered, project_path, element_type, properties, closed):
    path = f'{project_path}/elements'
    response = registered.signed_post(path, json=_element(element_type, properties, closed=closed))
    assert response.status_code == 201, response.text
    created = response.json()
    assert created['properties'] == properties
    updated = {**properties, 'level_id': str(uuid4()), 'axis_id': 'A', 'legacy_metadata': {'visible': True}}
    response = registered.signed_put(f"{path}/{created['id']}", json={'properties': updated})
    assert response.status_code == 200, response.text
    assert registered.client.get(path).json()[0]['properties'] == updated


@pytest.mark.parametrize(('element_type', 'properties'), [
    ('circle', {'radius': 0}),
    ('arc', {'discretization': {'min_segment_length_mm': 49}}),
    ('spline', {'control_points': TRIANGLE, 'weights': [1, 2]}),
    ('spline', {'control_points': TRIANGLE, 'weights': [1, 0, 2]}),
    ('polygon', {'inner_rings': [HOLE[:2]]}),
])
def test_invalid_geometry_on_create_and_update(registered, project_path, element_type, properties):
    path = f'{project_path}/elements'
    assert registered.signed_post(path, json=_element(element_type, properties)).status_code == 422
    created = registered.signed_post(path, json=_element(element_type, {}))
    assert created.status_code == 201, created.text
    assert created.json()['properties'] == {}
    assert registered.signed_put(f"{path}/{created.json()['id']}", json={'properties': properties}).status_code == 422


@pytest.mark.parametrize(('element_type', 'host_type'), [('door', 'wall'), ('window', 'wall'), ('opening', 'slab')])
def test_opening_host_validation(registered, project_path, element_type, host_type):
    path = f'{project_path}/elements'
    foreign = registered.signed_post('/api/projects', json={'name': 'Other project'}).json()
    foreign_wall = registered.signed_post(f"/api/projects/{foreign['id']}/elements", json=_element('wall', {})).json()
    host = registered.signed_post(path, json=_element(host_type, {})).json()
    non_host = registered.signed_post(path, json=_element('beam', {})).json()
    properties = {'host_id': host['id'], 'host_type': host_type, 'shape': 'rectangle', 'width_bo': 90, 'height_ho': 210}
    created = registered.signed_post(path, json=_element(element_type, properties))
    assert created.status_code == 201, created.text
    assert created.json()['properties'] == properties
    element_path = f"{path}/{created.json()['id']}"
    for bad_id in ('not-a-uuid', str(uuid4()), non_host['id'], foreign_wall['id']):
        invalid = {**properties, 'host_id': bad_id}
        assert registered.signed_post(path, json=_element(element_type, invalid)).status_code == 422
        assert registered.signed_put(element_path, json={'properties': invalid}).status_code == 422
    response = registered.signed_put(element_path, json={'properties': {**properties, 'width_bo': 100}})
    assert response.status_code == 200, response.text
    assert response.json()['properties']['width_bo'] == 100
    assert registered.signed_post(path, json=_element(element_type, {})).status_code == 201


@pytest.mark.parametrize('delete_host', [True, False])
def test_removing_host_detaches_opening_before_document_save(registered, project_path, delete_host):
    path = f'{project_path}/elements'
    host_type = 'wall' if delete_host else 'slab'
    host = registered.signed_post(path, json=_element(host_type, {}))
    assert host.status_code == 201, host.text
    host_id = host.json()['id']
    door = registered.signed_post(path, json=_element('door', {'host_id': host_id, 'width_bo': 90}))
    assert door.status_code == 201, door.text
    host_path = f'{path}/{host_id}'
    if delete_host:
        response = registered.signed_delete(host_path)
        assert response.status_code == 204, response.text
    else:
        response = registered.signed_put(host_path, json={'element_type': 'beam'})
        assert response.status_code == 200, response.text
    elements = registered.client.get(path).json()
    saved = registered.signed_put(f'{project_path}/document', json={'elements': elements})
    assert saved.status_code == 200, saved.text
    stored_door = next(item for item in saved.json()['elements'] if item['id'] == door.json()['id'])
    assert stored_door['properties'] == {'width_bo': 90}


def test_document_validates_hosts_against_replacement_elements(registered, project_path):
    wall_id, opening_id = str(uuid4()), str(uuid4())
    wall = {**_element('wall', {}), 'id': wall_id}
    opening = {**_element('opening', {'host_id': wall_id}), 'id': opening_id}
    path = f'{project_path}/document'
    saved = registered.signed_put(path, json={'elements': [opening, wall]})
    assert saved.status_code == 200, saved.text
    assert registered.signed_put(path, json={'elements': [opening]}).status_code == 422
    assert registered.signed_put(path, json={'elements': [opening, {**wall, 'element_type': 'beam'}]}).status_code == 422


@pytest.mark.parametrize('element_type', ['circle', 'opening'])
def test_element_accepts_short_story_id(registered, project_path, element_type):
    levels = registered.signed_put(f'{project_path}/levels', json={
        'stories': [{'id': 'base', 'name': 'Base', 'elevation_z': 0, 'height': 320}],
    })
    assert levels.status_code == 200, levels.text
    path = f'{project_path}/elements'
    response = registered.signed_post(path, json=_element(element_type, {'level_id': 'base'}))
    assert response.status_code == 201, response.text
    assert response.json()['properties']['level_id'] == 'base'
    for invalid in ('', 'x' * 65):
        response = registered.signed_post(path, json=_element(element_type, {'level_id': invalid}))
        assert response.status_code == 422, response.text


def test_grid_and_levels_default_to_empty(registered, project_path):
    assert registered.client.get(f'{project_path}/grids').json() == {'grid_systems': [], 'glue_elements': True}
    assert registered.client.get(f'{project_path}/levels').json() == {'stories': []}


def test_writing_implicit_grid_and_level_defaults_preserves_redo(registered, project_path):
    history_path = f'{project_path}/history'
    saved = registered.signed_put(f'{project_path}/document', json={'design_settings': {'unit': 'cm'}})
    assert saved.status_code == 200, saved.text
    undo = registered.signed_post(f'{history_path}/undo')
    assert undo.status_code == 200, undo.text
    assert undo.json()['can_redo'] and undo.json()['design_settings'] == {}
    for resource in ('grids', 'levels'):
        path = f'{project_path}/{resource}'
        current = registered.client.get(path)
        assert current.status_code == 200, current.text
        put = registered.signed_put(path, json=current.json())
        assert put.status_code == 200 and put.json() == current.json()
    history = registered.client.get(history_path).json()
    assert history['head_revision'] == undo.json()['head_revision']
    assert history['current_revision'] == undo.json()['revision']
    redo = registered.signed_post(f'{history_path}/redo')
    assert redo.status_code == 200, redo.text
    assert redo.json()['design_settings'] == {'unit': 'cm'}


def test_grid_and_levels_persist_through_document_history(registered, project_path):
    grids_path, levels_path = f'{project_path}/grids', f'{project_path}/levels'
    grids = registered.signed_put(grids_path, json={
        'glue_elements': False,
        'grid_systems': [
            {'id': 'main', 'name': 'Main', 'axes_u': [{'id': 'a', 'label': 'A', 'coordinate': 200, 'bubble_jog': True}]},
            {'id': 'annex', 'name': 'Annex', 'system_type': 'rotated', 'rotation_deg': 25, 'origin_x': 100},
            {'id': 'lobby', 'name': 'Lobby', 'system_type': 'radial', 'axes_v': [{'id': 'r', 'label': 'R1', 'coordinate': 300}]},
        ],
    })
    assert grids.status_code == 200, grids.text
    assert [grid['system_type'] for grid in grids.json()['grid_systems']] == ['orthogonal', 'rotated', 'radial']
    levels = registered.signed_put(levels_path, json={'stories': [
        {'id': 'roof', 'name': 'Cubierta', 'elevation_z': 320, 'height': 40, 'is_roof': True},
        {'id': 'base', 'name': 'Planta baja', 'elevation_z': 0, 'height': 320, 'is_base': True},
    ]})
    assert levels.status_code == 200, levels.text
    assert [story['id'] for story in levels.json()['stories']] == ['base', 'roof']
    expected = grids.json() | levels.json()
    assert registered.client.get(project_path).json()['design_settings'] == expected

    document = registered.signed_put(f'{project_path}/document', json={'design_settings': {'unit': 'cm'}})
    assert document.status_code == 200, document.text
    assert document.json()['design_settings'] == expected | {'unit': 'cm'}
    undo = registered.signed_post(f'{project_path}/history/undo')
    assert undo.status_code == 200, undo.text
    assert undo.json()['design_settings'] == expected
    assert registered.client.get(grids_path).json() == grids.json()
    assert registered.client.get(levels_path).json() == levels.json()
    assert registered.signed_post(f'{project_path}/history/undo').json()['design_settings'] == grids.json()
    assert registered.client.get(levels_path).json() == {'stories': []}
    assert registered.signed_post(f'{project_path}/history/redo').json()['design_settings'] == expected


@pytest.mark.parametrize('duplicate', ['id', 'name'])
def test_duplicate_levels_rejected_on_all_settings_writes(registered, project_path, duplicate):
    base = {'id': 'base', 'name': 'Base', 'elevation_z': 0, 'height': 320}
    upper = {'id': 'upper', 'name': 'Upper', 'elevation_z': 320, 'height': 320}
    stories = {'stories': [base, {**upper, duplicate: base[duplicate]}]}
    assert registered.signed_put(f'{project_path}/levels', json=stories).status_code == 422
    for path in (project_path, f'{project_path}/document'):
        assert registered.signed_put(path, json={'design_settings': stories}).status_code == 422


@pytest.mark.parametrize('resource', ['grids', 'levels'])
def test_geometry_settings_require_device_proof_and_project_access(registered, make_client, project_path, resource):
    path = f'{project_path}/{resource}'
    assert registered.client.put(path, json={}).status_code == 401
    other = _register(make_client())
    assert other.client.get(path).status_code == 404
    assert other.signed_put(path, json={}).status_code == 404
