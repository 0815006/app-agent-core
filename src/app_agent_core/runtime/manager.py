"""活跃 Run 注册表：seq_no 递增、事件入队、取消信号与断线恢复。"""

import asyncio
import contextlib
import json
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

from app_agent_core.api.ratelimit import Lease, RunLimiter
from app_agent_core.config.settings import Settings
from app_agent_core.db.approval_repository import ApprovalRepository
from app_agent_core.db.context_repository import ContextRepository
from app_agent_core.db.repositories import AgentRepository
from app_agent_core.db.run_event_repository import RunEventRepository
from app_agent_core.observability.audit import AuditService
from app_agent_core.observability.logging import log_event
from app_agent_core.observability.metrics import MetricsRecorder
from app_agent_core.runtime.approval import ApprovalCoordinator, ApprovalOutcome
from app_agent_core.runtime.budget import RunBudget, RunBudgetExceeded
from app_agent_core.runtime.context import ContextBuilder
from app_agent_core.runtime.protocol import AgentExecutor, EventType, RuntimeEvent
from app_agent_core.runtime.tool_context import (
    ToolContext,
    reset_tool_context,
    set_tool_context,
)


def _now_ms() -> int:
    return int(time.time() * 1000)


@dataclass
class Envelope:
    session_id: str
    run_id: str
    seq_no: int
    timestamp: int
    event_type: EventType
    payload: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "run_id": self.run_id,
            "seq_no": self.seq_no,
            "timestamp": self.timestamp,
            "payload": self.payload,
        }


@dataclass
class RunRecord:
    session_id: str
    run_id: str
    user_id: str
    status: str = "running"
    seq_no: int = 0
    events: list[Envelope] = field(default_factory=list)
    queue: asyncio.Queue[Envelope | None] = field(default_factory=asyncio.Queue)
    cancel_event: asyncio.Event = field(default_factory=asyncio.Event)
    pending_approvals: dict[str, dict[str, Any]] = field(default_factory=dict)
    paused_state: str | None = None
    task: asyncio.Task[None] | None = None
    lease: Lease | None = None
    budget: RunBudget | None = None


