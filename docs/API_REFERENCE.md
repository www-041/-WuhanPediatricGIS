# FastAPI接口参考

接口以`backend/wpgis_api/routers/api.py`、`schemas/api.py`和FastAPI生成的OpenAPI为准。运行服务后可访问`/docs`、`/redoc`及`/openapi.json`。默认端口8001；Vite开发代理将`/api`转发到后端。

除健康、元数据、情景和状态接口外，读取数据的接口默认`mode=real_validated`。真实数据未验收时返回HTTP 409，错误码`REAL_DATA_NOT_ACCEPTED`，不返回真实分析统计，不会回退到fixture。用户可显式设置`mode=synthetic_demo`访问合成夹具；响应均带`data_label=SYNTHETIC_TEST_ONLY`和`is_synthetic=true`。

## 通用业务错误

| HTTP | 错误码 | 触发 |
|---:|---|---|
| 409 | `REAL_DATA_NOT_ACCEPTED` | 正式数据目录缺失、标记不符、数据不完整或未通过校验 |
| 422 | `INVALID_REQUEST` | FastAPI/Pydantic参数校验失败 |
| 422 | `UNSUPPORTED_SERVICE` | 机构查询服务类型不是`outpatient_pediatrics` |
| 422 | `ANALYSIS_INVALID` | 覆盖计算拒绝请求参数 |
| 422 | `OPTIMIZATION_INVALID` | MCLP输入无效 |
| 404 | `FACILITY_NOT_FOUND` | 医院详情ID不存在 |
| 503 | `MODEL_SOLVER_ERROR` | PuLP求解器未能返回可用解 |

错误响应采用`{"error":{"code":"...","message":"...","message_zh":"..."}}`。FastAPI参数错误另有`details`数组。

## 端点

### `GET /api/health`

健康检查。无参数/请求体。200返回`status`、`service`、`api_version`。实现：`routers/api.py::health`。前端不用于分析计算。

```json
{"status":"ok","service":"wpgis-api","api_version":"0.2.0"}
```

### `GET /api/meta`

项目信息与默认模式。无参数/请求体。200返回项目/核心版本、`default_mode`、`real_data_state`、演示数据可用性及合成标签。实现：`metadata`；客户端由`frontend/src/api/client.ts`调用。

### `GET /api/data/status`

查询模式及文件状态。

| Query | 类型 | 必填 | 默认 |
|---|---|---:|---|
| `mode` | `real_validated`或`synthetic_demo` | 否 | `real_validated` |

200包含`mode`、`is_synthetic`、文件存在状态、`data_label`、`state`、`message_zh`、`validation`及图层文件状态。默认正式目录不存在时`state=pending`。实现：`data_status`/`DatasetService.inspect`；前端：`App.vue`、`api/client.ts`。

### `GET /api/scenarios`

无参数。返回服务、时段、日类型、阈值边界、21时baseline和默认K。200返回` supported_times`、`service_types`、`day_types`、`thresholds_m`、最小/最大/默认阈值、`baseline_time`和`default_k`。实现：`scenarios`；前端：`ScenarioControls.vue`。

### `GET /api/facilities`

机构列表和可选筛选。

| Query | 类型 | 默认 | 说明 |
|---|---|---|---|
| `mode` | 枚举 | `real_validated` | 数据模式 |
| `q` | 字符串 | 空 | 名称子串，不区分大小写 |
| `district` | 字符串 | 空 | 区名子串，不区分大小写 |
| `time` | `14:00`/`21:00`/空 | 空 | 指定后仅返回明确开放的机构 |
| `service` | 字符串 | `outpatient_pediatrics` | 其他值返回422 `UNSUPPORTED_SERVICE` |

200返回`mode`、`data_label`、`is_synthetic`、`count`和`items[]`。item字段包括`facility_id,name,district,address,lon,lat,out14,out21,service_type,service_time,currently_available,data_label,is_synthetic`。实现：`facilities`；前端：`api/client.ts`、`App.vue`。

```powershell
Invoke-RestMethod 'http://127.0.0.1:8001/api/facilities?mode=synthetic_demo&time=14%3A00'
```

示例数据只能来自本地fixture，响应标签必须为`SYNTHETIC_TEST_ONLY`；此处不在公开文档展示真实机构信息。

### `GET /api/facilities/{facility_id}`

路径参数`facility_id`：字符串，必填；query `mode`默认`real_validated`。200返回机构详情、可用schedule数组与来源标签；不存在返回404 `FACILITY_NOT_FOUND`。实现：`facility_detail`；前端：`App.vue`、`api/client.ts`。

### `GET /api/layers/facilities`、`GET /api/layers/population`

Query `mode`，默认正式模式。200返回FeatureCollection扩展对象：`type,mode,data_label,is_synthetic,features[]`。点几何为GeoJSON Point坐标，属性保留机构或人口识别字段及标签。实现：`facility_layer`、`population_layer`；前端：`MapCanvas.vue`。

### `GET /api/layers/coverage`

