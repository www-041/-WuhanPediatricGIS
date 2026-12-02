# M4-III 同版本接入

把经交付核对的来源放在本地忽略目录，并使用一个来源配置选择全部文件。prepare_frontend_data.py 需要显式的来源配置及新 staging 目录。旧版 pending_m3_0 无默认接入口。

来源配置兼容空间交付清单的 dataset_version 与 files 字段约定。每个记录用 file 和 sha256，路径相对于配置文件或使用本机绝对路径。通过 Git 共享本说明，不共享实际配置和数据。

| files 角色 | 所需来源 |
|---|---|
| hospitals / supply_metadata | 同批医院表、供给 metadata，并包含 B01 主体和外扩区的可核验文件来源或散列。新版供给构建脚本记录这两个散列 |
| hospital_geojson | 同批 WGS84 医院点，MID 与医院表 ID、坐标相同 |
| study_area / research_zone | B01 边界及外扩区的 WGS84 GeoJSON。保留主体与石洞街飞地，两文件带相同的边界版本 |
| population_points / population_raster | 同批人口表和 EPSG:4547 栅格。点表含 x_4547 / y_4547、lon / lat、grid_id、pop_0_14 |
| motor_roads | EPSG:4547 机动车 Shapefile。同一条文件记录的 sidecars 对象含 .shx、.dbf、.prj 到各自 SHA-256 的映射 |

```powershell
Get-FileHash -Algorithm SHA256 <本地交付文件>
.\.venv\Scripts\python.exe scripts\prepare_frontend_data.py --project . --stage outputs/integration/new-delivery --sources data/raw/source_config.json
.\.venv\Scripts\python.exe scripts\audit_spatial_delivery.py outputs/integration/new-delivery/data/processed/reference_v1/manifest.json
```

参考层输出 REAL_REFERENCE_ONLY，机构数量、门诊开放和候选数量从同批医院表计算。边界检查报告两部件分别被需求点覆盖、像元相交及研究范围内道路相交的情况。需对范围外需求点、飞地缺覆盖及跨界像元补齐核验记录后，方可将其用于研究。

使用 --build-review 时，只有需求点及道路支持两个部件且需求点落在边界内才启动现有试算工具。试算绑定参考层版本，工作台拒绝与已加载参考批次不一致的试算。试算继续使用既有日开夜闭情景，与供给侧审核候选各自保留口径。正式运行仍走 MapGIS OD、正式矩阵文件、接入和路线抽检及组内批准门控。

展厅按图01–11展示交付目录。图件与空间图层按 [空间交付格式](SPATIAL_DELIVERY.md) 登记。正式文件到位前下载保持待接入。
