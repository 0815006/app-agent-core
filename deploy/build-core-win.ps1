# Windows 本地打包：PyInstaller --onedir 输出至 bin/core/win/app-agent-core/
# 用法：powershell -File deploy/build-core-win.ps1
$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

# 冻结依赖（client 形态，排除 dev 组）
uv sync --frozen --extra client --no-dev

$OutDir = Join-Path $ProjectRoot "bin/core/win"
$WorkDir = Join-Path $ProjectRoot "build/pyinstaller"
New-Item -ItemType Directory -Force -Path $OutDir, $WorkDir | Out-Null

uv run pyinstaller `
    --onedir `
    --name app-agent-core `
    --noconfirm `
    --distpath $OutDir `
    --workpath $WorkDir `
    --specpath $WorkDir `
    --paths (Join-Path $ProjectRoot "src") `
    --collect-all agents `
    --collect-all openai `
    --hidden-import uvicorn.logging `
    --hidden-import uvicorn.loops.auto `
    --hidden-import uvicorn.protocols.http.auto `
    --hidden-import uvicorn.protocols.websockets.auto `
    --hidden-import uvicorn.lifespan.on `
    (Join-Path $ProjectRoot "deploy/pyinstaller_entry.py")

# 迁移脚本随产物分发（冻结态从可执行文件同级 migrations/ 读取）
Copy-Item -Recurse -Force `
    (Join-Path $ProjectRoot "migrations") `
    (Join-Path $OutDir "app-agent-core/migrations")

# Skill 资源随执行目录分发，冻结态由可执行文件同级 skills/ 自动发现
$SkillOutDir = Join-Path $OutDir "app-agent-core/skills"
New-Item -ItemType Directory -Force -Path $SkillOutDir | Out-Null
Copy-Item -Path (Join-Path $ProjectRoot "skills/*") -Destination $SkillOutDir -Recurse -Force

Write-Output "打包完成: $OutDir/app-agent-core/app-agent-core.exe"
