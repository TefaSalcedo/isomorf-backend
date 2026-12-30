# Análisis de pórticos de concreto: v1

El modelo analítico se deriva de los elementos, catálogos y cargas actuales del proyecto. Cada barra conserva su `element_id`. `analysis_runs` guarda una instantánea inmutable de los datos derivados y resultados; no es una fuente de geometría editable. `document_revision` identifica la revisión de documento activa, no una versión independiente del catálogo ni de las cargas.

## API

Prefijo: `/api/projects/{project_id}/analysis`.

| Método y ruta | Acceso | Resultado |
| --- | --- | --- |
| GET `/combinations?design_code=NSR-10` | Viewer | Combinaciones disponibles y factores |
| GET `/model` | Viewer | Modelo derivado a partir de los datos actuales |
| POST `/run` | Editor con prueba de dispositivo | Ejecuta el análisis y persiste la instantánea (201) |
| GET `/runs` | Viewer | Resumen de las ejecuciones guardadas |
| GET `/runs/{run_id}` | Viewer | Modelo, combinaciones, resultados y verificaciones guardados |

Ejemplo de cuerpo para `POST /run`:

```json
{
  "design_code": "ACI-318",
  "coordinate_unit": "cm",
  "node_merge_tolerance_m": 0.01,
  "use_cracked_sections": true,
  "include_self_weight": true,
  "support_overrides": [{"node_id": "N1", "support": "fixed"}]
}
```

- Se conectan únicamente los extremos coincidentes de `beam`, `grade_beam`, `joist`, `column` y `brace`. Los ejes se toman de `x1,y1,x2,y2`; no se infieren elevaciones ni uniones en cruces. Si el plano utiliza centímetros, indique `coordinate_unit: "cm"` o configure `design_settings.unit`; sin una unidad válida el valor por defecto es `m`.
- Las referencias son `material_id` del elemento (o de su sección) y `section_id`. Para usar un preset sin copiarlo al proyecto, use `properties.material_ref` y `properties.section_ref`, p. ej. `preset:concrete-28` y `preset:rect-30x50`. Las dimensiones de sección están siempre en metros.
- Los apoyos admiten `fixed`, `pinned`, `roller` (restringe Y), `roller_x` (restringe X) y `free`. El orden de prioridad es: override por nodo, `start_support`/`end_support` del elemento (o `support` como valor de inicio o mapa `{start, end}`), apoyo fijo por extremo o centro coincidente de una zapata/pilote. Revise los nodos en `GET /model` antes de enviar overrides.
- Las cargas uniformes usan kN/m sin posición y las puntuales usan kN con `position.a_m`, `position.a` (unidad de coordenadas) o `position.fraction` desde el inicio de la barra. Las nodales usan kN y `position.endpoint` (`start`/`end`) o `position.node_id`; pueden incluir `position.moment_knm` positivo antihorario. Las direcciones de fuerza son globales ±X y ±Y. Cargas de superficie o no vinculadas a una barra/nodo deben convertirse antes del análisis.
- Las cargas de una misma categoría se suman: no introduzca patrones alternativos como casos simultáneos. Use `dead`, `live`, `snow`, `wind` y `seismic` para D, L, S, W y E. En NSR-10, la categoría S del motor representa la acción de cubierta aplicable (carga viva de cubierta, granizo o empozamiento); no es una disposición colombiana sobre nieve. En el perfil ASCE 7-22, `seismic_vertical` suministra Ev; si falta, Ev = 0 y se informa en el modelo. El motor no calcula acciones sísmicas ni de viento.
- Para P–M de columnas y arriostres introduzca `reinforcement_layers` en las propiedades de sección o elemento: cada capa tiene `depth_mm` desde la cara inicial de compresión y `area_mm2`. Si faltan capas, P–M se marca sin verificar. `effective_depth_mm`, `fy_mpa` y `fyt_mpa` pueden especificarse allí; los valores por defecto son 0,90h, 420 MPa y el menor entre fy y 420 MPa, respectivamente.

