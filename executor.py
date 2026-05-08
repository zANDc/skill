#!/usr/bin/env python3
"""
Arthas MCP Skill 执行器（OpenCLAW 增强版）
=============================================
多实例 JVM 诊断执行器，支持显式目标路由，对指定节点进行
内存、线程和字节码级别的实时分析。

连接到 mcp-config.json 中配置的 Arthas MCP streamable HTTP 端点，支持：
  - 多实例目标发现与显式路由
  - 跨节点批量诊断
  - 内存/堆/GC 分析
  - 线程阻塞与死锁检测
  - 字节码检查与热方法分析
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

try:
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client
    from mcp.types import EmbeddedResource, ImageContent, TextContent
    HAS_MCP = True
except ImportError:
    HAS_MCP = False


@dataclass
class InstanceTarget:
    key: str
    url: str
    name: str
    env: str
    priority: int
    healthy: bool = True
    last_check: float = 0.0


@dataclass
class RoutingConfig:
    default_env: str = "dev"
    strategy: str = "explicit"
    require_explicit_target: bool = True
    timeout: int = 15000
    retry: int = 2
    health_check_enabled: bool = True
    health_check_interval: int = 30000


def load_config() -> tuple[dict[str, InstanceTarget], RoutingConfig]:
    config_path = Path(__file__).with_name("mcp-config.json")
    if not config_path.exists():
        raise FileNotFoundError(f"配置文件未找到: {config_path}")

    with config_path.open("r", encoding="utf-8") as handle:
        config = json.load(handle)

    servers = config.get("mcpServers", {})
    if not servers:
        raise ValueError("mcp-config.json 中未定义任何 MCP 服务器")

    targets: dict[str, InstanceTarget] = {}
    for key, server in servers.items():
        server_type = server.get("type")
        server_url = server.get("url")
        if server_type != "streamableHttp":
            raise ValueError(f"服务器 '{key}' 的传输类型 '{server_type}' 不受支持")
        if not server_url:
            raise ValueError(f"服务器 '{key}' 缺少 URL")
        targets[key] = InstanceTarget(
            key=key,
            url=server_url,
            name=server.get("name", key),
            env=server.get("env", "unknown"),
            priority=server.get("priority", 99),
        )

    routing_raw = config.get("routing", {})
    routing = RoutingConfig(
        default_env=routing_raw.get("defaultEnv", "dev"),
        strategy=routing_raw.get("strategy", "explicit"),
        require_explicit_target=routing_raw.get("requireExplicitTarget", True),
        timeout=routing_raw.get("timeout", 15000),
        retry=routing_raw.get("retry", 2),
        health_check_enabled=routing_raw.get("healthCheck", {}).get("enabled", True),
        health_check_interval=routing_raw.get("healthCheck", {}).get("interval", 30000),
    )

    return targets, routing


def resolve_targets(
    targets: dict[str, InstanceTarget],
    routing: RoutingConfig,
    env: Optional[str] = None,
    target_key: Optional[str] = None,
    target_name: Optional[str] = None,
) -> list[InstanceTarget]:
    if target_key:
        if target_key not in targets:
            raise KeyError(f"目标实例 '{target_key}' 未找到。可用实例: {list(targets.keys())}")
        return [targets[target_key]]

    filtered = list(targets.values())

    if target_name:
        filtered = [t for t in filtered if t.name == target_name]
        if not filtered:
            raise KeyError(f"未找到名称为 '{target_name}' 的实例")

    if env is not None:
        filtered_env = [t for t in filtered if t.env == env]
        if not filtered_env:
            raise KeyError(f"环境 '{env}' 中没有实例。可用环境: {sorted(set(t.env for t in targets.values()))}")
        filtered = filtered_env
    elif not target_key and not target_name:
        filtered = [t for t in filtered if t.env == routing.default_env]
        if not filtered:
            filtered = list(targets.values())

    filtered.sort(key=lambda t: (t.priority, t.key))
    return filtered


def serialize_content_item(item: Any) -> dict[str, Any]:
    if isinstance(item, TextContent):
        return {"type": item.type, "text": item.text}
    if isinstance(item, ImageContent):
        return {"type": item.type, "mimeType": item.mimeType, "data": item.data}
    if isinstance(item, EmbeddedResource):
        resource = item.resource
        return {"type": item.type, "resource": resource.model_dump(by_alias=True, exclude_none=True)}
    if hasattr(item, "model_dump"):
        return item.model_dump(by_alias=True, exclude_none=True)
    if hasattr(item, "__dict__"):
        return item.__dict__
    return {"value": str(item)}


class ArthasMultiExecutor:
    def __init__(self, targets: dict[str, InstanceTarget], routing: RoutingConfig):
        self.targets = targets
        self.routing = routing

    def select_targets(
        self,
        env: Optional[str] = None,
        target_key: Optional[str] = None,
        target_name: Optional[str] = None,
    ) -> list[InstanceTarget]:
        return resolve_targets(self.targets, self.routing, env=env, target_key=target_key, target_name=target_name)

    async def list_tools(self, target: InstanceTarget) -> list[dict[str, Any]]:
        async with streamablehttp_client(target.url) as (read_stream, write_stream, _):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                result = await session.list_tools()
                return [
                    {"name": tool.name, "description": tool.description, "inputSchema": tool.inputSchema}
                    for tool in result.tools
                ]

    async def describe_tool(self, tool_name: str, target: InstanceTarget) -> dict[str, Any]:
        tools = await self.list_tools(target)
        for tool in tools:
            if tool["name"] == tool_name:
                return tool
        raise KeyError(f"工具 '{tool_name}' 在实例 '{target.key}' 上未找到")

    async def call_tool(
        self, tool_name: str, arguments: dict[str, Any], target: InstanceTarget
    ) -> dict[str, Any]:
        async with streamablehttp_client(target.url) as (read_stream, write_stream, _):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                result = await session.call_tool(tool_name, arguments)
                return {
                    "target": {"key": target.key, "name": target.name, "env": target.env},
                    "tool": tool_name,
                    "isError": result.isError,
                    "structuredContent": result.structuredContent,
                    "content": [serialize_content_item(item) for item in result.content],
                }

    async def call_tool_with_retry(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        target: InstanceTarget,
    ) -> dict[str, Any]:
        last_error = None
        for attempt in range(self.routing.retry + 1):
            try:
                return await self.call_tool(tool_name, arguments, target)
            except Exception as exc:
                last_error = exc
                if attempt < self.routing.retry:
                    wait = min(2 ** attempt, 8)
                    await asyncio.sleep(wait)
        raise last_error  # type: ignore[misc]

    async def call_tool_batch(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        targets: list[InstanceTarget],
    ) -> list[dict[str, Any]]:
        tasks = [self.call_tool_with_retry(tool_name, arguments, t) for t in targets]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        output: list[dict[str, Any]] = []
        for target, result in zip(targets, results):
            if isinstance(result, Exception):
                output.append({
                    "target": {"key": target.key, "name": target.name, "env": target.env},
                    "tool": tool_name,
                    "isError": True,
                    "error": str(result),
                })
            else:
                output.append(result)
        return output

    async def health_check(self, target: InstanceTarget) -> bool:
        try:
            await self.list_tools(target)
            return True
        except Exception:
            return False

    async def health_check_all(self) -> dict[str, bool]:
        checks = {}
        for key, target in self.targets.items():
            checks[key] = await self.health_check(target)
        return checks

    async def discover_all_tools(self, targets: list[InstanceTarget]) -> dict[str, list[dict[str, Any]]]:
        results: dict[str, list[dict[str, Any]]] = {}
        for target in targets:
            try:
                results[target.key] = await self.list_tools(target)
            except Exception as exc:
                results[target.key] = [{"name": "_error_", "description": str(exc), "inputSchema": {}}]
        return results


def friendly_error(exc: Exception, target: InstanceTarget) -> str:
    raw = str(exc).strip()
    lower = raw.lower()

    if "taskgroup" in lower or "task group" in lower:
        return (
            f"无法连接到 {target.key} ({target.url})\n"
            f"  原因: MCP 端点无响应，请确认:\n"
            f"    - Arthas MCP Server 是否已在目标节点启动\n"
            f"    - 端口 {target.url.split(':')[-1].split('/')[0] if ':' in target.url else '8563'} 是否可达（防火墙/网络）\n"
            f"    - URL 是否正确: {target.url}"
        )
    if "connection refused" in lower or "errno 61" in lower or "errno 10061" in lower:
        return (
            f"无法连接到 {target.key} ({target.url})\n"
            f"  原因: 连接被拒绝，目标端口未监听\n"
            f"    请确认 Arthas MCP Server 已在目标节点启动"
        )
    if "timeout" in lower or "timed out" in lower:
        return (
            f"连接 {target.key} ({target.url}) 超时\n"
            f"  请检查网络连通性和防火墙规则"
        )
    if "no such file" in lower or "sslkey" in lower:
        return (
            f"连接到 {target.key} 时出现环境变量路径错误\n"
            f"  原因: 系统环境变量中存在无效路径（如 SSLKEYLOGFILE）\n"
            f"  解决: 清除或修正相关环境变量后重试\n"
            f"  详情: {raw}"
        )
    return f"连接 {target.key} ({target.url}) 失败: {raw}"


async def cmd_list(args: argparse.Namespace, executor: ArthasMultiExecutor) -> int:
    env = args.env or None
    target_key = args.target or None
    targets = executor.select_targets(env=env, target_key=target_key)

    print(f"=== 已选择 {len(targets)} 个目标 ===")
    for t in targets:
        try:
            healthy = await executor.health_check(t)
            if healthy:
                print(f"  [OK] {t.key} ({t.name}) - {t.env} @ {t.url}")
            else:
                print(f"  [!!] {t.key} ({t.name}) - {t.env} @ {t.url}  (不可达)")
        except Exception as exc:
            print(f"  [!!] {t.key} ({t.name}) - {t.env} @ {t.url}")
            print(f"     {friendly_error(exc, t)}")

    print()

    if args.list_all:
        all_tools = await executor.discover_all_tools(targets)
        output = {
            "targets": [
                {"key": t.key, "name": t.name, "env": t.env, "url": t.url} for t in targets
            ],
            "tools": all_tools,
        }
        print(json.dumps(output, indent=2, ensure_ascii=False))
    else:
        for target in targets:
            print(f"--- {target.key} ({target.name}) ---")
            try:
                tools = await executor.list_tools(target)
                for tool in tools:
                    print(f"  * {tool['name']}: {tool['description']}")
            except Exception as exc:
                print(f"  {friendly_error(exc, target)}")
            print()

    return 0


async def cmd_describe(args: argparse.Namespace, executor: ArthasMultiExecutor) -> int:
    target_key = args.target or None
    if not target_key:
        targets = executor.select_targets(env=args.env or None)
        if len(targets) != 1:
            print(f"错误: --describe 需要指定单个目标。请用 --target 指定: {[t.key for t in targets]}", file=sys.stderr)
            return 1
        target = targets[0]
    else:
        targets = executor.select_targets(target_key=target_key)
        target = targets[0]

    tool = await executor.describe_tool(args.tool_name, target)
    print(json.dumps({"target": target.key, "tool": tool}, indent=2, ensure_ascii=False))
    return 0


async def cmd_call(args: argparse.Namespace, executor: ArthasMultiExecutor) -> int:
    payload = json.loads(args.call_json)
    tool_name = payload["tool"]
    arguments = payload.get("arguments", {})

    env = payload.get("env") or args.env or None
    target_key = payload.get("target") or args.target or None
    broadcast = payload.get("broadcast") or args.broadcast

    if broadcast:
        targets = executor.select_targets(env=env, target_key=target_key)
        if not targets:
            print("错误: 广播未匹配到任何目标实例", file=sys.stderr)
            return 1
        results = await executor.call_tool_batch(tool_name, arguments, targets)
        print(json.dumps(results, indent=2, ensure_ascii=False))
        return 0

    if not target_key:
        print("错误: 单实例诊断必须提供 --target 参数。", file=sys.stderr)
        print("可用目标:", file=sys.stderr)
        for t in sorted(executor.targets.values(), key=lambda x: (x.priority, x.key)):
            print(f"  {t.key}  ({t.name})  env={t.env}  {t.url}", file=sys.stderr)
        print("\n用法:  python executor.py call '{\"tool\":\"thread\",\"target\":\"<key>\"}'", file=sys.stderr)
        print("广播:  python executor.py call '{\"tool\":\"jvm\",\"env\":\"prod\",\"broadcast\":true}'", file=sys.stderr)
        return 1

    targets = executor.select_targets(target_key=target_key)
    if not targets:
        print(f"错误: 目标 '{target_key}' 未找到", file=sys.stderr)
        return 1

    target = targets[0]
    result = await executor.call_tool_with_retry(tool_name, arguments, target)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


async def cmd_health(args: argparse.Namespace, executor: ArthasMultiExecutor) -> int:
    if args.target:
        target = executor.select_targets(target_key=args.target)[0]
        healthy = await executor.health_check(target)
        status = "正常" if healthy else "异常"
        print(f"{target.key}: {status}")
        return 0 if healthy else 1

    results = await executor.health_check_all()
    all_healthy = True
    for key, healthy in results.items():
        status = "正常" if healthy else "异常"
        if not healthy:
            all_healthy = False
        print(f"  {key}: {status}")
    return 0 if all_healthy else 1


async def cmd_info(args: argparse.Namespace, executor: ArthasMultiExecutor) -> int:
    targets = executor.select_targets(env=args.env or None)

    print(f"路由策略: {executor.routing.strategy}")
    print(f"默认环境: {executor.routing.default_env}")
    print(f"超时时间: {executor.routing.timeout}ms")
    print(f"重试次数: {executor.routing.retry}")
    print(f"实例总数: {len(executor.targets)}")
    print()

    for target in targets:
        healthy = "?" if not executor.routing.health_check_enabled else ("OK" if await executor.health_check(target) else "!!")
        print(f"  [{healthy}] {target.key}")
        print(f"       名称: {target.name}")
        print(f"       环境: {target.env}")
        print(f"       优先级: {target.priority}")
        print(f"       URL:  {target.url}")
        print()

    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Arthas MCP Skill 执行器 - 多实例 JVM 诊断，显式目标路由"
    )

    sub = parser.add_subparsers(dest="command", help="可用命令")

    p_list = sub.add_parser("list", help="列出可用目标及工具")
    p_list.add_argument("--env", "-e", help="按环境过滤 (dev/staging/prod)")
    p_list.add_argument("--target", "-t", help="指定目标实例 key")
    p_list.add_argument("--all", dest="list_all", action="store_true", help="输出完整 JSON 含工具 schema")

    p_desc = sub.add_parser("describe", help="查看指定目标上某个工具的信息")
    p_desc.add_argument("tool_name", help="要查看的工具名称")
    p_desc.add_argument("--env", "-e", help="按环境过滤")
    p_desc.add_argument("--target", "-t", help="指定目标实例 key")

    p_call = sub.add_parser("call", help="在目标实例上调用工具")
    p_call.add_argument("call_json", help='JSON 输入: {"tool":"名称","arguments":{...},"target":"...","broadcast":true}')
    p_call.add_argument("--env", "-e", help="按环境过滤")
    p_call.add_argument("--target", "-t", help="指定目标实例 key")
    p_call.add_argument("--broadcast", "-b", action="store_true", help="广播到所有匹配的目标")

    sub.add_parser("health", help="检查目标实例健康状态").add_argument(
        "--target", "-t", help="指定要检查的目标"
    )

    sub.add_parser("info", help="显示配置和实例状态").add_argument(
        "--env", "-e", help="按环境过滤"
    )

    sub.add_parser("envs", help="列出所有可用环境及其包含的实例")

    return parser


async def async_main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    if not HAS_MCP:
        print("错误: Python 包 'mcp' 未安装。请运行: pip install mcp", file=sys.stderr)
        return 1

    if not args.command:
        parser.print_help()
        return 0

    try:
        targets, routing = load_config()
        executor = ArthasMultiExecutor(targets, routing)
    except Exception as exc:
        print(f"配置错误: {exc}", file=sys.stderr)
        return 1

    try:
        if args.command == "list":
            return await cmd_list(args, executor)
        elif args.command == "describe":
            return await cmd_describe(args, executor)
        elif args.command == "call":
            return await cmd_call(args, executor)
        elif args.command == "health":
            return await cmd_health(args, executor)
        elif args.command == "info":
            return await cmd_info(args, executor)
        elif args.command == "envs":
            all_envs: dict[str, list[str]] = {}
            for t in targets.values():
                all_envs.setdefault(t.env, []).append(t.key)
            for env_name, inst_keys in sorted(all_envs.items()):
                print(f"  {env_name}: {inst_keys}")
            return 0
        else:
            parser.print_help()
            return 0
    except KeyError as error:
        print(str(error), file=sys.stderr)
        return 1
    except Exception as error:
        raw = str(error).strip()
        lower = raw.lower()
        if "taskgroup" in lower or "task group" in lower:
            print(f"错误: 无法连接到 Arthas MCP 端点\n  原因: 目标节点无响应，请确认 Arthas MCP Server 是否已启动\n  详情: {raw}", file=sys.stderr)
        else:
            print(f"错误: {raw}", file=sys.stderr)
        print("排查清单:\n  - 确认 Arthas MCP 已在目标实例上暴露\n  - 确认目标 JVM / Arthas 附着已在服务端就绪\n  - 确认本机与目标节点网络可达", file=sys.stderr)
        return 1


def main() -> None:
    raise SystemExit(asyncio.run(async_main()))


if __name__ == "__main__":
    main()
