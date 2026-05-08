---
name: arthas-jvm-diagnostics
description: 通过 Arthas MCP 对 Java 应用进行远程 JVM 诊断，支持多实例显式目标路由，覆盖内存、线程和字节码级别的实时分析。
metadata: { "openclaw": { "requires": { "bins": ["python"] } } }
---

# Arthas JVM 多实例远程诊断

## 概述
通过可配置的 Arthas MCP 端点集合，对 Java 应用进行远程 JVM 诊断。支持多实例部署的**显式目标路由**——你指定哪个实例就检测哪个，覆盖开发、预发、生产环境下的内存分析、线程诊断和字节码级别实时检测。

本技能连接到 `{baseDir}/mcp-config.json` 中定义的一个或多个 Streamable HTTP MCP 端点。每条诊断命令都必须显式指定目标实例 key（`--target`）或指定环境（`--env`）进行广播操作。

**核心原则：指定哪个就检测哪个。**

## 能力范围

### 运行时检查
- JVM 进程发现与运行时全景（dashboard、jvm、sysprop、sysenv）
- 内存分析：堆使用、GC 压力、元空间、直接缓冲区监控
- 线程诊断：CPU 热点、阻塞链、死锁检测、线程状态分布
- 类与类加载器检查：已加载类、重复加载、类加载器层次结构

### 代码级诊断
- `jad` 字节码反编译
- `sc` 类搜索与 `sm` 方法搜索
- `trace` 方法级调用链路耗时分析
- `stack` 调用栈捕获
- `watch` 入参/返回值/异常观察
- `monitor` 轻量级持续监控

### 多实例操作
- 跨环境目标发现
- 同环境所有节点广播诊断（用于对比）
- 单实例 / 全量健康检查
- 显式目标选择——无自动/随机路由

## 适用场景
- 用户请求 JVM 诊断、Arthas 排查、Java 故障定位
- 用户报告**特定节点**的高 CPU、内存泄漏、线程阻塞、慢请求
- 用户希望检查**特定实例**上运行时的字节码、类加载、方法调用
- 需要跨多实例对比行为差异（广播模式）
- 需要附着到远程 JVM 进程进行实时分析

## 前置依赖

使用本技能前，确保本地环境安装 `mcp` 包：

```bash
pip install mcp
```

## 配置

`{baseDir}/mcp-config.json` 定义所有 MCP 端点。**每个实例必须有唯一 key** 用于显式指定目标：

```json
{
  "mcpServers": {
    "local": {
      "type": "streamableHttp",
      "url": "http://localhost:8563/mcp",
      "name": "本地开发环境",
      "env": "dev",
      "priority": 1
    },
    "staging-01": {
      "type": "streamableHttp",
      "url": "http://staging-app-01:8563/mcp",
      "name": "预发环境-节点01",
      "env": "staging",
      "priority": 2
    },
    "prod-01": {
      "type": "streamableHttp",
      "url": "http://prod-app-01:8563/mcp",
      "name": "生产环境-节点01",
      "env": "prod",
      "priority": 3
    }
  },
  "routing": {
    "defaultEnv": "dev",
    "strategy": "explicit",
    "requireExplicitTarget": true,
    "timeout": 15000,
    "retry": 2
  }
}
```

根据你的部署拓扑编辑此文件，实例 key（如 `prod-01`）即为 `--target` 参数值。

## 工具发现

列出所有目标及工具：
```bash
cd {baseDir}
python executor.py list
```

按环境过滤：
```bash
python executor.py list --env prod
```

列出所有环境：
```bash
python executor.py envs
```

目标健康检查：
```bash
python executor.py health
python executor.py health --target prod-01
```

查看实例配置信息：
```bash
python executor.py info
```

查看指定实例上某个工具的 schema：
```bash
python executor.py describe <TOOL_NAME> --target <INSTANCE_KEY>
```

## 执行诊断

**`--target` 是单实例诊断的必填参数。** 不存在自动路由——你选择检哪个实例就检哪个。

### 单实例

指定目标执行（必须提供 `--target`）：
```bash
python executor.py call '{"tool":"thread","arguments":{"topNBusy":5},"target":"prod-01"}'
```

```bash
python executor.py call '{"tool":"dashboard","arguments":{},"target":"local"}'
```

```bash
python executor.py call '{"tool":"jvm","arguments":{},"target":"staging-01"}'
```

### 广播（多实例对比）

广播到某环境下所有实例——用于跨节点对比：
```bash
python executor.py call '{"tool":"jvm","arguments":{},"env":"prod","broadcast":true}'
```

