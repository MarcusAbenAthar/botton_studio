$ErrorActionPreference = "Stop"

$RootDir = $PSScriptRoot
$BackendDir = Join-Path $RootDir "backend"
$FrontendDir = Join-Path $RootDir "frontend"
$BackendUrl = "http://127.0.0.1:8000"
$FrontendUrl = "http://localhost:3000"

if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
  throw "Node.js e npm não foram encontrados no PATH."
}
if (-not (Test-Path (Join-Path $FrontendDir "node_modules"))) {
  throw "Dependências do frontend ausentes. Execute: cd frontend && npm install"
}

$BackendPython = Join-Path $BackendDir ".venv\Scripts\python.exe"
if (-not (Test-Path $BackendPython)) {
  throw "Ambiente virtual do backend não encontrado em backend\.venv."
}

Write-Host "Iniciando API: $BackendUrl"
$backendProc = Start-Process -FilePath $BackendPython `
  -ArgumentList "-m", "uvicorn", "app.main:app", "--reload", "--host", "127.0.0.1", "--port", "8000" `
  -WorkingDirectory $BackendDir `
  -NoNewWindow `
  -PassThru

Write-Host "Iniciando frontend: $FrontendUrl"
$frontendProc = Start-Process -FilePath "npm.cmd" `
  -ArgumentList "run", "dev" `
  -WorkingDirectory $FrontendDir `
  -NoNewWindow `
  -PassThru

try {
  $ready = $false
  for ($i = 0; $i -lt 60; $i++) {
    if ($backendProc.HasExited -or $frontendProc.HasExited) {
      throw "Um dos servidores encerrou durante a inicialização."
    }
    try {
      $apiOk = Invoke-WebRequest -Uri "$BackendUrl/api/health" -UseBasicParsing -TimeoutSec 1
      $frontOk = Invoke-WebRequest -Uri $FrontendUrl -UseBasicParsing -TimeoutSec 1
      if ($apiOk.StatusCode -eq 200 -and $frontOk.StatusCode -eq 200) {
        $ready = $true
        break
      }
    } catch {}
    Start-Sleep -Milliseconds 500
  }

  if (-not $ready) {
    throw "Tempo esgotado aguardando o frontend e a API."
  }

  Write-Host "`nBotton Studio disponível em $FrontendUrl"
  Write-Host "API: $BackendUrl/api/health"
  Write-Host "Pressione Ctrl+C para encerrar.`n"
  Start-Process $FrontendUrl

  Wait-Process -Id @($backendProc.Id, $frontendProc.Id)
} finally {
  if ($frontendProc -and -not $frontendProc.HasExited) {
    taskkill /PID $frontendProc.Id /T /F 2>$null | Out-Null
  }
  if ($backendProc -and -not $backendProc.HasExited) {
    taskkill /PID $backendProc.Id /T /F 2>$null | Out-Null
  }
}