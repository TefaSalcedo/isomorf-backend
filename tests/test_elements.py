"""Project element CRUD endpoints, ownership rules and payload validation."""

import uuid

import pytest
from conftest import _register

WALL = {'element_type': 'wall', 'x1': 0, 'y1': 0, 'x2': 400, 'y2': 0, 'length': 400, 'rotation': 0, 'properties': {}}


@pytest.fixture()
def project(registered):
    response = registered.signed_post('/api/projects', json={'name': 'With elements'})
    assert response.status_code == 201, response.text
    return response.json()


class TestCreate:
    def test_creates_element(self, registered, project):
        response = registered.signed_post(f"/api/projects/{project['id']}/elements", json=WALL)
        assert response.status_code == 201, response.text
        data = response.json()
        assert data['element_type'] == 'wall'
        assert data['project_id'] == project['id']
        assert data['length'] == 400

    def test_accepts_client_provided_id(self, registered, project):
        element_id = str(uuid.uuid4())
        response = registered.signed_post(f"/api/projects/{project['id']}/elements", json={**WALL, 'id': element_id})
        assert response.status_code == 201
        assert response.json()['id'] == element_id

    def test_rejects_degenerate_geometry(self, registered, project):
        response = registered.signed_post(
            f"/api/projects/{project['id']}/elements",
            json={**WALL, 'x2': 0, 'y2': 0},
        )
        assert response.status_code == 422

    def test_requires_device_proof(self, registered, project):
        response = registered.client.post(f"/api/projects/{project['id']}/elements", json=WALL)
        assert response.status_code == 401

    def test_other_users_project_returns_404(self, make_client):
        owner = _register(make_client())
        intruder = _register(make_client())
        owner_project = owner.signed_post('/api/projects', json={'name': 'P'}).json()
        response = intruder.signed_post(f"/api/projects/{owner_project['id']}/elements", json=WALL)
        assert response.status_code == 404


class TestCadPrimitives:
    """Roadmap week 8: annotation primitives persist alongside structural types."""

    @pytest.mark.parametrize('element_type', ['line', 'arc', 'circle', 'ellipse', 'rectangle', 'hatch'])
    def test_creates_primitive(self, registered, project, element_type):
        payload = {
            'element_type': element_type,
            'x1': 0,
            'y1': 0,
            'x2': 200,
            'y2': 150,
            'length': 250,
            'rotation': 0,
            'properties': {},
        }
        response = registered.signed_post(f"/api/projects/{project['id']}/elements", json=payload)
        assert response.status_code == 201, response.text
        assert response.json()['element_type'] == element_type

    def test_creates_polyline_with_vertices(self, registered, project):
        payload = {
            'element_type': 'polyline',
            'x1': 0,
            'y1': 0,
            'x2': 600,
            'y2': 400,
            'length': 2000,
            'rotation': 0,
            'properties': {'points': [{'x': 0, 'y': 0}, {'x': 600, 'y': 0}, {'x': 600, 'y': 400}, {'x': 0, 'y': 400}]},
        }
        response = registered.signed_post(f"/api/projects/{project['id']}/elements", json=payload)
        assert response.status_code == 201, response.text
        assert response.json()['properties']['points'][2] == {'x': 600, 'y': 400}

    def test_closed_polyline_allows_equal_endpoints(self, registered, project):
        payload = {
            'element_type': 'polyline',
            'x1': 0,
            'y1': 0,
            'x2': 0,
            'y2': 0,
            'length': 2000,
            'rotation': 0,
            'properties': {'closed': True, 'points': [{'x': 0, 'y': 0}, {'x': 600, 'y': 0}, {'x': 600, 'y': 400}, {'x': 0, 'y': 400}]},
        }
        response = registered.signed_post(f"/api/projects/{project['id']}/elements", json=payload)
        assert response.status_code == 201, response.text

    def test_line_still_rejects_degenerate_geometry(self, registered, project):
        response = registered.signed_post(
            f"/api/projects/{project['id']}/elements",
            json={'element_type': 'line', 'x1': 0, 'y1': 0, 'x2': 0, 'y2': 0, 'length': 1, 'rotation': 0, 'properties': {}},
        )
        assert response.status_code == 422

    def test_primitives_roundtrip_through_document(self, registered, project):
        element = registered.signed_post(
            f"/api/projects/{project['id']}/elements",
            json={'element_type': 'circle', 'x1': 100, 'y1': 100, 'x2': 150, 'y2': 100, 'length': 314.16, 'rotation': 0, 'properties': {'radius': 50}},
        ).json()
        response = registered.signed_put(
            f"/api/projects/{project['id']}/document",
            json={'elements': [element]},
        )
        assert response.status_code == 200, response.text
        saved = [el for el in response.json()['elements'] if el['id'] == element['id']]
        assert saved and saved[0]['element_type'] == 'circle'
        assert saved[0]['properties']['radius'] == 50


