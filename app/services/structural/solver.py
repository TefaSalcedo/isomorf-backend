from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from math import fsum, hypot, isfinite, sqrt
from uuid import UUID

from app.schemas.analysis import AnalyticalMember, AnalyticalModelPublic, Support
from app.services.structural.combinations import Category

RESTRAINTS = {
    Support.FREE: (), Support.FIXED: (0, 1, 2), Support.PINNED: (0, 1),
    Support.ROLLER: (1,), Support.ROLLER_X: (0,),
}


@dataclass(frozen=True)
class Station:
    x_m: float
    side: str
    axial_kn: float
    shear_kn: float
    moment_knm: float
    transverse_deflection_mm: float
    chord_relative_deflection_mm: float


@dataclass(frozen=True)
class MemberResult:
    element_id: UUID
    end_forces: dict[str, float]
    extrema: dict[str, Station]
    critical_stations: list[Station]


@dataclass(frozen=True)
class FrameResult:
    displacements: dict[str, dict[str, float]]
    reactions: dict[str, dict[str, float]]
    equilibrium_residual: dict[str, float]
    members: list[MemberResult]


class _Factorization:
    def __init__(self, matrix: list[list[float]]) -> None:
        if any(not isfinite(row[i]) or row[i] <= 0.0 for i, row in enumerate(matrix)):
            raise ValueError('Unstable frame: a free degree of freedom has no stiffness')
        scale = [sqrt(row[i]) for i, row in enumerate(matrix)]
        self.scale = scale
        self.lu = [[value / scale[i] / scale[j] for j, value in enumerate(row)] for i, row in enumerate(matrix)]
        self.permutation = list(range(len(matrix)))
        for j in range(len(matrix)):
            pivot = max(range(j, len(matrix)), key=lambda i: abs(self.lu[i][j]))
            if not isfinite(self.lu[pivot][j]) or abs(self.lu[pivot][j]) <= 1e-12:
                raise ValueError('Unstable or ill-conditioned frame: check supports, connectivity and member stiffness')
            self.lu[pivot], self.lu[j] = self.lu[j], self.lu[pivot]
            self.permutation[pivot], self.permutation[j] = self.permutation[j], self.permutation[pivot]
            diagonal = self.lu[j]
            for i in range(j + 1, len(matrix)):
                row = self.lu[i]
                multiplier = row[j] / diagonal[j]
                row[j] = multiplier
                if multiplier:
                    for k in range(j + 1, len(matrix)):
                        row[k] -= multiplier * diagonal[k]

    def solve(self, right: Sequence[float]) -> list[float]:
        vector = [right[i] / self.scale[i] for i in self.permutation]
        for i, row in enumerate(self.lu):
            vector[i] -= fsum(row[j] * vector[j] for j in range(i))
        for i in reversed(range(len(vector))):
            row = self.lu[i]
            vector[i] = (vector[i] - fsum(row[j] * vector[j] for j in range(i + 1, len(vector)))) / row[i]
        return [value / scale for value, scale in zip(vector, self.scale, strict=True)]


def _project(vector: Sequence[float], c: float, s: float) -> list[float]:
    return [c * vector[0] + s * vector[1], -s * vector[0] + c * vector[1], vector[2],
            c * vector[3] + s * vector[4], -s * vector[3] + c * vector[4], vector[5]]


@dataclass(frozen=True)
class _Element:
    member: AnalyticalMember
    dofs: tuple[int, ...]
    c: float
    s: float
    ei: float
    local: tuple[tuple[float, ...], ...]

    def equivalent(self, qx: float, qy: float, points: Sequence[tuple[float, float, float]]) -> list[float]:
        length = self.member.length_m
        result = [qx * length / 2, qy * length / 2, qy * length**2 / 12,
                  qx * length / 2, qy * length / 2, -qy * length**2 / 12]
        for a, px, py in points:
            t = a / length
            r = 1 - t
            contribution = (r * px, r**2 * (1 + 2*t) * py, length * t * r**2 * py,
                            t * px, t**2 * (3 - 2*t) * py, -length * r * t**2 * py)
            result = [left + right for left, right in zip(result, contribution, strict=True)]
        return result


def _poly(coefficients: Sequence[float], x: float) -> float:
    value = 0.0
    for coefficient in reversed(coefficients):
        value = value * x + coefficient
    return value


