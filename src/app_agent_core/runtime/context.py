"""上下文消息模型、token 估算与预算摘要构建。"""

from dataclasses import dataclass

from app_agent_core.db.context_repository import ContextRepository


@dataclass(frozen=True)
class ContextMessage:
    role_type: str
    content: str
    tool_call_id: str | None = None


def estimate_tokens(text: str) -> int:
    """启发式 token 估算：非 ASCII 按 1 token/字符，ASCII 按 4 字符/token。"""
    ascii_chars = sum(1 for ch in text if ord(ch) < 128)
    other_chars = len(text) - ascii_chars
    return other_chars + (ascii_chars + 3) // 4


class ContextBuilder:
    """构建单次运行的输入上下文：最新摘要 + 摘要后历史 + 当前输入。"""

    def __init__(
        self,
        repo: ContextRepository,
        context_window_tokens: int,
        summary_trigger_tokens: int,
    ) -> None:
        self.repo = repo
        self.context_window_tokens = context_window_tokens
        self.summary_trigger_tokens = summary_trigger_tokens

    def build(self, session_id: str, user_input: str) -> list[ContextMessage]:
        summary = self.repo.latest_summary(session_id)
        if summary is None:
            history = self.repo.list_messages(session_id)
        else:
            history = self.repo.list_messages_after_id(
                session_id, int(summary["source_until_seq_no"])
            )
        history_tokens = sum(estimate_tokens(row["content"]) for row in history)
        messages: list[ContextMessage] = []
        prefix: list[ContextMessage] = []
        if summary is not None:
            prefix.append(ContextMessage("system", f"会话摘要：{summary['summary']}"))
        if history_tokens >= self.summary_trigger_tokens:
            summarized = self._summarize(history)
            last_id = int(history[-1]["id"]) if history else 0
            self.repo.save_summary(
                session_id, summarized, estimate_tokens(summarized), last_id
            )
            prefix = [ContextMessage("system", f"会话摘要：{summarized}")]
            messages = prefix
        else:
            messages = prefix + [
                ContextMessage(row["role_type"], row["content"], row.get("tool_call_id"))
                for row in history
            ]
        messages.append(ContextMessage("user", user_input))
        return self._fit_window(messages)

    @staticmethod
    def _summarize(history: list[dict[str, object]]) -> str:
        parts: list[str] = []
        for row in history:
            content = str(row["content"])
            parts.append(f"{row['role_type']}: {content[:200]}")
        return "\n".join(parts)[:4000]

    def _fit_window(self, messages: list[ContextMessage]) -> list[ContextMessage]:
        total = sum(estimate_tokens(m.content) for m in messages)
        while total > self.context_window_tokens and len(messages) > 2:
            removed = messages.pop(1)
            total -= estimate_tokens(removed.content)
        return messages