class TestAnnotations:
    """Roadmap week 11: annotation types persist through the document API."""

    def test_point_text_allows_equal_endpoints_on_create_and_document_save(self, registered, project):
        payload = {
            'element_type': 'text',
            'x1': 100,
            'y1': 100,
            'x2': 100,
            'y2': 100,
            'length': 2.5,
            'rotation': 0,
            'properties': {'text': 'Point label', 'height': 2.5},
        }
        response = registered.signed_post(f"/api/projects/{project['id']}/elements", json=payload)
        assert response.status_code == 201, response.text
        element = response.json()

        document = registered.signed_put(f"/api/projects/{project['id']}/document", json={'elements': [element]})
        assert document.status_code == 200, document.text
        saved = [item for item in document.json()['elements'] if item['id'] == element['id']]
        assert saved and saved[0]['x1'] == saved[0]['x2'] and saved[0]['y1'] == saved[0]['y2']
        assert saved[0]['length'] == 2.5

    @pytest.mark.parametrize(
        ('element_type', 'properties'),
        [
            (
                'dimension',
                {
                    'kind': 'linear',
                    'dim_point': {'x': 250, 'y': 150},
                    'orientation': 'horizontal',
                    'dim_style_id': 'iso-25',
                },
            ),
            ('leader', {'text': 'Grid A', 'dim_style_id': 'iso-25'}),
            ('text', {'text': 'Planta 1:50', 'height': 2.5, 'bold': True}),
            ('table', {'rows': 2, 'cols': 2, 'cells': [['A', 'B'], ['C', 'D']], 'header': True, 'text_height': 2.5}),
        ],
    )
    def test_creates_and_roundtrips_annotation(self, registered, project, element_type, properties):
        payload = {
            'element_type': element_type,
            'x1': 100,
            'y1': 100,
            'x2': 101 if element_type == 'text' else 300,
            'y2': 200 if element_type == 'table' else 100,
            'length': 1 if element_type == 'text' else 200,
            'rotation': 0,
            'properties': properties,
        }
        response = registered.signed_post(f"/api/projects/{project['id']}/elements", json=payload)
        assert response.status_code == 201, response.text
        element = response.json()

        document = registered.signed_put(f"/api/projects/{project['id']}/document", json={'elements': [element]})
        assert document.status_code == 200, document.text
        saved = [item for item in document.json()['elements'] if item['id'] == element['id']]
        assert saved and saved[0]['element_type'] == element_type
        assert saved[0]['properties'] == properties


