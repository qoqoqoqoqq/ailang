# 端到端 Demo：三入口走同一个内核

> 2026-12-22 全链路实测通过。demo 载体：`examples/sample_project`（1 文件 3 函数的真实 Python 项目）。
> 每一步的命令都可以直接复制运行；输出为实测摘要，非示意。

## 0. 启动统一 HTTP 内核

```bash
ailang-server --host 127.0.0.1 --port 8766 --ui
```

`--ui` 挂载 NiceGUI Web UI（可选依赖 `pip install -e '.[webui]'`）。验证内核可达：

```bash
curl http://127.0.0.1:8766/health
# {"status":"ok","version":"0.1.0","cached_projects":0}
```

## 1. 链路① HTTP 内核：解析 → 查询 → 预算 → 骨架 → 漂移

| 步骤 | 命令 | 实测结果 |
|---|---|---|
| 解析 | `POST /api/parse {"root":"<项目绝对路径>"}` | `files_scanned: 1`，函数 `['fetch', '_request', 'normalize']` |
| 查询 | `POST /api/query {"field":"dependencies","op":"contains","value":"_request"}` | `count: 1` → `['fetch']`（谁调用了 `_request`） |
| 预算地图 | `POST /api/budget {"budget":400}` | `estimated_tokens: 8`，贪心选择 3 函数不超预算 |
| 限额骨架 | `POST /api/schema {"inclusion":"minimal","max_functions":2}` | `selected 2/3`，XML 691 字符 |
| 漂移检测 | `POST /api/check-drift`（独立重算 `observed_source_hash`，快照给 stale hash） | `has_drift: True`，诊断 `CONSISTENCY_DRIFT` |

完整请求/响应格式见 `skills/ailang/references/api-contract.md`。

## 2. 链路② Agent Skill 包：同一个内核，CLI 适配

```bash
export AILANG_KERNEL_URL=http://127.0.0.1:8766   # 默认 8765 时可省
S=skills/ailang/scripts/ailang.py
python $S status                                   # {"status": "ok", ...}
python $S parse /abs/path/to/sample_project        # 函数清单（params/依赖/effects）
python $S budget --budget 300                      # token 预算函数地图
python $S schema --inclusion minimal --max-functions 2   # 限额 XML 骨架
python $S schema --hydrate fetch                   # 按需展开单个函数
```

实测：五条命令全部命中 8766 内核返回正确结果。技能加载纪律（大项目先 budget、绝不无裁剪跑 schema）见 `skills/ailang/SKILL.md`。

## 3. 链路③ Web UI / MCP / LSP

| 入口 | 命令 | 实测结果 |
|---|---|---|
| Web UI | 内核带 `--ui` 启动后开 `http://127.0.0.1:8766/gui/` | HTTP 200，NiceGUI「ailang · 语义层工作台」渲染正常（输入项目路径→解析项目） |
| MCP | `printf '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}\n{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"parse","arguments":{"root":"<路径>"}}}\n' \| python -m ailang.mcp_server` | `tools/call parse` 返回完整函数 JSON，四工具 parse/query/schema/budget 可用 |
| LSP | `python -m ailang.lsp --root <路径>`，发 `initialize`（带正确 `Content-Length` 头） | 返回 capabilities：hoverProvider=true 等，协议握手正常 |

## 4. demo 要说明的事（诚实边界）

- sample_project 极小，只验证**链路通**，不验证语义层对 AI 的实际收益——那需要 A/B 实验（固定变量、换模型重测）。
- `/api/schema` 的 `<contracts>`/`<obligations>` 分区为空：语义层 JSON 尚不携带契约字段（见 ROADMAP「契约字段数据管道」）。
- demo 脚本 `examples/end_to_end.py` 是**库函数级**（不需要内核运行）；本文件的 curl/CLI/LSP 链路是**HTTP 级**（需要内核）。两者互补。

## 5. 一键复现清单

```bash
# 1) 起内核（带 UI）
ailang-server --host 127.0.0.1 --port 8766 --ui &
# 2) HTTP 链路：用 curl 或任意 HTTP 客户端按第 1 节表格打 5 个端点
# 3) Skill 链路：按第 2 节跑 5 条 CLI
# 4) Web UI：浏览器开 http://127.0.0.1:8766/gui/
# 5) MCP/LSP：按第 3 节冒烟
```
