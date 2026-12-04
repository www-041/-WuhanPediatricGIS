# M5.1 道路 OD 交付验收与同版本试算

道路 ZIP、原始数据和验收产物留在本机。零缺行只说明矩阵结构完整。组内批准、路线抽检版本及分析范围仍由正式验收流程核对。

## 接收和结构核验

先用独立收件目录保存原 ZIP、解压文件及 SHA-256 清单。检查 ZIP 路径、CRC 和 Shapefile 侧车文件。运行以下命令，路径按本地交付调整。

```powershell
.\.venv\Scripts\python.exe scripts\audit_road_od_delivery.py --bundle <本次解压目录> --out outputs\integration\new-road-review
.\.venv\Scripts\python.exe scripts\validate_m3_1_matrix.py --matrix outputs\integration\new-road-review\distance_matrix.csv --population outputs\integration\new-road-review\population_points.csv --facilities outputs\integration\new-road-review\hospitals.csv --metadata outputs\integration\new-road-review\network_metadata.json --output outputs\integration\new-road-review\cli-validator.json
.\.venv\Scripts\python.exe scripts\audit_spatial_delivery.py outputs\integration\new-road-review\manifest.json
```

新版交付的路线抽检表为 `od_pairs_15_v2_142点.csv`（GBK）。审计按起终点和距离核对 15 条记录与本批矩阵，并优先读取同包 `hospitals.csv` 的时段和候选资格。若提供 `--population-reference`，传入带 `grid_id`、`x_4547`、`y_4547`、`pop_0_14` 的 B 组同批 CSV。审计核对点位和道路 DBF 的两位小数人口权重，试算保留 B 组原始精度。

工具从本批 Shapefile 生成校验用点表和 WGS84 浏览图层。原始矩阵与网络元数据按字节复制。图07、08登记为 review。接入点与接入线只是接入几何，图08 的正式抽检需提供新版路径证据。当前缺完整边界或网格面时，资源清单处于 partial，业务 API 正式数据仍为 pending。“population_grid”源文件命名不能替代几何类型核验。

## 收齐同批材料后开展试算

按 [统一来源清单](M4_III_DATA_INTEGRATION.md) 绑定医疗成品、独立人口表/栅格、B01 行政边界/外扩区及路网。试算另需在 files 中配置带 SHA-256 的 od_receipt，指向上述道路审计生成的 manifest.json；population_grid 指向带 dataset_version、grid_id 和 pop_0_14 的官方交付 WGS84 网格面。运行 prepare_frontend_data.py --build-review。

如果合并后的 WebGIS 批次使用独立的 `dataset_version`，在来源清单顶层通过 `population_dataset_version` 登记 B 组网格文件原有的版本。参考图层和试算结果共享合并批次版本。参考清单可选登记 `access_points` 与 `access_lines`，对应网页「专题图层」里的路网接入点和接入线。

该流程核对路网四件套文件指纹、医院 ID/位置/时段/资格、人口 ID/位置/人口值，以及正式交付网格面与源栅格像元。它使用原始 OD 文件以及供给成品的 eligible_extension 调用现有模型，生成明确标记为 REAL_SOURCE_SCENARIO 的两时段、3/5 km 和 K=0/1/3/5 结果。接入线长度仅作诊断。不同版本的样本、人口格及网络不混入试算。正式目录仍使用已有 MapGIS、可复现性、审批和数据完整性门控。
