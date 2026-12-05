# Development Log

## 2026-11-17 — M0 + M1 (synthetic acceptance only)

### Environment and installation

- Work folder: `D:\WuhanPediatricGIS`; initial scan found no README, source tree, data or Git repository, so the new project files were added without replacing user files.
- System `python`: 3.11.6; system pip initially 23.2.1. The `py` launcher failed because it points to missing `E:\python3\python.exe`; project work used `python` and `.venv` only.
- Created `.venv`; upgraded its pip to 26.3; editable install completed with pandas 3.1.1, PyYAML 6.0.3, PuLP 3.2.2, pytest 9.2.0 and CBC bundled with PuLP. A pip latest-version check emitted a network warning after upgrade; dependency installation itself succeeded.

### Commands actually run

```powershell
python --version
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e '.[dev]'
.\.venv\Scripts\python.exe -m pip install 'PuLP>=3.2,<3.3'
.\.venv\Scripts\python.exe -m wpgis.cli validate --data-dir data/test --output-dir outputs/test/validate
.\.venv\Scripts\python.exe -m wpgis.cli coverage --data-dir data/test --time 14:00 --day-type weekday --service outpatient_pediatrics --threshold-m 3000 --output-dir outputs/test/coverage_1400
.\.venv\Scripts\python.exe -m wpgis.cli coverage --data-dir data/test --time 21:00 --day-type weekday --service outpatient_pediatrics --threshold-m 3000 --output-dir outputs/test/coverage
.\.venv\Scripts\python.exe -m wpgis.cli optimize --data-dir data/test --time 21:00 --day-type weekday --service outpatient_pediatrics --threshold-m 3000 --k 0 --output-dir outputs/test/optimize_k0
.\.venv\Scripts\python.exe -m wpgis.cli optimize --data-dir data/test --time 21:00 --day-type weekday --service outpatient_pediatrics --threshold-m 3000 --k 1 --output-dir outputs/test/optimize_k1
.\.venv\Scripts\python.exe -m wpgis.cli optimize --data-dir data/test --time 21:00 --day-type weekday --service outpatient_pediatrics --threshold-m 3000 --k 2 --output-dir outputs/test/optimize_k2
.\.venv\Scripts\python.exe -m pytest -q
```

### Verification outcome

- Final automated suite: **36 passed, 0 failed** (`36 passed in 2.34s`). CBC was available from the isolated PuLP installation.
- CLI validation: 3 hospital rows, 5 population rows, 15 distance pairs, 3 schedule rows; **0 errors, 0 warnings, complete=true**.
- T04 coverage: 14:00 = 300/300 (100%); 21:00 = 180/300 (60%).
- T04 MCLP: K=0 = 180 (gain 0); K=1 selects H002 = 280 (gain 100); K=2 selects H002 + H003 = 300 (gain 120). G004 contributes 40 once despite both candidates covering it.
- All CLI outputs in `outputs/test/` are derived from the artificial fixture and carry `SYNTHETIC_TEST_ONLY` labels. They are not Wuhan research findings.
- Output collision protection, BOM/leading-zero IDs, invalid input, unknown routes/opening states, incomplete matrices, zero population, empty candidates, inclusive threshold, overlapping coverage and CLI exports are covered by tests.

### Delivered and pending

- Delivered: runnable package/config, data contract and validators, synthetic fixtures, coverage and MCLP calculations, CLI, outputs, README, model explanation and MapGIS handoff instructions.
- Pending: accepted hospital points/schedules, aligned 0–14 population grid, verified study area/projection, topologically validated MapGIS network and complete network-distance matrix. MapGIS version, SDK availability/license, real route validation and any user interface are not verified or implemented.
- Next: place the accepted versioned files under a new folder in `data/processed/` / `data/analysis/`; include source metadata and explicit route status for every relevant grid/facility relation; run `validate` and resolve warnings before generating real coverage. Do not use `data/test/` or `outputs/test/` for final maps/reports.

## 2026-11-17 — M2 WebGIS

### 实施内容

