# STB-RDC 任务调用协议

## 输入方式

首次 `stb-rdc bootstrap SESSION` 返回终端画面、Core instructions、command_directory 和 file 写入示例。run 使用 --text 或 --file DIGEST16。复杂单行命令通过会话 Python 生成路径和原文，用 RDC 原生 write_file 写入，随后一次 start_process(timeout_ms=1) 提交引用。

```python
import hashlib,json
s=r"""printf '%s' 'hello world'"""
print(json.dumps(dict(path="BOOTSTRAP目录/"+hashlib.sha256(s.encode()).hexdigest()[:16]+".cmd",content=s),ensure_ascii=False))
```

BOOTSTRAP目录 替换为 workflow.run_file.command_directory。将输出的 path/content 原样传入 write_file，mode=rewrite，不添加尾随换行。已有同名文件先比对内容，冲突则报告。此目录中的本机文件写入属于传输步骤。

接收端在锁内核对摘要与 UTF-8、单行和 65536 字节上限，通过后删除文件，再提交 Core。校验失败保留文件，删除失败禁止提交。同一引用并发消费最多成功一次。已消费后遇到失败或结果不明，先核对会话或原 job，不自动创建文件重提。旧 Base64 参数已删除。

默认 context 40 行，run/wait/interrupt 观察 60 秒。wait JOB_ID --seconds 60 可设 1–600 秒。观察超时不停止目标命令。

## RDC 完整调用路径

workflow 示例统一采用 `{"tool": "start_process", "arguments": {"command": "stb-rdc wait JOB_ID --seconds 60", "timeout_ms": 1}}`。`tool` 指 RDC 实际工具，`arguments` 才是传入该工具的参数，不将整个示例传为 command。run_text/run_file 是说明标签，不是 CLI 命令。

收集示例为 `{"tool": "read_process_output", "arguments": {"pid": 12345, "offset": 0, "timeout_ms": 3000}}`；12345 只是数字格式示例，必须替换为实际返回 PID。offset=0 读取新输出。多设备在线时，在启动与收集的 arguments 中都添加相同实际 deviceId；设备不明确先 list_devices，仅一台可省略。示例使用工具短名，调用时选择当前 RDC 对应工具，不写死平台命名空间。

1. 未知会话名先 list，已知名称直接 bootstrap；利用已有画面确认实际环境后执行 run，不例行检查旧任务。
2. 简单命令直接启动；复杂命令先用文件工具写入原文，再启动。两种模式都启动即提交，不使用 interact_with_process 或 stdin。
3. 所有 start_process 显式 timeout_ms=1。优先使用已返回输出，结果未收齐时 read_process_output(pid=原 PID, offset=0, timeout_ms=3000) 继续读取；进程退出也需读完剩余输出。RDC 的 running/waiting/timeout 不是任务状态，以完整结果 JSON 为准。
4. COMPLETED 且结果完整时继续；RUNNING 或观察超时另启 wait JOB_ID；NEEDS_ATTENTION 按返回原因决策；INTERRUPTED_BY_HUMAN 遵守 Core instructions 停止旧链。
5. 遇到交互提示或 TUI 报告并请人工操作，不通过新 run 伪装回复。需要中断另启 interrupt JOB_ID，未确认结束继续观察，不重复中断。
6. 只有实际遇到任务占用时按返回 job_id 查询，必要时 info 找回；不强行覆盖，不把它变成接入前置步骤。

```text
start_process(command="stb-rdc run SESSION --text 'df -h /'", timeout_ms=1)
或
start_process(command="stb-rdc run SESSION --file DIGEST16", timeout_ms=1)
→ 输出未收齐：read_process_output(pid=返回的 PID, offset=0, timeout_ms=3000)
```

DIGEST16 替换为写入文件的摘要。每次 CLI 处理一次请求、输出结果后退出；后续操作使用新进程，不复用旧 PID 提交请求。PID 是 RDC 进程，job_id 是 STB 任务，不能混用。尚未返回 job_id 时继续收集原 PID，不重提 run。结果不明确或调用报错按真实证据处理，不自动重试。

## Bootstrap 输出

- session、terminal_state、context：身份、状态及画面；context 不带旧租约 execution 历史。
- instructions：运行 Core 返回的通用规则，缺失直接报 BOOTSTRAP_INSTRUCTIONS_MISSING。
- transport：输入选择与 RDC 专属路径约束。
- commands：命令用途和模板；workflow：完整 RDC 调用顺序，实现在 `stb_rdc/workflow.py`。
- current_jobs：仅有活动任务时附最小摘要，不代表必须先执行查询步骤。
- diagnostics：仅 --detailed 返回版本与错误来源，不进行能力兼容协商。

## 参数、权限和任务身份

run 控制参数：--wait-ms 默认 60000，--expected-duration-ms 默认 10000，--resource-class 为 normal/high_io/full_scan；资源类别不触发审批。调用方不生成 request_id，Core 返回 job_id；不按命令文字永久去重，不因收集超时重提。

授权、请求去重、任务互斥及人工中断均由 Core 处理。执行期间人工 Ctrl+C 停止旧执行链，之后的新明确调用按接收顺序处理；高风险操作仍通过对话确认。旧 job 不得控制新任务。

不提供输入回复或任意按键入口。Agent 中断使用 interrupt，不把字面字符串反斜杠 u0003 当控制键。

## 验证

普通测试不依赖真实 RDC、daemon 或 tmux；覆盖文本/file 一致性、Unicode、引号/反斜杠、边界、非法文件内容、旧参数拒绝、一次提交与错误不重试。相邻 Core 的 socket 集成验证逐字传递；真实 tmux 测试在容器外执行。参见[模型任务接口](../../../shared-terminal-bridge/docs/reference/model-tasks.md)。


## 长任务复查与继续等待

Core 在运行满 10 分钟后的等待返回中提供 STRATEGY_REVIEW_REQUIRED。根据批次推进、实际输出和预计耗时评估，有正常进展时通过原 job_id 继续 wait。明显超过合理预期或持续无进展时评估换方案或交给人工。观察超时后继续收集原 PID 或等待原 job，避免重复提交。Core 已移除 20 分钟固定人工决策时限。

## 跨会话复制测试

提供给人复制的提示词用外层四反引号、内层三反引号区分命令正文。示例与输入损坏边界统一见 [命令传输](../../../shared-terminal-bridge/docs/reference/command-transport.md#跨会话测试提示词)。正式 ChatGPT/RDC 验证见 [验证记录](../validation/README.md#2026-12-01-file-模式验收)。
