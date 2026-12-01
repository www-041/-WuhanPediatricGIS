# 空间资源和专题图交付

继续使用参考图层转换器生成的 `manifest.json`。每个交付目录对应一个 `dataset_version`、一个 `data_label` 和一个验收状态。原文件和本地清单放在忽略的 `data/processed/<version>/` 下，公共仓库只保留字段定义和合成测试。参考数据、试算数据和正式数据分别验证。任何报告只检查已有文件和审批字段。

| 字段 | 约定 |
|---|---|
| `schema_version`、`dataset_version` | 延续版本 1 和已有源数据版本。正式交付须与模型 metadata 的 `source_version`（或 `study_area_version`）一致 |
| `data_label` | `SYNTHETIC_TEST_ONLY`、`REAL_REFERENCE_ONLY`、`REAL_SOURCE_SCENARIO`、`REAL_VALIDATED` |
| `display_crs`、`analysis_crs` | WGS84 GeoJSON 用 `EPSG:4326`。本项目正式分析和人口源栅格用经组内确认的 `EPSG:4547` |
| `files[role]` | 延用转换器的 `file`（交付目录内相对路径）、`sha256`、`bytes`。GeoJSON 另有 `count`，顶层携带 `data_label` 与 `dataset_version` |
| 文件角色 | `facilities`（医院点）、`population_points_layer`（需求点）、`population`（像元面）、`population_raster`（原 TIFF）、`roads`、`study_area`、`coverage`、`optimization`。模型表使用 `hospitals`、`population_points`、`distance_matrix`、`metadata`、`network_metadata` |
| `population_total` | 与像元面人口合计一致。每个像元的 ID 和人口须与需求表对应。交付原栅格后逐像元核对 NoData、几何及人口值 |
| `maps[]` | 可选。每项填写 `map_id`（字符串 `01`–`11`）、`title`、`owner`、`figure_role`、`layer_roles`（数组）、`dataset_version`、`data_label`、`time`（14:00/21:00/comparison/null）、`threshold_m`、`k`、`source`、`acceptance_status`（pending/review/accepted）、`notes`。非情景图的阈值与 K 用 null。图件角色和图层角色引用同清单的 `files` |

PNG/PDF 与其配套空间数据应由责任组一起交付。清单校验文件存在、类型签名、散列和版本。制图负责人另核对图例、版式、比例尺、分辨率、来源和审批记录。校验工具给出已登记图号和缺项。若缺原始栅格或其他正式输入，参考交付会列为待补；正式交付校验失败。正式模型的 CSV 和 metadata 放在交付根目录，并经过已有 FastAPI 门控。业务模型和空间工作台仍使用当前各自入口，空间结果继续通过既有工作台核对逐格统计和情景配置。

```powershell
.\.venv\Scripts\python.exe scripts/audit_spatial_delivery.py data/processed/reference_v1/manifest.json
```

## 前端与 API 接入约定

API 先读取并校验对应版本清单，再提供资源和验收状态。图件和图层只按清单中的角色查找，下载限制在交付目录。前端按版本、模式和情景展示资源，模式或版本切换时清空前一批图层和结果。固定 PNG/PDF 用于成果浏览与下载，OpenLayers 继续绘制动态 GeoJSON。图件目录接口及正式成果页由对应模块负责人接续实现。