- 新增 FastAPI 后端 `backend/wpgis_api/`，直接复用 `wpgis` 覆盖率和 PuLP MCLP 函数；提供健康、元信息、数据状态、情景、机构查询、GeoJSON 图层、覆盖计算与优化接口。正式数据通过 metadata 审批标记及现有完整性校验双重门控；缺失或不完整时不回退到合成结果。
- 新增 Vue 3 / TypeScript / Vite / OpenLayers 页面、API 客户端和组件测试。默认正式模式仅显示待接入；用户明确切换后才载入 `SYNTHETIC_TEST_ONLY` 夹具。地图点、线、面图层均可载入；合成坐标是抽象测试几何，不用作距离计算且不显示在线底图。
- 新增 PowerShell 独立/一键启停脚本、`.gitignore` 前端构建忽略规则、`docs/REAL_DATA_INTEGRATION.md` 与本 README 的运行说明。

### 安装、检查与实际运行命令

```powershell
Set-Location D:\WuhanPediatricGIS
.\.venv\Scripts\python.exe -m pytest -q
Set-Location frontend
npm --cache ..\.npm-cache install
npm test
npm run typecheck
npm run build
npm audit --audit-level=low
Set-Location ..
.\Start-Dev.ps1
```

- 后端：**56 passed，0 failed**（保留 M0/M1 的 36 项，并新增 20 项 API/数据门控测试；6.62 秒）。
- 前端：**3 个测试文件、11 项通过**；Vue/TypeScript 类型检查通过；生产构建通过（Vite 8.3.8，209 modules）；npm audit **0 vulnerabilities**。
- Windows 一键启动脚本实际启动 API `127.0.0.1:8001` 与 Vite `127.0.0.1:5174`；`/api/health`、`/docs` 和网页均返回 200。真实模式状态为 pending，明确显示“真实数据待接入”。
- 浏览器实测合成模式：14:00 覆盖 300/300、100%；21:00 覆盖 180/300、60%；K=0 保持 180；K=1 选择 H002、覆盖 280；K=2 选择 H002/H003、覆盖 300。K=2 结果返回 5 个唯一网格行，G004 仅计 40 人一次，没有因两个候选机构重复计数。所有界面和 API 分析结果均带 `SYNTHETIC_TEST_ONLY`。
- 真实模式覆盖请求实测返回 HTTP 409 `REAL_DATA_NOT_ACCEPTED`，不输出研究统计值。浏览器检查确认 OpenLayers 地图可缩放/平移，合成点、人口点、测试线及抽象面均可见，切换时段后机构与图层会更新；覆盖分析和优化会经 Vite 代理调用运行中的 Python API。

### 本轮运行产物

- Vite 生产构建：`frontend/dist/index.html`、`frontend/dist/assets/index-CCzXeItA.css`、`frontend/dist/assets/index-D3Pl5BKa.js`（ignored build outputs）。
- Windows 启动日志：`outputs/dev/20261117_213527/backend.log`、`backend.error.log`、`frontend.log`、`frontend.error.log`；启动进程记录位于 `outputs/dev/processes.json`。测试日志和 `outputs/` 已列入忽略规则，不进入 Git 交付。

### 尚未完成与数据接入

- 当前没有组内验收的医院/服务时间、儿童人口需求点、研究区边界或 MapGIS 路网距离矩阵；系统没有生成任何真实武汉覆盖率或优化方案。
- MapGIS SDK/IGServer、Desktop 自动化和真实道路分析不在 M2 范围内。M3 需要按 `docs/REAL_DATA_INTEGRATION.md` 交付带稳定 `facility_id` / `grid_id` 的医院和人口 CSV、每个相关网格-医院组合的 `distance_matrix.csv`（`route_status` + MapGIS 实测米制 `distance_m`）、验收 metadata 及 WGS84 GeoJSON 图层；GIS 负责人/组长完成来源、坐标系、完整性和样本路线核验后，才可标记 `REAL_VALIDATED` / `accepted` 并启用正式分析。

## 2026-11-24 — M3.0 真实GIS数据导入与验收

