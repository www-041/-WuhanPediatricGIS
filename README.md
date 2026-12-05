# 武汉市儿科医疗服务时空可达性与资源配置优化研究

WuhanPediatricGIS V1.0 面向武昌区及周边儿科医疗服务，提供人口加权覆盖评价、最大覆盖选址优化（MCLP）和 WebGIS 空间决策界面。研究区包括武昌区主体和石洞街道飞地。用于机动车网络分析的道路范围外扩 5 km。

本次交付对应组内数据版本 `webgis-od-v2026-12-02-final`。安装获批交付包并通过系统校验后，正式计算使用 `REAL_VALIDATED` 数据。综合空间分析内的预计算情景保留 `REAL_SOURCE_SCENARIO` 标签，参考图件保留 `REAL_REFERENCE_ONLY`。新克隆环境可以显式切换到 `SYNTHETIC_TEST_ONLY`，用于验证功能。

## 研究与技术分工

- **MapGIS**：组内空间数据整理、投影统一、机动车路网拓扑、接入与抽样路径交叉核验，以及部分专题制图。
- **Python 3.11+ / pandas / PuLP**：数据契约校验、人口加权覆盖、MCLP优化与命令行工具。正式交付包的全量 OD 来源由交付元信息说明。
- **FastAPI / Uvicorn**：查询、GeoJSON图层、覆盖与优化API，直接调用Python核心模块。
- **Vue 3 / TypeScript / Vite / OpenLayers**：场景控制、地图展示、机构查询和分析结果交互。

```mermaid
flowchart LR
  G[GIS空间处理和路径核验] -->|医院、人口与路网| D[标准化版本数据与验收]
  N[Python有向路网OD] --> D
  D --> P[Python校验、覆盖计算、MCLP]
  P --> A[FastAPI查询与分析接口]
  A <--> V[Vue 3 + TypeScript WebGIS]
  V --> O[OpenLayers地图与结果面板]
  T[data/test 合成夹具] -->|显式演示模式| P
```

## V1.0 功能

- **研究概览**显示机构、儿童人口、需求网格和道路统计，以及门诊时段与行政区分布。
- **空间可达性分析**支持机构搜索定位、14:00 与 21:00 覆盖计算、路网距离阈值、昼夜对比、夜间缺口和优化对比。可查看网格明细、导入同版本成果并导出分析 ZIP。
- **资源配置优化**支持 K=0、1、3、5 情景、推荐延时机构、优化双地图与累计新增覆盖人口。地图可定位主体、飞地或完整研究区。
- **研究成果**提供 11 组已交付专题图的预览与 PNG 下载，图09～11另有已交付的 3 km、5 km PDF。
- 正式模式仅评价工作日普通儿科门诊。模型采用机动车路网净距离，接入段单列，路网裁剪会影响部分跨边界路线。结果估计潜在服务覆盖，仍需结合容量、交通条件、分龄收治和医院实际运营判断。

## 目录结构

```text
analysis/spatial_analysis/ 综合空间分析服务、成果校验与导出
backend/wpgis_api/     FastAPI路由、请求模型、数据服务和正式数据门控
config/                核心分析默认配置
data/test/             SYNTHETIC_TEST_ONLY夹具和测试GeoJSON（可公开）
docs/                  数据契约、架构、API、开发、MapGIS及阶段说明
frontend/              Vue/TypeScript应用、OpenLayers地图、测试及npm锁文件
scripts/               M3真实数据导入、MapGIS交接包生成及矩阵验收脚本
src/wpgis/             Python领域模型、读取验证、覆盖、MCLP、CLI
tests/                 Python核心、API与真实数据验收工具测试
Start-*.ps1 Stop-Dev.ps1 Windows开发启停脚本
data/incoming/         本机真实交付区（不提交）
data/processed/        本机候选/正式数据（不提交）
data/handoff/          本机GIS交接文件（不提交）
outputs/               本地运行、测试和分析产物（不提交）
```

详细职责见[项目结构](docs/PROJECT_STRUCTURE.md)。

## Windows快速启动

需要Git、Python 3.11或3.12、Node.js 22.22.2+或24.15.0+、npm。该版本要求也满足当前锁文件中测试工具的Node engine声明。PowerShell中：

```powershell
git clone https://github.com/www-041/-WuhanPediatricGIS.git
Set-Location -LiteralPath .\-WuhanPediatricGIS
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e '.[dev,gis-intake]' -r analysis/spatial_analysis/requirements.txt
Set-Location frontend
npm ci
Set-Location ..
.\Start-Dev.ps1
```

打开 <http://127.0.0.1:5174>。业务 API 文档为 <http://127.0.0.1:8001/docs>，综合空间分析服务使用 8766 端口。使用 `.\Stop-Dev.ps1` 停止同一脚本启动的服务。

```powershell
# Python及前端验证
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m unittest discover -s analysis/spatial_analysis/scripts -p 'test_*.py'
.\scripts\Test-DevIntegration.ps1
Set-Location frontend
npm test
npm run typecheck
npm run build
Set-Location ..
```

真实数据导入工具依赖栅格与GIS读取库时，安装可选依赖：`.\.venv\Scripts\python.exe -m pip install -e '.[dev,gis-intake]'`。

## 安装组内数据包

1. 从组内授权渠道取得对应版本的 ZIP，核对包内 `PACKAGE-CONTENTS.json` 中的数据版本与 SHA256。
2. 用 `.\Stop-Dev.ps1` 停止项目。备份本地已有的同名数据目录。
3. 按 ZIP 内部相对路径，将 `reference_v1`、`accepted_v1`、`real_scenario_v1` 和 `integrated_figures_v1` 放入 `data/processed/`。例如正式输入应位于 `data/processed/accepted_v1/metadata.json`。
4. 重新运行 `.\Start-Dev.ps1`，在网页选择「真实数据」，从「数据与方法」核对版本和验收状态。

真实 GIS 文件、OD 矩阵、审批材料和本地运行产物由组内共享。公开仓库包含合成测试夹具，正式模式仅在本地交付数据通过验收门控后启用。参见[真实数据接入指南](docs/REAL_DATA_INTEGRATION.md)与[空间交付指南](docs/SPATIAL_DELIVERY.md)。

## 文档导航

- [总体架构](docs/ARCHITECTURE.md) · [项目结构](docs/PROJECT_STRUCTURE.md) · [API参考](docs/API_REFERENCE.md)
- [开发指南](docs/DEVELOPMENT_GUIDE.md) · [协作规范](CONTRIBUTING.md)
- [数据契约](docs/DATA_CONTRACT.md) · [模型说明](docs/MODEL_EXPLANATION.md)
- [MapGIS交接](docs/MAPGIS_HANDOFF.md) · [M3.1网络分析指南](docs/M3_1_MAPGIS_NETWORK_GUIDE.md)
- [真实数据接入](docs/REAL_DATA_INTEGRATION.md) · [开发日志](docs/DEVELOPMENT_LOG.md)

## 许可与数据

本仓库没有声明真实医疗数据、第三方地图数据或MapGIS素材的再分发许可。上传前请遵守各数据源许可和学校/组内授权；敏感真实数据不属于公开仓库内容。

M4-I 三服务安装、启动、联调验证和部署代理见 [集成运行指南](docs/M4_INTEGRATION.md)。图件及空间文件版本约定见 [空间交付指南](docs/SPATIAL_DELIVERY.md)。