以GeoJSON FeatureCollection形式返回逐网格覆盖结果。Query：`mode=real_validated`、`time=21:00`（枚举14/21时）、`day_type=weekday`（当前仅此值）、`service=outpatient_pediatrics`、`threshold_m=3000`（有限正数，最大50000）。200返回图层集合；参数或分析无效返回422。实现：`coverage_layer`；前端：`MapCanvas.vue`。

### `GET /api/layers/roads`、`GET /api/layers/study_area`

Query `mode`默认正式模式。200返回所配置的WGS84 GeoJSON FeatureCollection，增加`mode`；路径缺失/不安全/格式无效时按DatasetService业务错误返回。实现：`external_geojson_layer`；前端：`MapCanvas.vue`。

### `GET /api/layers/selected`

Query `facility_ids`为逗号分隔字符串（默认空）、`mode=real_validated`。200返回被选中机构GeoJSON FeatureCollection；未知ID不会产生要素。实现：`selected_facility_layer`；前端：`MapCanvas.vue`、`api/client.ts`。

### `POST /api/coverage/calculate`

计算人口加权覆盖。JSON body为`AnalysisRequest`：

| 字段 | 类型 | 必填 | 默认/约束 |
|---|---|---:|---|
| `mode` | 枚举 | 否 | `real_validated` |
| `time` | `14:00`/`21:00` | 否 | `21:00` |
| `day_type` | `weekday` | 否 | `weekday` |
| `service` | 字符串 | 否 | `outpatient_pediatrics`，其他值不支持 |
| `threshold_m` | 有限数值 | 否 | 3000，必须大于0；后端计算配置最大50000 |

请求示例（显式合成模式）：

```json
{"mode":"synthetic_demo","time":"14:00","day_type":"weekday","service":"outpatient_pediatrics","threshold_m":3000}
```

200响应包含`parameters,mode,dataset_version,data_source,data_label,is_synthetic,status,validation,summary,by_grid,warnings`。`status`为`complete`或`incomplete`。汇总/逐网格数值均须与`SYNTHETIC_TEST_ONLY`标签一并使用。未验收正式模式请求返回409 `REAL_DATA_NOT_ACCEPTED`。实现：`coverage_calculate`；模型：`coverage.py`；前端：`api/client.ts`、`App.vue`。

### `POST /api/optimization/solve`

求解MCLP。请求继承`AnalysisRequest`并增加必填`k`（非负整数）。`time`默认21:00且只允许21:00作为夜间基线。示例：

```json
{"mode":"synthetic_demo","time":"21:00","day_type":"weekday","service":"outpatient_pediatrics","threshold_m":3000,"k":1}
```

200响应包含`parameters,mode,dataset_version,data_source,data_label,is_synthetic,status,validation,summary,selected_facilities,by_grid,warnings`。返回值是分析场景，不构成机构建设承诺。当前代码将模型输入错误映射为422 `OPTIMIZATION_INVALID`；求解器异常返回503 `MODEL_SOLVER_ERROR`。实现：`optimization_solve`；模型：`optimization.py`；前端：`api/client.ts`、`App.vue`。

## 自动生成的OpenAPI

```powershell
Invoke-WebRequest http://127.0.0.1:8001/openapi.json -OutFile outputs/openapi.json
```

该输出包含机器可读schema；检查后再分享，避免附带本地服务地址或运行状态。FastAPI交互文档：`http://127.0.0.1:8001/docs`。

## 第4.5节联调接口

* `POST /api/analysis/compare` 请求示例 `{"mode":"synthetic_demo","thresholds_m":[3000,5000],"k_values":[0,1,2,3,5]}`。返回版本、来源标签及 scenarios。每个阈值分别计算工作日普通儿科 14:00 和 21:00 现状、夜间 K=0 基线及请求的 K。重复参数只计算一次。每个情景独立统计，同一网格在一个情景只计一次。K 超过候选数时对应行返回 infeasible 和 candidate_count，其他情景保留。
* `POST /api/layers/optimization` 使用与 optimization/solve 相同的请求。返回 FeatureCollection、selected_facility_ids、parameters 和 geometry_source。要素属性含 grid_id、pop_0_14、baseline_covered、optimized_covered、gained_coverage。版本目录 metadata.json 的 geojson_layers.population_grid 可指定 WGS84 网格面文件，按字符串 grid_id 一一匹配。未配置时返回人口点并标明 population_points。配置了但缺文件、ID 不匹配或几何类型错误时返回 422。
* `POST /api/analysis/download?format=csv&detail=summary` 请求体与 compare 相同。CSV 支持 summary 或 by_grid，每行带来源、版本和参数；不可行情景保留状态行。format=json 下载含汇总及明细的完整响应。
* 正式目录需要与矩阵同版本的 network_metadata.json，字段按 M3_1_MAPGIS_NETWORK_GUIDE.md。截断矩阵设置 threshold_truncated=true 并提供已核验的阈值语义。正式数据未通过验收返回 409，请求距离超过 max_supported_distance_m 返回 422，求解器不可用返回 503。正式优化要求医院表每行有已审核的 eligible_extension（0 或 1）。
