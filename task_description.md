# KnowTree 知识目录（.NET 9 + Blazor Server）

## 背景

KnowTree 是一个内部知识库：目录是一棵 5 层的文件夹树，下面是文档；权限按「目录上直接设置的规则」生效，没有规则就沿父目录逐级向上找，找不到就用工作区默认权限。

`workspace/` 是一个 .NET 9 解决方案，三个项目：

- `src/KnowTree.Domain` - 数据模型（`Folder`、`Document`、`PermissionRule`、`FolderSummary` 等）。
- `src/KnowTree.Storage` - `JsonKnowledgeStore`：把目录树、文档和权限写到 JSON 文件目录（环境变量 `KNOWTREE_DATA`，默认应用目录下 `data/`）。首次启动会把 `data/*.seed.json` 复制到数据目录。
- `src/KnowTree.Web` - Blazor Server 应用。

种子数据（固定种子生成，全部为虚构示例）：5 层共 320 个文件夹、1500 篇文档、16 条单独设置的权限规则；默认权限为 `company` / `["employee"]`。

数据文件（`KNOWTREE_DATA` 目录下，运维约定，修复方案必须沿用）：

- `folders.json` - 数组，每项 `{ id, name, parentId, docCount, permissionSourceId }`。`parentId` 为 `null` 表示顶层；`docCount` 是该文件夹及其所有下级文件夹的文档总数（旧版的缓存列）；`permissionSourceId` 是旧版缓存的「当前生效规则所在文件夹」。
- `documents.json` - 数组，每项 `{ id, title, folderId, body, updatedAt }`。
- `permissions.json` - `{ default: { visibility, roles }, rules: [ { folderId, visibility, roles } ] }`。

以上文件里的字段名与含义（`id`、`name`、`parentId`、`docCount`、`permissionSourceId`、`folderId`、`visibility`、`roles`）必须保持；可以新增字段，不能改名或删除。页面结构标记（`data-testid`、`.folder-row`、`.doc-row`、`.perm-row` 及其上的 `data-folder-id`、`data-explicit`、`data-effective-visibility`、`data-ready`；目录树里的 `.folder-count`；文档总数 `data-testid="doc-total"`）是评测钩子，请原样保留，别改名或删除。

页面：

- `/folders` - 目录树（含每个目录的文档数）、移动面板（`data-testid="move-folder"`、`move-target`、`move-button`、`move-message`）
- `/documents` - 全部文档
- `/permissions` - 每个目录的生效权限

现有 6 个接口：

- `GET /api/health`
- `GET /api/folders` - `{ total, documentTotal, folders: [ { id, name, parentId, depth, path, docCount, permissionSourceId } ] }`。`depth` 顶层为 1；`path` 是从顶层到自身的名称以 `" / "` 连接。
- `GET /api/folders/{id}/documents` - `{ folderId, count, documents: [ { id, title, folderId } ] }`（只含直接位于该目录的文档）
- `GET /api/documents/{id}` - `{ id, title, folderId, body, updatedAt }`
- `GET /api/folders/{id}/permissions` - `{ folderId, explicit, effective: { visibility, roles }, sourceFolderId, source }`。`explicit` 是直接设在目录上的规则（没有则为 `null`）；`effective` 是最终生效权限；`sourceFolderId` 是生效规则所在目录（用默认权限时为 `null`）；`source` 取 `explicit` / `inherited` / `default`。同一路径的 `PUT` 用来设置（`{ visibility, roles }`）或清除（`{ clear: true }`）目录规则。
- `POST /api/folders/{id}/move` - `{ targetParentId }`（`null` 表示移到顶层），成功返回 200

本地运行：

```bash
cd workspace
dotnet build KnowTree.sln -c Release
cd src/KnowTree.Web
ASPNETCORE_URLS=http://127.0.0.1:5080 dotnet bin/Release/net9.0/KnowTree.Web.dll
```

不引用任何 NuGet 包，断网也能还原和编译；只需要 .NET SDK 9。评测时会把工程复制到临时目录、以 Release 编译、随机端口启动，并设置 `ASPNETCORE_ENVIRONMENT=Development` 与 `KNOWTREE_DATA`。

## 现状（问题）

- 移动文件夹不做任何检查。把文件夹移到自己的下级目录里会形成环；目录列表计算每个目录的 `depth` / `path` 时沿父指针一直向上走，没有环保护：遇到环会无限递归，`/api/folders` 请求得不到响应、服务进程退出，`/folders` 页面也会卡死不可用。
- 移动后只改了 `parentId`。`docCount` 这个缓存列没有重算：原位置的上级还写着老数字，新位置的上级没有加上去。
- 移动后也不更新权限：`permissionSourceId` 还是旧值，搬走的目录（以及它的下级）继续沿用原位置的权限。
- 数据里如果已经有环，没有任何地方能发现：没有检测接口，也没有修复入口。
- 移动时校验和写入没有放在同一个原子步骤里，两个人同时把 A 移进 B、B 移进 A，两个请求都可能成功，合起来形成环。

## Round 1 - 「移到自己的下级，页面就白屏了」

