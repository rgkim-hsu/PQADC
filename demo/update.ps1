# update.ps1 — 설치된 데모(%USERPROFILE%\SQA_demo)를 Drive의 새 버전으로 갱신한다
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File "D:\Drives\rgApexAI\SQA_demo\update.ps1"
#   옵션: -Target C:\SQA_demo
#
# 하는 일: 코드 덮어쓰기(runs·config.local.json·Python 환경·run_*.bat 은 그대로) → 의존성 확인
#          → 실험 원본에서 번들 재생성 → 논문 수치 대조 테스트
param([string]$Target = "$env:USERPROFILE\SQA_demo")
$ErrorActionPreference = "Stop"
$Src = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not (Test-Path -LiteralPath (Join-Path $Src "demo.py"))) { throw "update.ps1 은 SQA_demo 폴더(demo.py 가 있는 폴더) 안에 있어야 합니다: $Src" }
if (-not (Test-Path -LiteralPath (Join-Path $Target "run_demo.bat"))) { throw "설치본이 없습니다. 먼저 setup.ps1 로 설치하세요: $Target" }
if ((Resolve-Path $Src).Path -eq (Resolve-Path $Target).Path) { throw "원본과 설치 폴더가 같습니다. Drive 의 SQA_demo\update.ps1 을 실행하세요." }

Write-Host "== 1/4 코드 갱신: $Src → $Target" -ForegroundColor Cyan
robocopy $Src $Target /E /XD runs __pycache__ .git .venv /XF config.local.json run_demo.bat run_tests.bat /NFL /NDL /NJH /NJS | Out-Null
if ($LASTEXITCODE -ge 8) { throw "robocopy 실패 (코드 $LASTEXITCODE)" }
Set-Location $Target

$line = Get-Content (Join-Path $Target "run_demo.bat") | Where-Object { $_ -match 'python(\.exe)?" demo\.py' } | Select-Object -First 1
$py = $line -replace '^"([^"]+)".*$', '$1'
if (-not $py -or -not (Test-Path -LiteralPath $py)) { throw "run_demo.bat 에서 Python 경로를 찾지 못했습니다: '$line'" }
$cfg = Get-Content -Raw -Encoding UTF8 (Join-Path $Target "config.local.json") | ConvertFrom-Json
$root = $cfg.botare_root
Write-Host "   Python: $py"
Write-Host "   Bot@re-view: $root"

Write-Host "== 2/4 의존성 확인" -ForegroundColor Cyan
& $py -m pip install -q -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw "pip 설치 실패" }

Write-Host "== 3/4 데이터 번들 재생성" -ForegroundColor Cyan
& $py scripts\build_bundle.py --root "$root" --all-pool
if ($LASTEXITCODE -ne 0) { throw "번들 생성 실패" }

Write-Host "== 4/4 논문 수치 대조 테스트" -ForegroundColor Cyan
& $py tests\test_thesis_numbers.py
$testOk = ($LASTEXITCODE -eq 0)

if (Get-Command git -ErrorAction SilentlyContinue) {
  $ErrorActionPreference = "Continue"
  git add -A 2>$null | Out-Null
  git commit -q -m ("데모 갱신 " + (Get-Date -Format "yyyy-MM-dd HH:mm")) 2>$null | Out-Null
}
Write-Host ""
if ($testOk) { Write-Host "갱신 완료. 대조 테스트 통과. run_demo.bat 를 다시 실행하고 브라우저에서 Ctrl+F5." -ForegroundColor Green }
else { Write-Host "갱신은 끝났지만 대조 테스트에 실패 항목이 있습니다. 위 FAIL 줄을 확인하세요." -ForegroundColor Yellow }
if ($testOk) { exit 0 } else { exit 1 }