- 三个组员交付ZIP已复制进`data/incoming/source_archives/`并完成CRC/哈希登记和安全解压。共检查11个Shapefile及侧车文件；没有改动原件、M1夹具或M2前后端。
- 新增`wpgis.m3_intake`保守映射逻辑和`scripts/m3_ingest.py`导入工具。候选医院147条、人口点94条、人口栅格像元94个；项目分析参考系EPSG:4547，WebGeoJSON输出EPSG:4326。急诊和普通门诊分别记录；不确定的开放状态、年龄范围保持空白；源字段和问题清单可追溯。
- 新增`gis-intake`可选依赖组、M3.0报告/数据交接目录说明和自动化校验测试。候选结果写入`data/processed/pending_m3_0/`，标签为`REAL_CANDIDATE_PENDING_M3_0`。
- 医院边界、GCJ-02坐标来源转换、年龄资格和道路拓扑尚待GIS组确认；医院和人口道路接入平面间隙仅用于异常筛查。交付中不存在完整`distance_matrix.csv`，没有生成路网距离、真实覆盖率或MCLP效果。正式数据仍为pending。
- 实际验证：导入命令成功生成147家医院、94个人口点和7个可解析GeoJSON图层；Python 63项通过，Vue 11项通过，`npm run build`（含类型检查）通过。API服务进程未运行；TestClient直接访问数据状态接口返回HTTP 200且`state=pending`。

## 2026-11-24 — M3.1 网络分析准备

- 新增`data/handoff/m3_1_network/`：医院/人口EPSG:4547点Shapefile、源机动车道路Shapefile、两个候选面、ID及源字段交叉表、道路接入异常、待审核机构、方向权值确认模板、13,818组全量OD清单和15组真实候选点5×3样例。OD文件没有距离字段；边界与审批均标记pending。
- 新增`wpgis.network_matrix.validate_distance_matrix`和`scripts/validate_m3_1_matrix.py`，校验ID外键、全配对、重复键、距离/状态、单位、网络来源/版本、EPSG:4547、最大支持距离、阈值截断语义、未知路线和组内批准。脚本仅产出报告，不创建accepted数据。
- 新增`docs/M3_1_MAPGIS_NETWORK_GUIDE.md`说明交接目录、GIS核验顺序、MapGIS版本相关菜单以实际软件为准、批量导出格式、异常语义、运行命令和M3.2门槛。当前没有运行MapGIS网络分析，也没有真实距离矩阵。

## 2026-11-24 — 公共仓库工程整理与首次发布

- 完善公开版README、架构、项目结构、API参考、Windows开发指南、数据模板和贡献规范；更新真实数据状态、API错误门控、Windows启动流程与安全忽略规则。
- 公开提交仅包含源码、文档、锁文件、启动脚本和`SYNTHETIC_TEST_ONLY`夹具。真实incoming/processed/handoff数据、M3.0明细报告、日志、缓存、MapGIS文件及内部计划均未上传。
- 安装前端锁定依赖`npm ci`成功；报告0项依赖漏洞。Python测试70项通过，前端测试11项通过，typecheck和生产构建通过。
- 首次发布到Public仓库`https://github.com/www-041/-WuhanPediatricGIS`，分支`main`；本次首次提交ID记录见Git。远程main与本地提交一致。

## 2026-12-01 — M4-I 系统集成

- Windows一键脚本登记和检查三个服务，测试环境运行Vitest时跳过综合分析服务自动启动。统一依赖安装及生产代理写入集成指南。
- 新增空间交付清单审计工具、专题图登记约定、合成跨服务验收脚本及GitHub Actions。真实审计材料由组内共享。
- 合成联调通过业务结果导入、混版拒绝、专题图ZIP和停服验证。Python 79项、空间分析49项、前端33项、TypeScript检查和生产构建通过。

## 2026-12-05 — V1.0 最终交付

- 完成中文 WebGIS 工作台、机构搜索与覆盖分析、MCLP 求解、地图同步定位、三类空间分析详情及专题图展厅。分析详情按当前情景生成结果解读，技术出处集中到「数据与方法」。
- 对应数据版本为 `webgis-od-v2026-12-02-final`。正式业务数据、参考图件、真实来源试算和合成夹具分别保留各自标签。安装步骤见 README，真实数据包通过组内渠道交付。
- 最终本地复验通过 Python 核心与 API 95 项、空间分析 52 项、Vue 44 项、TypeScript 检查、Vite 生产构建及 Windows 三服务集成。4 个覆盖情景与 8 个优化情景的统计及逐格结果均与同版本交付基准一致。
- 在线街道底图依赖 OpenFreeMap。构建保留主 JavaScript 包体积提示。研究口径和模型限制见 README。
- 版本对应的代码提交可通过 `git log -1 --format=%H --grep="^release: finalize V1.0 WebGIS UI and analysis experience$"` 查询。
