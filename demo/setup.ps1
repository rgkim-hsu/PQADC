# setup.ps1 — 실험 PC에 데모를 설치한다 (관리자 권한 불필요)
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1
#   옵션: -Target C:\SQA_demo  -BotareRoot "D:\Drives\rgApexAI\Bot@re-view"  -NoConda
#
# 하는 일
#   1) 이 폴더를 로컬 디스크(-Target)로 복사 (Drive 스트리밍 폴더에서 실행하지 않기 위해)
#   2) Bot@re-view 루트를 찾아 config.local.json 작성
#   3) 실험 환경(conda arch)을 복제한 sqa_demo 환경에 서버 의존성 설치 (실험 환경은 건드리지 않음)
#   4) 실험 원본에서 데이터 번들을 다시 만들고(풀 975건 포함) 논문 수치 대조 테스트 실행
#   5) run_demo.bat 생성, git 저장소 초기화
param(
  [string]$Target = "$env:USERPROFILE\SQA_demo",
  [string]$BotareRoot = "",
  [string]$EnvName = "sqa_demo",
  [string]$BaseEnv = "arch",
  [switch]$NoConda,
  [switch]$Light   # arch 복제 대신 arch 의 패키지를 읽기 전용으로 상속하는 venv 생성 (빠름, arch 는 그대로)
)
$ErrorActionPreference = "Stop"
$Src = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not (Test-Path -LiteralPath (Join-Path $Src "demo.py"))) {
  throw "이 setup.ps1 은 SQA_demo 폴더(demo.py 가 있는 폴더) 안에서 실행해야 합니다. 현재 위치: $Src"
}

Write-Host "== 1/5 로컬 디스크로 복사: $Target" -ForegroundColor Cyan
robocopy $Src $Target /E /XD runs __pycache__ .git .venv /XF config.local.json /NFL /NDL /NJH /NJS | Out-Null
if ($LASTEXITCODE -ge 8) { throw "robocopy 실패 (코드 $LASTEXITCODE)" }
New-Item -ItemType Directory -Force (Join-Path $Target "runs") | Out-Null
Set-Location $Target

Write-Host "== 2/5 Bot@re-view 루트 찾기" -ForegroundColor Cyan
if (-not $BotareRoot) {
  $cands = @("D:\Drives\rgApexAI\Bot@re-view", "G:\내 드라이브\rgApexAI\Bot@re-view",
             "I:\내 드라이브\rgApexAI\Bot@re-view", "H:\내 드라이브\rgApexAI\Bot@re-view",
             "$env:USERPROFILE\Google Drive\rgApexAI\Bot@re-view")
  foreach ($c in $cands) {
    if (Test-Path -LiteralPath (Join-Path $c "2_CODE\scripts\replay_rq2.py")) { $BotareRoot = $c; break }
  }
}
if (-not $BotareRoot) { $BotareRoot = Read-Host "Bot@re-view 폴더 경로를 입력하세요 (예: D:\Drives\rgApexAI\Bot@re-view)" }
if (-not (Test-Path -LiteralPath (Join-Path $BotareRoot "2_CODE\scripts\replay_rq2.py"))) { throw "Bot@re-view 루트가 아닙니다: $BotareRoot" }
Write-Host "   루트: $BotareRoot"
$cfgPath = Join-Path $Target "config.local.json"
if (Test-Path -LiteralPath $cfgPath) {
  # 기존 설정(github_token·live_repos 등)은 유지하고 루트만 갱신
  $cfg = Get-Content -Raw -Encoding UTF8 $cfgPath | ConvertFrom-Json
  if ($cfg.PSObject.Properties.Name -contains "botare_root") { $cfg.botare_root = $BotareRoot }
  else { $cfg | Add-Member -NotePropertyName botare_root -NotePropertyValue $BotareRoot }
} else {
  $cfg = Get-Content -Raw -Encoding UTF8 (Join-Path $Target "config.local.example.json") | ConvertFrom-Json
  $cfg.botare_root = $BotareRoot
}
$cfg | ConvertTo-Json -Depth 8 | Set-Content -Encoding UTF8 $cfgPath

