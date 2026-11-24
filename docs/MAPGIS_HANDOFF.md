# MapGIS and Data Team Handoff

For the current project-specific EPSG:4547 input package, OD task lists and matrix validator, see [M3.1 MapGIS network guide](M3_1_MAPGIS_NETWORK_GUIDE.md). The generated package is local-only and contains candidate data; it is not an authoritative study area or an accepted network.

This Python package consumes tabular analysis outputs. It does not build road topology, geocode hospitals, process rasters or automate MapGIS. Before real results are produced, the group must agree on a local study area, network extent/buffer, analysis projection, point snapping rules, travel scenario and validation sample paths. Keep hospitals and usable road connections just outside the population boundary when they can affect access.

## Deliveries by data lead

1. **Hospital lead:** `hospitals.csv`, stable facility IDs, manually checked names/coordinates and source; distinguish routine pediatric outpatient from emergency service; confirm weekday 14:00 and 21:00 states. Keep the original workbook and cleaning log outside this package. Coordinate source/CRS must be explicit.
2. **Population lead:** retain the four source GeoTIFFs and processing log; verify CRS, nodata, pixel alignment and extent; sum the 0–1, 1–4, 5–9 and 10–14 layers cell by cell; export study-area demand points as `population_points.csv` with stable grid IDs, estimated population and verified WGS84 coordinates.
3. **Road/GIS lead:** validate network topology, barriers/bridges/tunnels, directionality and connectivity. Use MapGIS to calculate shortest network distance in meters from each population point's agreed road access point to each relevant hospital access point. Save the MapGIS project, parameters and sample route evidence.
4. **Analysis lead:** export the one-row-per-pair `distance_matrix.csv` and source metadata. Use explicit `reachable` + measured meters, `unreachable` + blank, or `unknown` + blank; do not encode failure as 0 or 999999. State whether every grid/facility relation was processed; check pair completeness.

## Example export schema

```csv
grid_id,facility_id,distance_m,route_status
GRID_00001,FAC_0001,1842.7,reachable
GRID_00001,FAC_0002,,unreachable
GRID_00002,FAC_0001,,unknown
```

Values above are field examples only, not Wuhan measurements. Distances must come from the validated MapGIS road network. No straight-line substitution is accepted.

## Validation and use

Place a versioned real dataset in a new folder under `data/processed/` or `data/analysis/`; do not replace `data/test/`. Add `metadata.json`. Run `python -m wpgis.cli validate --data-dir <folder> --output-dir outputs/<new-validation-folder>`. Fix errors and resolve completeness warnings. Inspect the report before running coverage. For full coverage and MCLP, include every required grid/facility result, including explicit unreachable pairs; unresolved `unknown` remains unknown and blocks optimization.

Before accepting a matrix, manually compare several MapGIS routes to exported distances, inspect units and CRS, check hospital/population points snap to the intended network, and reconcile row counts against source IDs. Document routing mode (e.g. driving), road restrictions, boundary/buffer, MapGIS version and distance method. MapGIS product version, SDK and license remain unverified; no MapGIS SDK feature is claimed here.
