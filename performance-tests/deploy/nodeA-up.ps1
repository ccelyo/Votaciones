# Nodo A (Windows): levanta el SUT de rendimiento y sus tres réplicas del Gateway.
# Desde la raíz del repo:  .\performance-tests\deploy\nodeA-up.ps1
# Con -Down baja el despliegue; con -Down -Reset borra además sus volúmenes (solo votaciones-perf).
param([switch]$Down, [switch]$Reset)
$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..\..')
$p = if ($env:P) { $env:P } else { 'votaciones-perf' }
$gwPort = if ($env:GATEWAY_PORT) { $env:GATEWAY_PORT } else { '8088' }
$webPort = if ($env:WEB_PORT) { $env:WEB_PORT } else { '3000' }
$compose = @('compose', '-f', 'docker-compose.yml', '-f', 'performance-tests/deploy/docker-compose.perf.yml', '-p', $p)

if ($Down) {
  if ($Reset) { docker @compose down -v } else { docker @compose down }
  return
}

$env:COMPOSE_PARALLEL_LIMIT = '1'
docker @compose config --quiet
if ($LASTEXITCODE -ne 0) { throw 'docker compose config falló' }
# El WAF publica la API; las réplicas adicionales y el interop-adapter completan
# los upstreams que comprueba /readyz.
docker @compose up -d --build platform waf gateway-1 gateway-2 gateway-3 interop-adapter
if ($LASTEXITCODE -ne 0) { throw 'docker compose up falló' }

Write-Host 'Esperando /readyz del Gateway (hasta 5 min)...'
foreach ($i in 1..60) {
  try {
    $r = & curl.exe --ssl-no-revoke --cacert .dev-certs\ca-public\ca.crt --fail --silent --show-error "https://localhost:$gwPort/readyz"
    if ($LASTEXITCODE -eq 0) {
      Write-Host "Gateway listo: $r"
      $web = & curl.exe --ssl-no-revoke --cacert .dev-certs\ca-public\ca.crt --fail --silent --show-error --output NUL --write-out 'HTTP %{http_code}' "https://localhost:$webPort"
      if ($LASTEXITCODE -ne 0) { throw 'El frontend no respondió correctamente' }
      Write-Host "Frontend: $web"
      return
    }
  } catch { Start-Sleep 5 }
}
throw "El Gateway no quedó listo. Revisa: docker $($compose -join ' ') ps / logs"