```bash
python executor.py call '{"tool":"thread","arguments":{},"env":"staging","broadcast":true}'
```

### CLI 简写

```bash
python executor.py call --target prod-01 '{"tool":"dashboard","arguments":{}}'
python executor.py call --env prod --broadcast '{"tool":"jvm","arguments":{}}'
```

## 诊断流程

### 流程一：内存分析
1. **选定目标** — 明确选择要诊断的实例
2. **全景概览** — 使用 `dashboard` 或 `jvm` 获取内存总览
3. **GC 检查** — 查看 GC 频率、停顿时间、堆各区域占比
4. **堆分析** — 识别内存占用最高的类
5. **泄漏检测** — 对比不同时间点的堆快照
6. **缩小范围** — 对疑似内存滞留的类进行 trace

### 流程二：线程分析
1. **选定目标** — 选择出现线程问题的实例
2. **线程总览** — 使用 `thread` 查看所有线程状态
3. **死锁检查** — 排查死锁或阻塞线程
4. **CPU 热点** — 用 `thread -n` 识别高 CPU 消耗线程
5. **栈分析** — 抓取可疑线程的调用栈
6. **跨实例** — 广播 `thread` 对比各节点线程模式差异

### 流程三：字节码与代码分析
1. **选定目标** — 选择目标代码所在实例
2. **类发现** — 用 `sc` 按模式查找已加载类
3. **方法枚举** — 用 `sm` 列出方法清单
4. **反编译** — 用 `jad` 反编译目标类
5. **调用追踪** — 用 `trace` 获得方法级耗时分解
6. **值观测** — 用 `watch` 捕获入参、返回值、异常

### 流程四：多实例对比
1. **健康检查** — 确认所有实例可达
2. **广播全景** — 向目标环境下所有节点发送 `jvm` 或 `dashboard`
3. **横向对比** — 识别内存、线程数、已加载类的差异
4. **深入排查** — 用 `--target` 针对异常实例做深入诊断

## 操作规则

1. **始终显式指定目标** — 执行器不会自动选择实例。用户或 AI 必须始终提供 `--target`（单实例）或 `--env` + `--broadcast`（多实例）。
2. **低风险优先** — 先使用只读全景工具（dashboard、thread overview、jvm），再使用高频率追踪工具。
3. **先发现目标** — 用户未标识目标时，先用 `python executor.py list` 展示可用实例，让用户选择。
4. **告知风险** — 使用大范围 `trace`、高频 `watch` 或长时间 `monitor` 前，须提示性能开销。
5. **保持探测范围窄** — 每次针对一个类/方法，尽可能附带条件表达式，限制采样次数和时长。
6. **参考文档** — 加载 `{baseDir}/references/arthas-workflows.md` 获取详细诊断剧本。
7. **多实例模式** — 加载 `{baseDir}/references/multi-instance.md` 获取广播和对比策略。

## 模糊症状的诊断顺序

用户只给出模糊症状、未指定目标时：
1. **展示可用实例** — 运行 `python executor.py list` 展示所有配置的目标
2. **让用户选择** — 让用户决定诊断哪个（哪些）实例
3. 在选定目标上检查运行时全景（JVM、内存、系统属性）
4. 线程与热点
5. 类与方法检查
6. 缩小范围的 trace / watch / stack
7. 汇总证据并给出下一步建议

## 故障处理

调用失败时，区分故障层级：

| 层级 | 症状 | 排查方向 |
|---|---|---|
| **技能/运行时** | Python 或 `mcp` 包错误 | `pip install mcp`，Python 版本 |
| **MCP 传输层** | 目标 URL 不可达，协议错误 | 检查端点 URL，确认 MCP 路由可用（非仅 Arthas Web 控制台） |
| **Arthas 侧** | JVM 未附着，命令不支持 | 确认 Arthas Agent 已附着到目标 JVM |
| **网络** | 远程节点超时 | 检查防火墙、VPN、DNS 解析 |
| **输入** | 工具名称错误或缺少 `--target` | 用 `describe` 检查工具 schema；务必提供 `--target` |

## 响应风格
- 操作摘要应简洁、基于证据
- 在生产环境操作时，执行前先提示风险操作
- 始终标明结果来自哪个目标实例
- 建议同一目标上的下一步安全缩小范围操作
- 使用 `{baseDir}/references/arthas-workflows.md` 中的报告模板
- 跨实例对比时，高亮差异可能指向的问题

## 参考文档
- `{baseDir}/references/arthas-workflows.md` — 常见问题的详细诊断剧本
- `{baseDir}/references/multi-instance.md` — 多实例显式路由与广播模式
