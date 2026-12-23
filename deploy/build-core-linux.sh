#!/usr/bin/env bash
# Linux 服务端冻结依赖打包：导出锁定依赖清单与源码轮子至 bin/core/linux/
# 用法：bash deploy/build-core-linux.sh
set -euo pipefail
PROJECT_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$PROJECT_ROOT"

OUT_DIR="$PROJECT_ROOT/bin/core/linux"
mkdir -p "$OUT_DIR"

# server 形态冻结安装（排除 dev 与 client 组）
uv sync --frozen --extra server --no-dev
# 导出精确版本清单供部署机 pip 安装
uv export --frozen --extra server --no-dev --no-emit-project -o "$OUT_DIR/requirements.lock.txt"
# 构建源码 wheel 供部署机安装
uv build --wheel --out-dir "$OUT_DIR"
# 迁移脚本随部署包分发
cp -r "$PROJECT_ROOT/migrations" "$OUT_DIR/migrations"
# Skill 资源随部署执行目录分发
mkdir -p "$OUT_DIR/skills"
cp -R "$PROJECT_ROOT/skills/." "$OUT_DIR/skills"

echo "服务端部署产物已输出: $OUT_DIR"
