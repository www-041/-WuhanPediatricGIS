import type { Plugin } from 'vite'
import { spawn, type ChildProcess } from 'node:child_process'
import { existsSync, readFileSync } from 'node:fs'
import { delimiter, resolve } from 'node:path'

/** Own D03-D06 adapter; does not change the shared model API. */
export function analysisService(port: number): Plugin {
  let child: ChildProcess | undefined
  return {
    name: 'local-spatial-analysis',
    async configureServer(server) {
      const module = resolve(server.config.root, '../analysis/spatial_analysis')
      async function ready() {
        try {
          const response = await fetch(`http://127.0.0.1:${port}/api/session`, { signal: AbortSignal.timeout(500) })
          const data = await response.json() as { token?: unknown; state?: unknown }
          return response.ok && typeof data.token === 'string' && typeof data.state === 'object'
        } catch { return false }
      }
      if (await ready()) return
      const runtimePath = resolve(module, '.local-runtime.json')
      try {
        const runtime = existsSync(runtimePath) ? JSON.parse(readFileSync(runtimePath, 'utf8').replace(/^\uFEFF/, '')) : {}
        const venv = resolve(module, process.platform === 'win32' ? '../../.venv/Scripts/python.exe' : '../../.venv/bin/python')
        const python = process.env.WPGIS_ANALYSIS_PYTHON || runtime.python || (existsSync(venv) ? venv : 'python')
        child = spawn(python, ['-B', resolve(module, 'scripts/workbench.py'), '--port', String(port)], {
          cwd: module, windowsHide: true, stdio: 'ignore',
          env: { ...process.env, PYTHONIOENCODING: 'utf-8', PYTHONPATH: [runtime.dependencies, process.env.PYTHONPATH].filter(Boolean).join(delimiter) },
        })
        child.on('error', () => server.config.logger.warn('综合分析服务启动失败，请检查 analysis/spatial_analysis 的 Python 依赖。'))
        server.httpServer?.once('close', () => { child?.kill(); child = undefined })
        for (let attempt = 0; attempt < 40; attempt++) {
          if (await ready()) return
          if (!child.pid || child.exitCode != null) break
          await new Promise(resolve => setTimeout(resolve, 200))
        }
        server.config.logger.warn('综合分析服务尚未就绪；原有查询、覆盖与优化功能仍可使用。')
      } catch (error) { server.config.logger.warn(`综合分析启动配置不可用：${String(error)}`) }
    },
  }
}
