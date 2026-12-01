# CSV Data Contract

CSV files use UTF-8 or UTF-8 BOM. Headers use the exact English spelling below. IDs are opaque strings and retain leading zeroes. Coordinates must be verified WGS84 (EPSG:4326); do not label GCJ-02 as WGS84. Blank values stay blank. Each dataset folder should include `metadata.json` with source, version, preparation date, CRS, research area, validation notes and `data_label` (`SYNTHETIC_TEST_ONLY` for the fixture; a real-data provenance value for accepted research data).

## Required tables

### `hospitals.csv`

| Field | Type | Rule |
|---|---|---|
| `facility_id` | string | Required, nonblank, stable, unique |
| `name` | text | Required |
| `district` | text | Optional; empty values warn |
| `lon`, `lat` | decimal degrees | WGS84; longitude -180..180, latitude -90..90 |
| `out14`, `out21` | `0`, `1`, blank | Weekday ordinary pediatric outpatient only; blank means unknown, never open |
| `eligible_extension` | optional `0`, `1`, blank | Must be reviewed; candidates with `out21=1` are excluded |
| `age_min`, `age_max` | integer years, blank | Admitting age range. `0 <= age_min <= age_max <= 18`; both fields blank when `age_status=未知` |
| `age_status` | `核实`, `推定`, `未知` | `核实` = stated in the source table; `推定` = inferred from public statements or same-category facilities and **must not be cited as measured**; `未知` = neither |
| `age_confidence` | `高`, `中`, `低`, blank | Only meaningful when `age_status=推定`; blank for `核实`/`未知`. Downstream age-stratified results must report this |

Example: `H001,Example Facility,Example District,114.0000,30.0000,1,0,1,0,14,核实,`. Replace every example with validated data before research use.

Age fields are optional as a group: a producer that cannot supply an age range leaves `age_min`/`age_max` blank and sets `age_status=未知`. A consumer must filter on `age_status=核实` when a measured age range is required, and must not treat inferred values as observed. `hospital_schedule.csv` only carries facilities whose age range is `核实`.

### `population_points.csv`

| Field | Type | Rule |
|---|---|---|
| `grid_id` | string | Required, nonblank, unique |
| `lon`, `lat` | decimal degrees | Verified WGS84 demand-point coordinate |
| `pop_0_14` | finite decimal | Nonnegative estimated number of children aged 0–14 |
| `district` | text | Optional; only used for aggregation with `metadata.json` field `district_verified: true` |

Example: `0007,114.0000,30.0000,125.5,Example District`. Preserve the source raster and its processing log separately.

### `distance_matrix.csv`

| Field | Type | Rule |
|---|---|---|
| `grid_id`, `facility_id` | string | Foreign keys to the two tables above |
| `distance_m` | finite nonnegative decimal or blank | Shortest road-network distance in meters; never straight-line distance |
| `route_status` | `reachable`, `unreachable`, `unknown` | Required preferred form; `reachable` requires a distance; the other states must not use magic numbers |

One row per grid/facility pair. The matrix is complete only when each demand grid has an explicit result for every facility relevant to the scenario. A missing row is unknown, not unreachable. Historical three-column files without `route_status` are accepted with a warning and are not considered complete.

### `hospital_schedule.csv` (optional extended record)

Fields: `facility_id, service_type, day_type, start_time, end_time, age_min, age_max, remark, source`. Service type currently accepts `outpatient_pediatrics`; day types are `weekday`, `weekend`, `holiday`; times are `HH:MM`; the age range is finite, nonnegative and ordered. This file is validated and retained, but current calculations use the explicitly reviewed `out14`/`out21` snapshots. Overnight and holiday schedule interpretation is future work.

### `metadata.json`

Recommended keys: `data_label`, `source`, `source_version`, `prepared_at`, `research_area`, `crs_geographic`, `projection_analysis`, `district_verified`, `distance_method`, `distance_unit`, `study_area_version`, `notes`. For the provided fixture, `data_label` must be exactly `SYNTHETIC_TEST_ONLY` and source/method must say values are artificial.

## CLI outputs

- `validation_report.json`: row counts, errors/warnings with file/row/ID context, completeness and label.
- `coverage_by_grid.csv`, `coverage_summary.json`: covered/uncovered/unknown status, nearest known open facility/distance, and weighted totals.
- `selected_hospitals.csv`, `optimized_coverage_by_grid.csv`, `optimization_summary.json`: selected IDs, retained baseline coverage, optimized totals, gain, status and label.

All output CSVs/JSONs carry `data_label`; CSV summaries also carry `is_synthetic` where applicable. An incomplete matrix may still reveal known covered grids, but unknown grids are never reported as uncovered, and MCLP refuses incomplete inputs.

## Network provenance and formal version gate

Analysis coordinates use the approved projected CRS recorded in `metadata.json`; current MapGIS handoff preparation expects EPSG:4547. CSV/GeoJSON point coordinates are WGS84 only after verified conversion. GCJ-02 is not a valid EPSG declaration and must not be relabelled as WGS84.

The distance matrix is a complete relation for the explicitly approved grid and facility sets. `reachable` requires a finite nonnegative network distance in meters. `unreachable` means the validated network has no route and requires a blank distance. `unknown` means analysis did not establish reachability (including calculation failure) and also requires a blank distance; unresolved `unknown` and missing pairs block formal model readiness. A missing row is not equivalent to either status.

Formal metadata must identify method, source, network/data version, supported distance range, route-check evidence, study area and approval record. If an analysis truncates at a maximum distance, explain how confirmed over-threshold paths differ from unknown/failed paths; do not alter this contract or convert missing rows to unreachable. Use the empty headers in `docs/templates/` for safe format examples. Templates contain no Wuhan records.

Only a new, reviewed version directory may be marked `REAL_VALIDATED`/`accepted`. Validation failure leaves the data in a pending candidate area, and the application must continue returning the existing pending status.
