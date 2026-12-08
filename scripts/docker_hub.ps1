<#
Build and push every InsureFlow microservice image to Docker Hub.
Docker Hub allows only <user>/<repo>, so images are named <user>/insureflow-<service>:<tag>.

  docker login
  ./scripts/docker_hub.ps1 -User yourhubname              # build + push, tag "latest"
  ./scripts/docker_hub.ps1 -User yourhubname -Tag v1.0.0
  ./scripts/docker_hub.ps1 -User yourhubname -NoPush      # build only
#>
param(
  [Parameter(Mandatory)][string]$User,
  [string]$Tag = "latest",
  [switch]$NoPush
)
$ErrorActionPreference = "Continue"  # docker writes progress to stderr; failures are caught via $LASTEXITCODE
Set-Location (Split-Path $PSScriptRoot -Parent)

$images = [ordered]@{
  "identity-service" = "services/identity-service/Dockerfile"
  "customer-service" = "services/customer-service/Dockerfile"
  "policy-service"   = "services/policy-service/Dockerfile"
  "quote-service"    = "services/quote-service/Dockerfile"
  "claims-service"   = "services/claims-service/Dockerfile"
  "billing-service"  = "services/billing-service/Dockerfile"
  "ai-agent"         = "ai-agent/Dockerfile"
  "api-gateway"      = "api-gateway/Dockerfile"   # Nginx + React SPA
}

foreach ($name in $images.Keys) {
  $ref = "$User/insureflow-$name`:$Tag"
  Write-Host "==> build $ref"
  docker build -f $images[$name] -t $ref .
  if ($LASTEXITCODE) { throw "build failed: $name" }
  if (-not $NoPush) {
    Write-Host "==> push $ref"
    docker push $ref
    if ($LASTEXITCODE) { throw "push failed: $name" }
  }
}
Write-Host "Done."