Write-Host "== 3/5 Python 환경 준비" -ForegroundColor Cyan
$py = $null
$conda = $null
$cc = Get-Command conda -ErrorAction SilentlyContinue
if ($cc) { $conda = $cc.Source }
if (-not $conda) {
  foreach ($p in @("$env:USERPROFILE\anaconda3\Scripts\conda.exe", "$env:USERPROFILE\miniconda3\Scripts\conda.exe",
                   "C:\ProgramData\anaconda3\Scripts\conda.exe", "C:\ProgramData\miniconda3\Scripts\conda.exe")) {
    if (Test-Path $p) { $conda = $p; break }
  }
}
function Get-EnvPython([string]$name) {
  # conda env list 에서 환경 경로를 찾아 python.exe 를 반환 (conda run 출력의 빈 줄 문제 회피)
  $line = (& $conda env list) | Where-Object { $_ -match "^\s*$([regex]::Escape($name))\s+" } | Select-Object -First 1
  if ($line) {
    $prefix = ($line -replace "^\s*$([regex]::Escape($name))\s+(\*\s+)?", "").Trim()
    $exe = Join-Path $prefix "python.exe"
    if (Test-Path -LiteralPath $exe) { return $exe }
  }
  $out = (& $conda run -n $name python -c "import sys; print(sys.executable)") | Where-Object { $_ -match "python(\.exe)?\s*$" } | Select-Object -Last 1
  if ($out) { return $out.Trim() }
  throw "conda 환경 '$name' 의 python.exe 를 찾지 못했습니다"
}
if ($conda -and $Light) {
  $archPy = Get-EnvPython $BaseEnv
  Write-Host "   '$BaseEnv' 패키지를 상속하는 가상환경 생성 (.venv, --system-site-packages)"
  if (-not (Test-Path ".venv")) { & $archPy -m venv --system-site-packages .venv }
  $py = Join-Path $Target ".venv\Scripts\python.exe"
} elseif ($conda -and -not $NoConda) {
  $envs = & $conda env list | Out-String
  if ($envs -notmatch "(?m)^\s*$EnvName\s") {
    if ($envs -match "(?m)^\s*$BaseEnv\s") {
      Write-Host "   실험 환경 '$BaseEnv' 를 복제해 '$EnvName' 생성 (실험 환경은 그대로 둠)"
      & $conda create -n $EnvName --clone $BaseEnv -y
    } else {
      Write-Host "   '$BaseEnv' 환경이 없어 새 환경 생성 (RAG 검색 없이 동작)"
      & $conda create -n $EnvName python=3.11 -y
    }
  }
  $py = Get-EnvPython $EnvName
} else {
  if (-not (Test-Path ".venv")) {
    if (Get-Command py -ErrorAction SilentlyContinue) { py -3 -m venv .venv }
    elseif (Get-Command python -ErrorAction SilentlyContinue) { python -m venv .venv }
    else { throw "Python 을 찾지 못했습니다 (conda 또는 python 필요)" }
  }
  $py = Join-Path $Target ".venv\Scripts\python.exe"
}
Write-Host "   Python: $py"
if (-not $py -or -not (Test-Path -LiteralPath $py)) { throw "Python 경로를 확인하지 못했습니다: '$py'" }
& $py -m pip install -q -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw "pip 설치 실패" }

Write-Host "== 4/5 데이터 번들 재생성 + 논문 수치 대조" -ForegroundColor Cyan
& $py scripts\build_bundle.py --root "$BotareRoot" --all-pool
if ($LASTEXITCODE -ne 0) { throw "번들 생성 실패" }
& $py tests\test_thesis_numbers.py
$testOk = ($LASTEXITCODE -eq 0)

Write-Host "== 5/5 실행 파일·git" -ForegroundColor Cyan
$bat = "@echo off`r`ncd /d `"%~dp0`"`r`nset PYTHONUTF8=1`r`n`"$py`" demo.py %*`r`npause`r`n"
[System.IO.File]::WriteAllText((Join-Path $Target "run_demo.bat"), $bat, [System.Text.Encoding]::Default)
$tbat = "@echo off`r`ncd /d `"%~dp0`"`r`nset PYTHONUTF8=1`r`n`"$py`" tests\test_thesis_numbers.py`r`npause`r`n"
[System.IO.File]::WriteAllText((Join-Path $Target "run_tests.bat"), $tbat, [System.Text.Encoding]::Default)
if (Get-Command git -ErrorAction SilentlyContinue) {
  if (-not (Test-Path ".git")) { git init -q; git add -A; git commit -q -m "데모 초기 설치" | Out-Null }
}

Write-Host ""
if ($testOk) { Write-Host "설치 완료. 논문 수치 대조 테스트 통과." -ForegroundColor Green }
else { Write-Host "설치는 끝났지만 대조 테스트에 실패 항목이 있습니다. 위 FAIL 줄을 확인하세요." -ForegroundColor Yellow }
Write-Host "실행: $Target\run_demo.bat  →  http://127.0.0.1:8765"
