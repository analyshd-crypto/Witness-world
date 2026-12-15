$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$frontend = Join-Path $projectRoot 'frontend'
$toolRoot = Join-Path $env:LOCALAPPDATA 'TRION\tooling\node-v26.13.1'
$nodeDirectory = Join-Path $toolRoot 'node-v26.13.1-win-x64'
$node = Join-Path $nodeDirectory 'node.exe'
$npmCli = Join-Path $nodeDirectory 'node_modules\npm\bin\npm-cli.js'
$archive = Join-Path (Split-Path -Parent $toolRoot) 'node-v26.13.1-win-x64.zip'

if (Get-Command node.exe -ErrorAction SilentlyContinue) {
    $systemNode = (Get-Command node.exe).Source
    $systemNodeDirectory = Split-Path -Parent $systemNode
    $systemNpmCli = Join-Path $systemNodeDirectory 'node_modules\npm\bin\npm-cli.js'
    if (Test-Path -LiteralPath $systemNpmCli) {
        $node = $systemNode
        $nodeDirectory = $systemNodeDirectory
        $npmCli = $systemNpmCli
    }
}

if (-not (Test-Path -LiteralPath $node)) {
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $toolRoot) | Out-Null
    Write-Host 'Downloading the official Node.js 26 LTS build for this React build…' -ForegroundColor Cyan
    curl.exe -fL --retry 2 --max-time 180 -o $archive 'https://nodejs.org/dist/v26.13.1/node-v26.13.1-win-x64.zip'
    if ($LASTEXITCODE -ne 0) { throw 'Could not download Node.js from the official site.' }
    New-Item -ItemType Directory -Force -Path $toolRoot | Out-Null
    tar.exe -xf $archive -C $toolRoot
    if ($LASTEXITCODE -ne 0) { throw 'Could not extract the Node.js build tools.' }
}

