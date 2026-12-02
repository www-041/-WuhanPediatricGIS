# 医院供给侧数据交付说明（supply_v2026-12-02）

本包是 A01 张文煊负责的「医疗服务供给分析」正式成果，对应任务书 4.1：图01–03、医院 CSV、服务时间表、候选名单、核验记录、空间图层。

数据版本 `supply_2026-11-19`，构建脚本 `scripts/build_supply_dataset.py`，可完整复现。

---

## 一、先看三条硬约束，否则数字一定对不上

**1. 14:00 开放是 135 家，不是 139 家。**
源表 147 家里有 4 家「仅部分工作日开放」（每周只开 1–2 天）。这 4 家的 `out14` 记 `0`，另在 `out14_days` 列保留开放日明细。早期版本按 `1` 计入得出 139，是错的，已修正并在 `docs/REAL_DATA_INTEGRATION.md` 留了口径回执。

**2. 21:00 开放是 34 家，其中 12 家是「门诊恰于 21:00 结束」。**
这 12 家源表原判「临界」，按组内口径算作在诊（`out21=1`）。台账里 `out21_source='临界'`、`out21_verdict` 以「【原判临界…】」开头，可逐家回溯。如果你需要「21:00 仍在接诊且不止于结束时刻」的更严口径，用 `out21_source != '临界'` 筛，得到 22 家。

**3. 87 家收治年龄是推定值，不是实测。**
`age_status` 三态：`核实` 60 家（源表已标注）、`推定` 87 家（依公开信息推理）、`未知` 0 家。**分龄分析必须加 `age_status == '核实'` 条件**，或至少按 `age_confidence`（高 5 / 中 36 / 低 46）做敏感性对比。`hospital_schedule.csv` 仍只含那 60 家，推定值刻意不写入，避免被当实测做时段约束。

---

## 二、包内文件与用途

| 目录 | 文件 | 行数/要素 | 用途 |
|---|---|---|---|
| `01_tables/` | `hospitals.csv` | 147 × 12 | **主契约表**，后端、模型、制图都从这里取机构与开放状态 |
| | `hospital_schedule.csv` | 81 × 9 | 工作日门诊时段，仅含 60 家年龄已核实机构 |
| | `extension_candidates.csv` | 107 × 18 | 延时服务候选名单（A/B 分层，含判定理由） |
| | `supply_review_log.csv` | 147 × 39 | **逐机构核验台账**，A01–A05 的证据都在这里 |
| `02_statistics/` | `t01`–`t07` | — | 圈层 / 区划 / 类别 / 昼夜矩阵 / 候选分层 / 年龄阈值 / 年龄来源 |
| `03_layers/` | `map01`–`map03` | 147 点 × 15 字段 | 图01–03 的空间图层，WGS84，带分级着色字段 |
| `04_figures/` | `fig01`–`fig03` | — | 三张成图，200 dpi PNG |
| `05_reference/` | `metadata.json` | — | 来源、CRS、口径、已知局限、边界校验和 |
| | `validation_report.json` | — | 23 项机读校验，错误 0、告警 4 类 |
| | `age_inference.csv` | 87 × 17 | 年龄推定的规则、依据、来源、置信度 |
| | `收治年龄推定表_87家.xlsx` | 87 | 同上，给人看的版本 |
| | `收治年龄待补录清单_87家.xlsx` | 87 | 电话核实用清单 |

---

## 三、字段字典

### `hospitals.csv`（主契约表，12 列）

| 字段 | 取值 | 说明 |
|---|---|---|
| `facility_id` | `WH001`…`WH310` | 主键，147 行唯一，全表通用 |
| `name` | 文本 | 机构全称 |
| `district` | 11 个区名 | 源表区划，**注意**：WH137 标「洪山区」、WH295 标「东湖风景区」，但几何落在武昌区内，见台账 `district_check` |
| `lon` / `lat` | 小数 | WGS84（EPSG:4326），高德坐标已纠偏 |
| `out14` | `0` / `1` / 空 | 工作日 14:00 有普通儿科门诊。空 = 未知 |
| `out21` | `0` / `1` / 空 | 工作日 21:00 同上，含原判临界的 12 家 |
| `eligible_extension` | `0` / `1` | 延时**模拟资格**，不代表机构同意延时 |
| `age_min` / `age_max` | 0–18 整数 / 空 | 收治年龄界限（岁） |
| `age_status` | `核实` / `推定` / `未知` | 见上文硬约束 3 |
| `age_confidence` | `高` / `中` / `低` / 空 | 仅推定行有值 |

### `extension_candidates.csv`（18 列，节选关键字段）

