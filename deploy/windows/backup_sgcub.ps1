$ErrorActionPreference = "Stop"

# --- CONFIGURAR ESTAS RUTAS SEGÚN LA PC ---
# Usar \18\ si PostgreSQL instalado es 18, o \15\ si es 15
$pgDump   = "C:\Program Files\PostgreSQL\18\bin\pg_dump.exe"
$dbHost   = "127.0.0.1"
$dbPort   = "5432"
$dbUser   = "sgcub_user"
$dbName   = "sgcub_db"
$env:PGPASSWORD = "CAMBIAR_CLAVE_SEGURA"

$mediaSrc = "C:\documentacion-padron"
# Cambiar por la carpeta sincronizada de OneDrive o Google Drive del club:
$backupDir = "C:\Users\Club\OneDrive\Backups_SGCUB"
$dbDir     = Join-Path $backupDir "db"
$mediaDst  = Join-Path $backupDir "media"
$statusFile = Join-Path $backupDir "backup_status.json"

$isoFormat = "yyyy-MM-ddTHH:mm:sszzz"
$startedAt = Get-Date -Format $isoFormat
$dumpSize  = $null
$failure   = $null

try {
    New-Item -ItemType Directory -Force -Path $dbDir, $mediaDst | Out-Null

    # 1. Dump de PostgreSQL (comprimido formato custom)
    $fecha = Get-Date -Format "yyyy-MM-dd_HH-mm"
    $dumpFile = Join-Path $dbDir "sgcub_$fecha.dump"
    & $pgDump -h $dbHost -p $dbPort -U $dbUser -F c -f $dumpFile $dbName
    if ($LASTEXITCODE -ne 0) {
        throw "pg_dump falló con código $LASTEXITCODE"
    }
    $dumpSize = (Get-Item $dumpFile).Length

    # 2. Borrar dumps con más de 30 días para no llenar la nube
    Get-ChildItem $dbDir -Filter "*.dump" |
        Where-Object { $_.LastWriteTime -lt (Get-Date).AddDays(-30) } |
        Remove-Item -Force

    # 3. Copia incremental de media/ (solo copia archivos nuevos o modificados)
    if (Test-Path $mediaSrc) {
        robocopy $mediaSrc $mediaDst /MIR /R:2 /W:5 /NP /NFL /NDL | Out-Null
        if ($LASTEXITCODE -ge 8) {
            throw "robocopy falló con código $LASTEXITCODE"
        }
    }
}
catch {
    $failure = $_.Exception.Message
}

[ordered]@{
    successful  = ($null -eq $failure)
    started_at  = $startedAt
    finished_at = Get-Date -Format $isoFormat
    dump_size   = $dumpSize
    error       = $failure
} | ConvertTo-Json | Set-Content -Path $statusFile -Encoding UTF8

if ($failure) {
    throw $failure
}