if (-not (Test-Path -LiteralPath $node)) { throw 'Node.js was not found after setup.' }
$rustBin = Join-Path $env:USERPROFILE '.cargo\bin'
$rustup = Join-Path $rustBin 'rustup.exe'
$cargo = Join-Path $rustBin 'cargo.exe'
if (-not (Test-Path -LiteralPath $rustup) -or -not (Test-Path -LiteralPath $cargo)) {
    throw 'The Rust toolchain is required for the integrity verifier. Install stable Rust with rustup and rerun .\build.ps1.'
}
$go = Get-Command go.exe -ErrorAction SilentlyContinue
if (-not $go) { throw 'The Go toolchain is required for the API gateway. Install Go and rerun .\build.ps1.' }
$env:Path = "$(Split-Path -Parent $node);$rustBin;$env:Path"
$installedRustTargets = & $rustup target list --installed
if ($LASTEXITCODE -ne 0) { throw 'Could not inspect the installed Rust targets.' }
if ($installedRustTargets -notcontains 'wasm32-unknown-unknown') {
    Write-Host 'Installing the official Rust WebAssembly target…' -ForegroundColor Cyan
    & $rustup target add wasm32-unknown-unknown
    if ($LASTEXITCODE -ne 0) { throw 'Could not install Rust target wasm32-unknown-unknown.' }
}
Write-Host 'Formatting, testing, and building the native Rust integrity core…' -ForegroundColor Cyan
& $cargo fmt --manifest-path (Join-Path $projectRoot 'rust\trion-core\Cargo.toml') -- --check
if ($LASTEXITCODE -ne 0) { throw 'The Rust integrity core is not rustfmt-clean.' }
& $cargo test --locked --manifest-path (Join-Path $projectRoot 'rust\trion-core\Cargo.toml')
if ($LASTEXITCODE -ne 0) { throw 'The Rust integrity core tests failed.' }
& $cargo build --locked --manifest-path (Join-Path $projectRoot 'rust\trion-core\Cargo.toml') --release
if ($LASTEXITCODE -ne 0) { throw 'The native Rust integrity core build failed.' }
$rustLibrary = Join-Path $projectRoot 'rust\trion-core\target\release\trion_core.dll'
$rustRuntime = Join-Path $projectRoot 'runtime\trion_core.dll'
if (-not (Test-Path -LiteralPath $rustLibrary)) { throw 'The native Rust DLL was not produced.' }
Copy-Item -LiteralPath $rustLibrary -Destination $rustRuntime -Force
Write-Host 'Building the Rust WebAssembly verifier…' -ForegroundColor Cyan
& $cargo build --locked --manifest-path (Join-Path $projectRoot 'rust\trion-core\Cargo.toml') --target wasm32-unknown-unknown --release
if ($LASTEXITCODE -ne 0) { throw 'The Rust integrity module build failed.' }
$gatewayRoot = Join-Path $projectRoot 'gateway'
$gatewayBin = Join-Path $gatewayRoot 'bin'
$gatewayExecutable = Join-Path $gatewayBin 'witness-world-gateway.exe'
New-Item -ItemType Directory -Force -Path $gatewayBin | Out-Null
Push-Location -LiteralPath $gatewayRoot
try {
    Write-Host 'Testing and building the Go API gateway…' -ForegroundColor Cyan
    & $go.Source test ./...
    if ($LASTEXITCODE -ne 0) { throw 'The Go API gateway tests failed.' }
    & $go.Source build -trimpath -ldflags '-s -w' -o $gatewayExecutable .
    if ($LASTEXITCODE -ne 0) { throw 'The Go API gateway build failed.' }
} finally { Pop-Location }
$juliaToolRoot = Join-Path $env:LOCALAPPDATA 'TRION\tooling'
$juliaRuntime = Join-Path $juliaToolRoot 'julia-1.13.4'
$julia = Join-Path $juliaRuntime 'bin\julia.exe'
if (-not (Test-Path -LiteralPath $julia)) {
    $juliaOnPath = Get-Command julia.exe -ErrorAction SilentlyContinue
    if ($juliaOnPath) {
        $juliaVersionOutput = & $juliaOnPath.Source --version
        if ($juliaVersionOutput -match '^julia version 1\.13\.4$') { $julia = $juliaOnPath.Source }
    }
}
if (-not (Test-Path -LiteralPath $julia)) {
    $juliaArchive = Join-Path $juliaToolRoot 'julia-1.13.4-win64.zip'
    $juliaArchiveSha256 = 'ce956aa7c158be0e87be8b0857d950afab3b54e061e1b08f868087731d81417c'
    New-Item -ItemType Directory -Force -Path $juliaToolRoot | Out-Null
    $downloadJulia = $true
    if (Test-Path -LiteralPath $juliaArchive) {
        $archiveInfo = Get-Item -LiteralPath $juliaArchive
        if ($archiveInfo.Length -eq 294767834) {
            $existingHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $juliaArchive).Hash.ToLowerInvariant()
            $downloadJulia = $existingHash -ne $juliaArchiveSha256
        }
    }
    if ($downloadJulia) {
        if (Test-Path -LiteralPath $juliaArchive) { Remove-Item -LiteralPath $juliaArchive -Force }
        Write-Host 'Downloading the official Julia 1.13.4 Windows runtime for protocol math validation…' -ForegroundColor Cyan
        curl.exe -fL --retry 3 --max-time 1200 -o $juliaArchive 'https://julialang-s3.julialang.org/bin/winnt/x64/1.13/julia-1.13.4-win64.zip'
        if ($LASTEXITCODE -ne 0) { throw 'Could not download Julia from the official release site.' }
    }
    $actualJuliaHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $juliaArchive).Hash.ToLowerInvariant()
    if ($actualJuliaHash -ne $juliaArchiveSha256) { throw 'The Julia archive did not match its pinned official SHA-256 checksum.' }
    Write-Host 'Julia release archive SHA-256 verified.' -ForegroundColor DarkGray
    Expand-Archive -LiteralPath $juliaArchive -DestinationPath $juliaToolRoot -Force
}
if (-not (Test-Path -LiteralPath $julia)) { throw 'The Julia runtime was not found after verified extraction.' }
Write-Host 'Running Julia protocol math validation…' -ForegroundColor Cyan
& $julia --startup-file=no --project=@stdlib (Join-Path $projectRoot 'math-validation\test\runtests.jl')
if ($LASTEXITCODE -ne 0) { throw 'The Julia protocol math validation failed.' }
$cppCompiler = Get-Command g++.exe -ErrorAction SilentlyContinue
if (-not $cppCompiler) { throw 'The C++20 compiler is required for the signal-processing core. Install g++ and rerun .\build.ps1.' }
$cppRoot = Join-Path $projectRoot 'cpp\trion-signal-processing'
$cppOutputDirectory = Join-Path $projectRoot 'tmp\build'
$cppTests = Join-Path $cppOutputDirectory 'trion-spectral-tests.exe'
$cppLibrary = Join-Path $projectRoot 'runtime\trion_signal_processing.dll'
New-Item -ItemType Directory -Force -Path $cppOutputDirectory | Out-Null
New-Item -ItemType Directory -Force -Path (Split-Path -Parent $cppLibrary) | Out-Null
Write-Host 'Building and testing the C++ signal-processing core…' -ForegroundColor Cyan
& $cppCompiler.Source '-std=c++20' '-Wall' '-Wextra' '-Wpedantic' '-Werror' '-O2' `
    "-I$(Join-Path $cppRoot 'include')" `
    (Join-Path $cppRoot 'src\spectral.cpp') `
    (Join-Path $cppRoot 'tests\spectral_tests.cpp') `
    '-o' $cppTests
