# Agent Instructions

## Response Completion
After completing any requested task or command execution, end the final response with:

喵~已完成~~

## Workflow & Development Guidelines
- **任务执行流程 (Workflow)**: 每次任务必须按以下流程执行：
  1. **先查原因**: 深入排查问题根源，在此期间绝对不要修改任何代码。
  2. **提出修改计划**: 查完原因后，向用户汇报具体原因以及计划如何修改，并提供清晰的修改方案。
  3. **等待用户授权**: 仅在用户确认同意修改计划后，才可以着手修改代码。
- **英文备注规则**: 除前端项目外，所有后端代码注释、系统日志描述以及写入数据库的各种状态/错误备注（如 FTP 上传/解析失败等记录）必须全部使用英文表达，禁止出现中文。
- **全量 Docker 化运行规则**: 所有更改与新增服务必须以 Docker 的方式运行（统一纳入 `docker-compose.yml` 编排），禁止依赖宿主机散落进程，确保后续在任意新机台上可通过 Docker 一键安装与启动。
- **临时脚本存放规则**: 如果只是临时脚本，统一放在 `backend/temp` 目录下面，并且不要上传 Gitee。
- **Gitee 提交规则**: 当用户说“推送到gitee”时，必须先将本次所有的变更内容整理更新到版本信息中，并向用户汇报展示更新后的版本号与变更明细。仅在用户再次确认同意后，才可以执行 `git commit` 和 `git push` 推送到 Gitee 远端。平时在完成代码修改后，只需在服务器本地保存并使之生效即可，绝对不要主动执行提交或推送。

## Tool Calling Rules & Parameter Constraints
- When invoking ANY tool, you MUST strictly check the tool's parameter schema and provide ALL required properties:
  - When using terminal/shell execution tools (`pwsh` / `bash`):
    - `command` (required): The exact command string to execute. NEVER omit this.
    - `description` (required): A clear, concise summary of what the command does.
  - When using code execution tools (`run_code`):
    - `code` (required): The complete body of the TypeScript/JavaScript async function. NEVER omit this.
    - `description` (required): A short description of what the code does.
  - When using file tools (`read`, `write`, `edit`):
    - `file_path` (required): The path to the file.
    - `content` (for `write`): The full UTF-8 text content.
    - `old_string` and `new_string` (for `edit`): The exact text to replace.
- NEVER submit partial or empty arguments. If a tool call fails with a validation error, do not retry with the same missing parameter; check the schema and supply all required fields.

## 上下文控制（高优先级，覆盖内置并行预读策略）

- **窄搜精读，禁止地毯式预读**：定位代码必须先用 `rg -l` / `rg -n` 锁定
  具体文件与行号，再只读直接调用链或待改文件；禁止猜测性批量并行 `read_file`
  （单轮并行读不确定文件 ≤ 3 个）。
- **大文件分段读**：超过 200 行的文件禁止不传 `StartLine`/`EndLine`
  整文件读取，先 `rg -n` 定位行号再按需读目标区间（≤ 200 行/次）。
- **命令输出限流**：用 `run_command` 跑 `rg` / `find` / `git diff` / `ls`
  默认带 `| head -n 60` 或 `-l`，避免撞 10KB 截断或触发后台日志二次读取。