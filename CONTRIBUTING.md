# 参与开发

团队使用开发分支与直接合并推送。每次开发前先同步远程 main，完成测试后再将开发分支合入并推送 main。

## 开发前同步

先运行 git status 确认当前改动已妥善保存，再同步主线并创建开发分支。修复问题也可使用 fix/ 前缀。

```powershell
git status --short --branch
git fetch origin --prune
git switch main
git merge --ff-only origin/main
git switch -c feature/short-description
```

## 开发与提交

提交前运行受影响模块的测试。Python 或 API 改动运行 pytest，前端改动运行 npm test、npm run typecheck 和 npm run build。跨模块改动按集成指南执行联调。接口、字段或模型规则变更时，同时更新测试和文档。

按文件暂存，核对暂存区的内容，特别是数据来源和本地运行文件。

```powershell
git add <明确的文件路径>
git diff --cached
git commit -m "docs: describe matrix validation flow"
```

## 合并与推送

推送前再次同步远程 main，优先使用快进合并。

```powershell
git fetch origin --prune
git switch main
git merge --ff-only origin/main
git merge --ff-only feature/short-description
git push origin main
```

如果主线和开发分支都已有新提交，先检查两侧改动，再按正常合并流程处理冲突，保留组员改动并重新运行相关测试。如果推送期间远程再次更新，重新同步后再推送。共享分支禁止强制推送。

## 公开仓库提交范围

可提交经审查的源码、文档、依赖锁文件、启动脚本及明确标记为 SYNTHETIC_TEST_ONLY 的合成夹具。以下内容留在本地或组内共享目录。

- 真实 GIS 源数据、医院明细、距离矩阵、候选及正式数据、图件成果和内部验收报告。
- data/incoming/、data/processed/、data/analysis/、data/handoff/ 下的真实交付。
- 虚拟环境、node_modules、构建产物、缓存、日志和 outputs/。
- 密钥、Token、.env、个人绝对路径、私人信息和未获授权再分发的数据。

更多运行及联调命令见 [Windows 集成指南](docs/M4_INTEGRATION.md)。
