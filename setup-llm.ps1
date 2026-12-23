$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
if (-not (Test-Path data/equipment_registry.json)) {
    Expand-Archive examples.zip -DestinationPath .
}
if (-not (Get-Command node.exe -ErrorAction SilentlyContinue)) {
    throw 'Install Node.js 22 x64 first.'
}
npm.cmd install --ignore-scripts --no-audit --no-fund --omit=optional --no-save node-llama-cpp@3.14.5 @node-llama-cpp/win-x64@3.14.5
if ($LASTEXITCODE) {throw 'npm installation failed'}
$sha = '74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db'
if (-not (Test-Path model.gguf)) {
    curl.exe -fsSL --retry 2 -o model.gguf.part https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/main/qwen2.5-0.5b-instruct-q4_k_m.gguf
    if ($LASTEXITCODE -or (Get-FileHash model.gguf.part).Hash -ne $sha) {throw 'Download verification failed'}
    Move-Item model.gguf.part model.gguf
}
if ((Get-FileHash model.gguf).Hash -ne $sha) {throw 'Model checksum mismatch'}
Write-Host 'Ready. Run: python app.py --model model.gguf'
