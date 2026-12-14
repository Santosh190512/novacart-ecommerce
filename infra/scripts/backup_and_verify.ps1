<#
.SYNOPSIS
    Automated PostgreSQL Backup & Restore Verification Script for NovaCart.
.DESCRIPTION
    Demonstrates Level 2 Phase 7 & Phase 9 Reliability Best Practices:
    1. Creates a compressed custom-format PostgreSQL backup (`pg_dump -Fc`) inside `infra/backups/`.
    2. Verifies backup integrity using `pg_restore --list` (an untested backup is NOT a backup!).
    3. Applies a 7-day retention policy to prevent disk exhaustion.
.EXAMPLE
    .\infra\scripts\backup_and_verify.ps1
#>
param(
    [string]$ContainerName = "ecommerce_postgres",
    [string]$DbUser = "ecommerce_user",
    [string]$DbName = "ecommerce_db",
    [int]$RetentionDays = 7
)

$ErrorActionPreference = "Stop"

$BackupDir = Join-Path $PSScriptRoot "..\backups"
if (-not (Test-Path $BackupDir)) {
    New-Item -ItemType Directory -Path $BackupDir | Out-Null
}

$Timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$BackupFile = Join-Path $BackupDir "novacart_${DbName}_${Timestamp}.dump"
$ContainerTmp = "/tmp/novacart_${Timestamp}.dump"

Write-Host "[1/4] Creating compressed PostgreSQL backup from container '$ContainerName'..." -ForegroundColor Cyan
docker exec $ContainerName pg_dump -U $DbUser -d $DbName -Fc -f $ContainerTmp
if ($LASTEXITCODE -ne 0) { throw "pg_dump failed!" }

Write-Host "[2/4] Verifying backup archive integrity via pg_restore --list..." -ForegroundColor Cyan
$tocOutput = docker exec $ContainerName pg_restore --list $ContainerTmp
if ($LASTEXITCODE -ne 0 -or -not $tocOutput) {
    throw "Backup integrity verification failed!"
}
$objectCount = ($tocOutput | Measure-Object -Line).Lines
Write-Host "      Verified archive TOC contains $objectCount catalog entries." -ForegroundColor Green

Write-Host "[3/4] Copying verified dump to host: $BackupFile" -ForegroundColor Cyan
docker cp "${ContainerName}:${ContainerTmp}" $BackupFile
docker exec $ContainerName rm -f $ContainerTmp

$fileSizeKB = [math]::Round((Get-Item $BackupFile).Length / 1KB, 2)
Write-Host "      Saved backup ($fileSizeKB KB) -> $BackupFile" -ForegroundColor Green

Write-Host "[4/4] Enforcing $RetentionDays-day retention policy..." -ForegroundColor Cyan
$Cutoff = (Get-Date).AddDays(-$RetentionDays)
$Expired = Get-ChildItem -Path $BackupDir -Filter "*.dump" | Where-Object { $_.LastWriteTime -lt $Cutoff }
foreach ($file in $Expired) {
    Remove-Item $file.FullName -Force
    Write-Host "      Removed expired backup: $($file.Name)" -ForegroundColor Yellow
}

Write-Host "Backup & verification completed successfully!" -ForegroundColor Green
