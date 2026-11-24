# M3.1 MapGIS机动车网络分析交接与验收指南

本指南配合GIS组执行道路网络核验和OD分析。当前只准备数据与任务，不代表MapGIS分析已运行。具体菜单、按钮名称取决于GIS组安装的MapGIS产品、版本及许可；本项目未连接MapGIS SDK/IGServer，也未核实任何版本专属菜单。按目标版本的官方帮助选择等效功能，并将版本号记录到交付元数据。

## 1. 交接目录

先在项目根目录执行：

```powershell
Set-Location D:\WuhanPediatricGIS
\.venv\Scripts\python.exe scripts\prepare_m3_1_handoff.py
```

交接包：`data/handoff/m3_1_network/`

| 文件/目录 | 内容 |
|---|---|
| `points/facilities_4547.shp` | 147家机构点，EPSG:4547；字段含FAC_ID、原MID、普通门诊状态、年龄审核状态、候选标签 |
| `points/population_4547.shp` | 94个人口点，EPSG:4547；字段含GRID_ID、源PID、栅格人口值、候选标签 |
| `network/motor_roads_candidate_4547.shp` | 源机动车道路全套Shapefile及旁文件；候选路网，未做拓扑修复或方向批准 |
| `areas/wuchang_boundary_candidate_4547.shp` | 未确认的候选武昌区边界 |
| `areas/research_zone_5km_candidate_4547.shp` | 未确认的5公里候选分析区 |
| `crosswalks/facility_id_mid.csv`、`grid_id_pid.csv` | 标准ID与源ID、来源图层交叉表 |
| `review/road_attachment_exceptions.csv` | 241个人口点/医院点平面接入间隙诊断记录；不是路网距离 |
| `review/facility_eligibility_pending.csv` | 有待核实状态、年龄或复核标记的机构 |
| `network/direction_weight_confirmation_template.csv` | ONEWAY、F0T0IMP/T0F0IMP等字段解释模板，须由GIS组填写 |
| `tasks/od_pairs_all_candidate.csv` | 全量候选94×147=13,818个配对，仅含OD ID，无距离 |
| `tasks/od_pairs_sample_5x3.csv` | 前5个排序grid_id × 前3个排序facility_id，共15个真实候选配对，无距离 |
| `handoff_metadata.json` | 数量、EPSG、候选状态和未审批标记 |

生成脚本拒绝覆盖非空交接目录。需要重建时，先把当前交接包改名存档，再运行脚本。交接边界必须保持候选标签；不要把它描述成权威区界。异常机构留在配对任务中，直至组内给出纳入范围和有效机构清单。

## 2. MapGIS侧建议流程

以下是GIS操作顺序，不依赖未经核实的菜单名称：

1. 在目标MapGIS版本中新建工程/工作空间，记录产品名称、完整版本号、坐标系统和项目文件路径。导入各Shapefile时逐图层查看坐标参考；确认所有网络计算输入为EPSG:4547。若软件识别缺失或不一致，先修正定义/转换后再分析，禁止只改坐标标签。
2. 核验机动车道路属性表和几何。按`OSM_ID`或源记录号保留稳定线ID；审查空几何、重叠、断点、伪节点、桥隧/跨江连接、单行道及研究区边缘截断。修复必须输出新版本，不覆盖源交付。
3. 在`direction_weight_confirmation_template.csv`中逐项确认`ONEWAY`编码B/F/T、`F0T0IMP`和`T0F0IMP`含义、-1表示禁行还是缺失、权值单位/生成规则、`LEN_M`与网络实际边长关系。不要因字段名猜测方向或长度单位。由两名组员复核方向样例并签名/注明日期。
4. 对照两个点图层和道路网络，检查网络定位结果及接入边/节点。对17家医院和27个人口点的>100m几何间隙逐条核查；不得静默吸附或移动源点。记录原坐标、选定接入要素ID、偏移距离、吸附规则和是否将接入段计入总距离。
5. 使用目标版本支持的网络构建/最短路径能力先运行`od_pairs_sample_5x3.csv`中的15对。用地图路径、起终点、路径总成本及方向限制人工核验样例，至少覆盖双向、正向/反向单行、跨江/桥隧、无接入/不可达和异常大值。保存任务参数、输出、核验人和日期。
6. 只有小样本通过后，使用`od_pairs_all_candidate.csv`运行批量OD。记录MapGIS版本、工程/网络数据版本、网络构建参数、成本字段及单位、接入规则、过滤/截断距离、运行日志和失败行数。批量失败必须保留为`unknown`并调查；只有网络已确认不存在通路才标记`unreachable`。
7. 导出UTF-8或UTF-8 BOM CSV，字段名严格为`grid_id,facility_id,distance_m,route_status`。ID应从任务表回填；不要只导出成功路径导致缺行。导出最大分析距离和可支持最大距离，说明超阈值路径、不可达和处理失败如何区分。

