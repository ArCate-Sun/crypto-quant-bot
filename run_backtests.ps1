$env:PYTHONIOENCODING="utf-8"
$ErrorActionPreference = "Continue"
Set-Location "C:\Users\sunar\.openclaw\workspace\crypto-quant-bot"
$strategies = @("ma_cross", "rsi_bollinger", "macd_combo", "momentum", "grid", "smart_grid")
$timeframes = @("15m", "1h", "4h", "1d")
$python = "C:\Users\sunar\.openclaw\workspace\crypto-quant-bot\.venv\Scripts\python.exe"

foreach ($s in $strategies) {
    foreach ($tf in $timeframes) {
        Write-Host "===== START $s $tf ====="
        try {
            $output = & $python main.py backtest -s $s --symbol ETHUSDT --timeframe $tf --initial-balance 50 --start 2025-09-01 2>$null
            Write-Host $output
        } catch {
            Write-Host "ERROR: $_"
        }
        Start-Sleep -Seconds 2
    }
}