def _roots(coefficients: Sequence[float], lower: float, upper: float) -> list[float]:
    scale = max(map(abs, coefficients))
    if not scale:
        return []
    coeff = [value / scale for value in coefficients]
    while len(coeff) > 1 and abs(coeff[-1]) < 1e-15:
        coeff.pop()
    if len(coeff) < 2:
        return []
    if len(coeff) == 2:
        root = -coeff[0] / coeff[1]
        return [root] if lower < root < upper else []
    cuts = [lower, *_roots([i * coeff[i] for i in range(1, len(coeff))], lower, upper), upper]
    roots = [cut for cut in cuts[1:-1] if abs(_poly(coeff, cut)) <= 1e-13]
    for a, b in zip(cuts, cuts[1:]):
        fa, fb = _poly(coeff, a), _poly(coeff, b)
        if fa * fb >= 0:
            continue
        for _ in range(52):
            middle = (a + b) / 2
            fm = _poly(coeff, middle)
            if fa * fm > 0:
                a, fa = middle, fm
            else:
                b = middle
        roots.append((a + b) / 2)
    return sorted(set(roots))


def _member_result(
    element: _Element, displacement: list[float], forces: list[float],
    qx: float, qy: float, points: list[tuple[float, float, float]],
) -> MemberResult:
    length = element.member.length_m
    chord_slope = (displacement[4] - displacement[1]) / length
    cuts = sorted({0.0, length, *(a for a, _, _ in points)})
    stations = []
    for left, right in zip(cuts, cuts[1:]):
        active = [(a, px, py) for a, px, py in points if a <= left]
        shear = forces[1] + qy * left + fsum(py for _, _, py in active)
        root_shear = -shear / qy if qy else 0.0
        candidates = {left: 'right', right: 'left'}
        if 0 < root_shear < right - left:
            candidates[left + root_shear] = 'interior'
        width = right - left
        # Solve v'(left+t*width)=0 in each continuous load interval.
        slope_coeffs = [
            displacement[2] * element.ei - forces[2]*left + forces[1]*left**2/2 + qy*left**3/6
            + fsum(py*(left-a)**2/2 for a, _, py in active),
            width * (-forces[2] + forces[1]*left + qy*left**2/2 + fsum(py*(left-a) for a, _, py in active)),
            width**2 * shear / 2,
            width**3 * qy / 6,
        ]
        for reference in (0.0, chord_slope):
            coefficients = [slope_coeffs[0] - reference * element.ei, *slope_coeffs[1:]]
            for root in _roots(coefficients, 0.0, 1.0):
                candidates[left + root*width] = 'interior'
        for x, side in sorted(candidates.items()):
            axial = -forces[0] - qx*x - fsum(px for _, px, _ in active)
            shear_x = forces[1] + qy*x + fsum(py for _, _, py in active)
            moment = -forces[2] + forces[1]*x + qy*x**2/2 + fsum(py*(x-a) for a, _, py in active)
            v = displacement[1] + displacement[2]*x + (
                -forces[2]*x**2/2 + forces[1]*x**3/6 + qy*x**4/24
                + fsum(py*(x-a)**3/6 for a, _, py in active)
            ) / element.ei
            stations.append(Station(x, side, axial, shear_x, moment, v*1000, (v - displacement[1] - chord_slope*x)*1000))
    extrema = {
        'max_moment': max(stations, key=lambda z: z.moment_knm),
        'min_moment': min(stations, key=lambda z: z.moment_knm),
        'max_shear': max(stations, key=lambda z: abs(z.shear_kn)),
        'max_axial': max(stations, key=lambda z: abs(z.axial_kn)),
        'max_tension': max(stations, key=lambda z: z.axial_kn),
        'max_compression': min(stations, key=lambda z: z.axial_kn),
        'max_transverse_deflection': max(stations, key=lambda z: abs(z.transverse_deflection_mm)),
        'max_chord_relative_deflection': max(stations, key=lambda z: abs(z.chord_relative_deflection_mm)),
    }
    return MemberResult(element.member.element_id, dict(zip(('N1', 'V1', 'M1', 'N2', 'V2', 'M2'), forces, strict=True)), extrema, stations)


