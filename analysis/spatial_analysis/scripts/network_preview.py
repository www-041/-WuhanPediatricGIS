"""Directed source-road graph for an explicitly declared nearest-road scenario.

This does not reproduce a MapGIS network or approve physical access points.
Intersections in line interiors are not connected automatically.
"""
from collections import defaultdict
import heapq
import math

from shapely.geometry import Point
from shapely.strtree import STRtree


class SourceRoadGraph:
    def __init__(self, geometries, weights):
        self.geometries = geometries
        self.weights = weights
        if not geometries or len(geometries) != len(weights):
            raise ValueError('道路几何和权值数量不一致')
        for geometry, pair in zip(geometries, weights):
            if geometry.geom_type != 'LineString' or not geometry.is_valid or geometry.length <= 0:
                raise ValueError('道路必须为有效且有长度的单部件线')
            if any(not math.isfinite(w) or (w < 0 and w != -1) for w in pair):
                raise ValueError('方向权值必须非负，或以-1表示禁行')
        self.tree = STRtree(geometries)
        self.attachments = {}
        self.nodes = {}
        self.adjacency = defaultdict(list)

    @staticmethod
    def endpoint(coordinate):
        return ('endpoint', round(coordinate[0], 2), round(coordinate[1], 2))

    def attach(self, coordinates):
        """Project each unchanged input point onto its nearest source line."""
        self.attachments = {}
        self.nodes = {}
        cuts = defaultdict(list)
        for identifier, xy in sorted(coordinates.items()):
            point = Point(xy)
            # Stable source-row tie-break when two segments are equally near.
            candidates = self.tree.query_nearest(point, all_matches=True)
            index = min(int(i) for i in candidates)
            line = self.geometries[index]
            position = line.project(point)
            snapped = line.interpolate(position)
            if position < 1e-7:
                node = self.endpoint(line.coords[0])
                position = 0.0
            elif line.length - position < 1e-7:
                node = self.endpoint(line.coords[-1])
                position = line.length
            else:
                node = ('virtual', index, round(position, 7))
            self.nodes[identifier] = node
            cuts[index].append((position, node))
            self.attachments[identifier] = {
                'entity_id': identifier, 'source_x': point.x, 'source_y': point.y,
                'road_row_1based': index + 1, 'snap_x': snapped.x, 'snap_y': snapped.y,
                'gap_m': point.distance(snapped), 'along_m': position,
                'access_status': 'nearest_road_scenario_only',
            }
        self.adjacency = defaultdict(list)
        for index, (line, (forward, reverse)) in enumerate(zip(self.geometries, self.weights)):
            values = [(0., self.endpoint(line.coords[0])), (line.length, self.endpoint(line.coords[-1])), *cuts[index]]
            ordered = sorted((position, node) for node, position in {node: p for p, node in values}.items())
            for (start, a), (end, b) in zip(ordered, ordered[1:]):
                if end - start <= 1e-9:
                    continue
                fraction = (end - start) / line.length
                if forward >= 0:
                    self.adjacency[a].append((b, forward * fraction))
                if reverse >= 0:
                    self.adjacency[b].append((a, reverse * fraction))

    def distances(self, origin):
        start = self.nodes[origin]
        costs = {start: 0.}
        queue = [(0., 0, start)]
        serial = 0
        while queue:
            cost, _, current = heapq.heappop(queue)
            if cost != costs[current]:
                continue
            for neighbor, weight in self.adjacency.get(current, []):
                candidate = cost + weight
                if candidate < costs.get(neighbor, math.inf):
                    costs[neighbor] = candidate
                    serial += 1
                    heapq.heappush(queue, (candidate, serial, neighbor))
        return {identifier: costs.get(node) for identifier, node in self.nodes.items()}
