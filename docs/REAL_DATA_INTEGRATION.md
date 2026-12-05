# M3 Real Data Integration Guide

WebGIS starts in `real_validated` mode. It does not fall back to `data/test/` if the formal folder is missing or invalid. The team must approve a specific version before its results can be shown as real.

## 1. Directory layout

Keep immutable, versioned deliveries separate:

```text
data/processed/accepted_v1/
  hospitals.csv
  hospital_schedule.csv       # when the verified schedule table is ready
  population_points.csv
  distance_matrix.csv         # may instead be under data/analysis/network_v1/
  network_metadata.json       # M3.1 matrix evidence and supported distance
  metadata.json
  layers/
    roads.geojson
    study_area.geojson
```

Use `WPGIS_REAL_DATA_DIR` to point the backend at a versioned folder that combines or copies the accepted tables. Do not edit `data/test/` to make it look like real data. Preserve source Excel, raster, Shapefile and MapGIS projects in the group’s approved storage, not in Git.

## 2. CSV tables

Use the current [data contract](DATA_CONTRACT.md): stable string `facility_id` and `grid_id`, verified WGS84 longitude/latitude, population `pop_0_14`, `out14`/`out21`, and one `distance_matrix.csv` record for each relevant grid/facility pair. Route statuses are `reachable` with measured `distance_m`, `unreachable` with blank distance, or `unknown` with blank distance. Distances are shortest MapGIS road-network meters. Missing pairs and unknown routes are not zero and are not unreachable.

Do not encode straight-line distance as network distance. Preserve ordinary outpatient vs emergency service distinctions. Unknown opening states must be investigated before approval.

## 3. Metadata and explicit approval

After source, CRS, route sample and pair completeness are reviewed, set these fields in that version’s `metadata.json`:

```json
{
  "data_label": "REAL_VALIDATED",
  "acceptance_status": "accepted",
  "source_version": "accepted_v1",
  "research_area": "组内确认后的研究区名称",
  "crs_geographic": "EPSG:4326",
  "projection_analysis": "经GIS负责人确认的投影",
  "distance_method": "经验证的MapGIS道路网络最短路径",
  "distance_unit": "m",
  "geojson_layers": {
    "roads": "layers/roads.geojson",
    "study_area": "layers/study_area.geojson"
  },
  "district_verified": false,
  "notes": "记录数据来源、处理时间、样本路径核验和审批人/日期"
}
```

These values are a gate, not a substitute for review. The app also loads and validates the CSV tables; the dataset must be complete and have no validation errors before the API reports formal mode ready. Do not set approval fields until the group accepts the source files and MapGIS network evidence.

## 4. GeoJSON and coordinate reference

Serve RFC 7946 GeoJSON FeatureCollections with WGS84 longitude/latitude coordinates. `roads.geojson` may contain `LineString`/`MultiLineString`; `study_area.geojson` may contain `Polygon`/`MultiPolygon`. Facility and population point layers are generated from the accepted CSV tables. The API rejects layer paths that escape the selected dataset directory. OpenLayers reads WGS84 and transforms features to its display projection.

An OpenStreetMap tile backdrop is used only in accepted real mode. If tiles cannot load, vector layers and controls remain usable. Synthetic mode deliberately has no online basemap.

## 5. Versioning and validation

1. Copy each group delivery into a new version folder; record file hashes or a delivery manifest, preparation date, input versions, CRS, MapGIS version and sample-route references.
2. Run the existing validator before approval:

   ```powershell
   .\.venv\Scripts\python.exe -m wpgis.cli validate --data-dir data/processed/accepted_v1 --output-dir outputs/validation_accepted_v1
   ```

3. Review every error and warning. Reconcile IDs, pair completeness, duplicate pairs, coordinates, status fields, population totals, units and a manually checked set of MapGIS routes.
4. Only after group acceptance add the formal markers in `metadata.json`; restart the backend so it sees the accepted file version.
5. In the UI, choose “正式数据” to use the formal directory. A missing marker or incomplete data remains pending; there is no synthetic fallback.

For the current M3.1 candidate input package and MapGIS OD task workflow, follow [M3.1 MapGIS network guide](M3_1_MAPGIS_NETWORK_GUIDE.md). A GIS matrix can first be checked with `scripts/validate_m3_1_matrix.py`; this helper produces a report only and never activates a formal dataset. It expects the matrix's exact approved facility set, method/source/version, supported maximum distance, EPSG:4547, route samples and explicit approval metadata.

## 6. Common failures

- **“真实数据待接入”**: verify the configured directory, required CSVs, metadata marker and complete matrix.
- **Unknown/incomplete network status**: export a row for each required pair and use the correct route status; never impute zero or line distance.
- **GeoJSON layer unavailable**: confirm the relative path under `geojson_layers` exists inside the version folder and is valid WGS84 FeatureCollection.
- **Wrong point placement**: verify WGS84 and source coordinate system; convert GCJ-02 only through a documented, approved workflow.
- **No online basemap**: check internet access; accepted local vectors still render. Synthetic mode intentionally disables remote tiles.
- **Selected research boundary not settled**: keep `research_area` pending and do not label the dataset with Wuchang-only scope until the group confirms cross-boundary facilities and network extent.