if ($LASTEXITCODE -ne 0) { throw 'The C++ signal-processing core did not compile.' }
& $cppTests
if ($LASTEXITCODE -ne 0) { throw 'The C++ signal-processing tests failed.' }
& $cppCompiler.Source '-std=c++20' '-Wall' '-Wextra' '-Wpedantic' '-Werror' '-O2' `
    '-shared' '-static' '-static-libgcc' '-static-libstdc++' `
    "-I$(Join-Path $cppRoot 'include')" `
    (Join-Path $cppRoot 'src\spectral.cpp') `
    (Join-Path $cppRoot 'src\c_api.cpp') `
    '-o' $cppLibrary
if ($LASTEXITCODE -ne 0) { throw 'The C++ signal-processing API library did not compile.' }
Push-Location -LiteralPath $frontend
try {
    if (-not (Test-Path -LiteralPath 'node_modules\esbuild-wasm\package.json') -or
        -not (Test-Path -LiteralPath 'node_modules\react\package.json') -or
        -not (Test-Path -LiteralPath 'node_modules\react-dom\package.json') -or
        -not (Test-Path -LiteralPath 'node_modules\lucide-react\dist\esm\lucide-react.mjs') -or
        -not (Test-Path -LiteralPath 'node_modules\typescript\bin\tsc')) {
        if (-not (Test-Path -LiteralPath $npmCli)) { throw 'React build dependencies are missing and npm was not found beside node.exe.' }
        & $node $npmCli ci --no-audit --no-fund
        if ($LASTEXITCODE -ne 0) { throw 'Could not install the React build dependencies.' }
    }
    & $node $npmCli run test:sdk
    if ($LASTEXITCODE -ne 0) { throw 'The TypeScript SDK runtime tests failed.' }
    & $node (Join-Path $frontend 'node_modules\typescript\bin\tsc') --project (Join-Path $projectRoot 'sdk\typescript\tsconfig.json')
    if ($LASTEXITCODE -ne 0) { throw 'The TypeScript SDK type check failed.' }
    $previousBuildEntropy = $env:TRION_BUILD_ENTROPY_HEX
    $buildEntropyBytes = [byte[]]::new(32)
    $buildEntropyGenerator = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $buildEntropyGenerator.GetBytes($buildEntropyBytes)
        $env:TRION_BUILD_ENTROPY_HEX = [Convert]::ToHexString($buildEntropyBytes).ToLowerInvariant()
    } finally {
        $buildEntropyGenerator.Dispose()
    }
    try {
        & $node '.\build.mjs'
        if ($LASTEXITCODE -ne 0) { throw 'The React build failed.' }
        $wasmSource = Join-Path $projectRoot 'rust\trion-core\target\wasm32-unknown-unknown\release\trion_core.wasm'
        $wasmAssets = Join-Path $frontend 'dist\assets'
        if (-not (Test-Path -LiteralPath $wasmSource)) { throw 'The Rust WebAssembly module is missing.' }
        Copy-Item -LiteralPath $wasmSource -Destination (Join-Path $wasmAssets 'trion_core.wasm') -Force
    } finally {
        if ($null -eq $previousBuildEntropy) {
            Remove-Item Env:\TRION_BUILD_ENTROPY_HEX -ErrorAction SilentlyContinue
        } else {
            $env:TRION_BUILD_ENTROPY_HEX = $previousBuildEntropy
        }
        [Array]::Clear($buildEntropyBytes, 0, $buildEntropyBytes.Length)
    }
} finally { Pop-Location }

Write-Host 'Witness World build complete: Go gateway, Julia math checks, C++ signal processing, Rust verifier, TypeScript SDK, and React app. Start with .\start.ps1' -ForegroundColor Green
