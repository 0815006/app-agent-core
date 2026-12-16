"""client 模式 PyInstaller 打包启动入口（HOST 固定 127.0.0.1，PORT 由宿主传入）。"""

import os


def main() -> None:
    # 冻结产物强制 client 模式回环监听；数据库路径与 Token 由宿主注入环境变量
    os.environ.setdefault("RUNTIME_MODE", "client")
    os.environ["HOST"] = "127.0.0.1"
    from app_agent_core.main import main as serve

    serve()


if __name__ == "__main__":
    main()