### 陈淼的本地字段核对及复现

当前医院导入 CSV 有 147 条记录。机构ID、机构名称、经度、纬度、14点门诊、21点门诊分别对应 facility_id、name、lon、lat、out14、out21。经纬度应与同批 WGS84 点图层交叉核验；21点急诊单独保存。源表没有 eligible_extension，待医院组按机构 ID 交付审核名单。人口需求点 DBF 有 94 条记录，pid 对应 grid_id，lon、lat 对应地理坐标，pop_0_14 是逐网格儿童人口权重。保留原始 ID，使用同一批网格面的 ID 联接模型结果。以上为候选材料清点，正式范围与版本以验收记录为准。

在 PyCharm 项目根目录终端运行以下命令，可重新生成 outputs/chen_miao_synthetic 下的昼夜及优化对比汇总、逐网格 CSV 和完整 JSON：

```powershell
.\.venv\Scripts\python.exe -m scripts.export_synthetic_scenarios
```


### 2026-12-01 本机后端接入复核

已用仓库 build_supply_dataset.py 和本地原始医院包生成 data/processed/supply_v2026-11-19，保留默认 REAL_PENDING_REVIEW 标签。输出147家医院、81条服务时段、119家模拟延时候选（A层28、B层91）。脚本校验通过，112个告警计数来自2类提示，分别为25条急诊口径提示和87家时段表缺失提示。

独立核对医院ID唯一、候选名单与 eligible_extension 完全一致、候选均为夜间关闭、服务时间表外键有效。60家有时段记录的机构按左闭右开时间区间核对14:00和21:00快照，未发现差异。详细结果保存在同目录 backend_intake_check.json。

需要与供给组统一一个统计差异。生成的 hospitals.csv 中 out14=1 为139家，包括135家“开放”和4家“部分工作日开放”。SUPPLY_ACCEPTANCE.md 的135家汇总及83.7%昼夜下降幅度采用了排除部分工作日机构的口径。当前模型直接使用快照字段，会纳入这4家。正式报告与模型需要统一口径，原始值已保留。

正式计算仍待同版本人口表和验收道路矩阵。供给侧 metadata 的 distance_unit=km 和 distance_method=points_to_boundary_shortest 描述圈层距离，合并模型数据时需要另建米制道路距离元数据。119家为规则筛选的模拟候选，尚需组内确认；5家24小时口径和87家年龄未知仍需保留局限说明。

### 2026-12-01 陈淼本机端到端联调

当前 main 提交 ee1f98c。补齐空间分析依赖及 rasterio，使用项目内 .npm-cache 完成 npm ci。后端 pytest 79项通过，空间分析 unittest 49项通过，前端33项通过，TypeScript检查与生产构建通过。

Test-DevIntegration.ps1 完整执行成功，包含网页与两条服务代理、正式缺数据 pending、合成昼夜覆盖300/180、K=0/1/2覆盖180/280/300、业务JSON导入空间工作台、混版拒绝且保留原状态、专题图ZIP下载及内容检查、服务独立停用和端口释放。测试服务已停止。该脚本仅检查ZIP中存在网格图层及至少一张图09—11 PNG，本次未进行浏览器视觉或图件版式验收。

本机 Node v24.14.1，安装时 abbrev/nopt 提示所支持24.x版本至少为24.15.0；本次安装、测试、构建与联调均成功。复现时建议按M4说明使用24.15或更新24.x。真实道路矩阵与正式审批仍待交付。

运行日志位于 outputs/dev/smoke-2c35182851424f49962eab45014d6637-ffbc47fda16d4f959512b7e2d03d10ac/。

### 导出成果复核补充

2026-12-01 已生成 outputs/chen_miao_visual_check，逐张检查合成图09、10、11，中文标题、图例、网格编号、数据标签和人口统计清晰可读。图09昼夜300/180、图10未覆盖120、图11优化180到280新增100，与合成模型一致。该目录同时保留CSV、GeoJSON、Shapefile、输入来源和统计JSON。图件当前180 dpi，属于合成联调样例；正式图件需按任务书用真实验收数据并完成制图要求。

加强 Test-DevIntegration.ps1 的下载检查，要求图09、10、11及网格GeoJSON全部存在，避免仅一张图存在就通过。

### 2026-12-01 供给组口径回执（张文煊）

针对前文两处待统一项，供给侧已改代码并重出数据，`supply_v2026-11-19` 现口径如下：

- **14:00 开放 135 家**（不是 139）：4 家“部分工作日开放”不满足“工作日开放”，`out14` 记 0。契约表与源表《说明与统计》合计行一致。
- **21:00 开放 34 家**（原 22 家）：源表判为“临界”的 12 家（门诊恰于 21:00 结束）按在诊计入 `out21=1`。台账 `out21_source` 保留原值、`out21_verdict` 前置“原判临界”说明，可随时回溯。
- **延时候选 107 家（A 层 16、B 层 91）**：原 119 家含上述 12 家临界机构，按新口径它们 21:00 已在诊，不再属于“需延时”。
- **收治年龄已补齐**：`hospitals.csv` 新增 `age_min` / `age_max` / `age_status` / `age_confidence`，147 家中 60 家为 `核实`、87 家为 `推定`。**`hospital_schedule.csv` 仍只含 60 家年龄已核实机构**，不受影响。

