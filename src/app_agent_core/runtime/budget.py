"""单次运行的工具调用与耗时预算。"""

import time


class RunBudgetExceeded(Exception):
    """步数/工具调用/耗时预算耗尽。"""


class RunBudget:
    def __init__(self, max_tool_calls: int, timeout_sec: int) -> None:
        self.max_tool_calls = max_tool_calls
        self.timeout_sec = timeout_sec
        self.tool_calls = 0
        self.started = time.monotonic()

    def consume_tool_call(self) -> None:
        self.tool_calls += 1
        if self.tool_calls > self.max_tool_calls:
            raise RunBudgetExceeded("工具调用次数超出预算")

    def check_timeout(self) -> None:
        if time.monotonic() - self.started > self.timeout_sec:
            raise RunBudgetExceeded("运行耗时超出预算")
