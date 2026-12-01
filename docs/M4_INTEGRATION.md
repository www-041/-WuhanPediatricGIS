# M4-I 集成验收与 Windows 运行

本轮在独立集成分支核对原始发布版之后的变化，范围包括运行环境、数据交付约定和合成联调。真实参考层和试算继续沿用各自标签。正式模式需要同版本的 MapGIS 距离矩阵、网络证据、权威边界和组内审批。

## 从克隆到启动

使用 PowerShell 7、Python 3.11、Node 24.15 或更新的 24.x。已有克隆在开始开发前先核对工作区并同步 `main`，再切到自己的分支。以下命令从项目根目录运行。

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e '.[dev,gis-intake]' -r analysis/spatial_analysis/requirements.txt
Push-Location frontend
npm ci
Pop-Location
.\Start-Dev.ps1
```

- WebGIS 在 http://127.0.0.1:5174，FastAPI 文档在 http://127.0.0.1:8001/docs，空间分析服务默认监听 8766。
- 停止使用 `.\Stop-Dev.ps1`。另开实例可用 `.\Start-Dev.ps1 -Instance review -ApiPort 8011 -WebPort 5180 -AnalysisPort 8770`，对应的停止参数为 `-Instance review`。
- 日志在本地 `outputs/dev/`。一键启动检查端口、FastAPI 健康和两条 Vite 代理。空间分析依赖或服务出错时保留业务 API 和网页。需要单独排查时可用 `-SkipAnalysis`，或分别使用原有三个启动入口。
- 保持静态生产站与 API 同源。代理 `/api/` 到 8001、保留原路径。代理 `/spatial-analysis/` 到 8766、去掉该前缀，并给上游发本机 Host（如 `127.0.0.1:8766`）。需同时代理该前缀下的 `/download/`，并保留 `X-Workbench-Token` 请求头。仅部署 `frontend/dist` 不会启动 Python 服务。工作台保存在进程内的会话及分析状态适用于本机使用，多用户部署需要另议会话隔离。

## 验证

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m unittest discover -s analysis/spatial_analysis/scripts -p 'test_*.py'
Push-Location frontend
npm test
npm run typecheck
npm run build
Pop-Location
.\scripts\Test-DevIntegration.ps1
```

烟测用独立端口直接穿过 Vite 代理请求两个服务，核对正式缺数据状态、显式合成模式、14/21 时、K=0/1/2、业务 JSON 导入空间工作台、拒绝混版、专题图 ZIP 和停服后的端口释放。GitHub Actions 使用相同入口和公开合成夹具。

## 本地数据路径

FastAPI 使用 WPGIS_REAL_DATA_DIR 和 WPGIS_TEST_DATA_DIR，综合分析服务可通过 WPGIS_REFERENCE_DIR 和 WPGIS_REVIEW_SCENARIO_DIR 指向已校验的本地版本。缺省值仍为项目内约定的数据目录。真实数据路径与结果包通过组内交付渠道共享。

## 接口与验收记录

- FastAPI `/api/analysis/compare`、`/api/analysis/download`、`/api/layers/optimization` 复用原有模型。[API 参考](API_REFERENCE.md)
- `analysis/spatial_analysis` 提供参考图层转换、结果关联、缺口、优化图和导出。空间工作台 JSON 包的配置、网格、机构、结果、元信息必须同版本。参考图层就绪、试算可显示、正式模型通过验收是三个独立状态。[空间交付和图件清单](SPATIAL_DELIVERY.md)
- 合入前请由业务 API、空间工作台及地图负责人一起复核数据目录和图件接入，正式运行前按研究区、医院、人口与道路交付约定核验。[正式数据集成](REAL_DATA_INTEGRATION.md)
