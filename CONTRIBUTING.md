# 参与开发

本项目使用简洁的分支与Pull Request流程，不分配个人任务。

## 基本流程

1. `main`保持稳定；开始工作前同步：

   ```powershell
   git switch main
   git pull --ff-only origin main
   git switch -c feature/short-description
   # 修复可用 fix/short-description
   ```

2. 在自己的分支修改文件，不覆盖其他成员未提交的变更。提交前先运行相关测试，完成后运行全套Python测试；前端变更还运行`npm test`、`npm run typecheck`及`npm run build`。
3. 提交信息简短说明动作和范围，例如：`docs: describe matrix validation flow`、`fix: preserve unknown route status`。

   ```powershell
   git status --short
   git add <明确的文件路径>
   git diff --cached
   git commit -m "docs: describe matrix validation flow"
   git push -u origin feature/short-description
   ```

4. 在GitHub创建Pull Request，说明目的、影响文件、验证命令和数据/界面截图（不得包含真实敏感数据）；由项目负责人审核并合入`main`。
5. 更新API、数据字段、模型规则时同步更新对应文档和测试。

## 不要提交

- `.venv/`、`node_modules/`、构建产物、缓存、运行日志、`outputs/`；
- `data/incoming/`、真实`data/processed/`、`data/analysis/`、`data/handoff/`；
- GeoTIFF、Shapefile、GeoPackage、MapGIS工程/数据库、距离矩阵和真实分析结果；
- 密钥、Token、`.env`、个人绝对路径、联系方式或未经授权再分发的数据。

公开提交只保留经审查的源码、文档、依赖锁文件、启动脚本及明确标记的`data/test/`合成夹具。不要直接推送到`main`，不要用强制推送重写共享历史。
