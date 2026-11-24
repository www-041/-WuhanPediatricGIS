# Windows开发指南

## 环境和克隆

需要Git、Python 3.11/3.12、Node.js 22.22.2+或24.15.0+及npm。此范围覆盖当前前端锁文件的引擎要求。项目依赖限定在虚拟环境和`frontend/node_modules`。

```powershell
git clone https://github.com/www-041/-WuhanPediatricGIS.git
Set-Location -LiteralPath .\-WuhanPediatricGIS
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e '.[dev]'
Set-Location frontend
npm ci
Set-Location ..
```

GIS导入脚本额外需要`.\.venv\Scripts\python.exe -m pip install -e '.[dev,gis-intake]'`。

## 启动/停止与调试

```powershell
.\Start-Dev.ps1
# 页面 http://127.0.0.1:5174；API文档 http://127.0.0.1:8001/docs
.\Stop-Dev.ps1
```

改变端口：`.\Start-Dev.ps1 -ApiPort 8011 -WebPort 5180`。默认数据目录由脚本明确设置。API本地配置变量：`WPGIS_PROJECT_ROOT`、`WPGIS_REAL_DATA_DIR`、`WPGIS_TEST_DATA_DIR`、`WPGIS_API_PORT`、`WPGIS_API_HOST`；前端Vite端口为`VITE_PORT`。如单独开发，先运行`Start-Backend.ps1`，再运行`Start-Frontend.ps1`。

后端调试可在`http://127.0.0.1:8001/docs`尝试请求；前端在`frontend`目录运行`npm run dev`，Vite代理会访问本地API。地图数据来自API的WGS84 GeoJSON，OpenLayers只负责展示。页面/地图修改看`App.vue`与`components/MapCanvas.vue`，API调用看`src/api/client.ts`。

## 数据模式

默认正式模式需要新版本目录、完整数据契约、MapGIS来源记录和组内批准。当前真实数据未验收，正式模式应显示pending。演示模式须由用户显式选择，`data/test/`内的人工数据和结果始终标记`SYNTHETIC_TEST_ONLY`。不要把M3候选目录设成已接受目录。

真实数据导入按阶段指南执行：`scripts/m3_ingest.py`将来源数据生成pending候选；`scripts/prepare_m3_1_handoff.py`生成MapGIS网络交接和OD任务；GIS组交付矩阵和metadata后用`validate_m3_1_matrix.py`检查。该工具不会生成网络距离或自动激活正式数据。具体要求见`M3_0_DATA_ACCEPTANCE_REPORT.md`、`M3_1_MAPGIS_NETWORK_GUIDE.md`和`REAL_DATA_INTEGRATION.md`。

## 测试、改动和扩展

```powershell
.\.venv\Scripts\python.exe -m pytest -q
Set-Location frontend
npm test
npm run typecheck
npm run build
Set-Location ..
```

改Python计算或校验后运行相应pytest及全套测试；改API则更新Pydantic schema、测试和`API_REFERENCE.md`；改前端则运行Vitest、typecheck和build；改数据字段同步`DATA_CONTRACT.md`及样例。新增API先补路由请求/响应模型和测试，再加客户端类型/调用与界面。

## 常见问题

- Python依赖不在系统Python：确认使用`.venv\Scripts\python.exe`。
- `Start-Dev.ps1`提示Node缺失：重新安装受支持版本Node.js并重开PowerShell。
- 端口占用：先用`Stop-Dev.ps1`停止本脚本记录的进程，或更换端口。
- 正式数据显示pending：检查正式数据目录、矩阵配对、metadata和验收报告；禁止复制合成数据填补。
- OpenLayers图层空白：检查API状态、GeoJSON是否WGS84以及metadata相对路径。
- MCLP失败：检查输入完整性及PuLP/CBC错误；不可通过放宽验证伪造有效结果。
- npm依赖不一致：在`frontend`目录运行`npm ci`，不要删除或手改锁文件来规避错误。

开发日志见`DEVELOPMENT_LOG.md`。MapGIS工具菜单随版本不同，以本机实际产品帮助为准。