class RunManager:
    """管理运行生命周期；事件同时入库（摘要）与内存（全量，供 SSE/resume）。"""

    def __init__(self, settings: Settings, repo: AgentRepository, executor: AgentExecutor) -> None:
        self.settings = settings
        self.repo = repo
        self.executor = executor
        self.runs: dict[str, RunRecord] = {}
        self.context_repo = ContextRepository(repo.db)
        self.event_repo = RunEventRepository(repo.db)
        self.approval_repo = ApprovalRepository(repo.db)
        self.approval_coordinator = ApprovalCoordinator(
            repo.db, self.approval_repo, settings.approval_ttl_sec
        )
        self.limiter = RunLimiter(
            per_user=settings.max_concurrent_runs_per_user,
            global_limit=settings.max_concurrent_runs_global,
        )
        self.metrics = MetricsRecorder()
        self.audit = AuditService(repo.db)
        self.context_builder = ContextBuilder(
            self.context_repo,
            context_window_tokens=settings.context_window_tokens,
            summary_trigger_tokens=settings.context_summary_trigger_tokens,
        )

    def get(self, run_id: str) -> RunRecord | None:
        return self.runs.get(run_id)

    def start_run(
        self, session_id: str, user_id: str, user_input: str, lease: Lease | None = None
    ) -> RunRecord:
        run_id = f"run_{uuid.uuid4().hex[:24]}"
        record = RunRecord(session_id=session_id, run_id=run_id, user_id=user_id)
        record.lease = lease
        record.budget = RunBudget(
            max_tool_calls=self.settings.max_tool_calls_per_run,
            timeout_sec=self.settings.run_timeout_sec,
        )
        self.runs[run_id] = record
        self.repo.create_run(run_id, session_id, user_id)
        self.metrics.inc_run_started()
        log_event("run_started", user_id=user_id, session_id=session_id, run_id=run_id)
        self.context_repo.append_message(session_id, run_id, user_id, "user", user_input)
        context = self.context_builder.build(session_id, user_input)
        record.task = asyncio.create_task(
            self._consume(
                record,
                self.executor.run_stream(session_id, run_id, user_input, context=context),
            )
        )
        return record

    def submit_approval(
        self, record: RunRecord, approval_id: str, decision: str, reason: str
    ) -> ApprovalOutcome:
        """提交审批决策；全部集齐后恢复执行。"""
        if record.status not in ("paused_approval", "running"):
            row = self.approval_repo.get(approval_id)
            if row is not None and row["status"] in ("approved", "rejected"):
                expected = "approve" if row["status"] == "approved" else "reject"
                if decision == expected:
                    return ApprovalOutcome("idempotent")
                return ApprovalOutcome("conflict")
        outcome = self.approval_coordinator.submit(
            record.user_id, record.run_id, approval_id, decision, reason
        )
        if outcome.kind == "expired":
            record.status = "failed"
            self.repo.update_run_status(record.run_id, "failed")
            record.pending_approvals.clear()
            record.queue.put_nowait(None)
            return outcome
        if outcome.kind != "resume":
            return outcome
        if not record.paused_state:
            return ApprovalOutcome("not_found")
        record.pending_approvals.clear()
        record.status = "running"
        self.repo.update_run_status(record.run_id, "running")
        paused_state = record.paused_state
        record.paused_state = None
        self.repo.save_paused_state(record.run_id, None)
        record.task = asyncio.create_task(
            self._consume(
                record,
                self.executor.resume_stream(
                    record.session_id,
                    record.run_id,
                    paused_state,
                    outcome.decisions or {},
                ),
            )
        )
        return outcome

    def _close_stream_if_terminal(self, record: RunRecord) -> None:
        """运行已终态（如恢复后立即完成）时，确保订阅者能收到结束信号。"""
        if record.status in ("completed", "failed", "cancelled"):
            record.queue.put_nowait(None)

    def cancel(self, record: RunRecord) -> None:
        record.cancel_event.set()
        record.status = "cancelled"
        self.repo.update_run_status(record.run_id, "cancelled")
        cancel_fn = getattr(self.executor, "cancel", None)
        if callable(cancel_fn):
            cancel_fn(record.run_id)
        if record.task and not record.task.done():
            record.task.cancel()
        record.queue.put_nowait(None)

    async def _emit(self, record: RunRecord, event: RuntimeEvent) -> Envelope:
        record.seq_no += 1
        if event.event_type == "tool_call":
            self.metrics.inc_tool_call()
        elif event.event_type == "approval":
            self.metrics.inc_approval()
        payload = dict(event.payload)
        paused_state = payload.pop("paused_state", None)
        envelope = Envelope(
            session_id=record.session_id,
            run_id=record.run_id,
            seq_no=record.seq_no,
            timestamp=_now_ms(),
            event_type=event.event_type,
            payload=payload,
        )
        record.events.append(envelope)
        if len(record.events) > self.settings.max_events_per_run:
            del record.events[: len(record.events) - self.settings.max_events_per_run]
        summary = json.dumps(payload, ensure_ascii=False)
        self.event_repo.append(record.run_id, envelope.seq_no, event.event_type, payload)
        self.repo.append_step(
            record.run_id, envelope.seq_no, event.role_type, event.event_type, summary
        )
        if event.event_type == "approval":
            self._register_approval(record, envelope.payload, paused_state)
        elif event.event_type == "done":
            record.status = payload.get("status", "completed")
            self.repo.update_run_status(record.run_id, record.status)
            self._persist_final_message(record)
            self.metrics.inc_run_finished()
            log_event(
                "run_finished",
                user_id=record.user_id,
                run_id=record.run_id,
                status=record.status,
            )
        elif event.event_type == "error":
            record.status = "failed"
            self.repo.update_run_status(record.run_id, "failed")
            self.metrics.inc_run_finished()
            log_event(
                "run_failed",
                user_id=record.user_id,
                run_id=record.run_id,
                code=payload.get("code"),
            )
        record.queue.put_nowait(envelope)
        return envelope

    def _persist_final_message(self, record: RunRecord) -> None:
        finals = [
            e.payload.get("text", "")
            for e in record.events
            if e.event_type == "message" and e.payload.get("final")
        ]
        if finals:
            self.context_repo.append_message(
                record.session_id, record.run_id, record.user_id, "assistant", finals[-1]
            )

    def _register_approval(
        self, record: RunRecord, payload: dict[str, Any], paused_state: str | None
    ) -> None:
        approval_id = payload["approval_id"]
        expires_at = self.approval_coordinator.register(
            approval_id,
            record.run_id,
            record.session_id,
            record.user_id,
            payload.get("tool_name", "unknown"),
            payload.get("arguments", {}),
            payload.get("risk_level", "high"),
        )
        payload["expires_at"] = expires_at
        record.pending_approvals[approval_id] = payload
        if paused_state:
            record.paused_state = paused_state
            self.repo.save_paused_state(record.run_id, paused_state)
        record.status = "paused_approval"
        self.repo.update_run_status(record.run_id, "paused_approval")

    async def _consume(self, record: RunRecord, stream: AsyncIterator[RuntimeEvent]) -> None:
        session = self.repo.get_session(record.session_id)
        tenant_id = session["tenant_id"] if session else ""
        workspace_key = session["workspace_key"] if session else ""
        token = set_tool_context(
            ToolContext(
                record.user_id, tenant_id, record.session_id, record.run_id, workspace_key
            )
        )
        try:
            async with asyncio.timeout(self.settings.run_timeout_sec):
                async for event in stream:
                    if record.cancel_event.is_set():
                        break
                    if event.event_type == "tool_call" and record.budget is not None:
                        try:
                            record.budget.consume_tool_call()
                        except RunBudgetExceeded:
                            await self._emit(
                                record,
                                RuntimeEvent(
                                    "error",
                                    {
                                        "code": "RUN_BUDGET_EXCEEDED",
                                        "message": "工具调用预算耗尽",
                                        "retryable": False,
                                    },
                                ),
                            )
                            break
                    await self._emit(record, event)
        except asyncio.CancelledError:
            record.status = "cancelled"
        except TimeoutError:
            await self._emit(
                record,
                RuntimeEvent(
                    "error",
                    {"code": "RUN_TIMEOUT", "message": "运行超时", "retryable": True},
                ),
            )
        except Exception as exc:
            await self._emit(
                record,
                RuntimeEvent(
                    "error",
                    {"code": "INTERNAL_ERROR", "message": str(exc), "retryable": False},
                ),
            )
        finally:
            reset_tool_context(token)
            if record.lease is not None:
                record.lease.release()
                record.lease = None
            with contextlib.suppress(Exception):
                await stream.aclose()  # type: ignore[attr-defined]
            record.queue.put_nowait(None)

    async def stream_record(self, record: RunRecord) -> AsyncIterator[Envelope]:
        """订阅当前运行事件直至终态（paused_approval 也视为本次流结束）。"""
        while True:
            envelope = await record.queue.get()
            if envelope is None:
                return
            yield envelope

    def events_after(self, record: RunRecord, after_seq_no: int) -> list[Envelope]:
        cached = [e for e in record.events if e.seq_no > after_seq_no]
        if cached:
            return cached
        rows = self.event_repo.list_after(record.run_id, after_seq_no)
        return [
            Envelope(
                session_id=record.session_id,
                run_id=record.run_id,
                seq_no=int(row["seq_no"]),
                timestamp=int(row["created_at"]),
                event_type=row["event_type"],
                payload=json.loads(row["payload_json"]),
            )
            for row in rows
        ]

    def load_record(self, run_id: str) -> RunRecord | None:
        """从数据库恢复运行视图（供重启后 resume/approval 使用）。"""
        existing = self.runs.get(run_id)
        if existing is not None:
            return existing
        row = self.repo.get_run(run_id)
        if row is None:
            return None
        record = RunRecord(
            session_id=row["session_id"],
            run_id=run_id,
            user_id=row["user_id"],
            status=row["status"],
            seq_no=self.event_repo.max_seq_no(run_id),
            paused_state=row.get("paused_state_json"),
        )
        if record.status == "paused_approval":
            for approval in self.approval_repo.list_pending(run_id):
                record.pending_approvals[approval["approval_id"]] = {
                    "approval_id": approval["approval_id"],
                    "tool_name": approval["tool_name"],
                    "arguments": json.loads(approval["arguments_json"]),
                    "risk_level": approval["risk_level"],
                    "summary": "",
                    "expires_at": approval["expires_at"],
                }
        self.runs[run_id] = record
        return record
