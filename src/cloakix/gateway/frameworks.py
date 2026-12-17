"""Optional boundary for text-only LangChain runnables and LangGraph message state."""

from __future__ import annotations

import sys
from collections.abc import Callable, Iterable, Sequence
from typing import Any

if sys.version_info < (3, 11):
    raise ImportError("The optional framework adapters require Python 3.11+")

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage

from .policy import GatewayError, Policy
from .service import Gateway, Message, Provider
from .sessions import Access


def _convert(item: BaseMessage) -> Message:
    roles = {
        HumanMessage: "user",
        AIMessage: "assistant",
        SystemMessage: "system",
        ToolMessage: "tool",
    }
    if type(item) not in roles or not isinstance(item.content, str) or item.additional_kwargs:
        raise GatewayError("unsupported_message", 422)
    if isinstance(item, AIMessage) and (item.tool_calls or item.invalid_tool_calls):
        raise GatewayError("unsupported_tool", 422)
    if isinstance(item, ToolMessage) and item.artifact is not None:
        raise GatewayError("unsupported_tool", 422)
    return Message(roles[type(item)], item.content)


def _provider(invoke: Callable[[Any], Any], graph: bool) -> Provider:
    def send(rows: tuple[Message, ...]) -> Iterable[str]:
        cleaned: list[BaseMessage] = []
        for item in rows:
            # Rebuild messages without untrusted IDs, names, metadata or tool artifacts.
            if item.role == "assistant":
                cleaned.append(AIMessage(content=item.content))
            elif item.role == "system":
                cleaned.append(SystemMessage(content=item.content))
            elif item.role == "tool":
                cleaned.append(HumanMessage(content="Tool result: " + item.content))
            else:
                cleaned.append(HumanMessage(content=item.content))
        result = invoke({"messages": cleaned} if graph else cleaned)
        output = result["messages"][-1] if graph else result
        if type(output) is not AIMessage:
            raise ValueError("Expected assistant text")
        yield _convert(output).content

    return send


def invoke_masked(
    policy: Policy,
    access: Access,
    messages: Sequence[BaseMessage],
    invoke: Callable[[Any], Any],
    *,
    graph: bool = False,
) -> AIMessage:
    """Call outside traced code. Only masked, newly constructed input enters invoke()."""
    gateway = Gateway(policy, provider=_provider(invoke, graph))
    result = gateway.complete(access, [_convert(m) for m in messages])
    return AIMessage(content=result.text)
