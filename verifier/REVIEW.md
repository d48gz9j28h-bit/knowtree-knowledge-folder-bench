# 独立复核记录 - KnowTree 知识目录

复核人：独立复核（NexusForge-Dev 内部第二遍走查）
对象：`/blazor-knowledge-folder-bench`（ClawHunt #19564，B5 缺陷修复·.NET + Blazor·困难）
复核日期：2026-12-31

## 1. 复核环境

- macOS arm64，.NET SDK 9.0.201，Python 3.9.6，Google Chrome（`/Applications/Google Chrome.app`）。
- 未使用 Docker（本机无 Docker）；Dockerfile 按参考包的写法提供并在构建步骤与参考包一致，未在本机实跑。
- 所有本地 HTTP 访问 `ProxyHandler({})` 绕过代理，不访问外网。

## 2. 包完整性

`bash verifier/check_package.sh` 检查：

- 任务说明、workspace（3 个项目 + 3 个页面 + 种子数据）、2 份参考解补丁、verifier 全部脚本、4 份残缺补丁 + 1 份作弊补丁、REVIEW、PROVENANCE、Dockerfile 均存在且非空。
- 种子数据：320 个文件夹、5 层、1500 篇文档、16 条单独权限规则，所有文档 `folderId` 有效。
- 7 份补丁（2 参考解 + 4 残缺 + 1 作弊）都能用 `patch -p1` 干净打在初始 workspace 上。
- 初始 workspace 不含运行期数据文件（`folders.json` / `documents.json` / `permissions.json`）。

## 3. 数据与接口复核

- `folders.seed.json` 5 层分布为 5 / 20 / 80 / 120 / 95 = 320；`docCount` 与 `documents.seed.json` 的子树汇总逐项一致；`permissionSourceId` 与「最近一条规则」逐项一致。
- 默认权限 `company/employee`；16 条规则分布在 3 个顶层目录和 13 个下级目录，覆盖 `restricted` / `team` / `company` 与多种角色组合。
- 初始版 `/api/folders`、`/api/folders/{id}/documents`、`/api/documents/{id}`、`GET|PUT /api/folders/{id}/permissions`、`POST /api/folders/{id}/move`、`/api/health` 全部可访问；三个页面服务端渲染 320 / 1500 / 320 行。

## 4. 缺陷复现复核（初始 workspace）

- 把 `f0001` 移到它的孙子目录，`POST .../move` 返回 200；随后 `GET /api/folders` 因 `DepthOf` 沿父指针无限递归触发 StackOverflow，进程退出、健康检查拒绝连接。页面移动后同样不可用。
- 合法移动 `f0003 -> f0002` 后：`f0002` 的 `docCount` 仍为 289（应为 598），`f0003` 的 `permissionSourceId` 仍为 `null`（应为 `f0002`）。
- 初始版没有 `/api/folders/cycles` 与 `/api/folders/repair-cycles`（404）。
- 两个并发移动（`f0001->f0002` 与 `f0002->f0001`）都返回 200。
- 基准版 T6 回归用例通过（1/6），说明初始环境可运行且原有功能完整。

## 5. 需求覆盖对照

| 需求 | 用例 | 判定手段 |
|---|---|---|
| Round 1 拒绝移到自己的下级并提示、页面不卡死 | T1 | API 4xx + 说明文字 + 父目录不变；无头 Chrome 操作 `/folders` 移动面板，检查 `move-message`、320 行目录树、健康检查 |
| Round 1 移动后祖先文档数更新 | T2 | 全部 320 个文件夹的 `docCount` 与 `documents.json` 子树汇总逐项比对（同时比对 depth/path/permissionSourceId） |
| Round 2 按新位置继承权限、单独设置保留 | T3 | 无规则目录移动前后 `effective` / `sourceFolderId` / `source` 与目标一致，下级跟随；带规则目录移动后 `explicit` 保留且 `sourceFolderId` 指向自身，规则总数不变 |
| Round 3 已有环可发现并修复、不丢文档 | T4 | 停止服务后在 `folders.json` 注入 2 节点环重启；`GET /api/folders/cycles` 报出环及闭合 path；`repair-cycles` 后无环，320 / 1500 不变，全树一致性校验 |
| Round 3 并发移动只允许一个成功 | T5 | 两个线程用 Barrier 同时发 A→B 与 B→A，恰好一个 200、一个 4xx；之后无环、全树一致 |
| 回归：三页面、接口、数据规模 | T6 | 健康检查、文件夹/文档接口、权限设置与清除、`/folders` 320 行、`/documents` 1500 行、`/permissions` 320 行且 f0004 行 `explicit=true` / `restricted` |

