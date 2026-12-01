# 武汉市儿科医疗服务时空可达性与资源配置优化研究

本项目围绕儿童医疗服务空间分布与交通可达性，构建人口加权覆盖评价、最大覆盖选址优化（MCLP）和WebGIS辅助决策原型。当前以武昌区及周边作为数据准备范围，**权威研究边界仍待组内确认**。

> **真实数据尚未验收。** 当前没有正式MapGIS道路距离矩阵，因此不发布真实覆盖率或优化结果。默认正式模式显示“真实数据待接入”。`data/test/`是人工构造的算法测试夹具，所有相关结果均为`SYNTHETIC_TEST_ONLY`，不代表武汉真实研究结果。

## 研究与技术分工

- **MapGIS**：组内空间数据整理、投影统一、机动车路网拓扑/接入核验、网络最短路径和专题制图。项目尚未集成MapGIS SDK或IGServer。
- **Python 3.11+ / pandas / PuLP**：数据契约校验、人口加权覆盖计算、MCLP优化与命令行工具。
- **FastAPI / Uvicorn**：查询、GeoJSON图层、覆盖与优化API，直接调用Python核心模块。
- **Vue 3 / TypeScript / Vite / OpenLayers**：场景控制、地图展示、机构查询和分析结果交互。

```mermaid
flowchart LR
  G[MapGIS空间处理与网络分析] -->|医院/人口/路网/距离矩阵| D[标准化版本数据与验收]
  D --> P[Python校验、覆盖计算、MCLP]
  P --> A[FastAPI查询与分析接口]
  A <--> V[Vue 3 + TypeScript WebGIS]
  V --> O[OpenLayers地图与结果面板]
  T[data/test 合成夹具] -->|显式演示模式| P
```

## 当前状态

| 阶段 | 实际状态 |
|---|---|
| M0/M1 | Python数据契约、覆盖计算、MCLP和CLI已实现；小样本手算测试通过 |
| M2 | FastAPI + Vue 3 + OpenLayers原型已实现，真实模式无合成回退 |
| M3.0 | 已导入147家候选机构、94个人口需求点及道路候选文件；边界、坐标/资格及路网尚未最终验收 |
| M3.1准备 | 已准备MapGIS交接包和13,818组候选OD清单；网络分析结果未交付 |
| 正式分析 | pending；没有正式矩阵，不计算真实覆盖率或优化方案 |

## 功能

- 医疗机构检索、详情和工作日14:00/21:00普通儿科门诊筛选。
- 合成数据模式的人口覆盖率计算和MCLP选址情景求解。
- 医院、人口、路网、研究区及覆盖结果GeoJSON图层展示。
- CSV数据验证、CLI结果导出、API错误和验收门控。
- 真实数据矩阵校验工具及MapGIS交接清单。

当前仅支持工作日普通儿科门诊情景。急诊与门诊分开记录，正式分析、真实机构资格、MapGIS路网分析和正式结果导出仍待验收。

## 目录结构

```text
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

打开<http://127.0.0.1:5174>；API文档为<http://127.0.0.1:8001/docs>。使用`.\Stop-Dev.ps1`停止脚本启动的服务。也可分别运行`Start-Backend.ps1`与`Start-Frontend.ps1`。

```powershell
# Python及前端验证
.\.venv\Scripts\python.exe -m pytest -q
Set-Location frontend
npm test
npm run typecheck
npm run build
Set-Location ..
```

真实数据导入工具依赖栅格与GIS读取库时，安装可选依赖：`.\.venv\Scripts\python.exe -m pip install -e '.[dev,gis-intake]'`。

## 数据使用与隐私

公开仓库只包含小型合成测试夹具。真实医院/人口源文件、候选成果、MapGIS工程及矩阵应通过组内获批共享盘单独获取，按[真实数据接入指南](docs/REAL_DATA_INTEGRATION.md)放入本地`data/incoming/`并生成版本候选；不要经GitHub传输。正式数据需要完整MapGIS距离矩阵、来源元信息、边界/资格核验和明确组内批准，才可进入正式目录。

## 文档导航

- [总体架构](docs/ARCHITECTURE.md) · [项目结构](docs/PROJECT_STRUCTURE.md) · [API参考](docs/API_REFERENCE.md)
- [开发指南](docs/DEVELOPMENT_GUIDE.md) · [协作规范](CONTRIBUTING.md)
- [数据契约](docs/DATA_CONTRACT.md) · [模型说明](docs/MODEL_EXPLANATION.md)
- [MapGIS交接](docs/MAPGIS_HANDOFF.md) · [M3.1网络分析指南](docs/M3_1_MAPGIS_NETWORK_GUIDE.md)
- [真实数据接入](docs/REAL_DATA_INTEGRATION.md) · [开发日志](docs/DEVELOPMENT_LOG.md)

## 许可与数据

本仓库没有声明真实医疗数据、第三方地图数据或MapGIS素材的再分发许可。上传前请遵守各数据源许可和学校/组内授权；敏感真实数据不属于公开仓库内容。

M4-I 三服务安装、启动、联调验证和部署代理见 [集成运行指南](docs/M4_INTEGRATION.md)。图件及空间文件版本约定见 [空间交付指南](docs/SPATIAL_DELIVERY.md)。