| 字段 | 说明 |
|---|---|
| `tier` | `A` 层 16 家（21:00 急诊可及，已有夜间人力）、`B` 层 91 家（需新增人力） |
| `reason` | 入选理由，直接可引用 |
| `ring` / `bank` / `distance_to_boundary_km` | 圈层、岸别、到边界线距离（非路网距离） |
| `out14_days` | 14:00 开放的星期明细 |

### `supply_review_log.csv`（39 列，按用途分五组）

| 组 | 字段 |
|---|---|
| 身份 | `facility_id`、`name`、`district`、`district_code`、`category`、`level` |
| 位置 | `lon_wgs84`、`lat_wgs84`、`position_source`、`position_precision`、`district_check`、`ring`、`ring_source`、`ring_source_value`、`ring_in_enclave`、`in_zone_5km`、`distance_to_boundary_km`、`bank` |
| 14:00 | `out14_status_raw`（是/部分/否/不适用）、`out14_days`、`out14_verdict` |
| 21:00 | `out21_source`（原值，含「临界」）、`out21_status_raw`（归一后）、`out21_days`、`out21_verdict`、`emergency_21`、`night_fallback` |
| 结论 | `services`、`age_*`、`hospitals_out14`、`hospitals_out21`、`eligible_extension`、`candidate_tier`、`known_issues` |

`ring` 是按 B01 边界算的**新值**，`ring_source_value` 是源表原值，两家都留着。仅 3 家不同（WH137、WH076、WH187）。

### 图层字段（`03_layers/`，大写短名，MapGIS 口径）

| 字段 | 说明 |
|---|---|
| `MID` / `NAME` / `DIST` / `CAT` | 对应主表 `facility_id` / `name` / `district` / `category` |
| `TIER` | 圈层：核心 / 紧邻 / 周边 |
| `BANK` | 岸别，跨江机构用东岸 / 西岸 |
| `OPEN14` / `OPEN21` / `EM21` | 与主表 `out14` / `out21` / `emergency_21` 一致 |
| `AGE_MIN` / `AGE_STAT` / `PREC` | 年龄下限、年龄状态、坐标精度 |
| `MAP01_CLASS` / `MAP02_PANEL14` / `MAP02_PANEL21` / `MAP03_CLASS` | 分级着色字段，直接按值配符号 |

**注意**：图层属性名是大写短名，主表是小写，二者靠 `MID` ↔ `facility_id` 对应。别按键序读，按名读。

---

## 四、按角色取数

| 使用方 | 要什么 | 取哪里 |
|---|---|---|
| 陈淼（模型/后端） | 机构集合、昼夜状态、候选资格 | `hospitals.csv` + `metadata.json`（`source_version` 做版本门控） |
| 侯逸文（可达性/优化制图） | 机构点 + 点属性 | `03_layers/`，或 `hospitals.csv` 自行建点 |
| 张润昕（路网 OD） | 机构坐标 | `hospitals.csv` 的 `lon`/`lat`，147 家已核过唯一性 |
| 赵新雨（人口/范围） | 机构 + 研究范围 | 机构同上；范围用 `boundary_v2026-12-02` 图层的 `research_zone_5km` |
| 白佳琪（前端） | 网页图层 | `03_layers/`（分级字段已带好），注意 `TIER`/`OPEN21` 是字符串 |

---

## 五、已知局限（引用结论时必须带）

1. 圈层距离是**点到边界线最短距离**，不是路网距离。紧邻圈有 15 家在长江对岸，直线 2 km 内但需过桥。
2. 周末与节假日时段未采集，`hospital_schedule.csv` 只有 `day_type=weekday`。
3. 21:00 急诊可及 25 家，其中门诊已关闭 17 家；源表《说明与统计》合计行写 19 家，那是「仅急诊兜底」口径，**两个数不要混用**。
4. 石洞街道飞地距主体 15.76 km，图件另出插图，主图幅不含它。
5. 87 家年龄为推定值；60 家「核实」只表示源表已标注，不等于电话核实过——47 家社区卫生服务中心的下限几乎全在 3–12 岁、上限统一 18 岁，同质化异常，很可能是名单备注转录。

---

## 六、复现

```bash
python scripts/build_supply_dataset.py \
  --source "data/raw/supply_2026-11/武昌区及其周边_医疗机构数据" \
  --out data/processed/supply_v2026-11-19

python scripts/infer_admitting_age.py \
  --clean data/analysis/supply/clean__医院清洗表.csv \
  --review data/processed/supply_v2026-11-19/supply_review_log.csv \
  --out data/processed/supply_v2026-11-19

python scripts/make_supply_figures.py --data data/processed/supply_v2026-11-19
python scripts/export_hospitals_package.py
```