## 3. 距离矩阵与来源元数据

每个需求点与有效设施的相关配对需恰有一行。若全量147家都有效，94×147=13,818行。字段要求：

| 字段 | 规则 |
|---|---|
| `grid_id` | 需求点CSV中的稳定ID；不得改写前导零 |
| `facility_id` | 医院CSV中的标准ID；不得使用不映射的临时编号 |
| `distance_m` | 可达时为有限、非负、单位米的MapGIS网络路径距离；不可达/未知时留空 |
| `route_status` | `reachable`、`unreachable`、`unknown`；三者不能混用 |

另附`network_metadata.json`，建议字段如下。除已知固定值外，其余由GIS组根据实际运行填写；不能用占位值冒充已确认：

```json
{
  "distance_unit": "m",
  "analysis_crs": "EPSG:4547",
  "network_method": "MapGIS最短路径分析的实际工具/算法",
  "network_source": "机动车路网交付版本或文件清单及校验值",
  "network_version": "组内版本号",
  "sample_routes_reference": "路线样例核验表/证据文件",
  "max_supported_distance_m": 50000,
  "max_distance_m": null,
  "threshold_semantics_confirmed": false,
  "study_area_confirmed": false,
  "facility_set_confirmed": false,
  "network_direction_confirmed": false,
  "network_access_confirmed": false,
  "group_approved": false,
  "approval_reference": ""
}
```

`max_supported_distance_m`是此次网络计算实际支持并完成质量检查的最大范围，不能只填研究阈值。若MapGIS仅输出阈值内路线，需要元数据明确阈值，并由GIS组确认阈值外路径如何区分“已确认超出”和“未知/失败”。工具不会自行将缺行或`unknown`改成`unreachable`，也不会修改数据契约。

## 4. 距离矩阵校验命令

把MapGIS矩阵和来源JSON放到单独交付目录，然后执行：

```powershell
.\.venv\Scripts\python.exe scripts\validate_m3_1_matrix.py `
  --matrix data\incoming\mapgis_delivery\distance_matrix.csv `
  --metadata data\incoming\mapgis_delivery\network_metadata.json `
  --max-distance-m 3000 `
  --output outputs\m3_1_matrix_validation.json
```

只有MapGIS明确使用阈值截断时才加`--threshold-truncated`。脚本以当前M3.0候选医院/人口表作为关联ID基准；正式有效医院集合确认后，应将`--facilities`指向那份审核后清单。退出码0表示完整性与声明的验收门控均通过；退出码1表示仍有阻塞项。输出报告列出缺失配对、重复键、外部ID、无效距离、状态数、阈值外数量、来源/版本/最大范围和审批缺项。它只生成校验报告，不复制矩阵、不创建`accepted_v1`，不更改metadata，也不运行覆盖模型。

## 5. 异常处理

- 路线计算失败、超出软件搜索范围或输入点未定位：`unknown`，距离空白，并在独立错误清单写明原因。
- 已通过网络连通性核验且不存在合法路径：`unreachable`，距离空白，并保留网络/方向依据。
- 明确找到路径：`reachable`，填实际网络米制距离。
- 负值、NaN、Infinity、哨兵值、单位不明、重复配对或ID无法关联均为验收错误。
- 可使用直线距离做粗略异常筛查，但不能替代、修正或回填网络距离。异常阈值应由项目组确认，不要把长距离自动删除。

## 6. M3.2接入验收清单

- [ ] 权威边界、研究区外延、飞地及医院纳入集合已组内确认。
- [ ] 医院服务/年龄资格、WGS84坐标和来源复核已完成；每个排除项保留理由。
- [ ] 机动车方向编码、成本字段单位、网络拓扑和接入位置已复核。
- [ ] 5×3样例路线通过人工检查，分析版本、参数、样例证据可追溯。
- [ ] 批量矩阵覆盖所有应有配对、键唯一、状态/距离合法，最大支持范围和阈值语义清楚。
- [ ] 校验器没有阻塞项，数据契约检查无错误。
- [ ] 组内审批人、日期、有效设施集合、研究区版本已留档。
- [ ] 在新版本目录完成显式审批后，才由负责人准备正式目录；不得覆盖`data/test/`或pending交接包。

在上述条件全部通过前，系统正式模式保持pending，不发布真实覆盖率或优化结果。
