# 系统架构

## 总体结构

```mermaid
flowchart LR
  subgraph GIS[MapGIS与GIS组]
    G1[源矢量/栅格] --> G2[投影、边界、拓扑与接入核验]
    G2 --> G3[网络OD距离与制图成果]
  end
  G3 --> C[CSV + metadata + WGS84 GeoJSON]
  C --> V[Python读取与契约校验]
  V --> M[覆盖计算 / PuLP MCLP]
  M --> S[FastAPI服务]
  S <--> W[Vue 3 + TypeScript客户端]
  W --> O[OpenLayers地图与结果面板]
  F[data/test: SYNTHETIC_TEST_ONLY] --> V
```

## 职责边界

- **MapGIS/GIS组**负责坐标和边界确认、路网编辑与拓扑、网络接入、最短道路距离、空间制图及过程记录。当前无MapGIS SDK/IGServer集成；软件版本和许可由运行MapGIS的组员确认。
- **Python核心 `src/wpgis/`**负责表格读取、数据契约验证、人口加权覆盖和MCLP；算法不推断缺失距离。未知路线不会变成不可达。
- **FastAPI `backend/wpgis_api/`**通过Python函数调用分析核心，完成模式选择、查询、图层服务、参数校验和数据门控。它不启动CLI子进程，也不连接MapGIS。
- **WebGIS `frontend/`**调用`frontend/src/api/client.ts`，通过Vite开发代理访问API并用OpenLayers展示GeoJSON；客户端不重新计算距离或MCLP。

## 数据流与正式门控

1. GIS交付源数据、稳定ID、网络结果、元数据和核验记录。
2. M3导入脚本写入独立pending候选目录，保留源字段、候选标签和异常清单。
3. 数据负责人将已审版本复制到新的正式版本目录，并运行Python validator。需要逐项确认医院/人口外键、矩阵一对一配对、路线状态和MapGIS来源。
4. 仅在组内明确审批后，正式版本metadata才可设置`data_label=REAL_VALIDATED`和`acceptance_status=accepted`。FastAPI还会重新加载和校验表格；标记本身不能绕过完整性检查。
5. 默认`real_validated`缺数据或不完整时返回pending；正式计算返回`REAL_DATA_NOT_ACCEPTED`，不会回退到合成数据。
6. 用户主动选`synthetic_demo`才会读取`data/test/`；API与页面显著返回`SYNTHETIC_TEST_ONLY`。

```mermaid
sequenceDiagram
  participant GIS as MapGIS/GIS组
  participant D as 版本数据目录
  participant API as FastAPI
  participant Core as wpgis核心
  participant UI as Vue/OpenLayers
  GIS->>D: CSV、GeoJSON、矩阵与来源核验
  UI->>API: 请求正式数据状态
  API->>D: 检查文件、metadata和矩阵
  D-->>API: 缺失/未批准时pending
  API-->>UI: 状态，不返回真实分析值
  UI->>API: 显式演示模式请求
  API->>D: 读取data/test夹具
  API->>Core: 覆盖/MCLP函数调用
  Core-->>API: SYNTHETIC_TEST_ONLY结果
  API-->>UI: 测试结果与标签
```

真实接入细节见[数据契约](DATA_CONTRACT.md)、[真实数据接入指南](REAL_DATA_INTEGRATION.md)与[M3.1网络分析指南](M3_1_MAPGIS_NETWORK_GUIDE.md)。
