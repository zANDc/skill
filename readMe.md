# Arthas JVM 多实例远程诊断 — 使用手册

> 基于 OpenClaw AI 对话的远程 JVM 诊断技能。用自然语言描述问题，AI 自动选择诊断工具并生成分析报告。

---

## 目录

1. [快速开始](#1-快速开始)
2. [配置目标实例](#2-配置目标实例)
3. [技能触发方式](#3-技能触发方式)
4. [实战案例](#4-实战案例)
   - 案例一：CPU 飙升，AI 一分钟定位热代码
   - 案例二：线程池打满，AI 排查阻塞根因
   - 案例三：节点内存泄漏，AI 对比揪出泄漏对象
5. [使用技巧](#5-使用技巧)
6. [故障排查](#6-故障排查)

---

## 1. 快速开始

### 1.1 安装

```bash
# 本地安装
openclaw skill install --path d:\trace\arthas-jvm-skill
```

安装后在 OpenClaw **新开一个对话会话**，AI 会自动加载该技能。

### 1.2 安装依赖

```bash
pip install mcp
```

### 1.3 验证安装

在 OpenClaw 对话中输入：

> **你**：list 一下可用的诊断目标

AI 会执行 `python executor.py list` 并回复所有已配置的实例。

> 图中请放：OpenClaw 对话截图（用户说"list 一下可用诊断目标"，AI 回复实例列表）

---

## 2. 配置目标实例

编辑 `mcp-config.json`：

```json
{
  "mcpServers": {
    "prod-01": {
      "type": "streamableHttp",
      "url": "http://192.168.1.101:8563/mcp",
      "name": "订单服务-节点01",
      "env": "prod",
      "priority": 1
    },
    "prod-02": {
      "type": "streamableHttp",
      "url": "http://192.168.1.102:8563/mcp",
      "name": "订单服务-节点02",
      "env": "prod",
      "priority": 1
    },
    "staging-01": {
      "type": "streamableHttp",
      "url": "http://10.0.2.100:8563/mcp",
      "name": "预发环境",
      "env": "staging",
      "priority": 2
    }
  },
  "routing": {
    "defaultEnv": "prod",
    "strategy": "explicit",
    "requireExplicitTarget": true,
    "timeout": 15000,
    "retry": 2
  }
}
```

每个 `key`（如 `prod-01`）就是后续对话中用到的实例名。

---

## 3. 技能触发方式

安装后，在 OpenClaw 中用自然语言触发，无需记住任何命令：

| 你想做什么 | 对话示例 |
|-----------|---------|
| 查看实例列表 | "有哪些实例可以诊断" |
| 健康检查 | "检查 prod 环境所有节点是否正常" |
| JVM 全景 | "看一下 prod-01 的 JVM 运行状况" |
| 线程状况 | "prod-01 现在的线程状态怎么样" |
| 反编译 | "反编译 prod-01 的 com.example.OrderService" |
| 方法耗时 | "排查 prod-01 上 OrderService.createOrder 为什么慢" |
| 多实例对比 | "对比 prod 环境所有节点的内存情况" |
| 热更新验证 | "确认 staging-01 和 prod-01 上 ResponseBuilder 的字节码是否一致" |

> **注意**：每次单实例诊断必须指定目标节点名（如 prod-01）。如果不指定，AI 会先列出可用实例让你选。

---

## 4. 实战案例

以下案例全部基于 **OpenClaw AI 对话**，你只需描述问题，AI 自动选择工具、执行诊断并给出分析报告。

### 案例一：CPU 飙升，AI 一分钟定位热代码

#### 场景

 CPU 排查。

#### 对话过程

![78f8f6e8-43af-4bdb-a12d-346e6f70da99](D:\trace\skill\图片\78f8f6e8-43af-4bdb-a12d-346e6f70da99.png)

> 案例二：线程池打满，AI 排查阻塞根因

#### 场景

接口间歇超时，怀疑线程池出了问题。

#### 对话过程

![ddeb9ad2-30f6-4c6b-95c2-6f9a18059023](D:\trace\skill\图片\ddeb9ad2-30f6-4c6b-95c2-6f9a18059023.png)

> ### 案例三：内存泄漏，AI 揪出泄漏对象

#### 场景

 堆内存每周增长 ~200MB，Full GC 后仍不释放。

#### 对话过程

![4654cf97-5254-4dda-a5a6-69617434aa98](D:\trace\skill\图片\4654cf97-5254-4dda-a5a6-69617434aa98.png)

## 5. 使用技巧

### 5.1 对话时尽量说清「哪个实例」

```
✅ 好："看一下 dev环境本地jvm 的线程状态"
❌ 差："看下线程" → AI 会追问你要查哪个节点
```

### 5.2 跨节点对比用 broadcast

```
"对比一下 prod 环境所有节点的 JVM 状态"
"把 staging 环境所有节点的线程都拉出来看看"
```

### 5.3 让 AI 帮你过滤和解读

```
"只看 BLOCKED 状态的线程"
"看下最近 5 秒 GC 的情况"
"帮我找调用次数最多的 3 个方法"
```

### 5.4 从现象到根因，逐步深入

```
你："我的服务变慢了"
AI：先 dashboard → 发现线程有异常
你："看下那些阻塞的线程"
AI：thread → stack → jad → 定位到具体类和方法
你："这个方法哪些地方耗时最长"
AI：trace → 精确到行
```

---

## 6. 故障排查

### 6.1 技能未生效

**现象**：对话中 AI 没有使用 Arthas 诊断能力

**排查**：
```bash
openclaw skill list
```
确认 `arthas-jvm-diagnostics` 状态为 `installed`。如果没有，重新安装并新开会话。

### 6.2 目标连不上

**现象**：AI 回复 "无法连接到 xxx"

**排查**：
- 确认目标节点的 Arthas MCP Server 是否启动
- `curl http://<目标IP>:8563/mcp` 测试连通性

### 6.3 AI 不指定目标就执行

**现象**：你说了个模糊指令，AI 就开始跑了

**原因**：正常行为。AI 会在默认环境（`defaultEnv`）中选一个实例执行。如果不符合预期，下次对话时明确指定实例名。

### 6.4 SSLKEYLOGFILE 环境变量报错

**现象**：所有命令都报 `No such file or directory: ...sslkey.log`

**解决**：在系统环境变量中删除 `SSLKEYLOGFILE`，或设为空值。

### 6.5 mcp 包未安装

**现象**：AI 回复 "mcp 包未安装"

**解决**：
```bash
pip install mcp
```
