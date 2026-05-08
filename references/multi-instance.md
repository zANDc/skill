# 多实例显式路由指南

## 设计理念：指定哪个就检测哪个

本技能**绝不自动选择目标实例**。每条诊断命令必须显式指定目标实例名称。此设计确保：

- **无意外路由** — 你始终知道正在诊断哪个实例
- **数据准确** — 结果始终关联到特定、已知的实例
- **生产安全** — 不会意外对错误环境执行诊断
- **有意对比** — 跨实例对比通过广播模式显式执行

## 目标指定方式

### 1. 直接指定目标 Key（推荐）

使用 `mcp-config.json` 中的实例 key：

```bash
python executor.py call '{"tool":"thread","target":"prod-01"}'
python executor.py call '{"tool":"dashboard","target":"local"}'
```

### 2. CLI 参数

```bash
python executor.py call --target prod-01 '{"tool":"thread"}'
python executor.py call -t staging-01 '{"tool":"jvm"}'
```

### 3. 环境广播

将同一工具广播到某环境下的所有实例：

```bash
python executor.py call '{"tool":"dashboard","env":"prod","broadcast":true}'
python executor.py call -e staging -b '{"tool":"thread"}'
```

## 不指定目标会发生什么

如果执行 `call` 时不带 `--target`，执行器会**拒绝执行**并列出可用实例：

```
Error: --target is required for single-instance diagnostics.
可用目标:
  local         (本地开发环境)     env=dev    http://localhost:8563/mcp
  staging-01    (预发环境-节点01)   env=staging http://staging-app-01:8563/mcp
  staging-02    (预发环境-节点02)   env=staging http://staging-app-02:8563/mcp
  prod-01       (生产环境-节点01)   env=prod   http://prod-app-01:8563/mcp
  prod-02       (生产环境-节点02)   env=prod   http://prod-app-02:8563/mcp
```

## 多实例使用模式

### 模式一：单实例深度排查

```
1. python executor.py list                    # 发现目标
2. python executor.py call --target prod-01 '{"tool":"dashboard"}'
3. python executor.py call --target prod-01 '{"tool":"thread","arguments":{"topNBusy":10}}'
4. python executor.py call --target prod-01 '{"tool":"trace","arguments":{...}}'
```

### 模式二：环境级健康检查

```
1. python executor.py health                  # 检查所有实例
2. # 如有不健康的，深入排查:
3. python executor.py health --target prod-02 # 检查特定实例
```

### 模式三：跨实例对比

```
1. python executor.py call -e prod -b '{"tool":"jvm"}'          # 广播 JVM 信息
2. # 对比各节点内存、线程、运行时长
3. # 深入异常实例:
4. python executor.py call --target prod-02 '{"tool":"thread"}'
5. python executor.py call --target prod-02 '{"tool":"dashboard"}'
```

### 模式四：按环境分阶段诊断

```
1. python executor.py call --target local '{"tool":"trace",...}'   # 先 dev
2. python executor.py call --target staging-01 '{"tool":"trace",...}'
3. python executor.py call --target prod-01 '{"tool":"trace",...}' # 最后 prod
```

## 配置实例拓扑

编辑 `mcp-config.json` 匹配你的部署：

```json
{
  "mcpServers": {
    "<唯一key>": {
      "type": "streamableHttp",
      "url": "http://<host>:8563/mcp",
      "name": "<可读名称>",
      "env": "dev|staging|prod",
      "priority": <整数>
    }
  }
}
```

配置说明：
- **Key**：短唯一标识符（如 `prod-01`、`staging-us-east`、`my-local`）
- **Name**：用于展示的可读名称
- **Env**：用于广播操作的逻辑分组
- **Priority**：数字越小，列表中越靠前（可选）
- **URL**：必须指向 Arthas MCP streamable HTTP 端点（`/mcp`）

## 路由配置

```json
{
  "routing": {
    "defaultEnv": "dev",
    "strategy": "explicit",
    "requireExplicitTarget": true,
    "timeout": 15000,
    "retry": 2,
    "healthCheck": {
      "enabled": true,
      "interval": 30000,
      "path": "/mcp"
    }
  }
}
```

- `strategy`：始终为 `"explicit"` — 无自动选择
- `requireExplicitTarget`：为 `true` 时，不带 `--target` 的 `call` 返回错误
- `defaultEnv`：`list` 和 `info` 无环境过滤时的默认值
- `retry`：瞬时失败的重试次数

## 安全清单

对目标执行诊断前：
1. 确认你使用了正确的 `--target` key
2. 生产环境先从只读工具开始（`dashboard`、`jvm`、`thread`）
3. 追踪/观测时限制范围和时长
4. 只在故意做跨实例对比时使用 `broadcast`
