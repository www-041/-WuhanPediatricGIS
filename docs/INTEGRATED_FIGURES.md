# 综合空间分析图09–11

制图负责人：白佳琪。初次制图：2026-12-04。

图09为昼夜儿科医疗可达性对比，图10为夜间服务不足区域，图11为MCLP优化前后对比。网页「研究成果 → D · 综合空间分析」展示3公里、K=1的固定快照；切换分析参数不会自动重绘成果图。

## 参数与结果位置

读取本地 `data/processed/accepted_v1`。工作日普通儿科门诊，0–14岁人口权重；阈值使用有向道路OD净距离，未计起终点接入段。网页默认展示3公里、K=1，另生成5公里补充版本。

机构数、网格数、人口、覆盖率、推荐机构及缺口组统计保存在本地 `data/processed/integrated_figures_v1/analysis_3000/analysis_summary.json`、`analysis_5000/analysis_summary.json` 和 `scenario_statistics.csv`，不在版本控制说明中固化真实结果。组内成果包另附详细结果说明。

## 方法与文件

- 调用与网页相同的FastAPI `/api/analysis/compare` 路由，读取通过原有正式验收门禁的数据，沿用Python覆盖模型和PuLP/CBC MCLP规则。
- 依据逐网格输出连接原人口网格面，核对ID、人口权重、未知状态、昼夜基线和优化人口守恒。原网格几何完整保留，未按区界重新裁剪或重新估计人口。
- 空间分析与制图使用EPSG:4547；主图与飞地分别展示，比例尺独立，双图主图范围和尺度相同。浅绿表示覆盖，黄色表示未覆盖，蓝色表示新增覆盖。
- 图10的缺口组采用Rook共边邻接，属于描述性分组；没有执行统计显著性热点检验。圆面积表示网格未覆盖人口。
- 图11是规划情景，不表示机构的延时服务承诺或容量保障。
- PNG为4800×2850、300 dpi；另附PDF。制图由Matplotlib完成，未声称为MapGIS原生成图；GIS网格结果含GeoJSON、Shapefile、CSV，可导入MapGIS复核。

`data/processed/integrated_figures_v1` 保存两种阈值的图件、统计表、API结果、源文件哈希及两组GIS输出；`reference_v1/figure_09.png`至`figure_11.png`及其manifest登记供网页展示。原始数据和生成结果均遵循仓库现有Git忽略规则。

## 重新生成

在仓库根目录安装项目依赖与 `analysis/spatial_analysis/requirements.txt`，开发环境需有FastAPI测试客户端依赖（`pip install -e ".[dev]"`）。Windows使用微软雅黑；Linux可安装Noto CJK字体。

```powershell
.\.venv\Scripts\python.exe scripts/make_integrated_figures.py --out outputs/integrated-figures-new --k 1 --author 白佳琪
```

输出目录必须为空。脚本重新计算3公里/5公里、K=0/1/3/5及指定K的情景，生成两组图09–11；不会修改验收状态、网页数据清单或覆盖旧图。核查后再替换本地 `reference_v1` 的PNG及manifest字节数、SHA256和说明。

每次数据版本变化应重新计算并检查图件，不能只改图上的版本文字。队友复现时需同步代码与本地数据包；真实数据不上传远程仓库。
