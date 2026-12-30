#requires -Version 7.3
# Optional manual MCP diagnostics. Project hooks use their own bank.local switch.
$ErrorActionPreference = 'Stop'
# Pass flags such as Codex -c through without PowerShell treating them as -Client.
$Client = $args[0]
$options = @($args | Select-Object -Skip 1)
if ($Client -notin 'codex', 'claude') {
    throw 'Usage: ./tools/hindsight/start.ps1 codex|claude [client arguments]'
}
$config = Join-Path $PSScriptRoot 'claude.mcp.example.json'
$url = (Get-Content -Raw -LiteralPath $config | ConvertFrom-Json).mcpServers.hindsight.url
if ($url -cne 'http://127.0.0.1:18888/mcp/exfw-pilot/') {
    throw 'This launcher is restricted to the local exfw-pilot bank.'
}
$previous = $env:NO_PROXY
$oldHooks = $env:HINDSIGHT_DISABLE_HOOKS
Push-Location (Join-Path $PSScriptRoot '../..')
try {
    # Disable full-transcript capture by official coding-agents 0.10.1.
    $env:HINDSIGHT_DISABLE_HOOKS = '1'
    $env:NO_PROXY = (@('localhost', '127.0.0.1', '::1', $previous) |
        Where-Object { $_ }) -join ','
    if ($Client -eq 'codex') {
        & codex -c "mcp_servers.hindsight.url=`"$url`"" `
            -c 'mcp_servers.hindsight.enabled=true' `
            -c 'mcp_servers.hindsight.enabled_tools=["recall","retain"]' @options
    } else {
        & claude --mcp-config $config @options
    }
    $code = $LASTEXITCODE
} finally {
    $env:NO_PROXY = $previous
    $env:HINDSIGHT_DISABLE_HOOKS = $oldHooks
    Pop-Location
}
exit $code