class FrameSolver:
    def __init__(self, model: AnalyticalModelPublic) -> None:
        if not model.members:
            raise ValueError('No supported frame members to analyze')
        self.model = model
        self.node_indices = {node.id: 3*i for i, node in enumerate(model.nodes)}
        self.size = 3 * len(model.nodes)
        self.fixed = {self.node_indices[node.id] + dof for node in model.nodes for dof in RESTRAINTS[node.support]}
        self.free = [i for i in range(self.size) if i not in self.fixed]
        self.elements: dict[UUID, _Element] = {}
        self.matrix = [[0.0] * self.size for _ in range(self.size)]
        nodes = {node.id: node for node in model.nodes}
        for member in model.members:
            i, j = self.node_indices[member.start_node_id], self.node_indices[member.end_node_id]
            start, end = nodes[member.start_node_id], nodes[member.end_node_id]
            length = hypot(end.x_m - start.x_m, end.y_m - start.y_m)
            if length <= 0 or abs(member.length_m / length - 1) > 1e-10:
                raise ValueError('Invalid frame member length')
            c, s = (end.x_m - start.x_m) / length, (end.y_m - start.y_m) / length
            ea_l = member.ec_mpa * 1000 * member.area_m2 / length
            ei = member.ec_mpa * 1000 * member.inertia_m4
            b, g, d = 12*ei/length**3, 6*ei/length**2, 4*ei/length
            local = (
                (ea_l, 0, 0, -ea_l, 0, 0),
                (0, b, g, 0, -b, g),
                (0, g, d, 0, -g, d/2),
                (-ea_l, 0, 0, ea_l, 0, 0),
                (0, -b, -g, 0, b, -g),
                (0, g, d/2, 0, -g, d),
            )
            dofs = (i, i+1, i+2, j, j+1, j+2)
            self.elements[member.element_id] = _Element(member, dofs, c, s, ei, local)
            for column, global_col in enumerate(dofs):
                local_displacement = _project([float(k == column) for k in range(6)], c, s)
                global_forces = _project([fsum(a*b for a, b in zip(row, local_displacement, strict=True)) for row in local], c, -s)
                for row_idx, value in zip(dofs, global_forces, strict=True):
                    self.matrix[row_idx][global_col] += value
        self.factor = _Factorization([[self.matrix[i][j] for j in self.free] for i in self.free])

    def solve(self, factors: dict[Category, float]) -> FrameResult:
        force = [0.0] * self.size
        distributed: dict[UUID, list[tuple[float, float]]] = defaultdict(list)
        points: dict[UUID, list[tuple[float, float, float]]] = defaultdict(list)
        applied_global: list[tuple[float, float, float]] = []
        nodes = {node.id: node for node in self.model.nodes}
        for load in self.model.loads:
            factor = factors.get(load.category, 0.0)
            if factor == 0.0:
                continue
            x, y = load.x * factor, load.y * factor
            if load.kind == 'nodal':
                if load.node_id is None:
                    raise ValueError('Nodal load has no node')
                node = nodes[load.node_id]
                i = self.node_indices[node.id]
                moment = load.moment_knm * factor
                force[i] += x
                force[i+1] += y
                force[i+2] += moment
                applied_global.append((x, y, moment + node.x_m*y - node.y_m*x))
                continue
            if load.element_id is None:
                raise ValueError('Member load has no element')
            element = self.elements[load.element_id]
            px, py = element.c*x + element.s*y, -element.s*x + element.c*y
            start = nodes[element.member.start_node_id]
            if load.kind == 'distributed':
                distributed[load.element_id].append((px, py))
                position = element.member.length_m / 2
                x *= element.member.length_m
                y *= element.member.length_m
            else:
                if load.position_m is None:
                    raise ValueError('Point load has no position')
                position = load.position_m
                points[load.element_id].append((position, px, py))
            applied_global.append((x, y, (start.x_m + position*element.c)*y - (start.y_m + position*element.s)*x))
        element_loads = {}
        for key, element in self.elements.items():
            qx = fsum(x for x, _ in distributed[key])
            qy = fsum(y for _, y in distributed[key])
            equivalent = element.equivalent(qx, qy, points[key])
            element_loads[key] = (qx, qy, equivalent)
            for dof, value in zip(element.dofs, _project(equivalent, element.c, -element.s), strict=True):
                force[dof] += value
        displacement = [0.0] * self.size
        for i, value in zip(self.free, self.factor.solve([force[i] for i in self.free]), strict=True):
            displacement[i] = value
        displacements = {}
        reactions = {}
        for node in self.model.nodes:
            i = self.node_indices[node.id]
            displacements[node.id] = dict(zip(('ux_m', 'uy_m', 'rz_rad'), displacement[i:i+3], strict=True))
            if node.support != Support.FREE:
                rx, ry, rm = [fsum(a*b for a, b in zip(self.matrix[k], displacement, strict=True)) - force[k]
                              if k in self.fixed else 0.0 for k in range(i, i+3)]
                reactions[node.id] = {'fx_kn': rx, 'fy_kn': ry, 'mz_knm': rm}
                applied_global.append((rx, ry, rm + node.x_m*ry - node.y_m*rx))
        residual = {name: fsum(load[i] for load in applied_global) for i, name in enumerate(('fx_kn', 'fy_kn', 'mz_knm'))}
        members = []
        for key, element in self.elements.items():
            qx, qy, equivalent = element_loads[key]
            local_d = _project([displacement[i] for i in element.dofs], element.c, element.s)
            local_f = [fsum(a*b for a, b in zip(row, local_d, strict=True)) - f for row, f in zip(element.local, equivalent, strict=True)]
            members.append(_member_result(element, local_d, local_f, qx, qy, points[key]))
        return FrameResult(displacements, reactions, residual, members)