El motor aplica el subconjunto de cargas definido para v1 de [NSR-10 Título B](https://www.idrd.gov.co/sites/default/files/documentos/Construcciones/2titulo-b-nsr-100.pdf) y [ASCE 7-22 §§2.3.1 y 2.3.6](https://seau.starchapter.com/images/meeting/022024/seau_2024_asce_7_22_updates.pdf), con verificaciones seccionales basadas en [NSR-10 Título C](https://www.idrd.gov.co/sites/default/files/documentos/Construcciones/3titulo-c-nsr-100.pdf) y [ACI 318-19](https://www.concrete.org/Portals/0/Files/PDF/Previews/318-19_preview.pdf). Las verificaciones de flexión y cortante dimensionan la capacidad de una sección y el refuerzo requerido, no verifican refuerzo construido. El cálculo es elástico lineal de primer orden, no diseña el detallado ni certifica cumplimiento. En servicio se verifica L/360 para la flecha viva inmediata de piso; la flecha elástica inmediata D+L es informativa, sin multiplicador de largo plazo λ_Δ (fluencia/retracción).

## Verificación en vivo con PostgreSQL 16

Se ejecutó Alembic hasta `0011_structural_analysis` y Uvicorn en `127.0.0.1:8011`. Un cliente HTTP real registró un usuario, firmó las escrituras y comprobó `GET /health` (200), las ejecuciones (201) y la lectura de la instantánea guardada (200, idéntica a la respuesta del POST). Los casos son reproducibles con `run_beam_example` y `run_column_example` de `tests/test_analysis.py`: desde la raíz del repositorio, con el servidor iniciado, ejecute:

```bash
PYTHONPATH=tests:. .venv/bin/python - <<'PY'
import httpx
from conftest import _register
from test_analysis import run_beam_example, run_column_example

with httpx.Client(base_url='http://127.0.0.1:8011') as client:
    client.get('/health').raise_for_status()
    actor = _register(client)
    path, _, beam = run_beam_example(actor)
    persisted = client.get(f"{path}/analysis/runs/{beam['id']}")
    assert persisted.status_code == 200 and persisted.json() == beam
    run_column_example(actor)
PY
```

**Viga simplemente apoyada NSR-10:** 6 m, 300×500 mm, d=450 mm, f′c=28 MPa, Ec=24 870 MPa, fy=420 MPa. Peso propio = 3,530394 kN/m, L=12 kN/m. Con U2, w=1,2·3,530394+1,6·12; R=wℓ/2 y M=wℓ²/8. El bloque de Whitney usa M=0,90·0,85f′c·b·a·(d−a/2), y As=0,85f′c·b·a/fy. Para servicio, δ=5wℓ⁴/(384EI).

| Magnitud | Cálculo manual y respuesta API |
| --- | ---: |
| Reacción vertical, cada apoyo | 70,309418 kN |
| Momento positivo máximo en ℓ/2 | 105,464128 kN·m |
| As requerida | 647,407007 mm² |
| Vc, NSR-10 C.11.2.1.1 | 121,439985 kN |
| Flecha viva inmediata (límite 16,666667 mm) | 2,605549 mm |
| Flecha inmediata D+L, sin verificación de largo plazo | 3,372100 mm |

**Columna en voladizo:** 3 m, sección 400×400 mm, f′c=28 MPa, fy=420 MPa, dos capas de 1 000 mm² a 50 y 350 mm, D nodal=120 kN y W nodal=20 kN. Con U4+, Rx=−γwW, Ry=1,2D, Mz=γwWℓ y la flecha horizontal = γwWℓ³/(3Ec·0,70Ig). Para el caso P–M que gobierna, Pu=0,9D=108 kN. Del equilibrio de fuerzas con εcu=0,003, el refuerzo inferior fluye a tracción y el superior permanece elástico dentro del bloque de compresión: \(108000/0.65 = 8092c + 156200 - 30000000/c\), con c en mm. Al tomar momentos respecto al centroide se obtiene φMn=105,818911 kN·m; φPn,max=0,65·0,80·[0,85f′c(Ag−Ast)+fyAst]=2 392,208 kN.

| Perfil | Rx (kN) | Ry (kN) | Mz (kN·m) | Flecha en punta (mm) | DCR P–M |
| --- | ---: | ---: | ---: | ---: | ---: |
| NSR-10 (γw=1,6) | −32,000000 | 144,000000 | 96,000000 | 7,754590 | 0,907210 |
| ACI-318 / ASCE 7-22 (γw=1,0) | −20,000000 | 144,000000 | 60,000000 | 4,846619 | 0,567006 |

Máximo residuo de equilibrio de la columna: 2,842×10⁻¹⁴ en unidades globales kN/kN·m.
