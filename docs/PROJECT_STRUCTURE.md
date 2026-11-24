# 项目结构与代码导航

下表基于当前仓库文件。修改接口、字段或计算规则时同步更新对应测试和[API/数据文档](API_REFERENCE.md)。

| 路径 | 职责 | 输入与输出 | 修改注意 |
|---|---|---|---|
| `src/wpgis/domain.py` | Dataset、验证报告和分析结果领域结构 | CSV表 -> 对象 | 对象字段变化需同步IO、API和测试 |
| `src/wpgis/io.py`、`validation.py` | CSV/metadata加载与数据契约验证 | 目录 -> Dataset/报告 | 未知不可当作不可达或关闭 |
| `src/wpgis/coverage.py` | 人口加权覆盖计算 | Dataset、情景、网络阈值 -> 分网格/汇总 | 路网距离限定米；不得用几何近似替代 |
| `src/wpgis/optimization.py` | PuLP MCLP模型与求解 | 完整Dataset、阈值、K -> 机构选择/覆盖 | 保持基线覆盖约束并验证重复覆盖只计一次 |
| `src/wpgis/cli.py`、`exporters.py` | validate/coverage/optimize命令及结果文件 | 参数 -> JSON/CSV报告 | 输出需带数据来源标签 |
| `src/wpgis/m3_intake.py` | M3候选字段映射及保守标准化 | 来源字段 -> pending标准字段 | 不替用户判定未知服务/年龄 |
| `src/wpgis/network_matrix.py` | MapGIS距离矩阵验收辅助函数 | OD行和来源metadata -> 完整性报告 | 只校验，不生成距离、不批准数据 |
| `backend/wpgis_api/main.py` | 创建FastAPI应用及错误响应 | Settings -> app | 应用默认正式模式并保持pending门控 |
| `backend/wpgis_api/routers/api.py` | `/api`路由与核心函数调用 | HTTP请求 -> JSON/GeoJSON | schema与API_REFERENCE需同步 |
| `backend/wpgis_api/services/datasets.py` | 数据目录、metadata、验收及图层读取 | 模式/目录 -> Dataset或业务错误 | 不得设置无来源的accepted状态 |
| `backend/wpgis_api/schemas/api.py` | 覆盖/MCLP请求Pydantic模型 | JSON -> 已校验请求 | 默认、范围和Literal枚举须记入API文档 |
| `frontend/src/main.ts`、`App.vue` | Vue入口、页面状态和流程编排 | 组件/API状态 -> 页面 | 不实现分析算法 |
| `frontend/src/api/client.ts`、`types/api.ts` | API请求与类型定义 | 请求参数 -> 类型化响应 | 后端schema变化需更新客户端测试 |
| `frontend/src/components/MapCanvas.vue` | OpenLayers底图与GeoJSON图层 | GeoJSON -> 可交互地图 | 仅正式验收模式使用在线正式图层 |
| `ScenarioControls.vue` | 时段、阈值、K等参数输入 | 用户参数 -> 事件 | 与API验证范围保持一致 |
| `frontend/src/styles/main.css` | WebGIS布局和样式 | CSS -> 页面 | 使用现有响应式布局 |
| `scripts/m3_ingest.py` | 三类源数据导入和M3.0核验 | ZIP解压文件 -> pending候选表/图层/报告 | 不能写入accepted目录 |
| `scripts/prepare_m3_1_handoff.py` | 创建MapGIS交接文件及OD任务 | M3.0 pending -> EPSG:4547交接包 | 任务只含ID，不得生成距离 |
| `scripts/validate_m3_1_matrix.py` | MapGIS矩阵验收命令 | GIS矩阵和metadata -> 校验报告 | 不会激活正式模式 |
| `tests/` | Python、API、GIS导入与矩阵测试 | fixture -> 断言 | 新功能先覆盖边界和失败情形 |
| `Start-Dev.ps1`等 | Windows前后端启动/停止 | 本机端口和`.venv` -> 进程/日志 | 只终止脚本记录的同一进程 |
| `pyproject.toml` | Python运行及可选依赖 | pip安装配置 | GIS读取库在`gis-intake`额外组 |
| `frontend/package.json`、`package-lock.json` | 前端脚本与依赖锁定 | npm -> build/test | 使用`npm ci`复现依赖 |

## 如何找到需要修改的代码

- 网页布局：`frontend/src/App.vue`、`frontend/src/styles/main.css`。
- 医院查询/详情或筛选：`backend/wpgis_api/routers/api.py`、`frontend/src/api/client.ts`、对应组件。
- 地图图层：`frontend/src/components/MapCanvas.vue`、`backend/wpgis_api/services/datasets.py`。
- 新增后端接口：先看`routers/api.py`和`schemas/api.py`，再补`tests/test_api.py`及`API_REFERENCE.md`。
- 覆盖或MCLP算法：`src/wpgis/coverage.py`、`optimization.py`，并修改对应测试和`MODEL_EXPLANATION.md`。
- 数据字段/约束：`src/wpgis/validation.py`、`domain.py`及`DATA_CONTRACT.md`，不要只改前端。
- 导入真实GIS包：`scripts/m3_ingest.py`；准备MapGIS输入运行`prepare_m3_1_handoff.py`；矩阵到位后运行`validate_m3_1_matrix.py`。真实源数据始终留本地共享区。

工程边界与数据流见[ARCHITECTURE.md](ARCHITECTURE.md)。
