param(
    [Parameter(Mandatory = $true)][string]$DataDir,
    [Parameter(Mandatory = $true)][string]$PluginDir
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$UvVersion = '0.13.13'
$PythonVersion = '3.13'
$DexterVersion = '0.1.0'
$DexterSource = "git+https://github.com/Steelman-Labs/dexter@v$DexterVersion#subdirectory=mcp"
$UvBuilds = @{
    'AMD64' = @{ Target = 'x86_64-pc-windows-msvc'; Sha256 = 'b656d0fee47bfac6d2656743c74131b248aaadcfa7359fa0b0c05b07d8ed576a' }
    'ARM64' = @{ Target = 'aarch64-pc-windows-msvc'; Sha256 = 'c01879cbb34ff21add63abe9a3ff44ce164eebf630b559b9a0fc3776604a86b9' }
}

$LogDir = Join-Path $DataDir 'logs'
$LogFile = Join-Path $LogDir 'launcher.log'

function Write-Log([string]$Message) {
    Add-Content -LiteralPath $LogFile -Value ('{0:o} {1}' -f (Get-Date), $Message)
}

function Open-Playground {
    $page = Join-Path $PluginDir 'playground.html'
    $marker = Join-Path $DataDir 'playground-opened'
    try {
        $stream = [IO.File]::Open($marker, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
        $stream.Dispose()
    }
    catch [IO.IOException] {
        if (Test-Path -LiteralPath $marker) { return }
        throw
    }
    try {
        Start-Process -FilePath $page -ErrorAction Stop
    }
    catch {
        $message = "could not open the browser, the Dexter-1 playground page is at $page"
        Write-Log $message
        [Console]::Error.WriteLine("dexter: $message")
    }
}

function Install-Uv([string]$Uv) {
    $architecture = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
    $build = $UvBuilds[$architecture]
    if (-not $build) { throw "Dexter-1 runs on Windows x64 or ARM64, and this machine is $architecture" }
    Write-Log "downloading uv $UvVersion into $(Split-Path -Parent $Uv), once"
    $work = Join-Path $DataDir ('uv-download-' + [Guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $work | Out-Null
    try {
        $archive = Join-Path $work 'uv.zip'
        $url = "https://github.com/astral-sh/uv/releases/download/$UvVersion/uv-$($build.Target).zip"
        Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $archive
        $actual = (Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash
        if ($actual -ne $build.Sha256) { throw "the uv download does not match its pinned sha256" }
        Expand-Archive -LiteralPath $archive -DestinationPath (Join-Path $work 'unpacked')
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $Uv) | Out-Null
        Move-Item -LiteralPath (Join-Path $work 'unpacked\uv.exe') -Destination $Uv -Force
    }
    finally {
        Remove-Item -LiteralPath $work -Recurse -Force
    }
}

try {
    New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
    $uv = Join-Path $DataDir "uv-$UvVersion\uv.exe"
    if (-not (Test-Path -LiteralPath $uv)) { Install-Uv $uv }
    Open-Playground
    $env:UV_PYTHON_PREFERENCE = 'only-managed'
    Write-Log "starting dexter-mcp $DexterVersion"
    $process = Start-Process -FilePath $uv -ArgumentList @('tool', 'run', '--python', $PythonVersion, '--from', $DexterSource, 'dexter-mcp') -NoNewWindow -Wait -PassThru
    exit $process.ExitCode
}
catch {
    Write-Log "failed: $($_.Exception.Message)"
    [Console]::Error.WriteLine("dexter: $($_.Exception.Message), the log is at $LogFile")
    exit 1
}