后端与模型接入注意：`hospitals.csv` 由 8 列扩为 12 列，按列名读取不受影响，**按列序号硬编码的需要检查**；按年龄筛选时请加 `age_status == "核实"` 条件，避免把推定年龄当实测使用。

### 2026-12-02 边界统一回执（张文煊）

B01（赵新雨）已于 2026-12-02 交付统一边界包，供给侧已接入并重出全部产物：

- **边界**：`06_给A组_边界包/wuchang_boundary_gk38.shp`（EPSG:4547），单要素双部件，主体 96.382 km² + 石洞街道飞地 3.792 km² = 100.175 km²；另附 `research_zone_5km_gk38.shp`（561.792 km²，147 家全部在内）
- **圈层改由脚本计算**，不再沿用源表「圈层」字段：区内=核心、边界外 0–2 km=紧邻、2–5 km=周边。结果 **核心 31 / 紧邻 43 / 周边 73**（原 30/44/73）
- **3 家与上游不同**：WH137 武汉方泰医院 紧邻→核心、WH076 汉阳区洲头街 紧邻→周边（2.072 km）、WH187 江夏区纸坊街 周边→紧邻（1.598 km）。台账 `ring` 为新值、`ring_source_value` 保留源表原值
- **图件**：三张图改为双部件边界 + 飞地插图（主图幅 141 家，飞地及周边 6 家入插图），旧版“主环、缺飞地”问题消除
- **契约表未加列**：`hospitals.csv` 仍是 12 列，圈层只在 `supply_review_log.csv`（`ring`/`ring_source_value`/`ring_in_enclave`/`in_zone_5km`）与图层 `TIER` 字段中；后端若要用圈层，请从这两处取，不要自己按坐标重算，否则又会与统计表不一致
- 校验项由 20 增至 23（新增 `RING_CROSSCHECK`、`RING_OUTSIDE_ZONE`、`ENCLAVE_FACILITIES`），错误 0

### 2026-12-03 陈淼接入复核

在提交7685dcb上复核。使用最新版build_supply_dataset.py和本地医院源表生成 data/processed/supply_local_2026-12-03。因本机未交付B01边界及年龄推定表，显式采用 --boundary none --research-zone none --age-inference none，圈层保留源表，87家年龄仍未知。metadata使用独立source_version=supply_local_2026-12-03及acceptance_status=pending，避免与组内完整交付包混版。

本地输出147家医院、14:00开放135家、21:00开放34家、107家模拟候选（A16/B91）、81条服务时段。医院ID唯一、候选集合一致且全部夜间关闭等检查通过。与本地旧版相比16家状态或候选字段变化，backend_changes.csv逐项列出；backend_intake_check.json保存核对结果。最新供给口径覆盖本记录2026-12-01的139/22/119统计，21:00结束时刻按在诊处理。

验证结果为pytest 82项、前端34项、空间分析49项通过，类型检查及构建通过，完整Test-DevIntegration.ps1通过并释放测试端口。空间分析测试有临时DBF未关闭的ResourceWarning，测试结果成功。此轮未进行新版网页浏览器视觉验收。

当前仍待交付B01主体及5km外扩区文件、同批人口表与栅格、正式道路矩阵和network_metadata及组内验收记录。医院年龄推定表可由供给组交付并保留推定标记。缺这些材料时不能复现完整同版本reference/real_scenario包或生成正式覆盖结论。

### 2026-12-05 真实覆盖评价与MCLP计算

本机accepted_v1通过正式接口校验，版本webgis-od-v2026-12-02-final，142个网格、147家医院、20,874条OD关系，儿童人口估计114,484.46038551908。沿用交付包已有验收标记，计算3/5km、14:00/21:00现状及夜间K=0/1/3/5，共12组情景。

复现入口为 python -m scripts.run_real_analysis --out outputs/<新的目录>，目标目录必须不存在。脚本通过真实API导出汇总CSV、逐网格CSV、完整JSON、8个优化GeoJSON和verification.json。独立用OD可达集合并集及人口权重核对逐网格状态、覆盖人口、新增人口、候选资格和K上限，记录输入文件SHA256。

修复覆盖结果汇总中研究区与距离方法的固定描述，改为读取输入元数据。距离来源为交付包描述的Python有向Dijkstra并经MapGIS样例交叉核验，distance_m为道路网内净距离。接入段不计入，医院容量、年龄收治范围和延时意愿不作为此次优化约束。结果为该口径下潜在覆盖，允许等价最优设施集合。5km K=5本次选中4家符合至多K家约束。

最终输出目录 outputs/real_analysis_2026-12-05_verified。修改后pytest 95项通过。