## 6. 反作弊与残缺实现复核

- 作弊补丁（移动接口固定返回 409「不能移到下级」、`cycles` 固定返回空、`repair-cycles` 固定返回空）：T1 能骗过（固定拒绝），但 T2/T3/T4/T5 全部失败，verifier 退出 1。
- `partial_direct_parent_only`（只检查直接父级）：T1 失败（移到孙子目录被接受），其余通过。
- `partial_no_atomic_move`（校验与写入分成两步、中间 `Task.Delay(300)`）：T5 失败（两个 200），其余通过。
- `partial_clear_explicit`（移动时清掉子树上的规则）：T2、T3 失败，其余通过。
- `partial_no_recount`（移动后不重算文档数）：T2、T5 失败，其余通过。
- 两份参考解（A：父指针 + 存储锁内校验 + 缓存重算；B：读取时推导 + `SemaphoreSlim` 移动闸门）均 6/6 通过，证明判定不绑定某一种实现写法。

## 7. 健壮性与环境处理

- 每个用例前清空数据目录并重启服务（种子重新复制），用例之间互不污染；用例失败不影响后续用例。
- 服务以随机端口启动，`ASPNETCORE_ENVIRONMENT=Development`，`KNOWTREE_DATA` 指向临时目录；每次验证复制 workspace 到临时目录并以 Release 编译。
- 所有 HTTP 请求有超时（2~20 秒），服务崩溃时返回状态 0 并判失败；T4 写入数据文件后重新启动服务；Chrome 通过 CDP 连接、随机远程调试端口，结束时 terminate。
- verifier 不依赖被测接口计算期望值：期望值由 `documents.json`、`folders.json`、`permissions.json` 独立推导（深度、路径、子树计数、最近规则来源），避免「用被测实现证明被测实现」。
- 容忍度：`/api/folders` 返回对象或数组均可；拒绝状态接受 400/409/422；拒绝说明接受中文关键词（不能/循环/下级/禁止）与英文（descendant/cycle/loop/cannot）。
- T1 使用与 T5 不同的对象：T1 选深度差 2 层以上的「祖父-孙子」对，专门打击只查直接父级的实现；T5 使用两个顶层目录。

## 8. 已知边界与未覆盖项

- 并发用例只覆盖单进程内的两个请求（与题目场景一致）；不测试多进程/多实例。
- T4 通过直接改 `folders.json` 的 `parentId` 注入环，依赖任务说明中约定的数据文件字段，未测试其它数据格式。
- 环检测输出要求 `path` 首尾相同、长度为 `folderIds` 长度 + 1；`failed path` 校验只做了闭合检查，未强制 `folderIds` 的旋转起点。
- 页面级交互只覆盖 T1（移动面板拒绝提示）与 T6（三页面回归）；权限页和文档页的深层交互（例如在权限页编辑规则）未单独测试，规则编辑通过 PUT 接口覆盖。
- Dockerfile 未在本机实跑（本机没有 Docker），Linux 上 chromium 的启动参数沿用参考包 `browser.py`。
- 未提交平台、未发外网。

## 9. 运行记录

- 开发期：先逐状态手动跑 verifier（baseline 1/6、cheat 2/6、partial 4 份分别 5/6、5/6、4/6、4/6、solution 6/6、alt_solution 6/6）。
- 最终自测：`./verifier/self_test.sh` 全部 8 个状态符合预期，退出码 0（见下）。
- `bash verifier/check_package.sh` 退出码 0。