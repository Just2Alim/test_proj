[CmdletBinding()] param([switch]$CheckOnly,[switch]$Offline)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$dir = Join-Path $env:LOCALAPPDATA 'RBI-KZ'
New-Item -Path $dir -ItemType Directory -Force | Out-Null
$file = Join-Path $dir 'index.html'
$tmp = Join-Path $dir ("portal-" + [guid]::NewGuid() + ".html")
$cached = $true
$env:GIT_TERMINAL_PROMPT = '0'
$env:GCM_INTERACTIVE = 'never'
try {
    if (!$Offline) {
        $git = (Get-Command git.exe).Source
        $proc = Start-Process -FilePath $git -WorkingDirectory $root -ArgumentList @('fetch','--quiet','--no-tags','origin','main') -WindowStyle Hidden -PassThru
        if (!$proc.WaitForExit(20000)) { $proc.Kill(); throw 'Timeout' }
        if ($proc.ExitCode -ne 0) { throw 'Sync failed' }
        $read = Start-Process -FilePath $git -WorkingDirectory $root -ArgumentList @("cat-file","blob","origin/main:dashboard/build/index.html") -WindowStyle Hidden -RedirectStandardOutput $tmp -Wait -PassThru
        if ($read.ExitCode -ne 0) { throw 'Portal missing' }
        $html = [IO.File]::ReadAllText($tmp)
        if (!$html.Contains('const DATA = ') -or !$html.Contains('id="archive"') -or !$html.Contains('</html>')) { throw 'Invalid build' }
        if (Test-Path -LiteralPath $file) { [IO.File]::Replace($tmp,$file,($tmp + ".bak")); Remove-Item -LiteralPath ($tmp + ".bak") } else { [IO.File]::Move($tmp,$file) }
        $cached = $false
    }
} catch {
    Write-Verbose $_.Exception.Message; Write-Warning 'Using the latest local dashboard.'
} finally {
    if (Test-Path -LiteralPath $tmp) { Remove-Item -LiteralPath $tmp }
}
if (!(Test-Path -LiteralPath $file)) { $file = Join-Path $root 'dashboard/build/index.html' }
if ($CheckOnly) { return [pscustomobject]@{File=$file;Cached=$cached} }
if ($cached) {
    $copy=Join-Path $dir 'offline.html'
    [IO.File]::WriteAllText($copy,[IO.File]::ReadAllText($file).Replace("location.search.includes('offline=1')","true"))
    $file=$copy
}
Start-Process -FilePath $file