class TestConcreteProperties:
    @pytest.mark.parametrize(
        ('element_type', 'properties', 'invalid'),
        [
            ('slab', {'slab_subtype': 'solid_one_way', 'thickness_h': 180}, {'thickness_h': 0}),
            ('slab', {'slab_subtype': 'solid_two_way', 'span_direction': 'two_way'}, {'span_direction': 'diagonal'}),
            ('slab', {'slab_subtype': 'ribbed_one_way', 'filler_type': 'eps_polystyrene'}, {'filler_unit_weight': -1}),
            ('slab', {'slab_subtype': 'waffle_two_way', 'top_slab_thickness': 50}, {'slab_subtype': 'ribbed_two_way'}),
            ('joist', {'width_bw': 100, 'height_h': 320, 'clear_spacing_sn': 470}, {'width_bw': 99}),
            ('beam', {'section_type': 'T', 'elevation_type': 'dropped', 'flange_width_bf': 800}, {'flange_width_bf': -1}),
            ('beam', {'section_type': 'L', 'elevation_type': 'embedded', 'flange_side': 'left'}, {'flange_side': 'middle'}),
            ('column', {'section_type': 'rectangular', 'width_b': 400, 'depth_h': 450}, {'width_b': -1}),
            ('column', {'section_type': 'circular', 'diameter_d': 400}, {'diameter_d': 0}),
            ('column', {'section_type': 'L', 'web_thickness_bw': 200}, {'web_thickness_bw': 0}),
            ('column', {'section_type': 'T', 'flange_thickness_hf': 200}, {'top_fixity': 'invalid'}),
            ('wall', {'thickness_tw': 150, 'pier_label': 'P1'}, {'thickness_tw': 99}),
            ('footing', {'foundation_subtype': 'isolated_footing', 'bx': 1800}, {'bx': 0}),
            ('footing', {'foundation_subtype': 'combined_footing', 'combined_shape': 'trapezoidal'}, {'combined_shape': 'circle'}),
            ('footing', {'foundation_subtype': 'strip_footing', 'length_l': 4000}, {'length_l': 0}),
            ('mat_foundation', {'foundation_subtype': 'mat_foundation', 'subgrade_modulus_ks': 18000}, {'subgrade_modulus_ks': 0}),
            ('grade_beam', {'foundation_subtype': 'tie_beam', 'width_b': 300}, {'depth_df': -1}),
            ('pile', {'foundation_subtype': 'pile_cap', 'piles': [{'local_x': 1}]}, {'piles': {}}),
            ('stair', {'stair_subtype': 'u_shaped_two_flight', 'num_steps': 18}, {'throat_thickness_tg': 119}),
        ],
    )
    def test_concrete_crud(self, registered, project, element_type, properties, invalid):
        path = f"/api/projects/{project['id']}/elements"
        properties = {**properties, 'layer_id': 'structure', 'legacy': None}
        payload = {**WALL, 'element_type': element_type, 'properties': properties}
        rejected = registered.signed_post(path, json={**payload, 'properties': {**properties, **invalid}})
        assert rejected.status_code == 422, rejected.text
        assert rejected.json()['detail'][0]['loc'] == ['body', 'properties', next(iter(invalid))]

        created = registered.signed_post(path, json=payload)
        assert created.status_code == 201, created.text
        element = created.json()
        assert element['properties'] == properties
        element_path = f"{path}/{element['id']}"

        rejected = registered.signed_put(element_path, json={'properties': {**properties, **invalid}})
        assert rejected.status_code == 422, rejected.text
        assert rejected.json()['detail'][0]['loc'] == ['body', 'properties', next(iter(invalid))]
        assert registered.client.get(path).json() == [element]

        changes = {**properties, 'cover_mm': 45, 'cracked_inertia_factor': 0.7}
        updated = registered.signed_put(element_path, json={'properties': changes})
        assert updated.status_code == 200, updated.text
        assert updated.json()['properties'] == changes
        assert registered.client.get(path).json() == [updated.json()]
        cleared = registered.signed_put(element_path, json={'properties': {}})
        assert cleared.status_code == 200, cleared.text
        assert cleared.json()['properties'] == {}
        assert registered.signed_delete(element_path).status_code == 204
        assert registered.client.get(path).json() == []

    def test_document_validates_and_preserves_concrete_properties(self, registered, project):
        project_path = f"/api/projects/{project['id']}"
        path = f'{project_path}/document'
        properties = {'foundation_subtype': 'mat_foundation', 'height_h': 350, 'layer_id': 'foundation'}
        payload = {**WALL, 'element_type': 'mat_foundation', 'properties': properties}
        saved = registered.signed_put(path, json={'elements': [payload]})
        assert saved.status_code == 200, saved.text
        element = saved.json()['elements'][0]
        assert element['properties'] == properties

        rejected = registered.signed_put(path, json={'elements': [{**element, 'properties': {**properties, 'height_h': 0}}]})
        assert rejected.status_code == 422, rejected.text
        assert rejected.json()['detail'][0]['loc'] == ['body', 'elements', 0, 'properties', 'height_h']
        assert registered.client.get(f'{project_path}/elements').json() == [element]

    def test_type_change_validates_resulting_properties(self, registered, project):
        path = f"/api/projects/{project['id']}/elements"
        created = registered.signed_post(path, json={**WALL, 'element_type': 'column', 'properties': {'section_type': 'circular'}})
        assert created.status_code == 201, created.text
        element_path = f"{path}/{created.json()['id']}"
        assert registered.signed_put(element_path, json={'element_type': 'beam'}).status_code == 422
        updated = registered.signed_put(element_path, json={'element_type': 'beam', 'properties': {'section_type': 'T'}})
        assert updated.status_code == 200, updated.text
        assert updated.json()['element_type'] == 'beam'


class TestList:
    def test_lists_elements(self, registered, project):
        registered.signed_post(f"/api/projects/{project['id']}/elements", json=WALL)
        registered.signed_post(f"/api/projects/{project['id']}/elements", json={**WALL, 'element_type': 'column', 'x2': 0, 'y2': 300, 'length': 300})

        response = registered.client.get(f"/api/projects/{project['id']}/elements")
        assert response.status_code == 200
        types = [item['element_type'] for item in response.json()]
        assert types == ['wall', 'column']

    def test_other_users_project_returns_404(self, make_client):
        owner = _register(make_client())
        intruder = _register(make_client())
        owner_project = owner.signed_post('/api/projects', json={'name': 'P'}).json()
        assert intruder.client.get(f"/api/projects/{owner_project['id']}/elements").status_code == 404


class TestUpdate:
    def test_updates_element(self, registered, project):
        element = registered.signed_post(f"/api/projects/{project['id']}/elements", json=WALL).json()
        response = registered.signed_put(
            f"/api/projects/{project['id']}/elements/{element['id']}",
            json={'properties': {'layer_id': 'l1'}, 'rotation': 15},
        )
        assert response.status_code == 200
        assert response.json()['properties'] == {'layer_id': 'l1'}
        assert response.json()['rotation'] == 15

    def test_unknown_element_returns_404(self, registered, project):
        response = registered.signed_put(f"/api/projects/{project['id']}/elements/{uuid.uuid4()}", json={'rotation': 1})
        assert response.status_code == 404


class TestDelete:
    def test_deletes_element(self, registered, project):
        element = registered.signed_post(f"/api/projects/{project['id']}/elements", json=WALL).json()
        assert registered.signed_delete(f"/api/projects/{project['id']}/elements/{element['id']}").status_code == 204
        assert registered.client.get(f"/api/projects/{project['id']}/elements").json() == []

    def test_unknown_element_returns_404(self, registered, project):
        assert registered.signed_delete(f"/api/projects/{project['id']}/elements/{uuid.uuid4()}").status_code == 404