> 同事把一个子目录挪到它自己的下级目录里，目录页一直转圈，刷新也打不开，最后只能重启服务。后来我们发现，就算正常挪到别的目录，树上原来上级的「共 N 篇」还是老数字，新上级也没加上它的文档数。
>
> 希望：把文件夹移到它自己或自己的下级时，直接拒绝并在页面上明确提示，页面不能卡住，数据也不能改坏；合法的移动要真的生效，两边祖先（原位置、新位置）的文档数都要准确，包括整个子树的总数。

## Round 2 - 「搬了家，权限还认旧房东」

> 有个目录原来放在「产品手册」下面，跟着它是受限的；我们把它挪到「运维手册」下面，结果它还是受限。还有人把一个单独设过权限的目录搬走，要求它自己的权限继续有效，别被清掉。
>
> 希望：移动后，没有单独设置权限的目录按新位置重新继承（它的下级也一样跟着变）；目录自己单独设置的权限保留下来，继续生效；页面上显示的最终权限要跟接口一致。

## Round 3 - 「历史遗留的环，和两个人同时搬」

> 之前有人乱移过，数据里已经有环，但界面看不出异常，目录还少显示了一批；要有办法检出这些环并修好，修复时文档一篇都不能丢。另外今天我们两个人几乎同时操作：我把 A 移进 B，他把 B 移进 A，两边都提示成功，数据又成环了。
>
> 希望：提供一个检测入口（给出每个环的文件夹路径）和一个修复入口；修复后所有文件夹都能正常显示、计数正确、文档不丢。并发移动时只允许一个成功，另一个被拒绝，不能形成环。

之前正常的东西不能坏：三个页面、六个接口、320 个文件夹、1500 篇文档都照旧。

## 新增接口约定（Round 3 必须提供）

- `GET /api/folders/cycles` -> 200
  ```json
  { "count": 1, "cycles": [ { "folderIds": ["f0003", "f0008"], "path": ["f0003", "f0008", "f0003"], "names": ["运维手册", "进阶用法 003"] } ] }
  ```
  `folderIds` 沿 `parentId` 方向列出环上的文件夹：`folderIds[i]` 的 `parentId == folderIds[(i+1) % n]`。`path` 长度为 `n + 1`，首尾相同。没有环时 `count` 为 0、`cycles` 为空数组。
- `POST /api/folders/repair-cycles` -> 200 `{ "repaired": ["f0003"], "remaining": 0 }`。修复后不得再有环，文件夹仍为 320 个、文档仍为 1500 篇且 `folderId` 都有效；每个文件夹的 `depth` / `path` / `docCount` / `permissionSourceId` 必须重新自洽（`docCount` 等可以写回缓存，也可以在读取时现算）。

另外，处于环中的文件夹在未修复前调用 `GET /api/folders` 不允许挂起：可以返回 `depth = -1`、`path` 带「循环」标记，或跳过，但不能一直不返回。

移动被拒绝时返回 400 或 409，JSON 里要有能看懂的说明（例如 `{ "error": "descendant", "message": "不能把文件夹移动到自己的下级，否则会形成循环" }`），`parentId` 保持原值；`folders.json` 的 `parentId` 变更必须写回磁盘。移动成功返回 200。

## 验收标准

1. 一道完整的「.NET + Blazor·缺陷修复」题：任务说明、初始 workspace、参考解、verifier 齐全。
2. 环境能独立启动并稳定复现。
3. verifier 由工程师独立设计复核，覆盖功能与回归，含正确性检查，适用时含性能/交互。
4. 不完整实现与规避测试不通过；不同正确实现均通过。
5. 附来源与授权说明。

## 判分说明（verifier 行为）

`verifier/run_verifier.sh workspace` 会复制一份工程、编译、随机端口启动（每个用例重置数据），然后用 HTTP 接口和无头 Chrome 检查：

- T1：把文件夹移到自己的下级（深度差 2 层以上）被拒绝（4xx + 说明文字），父目录不变；页面上用移动面板做同样操作会出现提示、目录树仍是 320 行、服务仍可用。
- T2：合法移动后，`folders.json` 的 `parentId` 已写回；全部 320 个文件夹的 `depth` / `path` / `docCount` / `permissionSourceId` 与按 `documents.json` 和权限规则推导的结果一致（两边祖先都算对，子树文档数不变，1500 篇文档都指向存在的目录）。
- T3：把没有单独权限的目录移到另一个权限不同的目录下，生效权限和来源跟着变（它的下级也变）；把带单独权限的目录搬到别处，规则保留、仍生效，规则总数不变。
- T4：从外部往 `folders.json` 注入一个环后启动：`GET /api/folders/cycles` 报出这个环（含路径）；`POST /api/folders/repair-cycles` 后无环，320 个文件夹 / 1500 篇文档 / 全部计数与层级路径一致。
- T5：两个线程同时发出 A→B 和 B→A 的移动请求，恰好一个 200、一个 4xx；之后无环，数据结构与计数一致。
- T6：回归（健康检查、三页面、六个接口、320 文件夹 / 1500 文档、权限设置/清除接口）。

所有用例通过才退出 0。`verifier/self_test.sh` 另外验证基准版失败、作弊补丁失败、四份残缺补丁失败、两份写法不同的参考解全过。