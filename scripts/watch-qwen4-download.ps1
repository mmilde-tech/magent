# Live progress for Qwen4 UD-IQ2_XXS download (hf CLI + partial files)
$ErrorActionPreference = "SilentlyContinue"
$dir = "E:\work\magent\models\coder\Qwen4-35B-A3B-GGUF"
$shard1 = 11876524128
$shard2 = 11520258240
$total = $shard1 + $shard2
$prev = -1
$prevTime = Get-Date

function Get-DownloadedBytes {
    $sum = [int64]0
    Get-ChildItem "$dir\UD-IQ2_XXS\*.gguf" -ErrorAction SilentlyContinue | ForEach-Object {
        $sum += $_.Length
    }
    Get-ChildItem "$dir\.cache\huggingface\download\UD-IQ2_XXS\*.incomplete" -ErrorAction SilentlyContinue | ForEach-Object {
        $sum += $_.Length
    }
    return $sum
}

Write-Host "Watching Qwen4 download in:`n  $dir`nTarget: $([math]::Round($total/1GB,2)) GB total. Press Ctrl+C to stop.`n" -ForegroundColor Cyan

while ($true) {
    $now = Get-Date
    $bytes = Get-DownloadedBytes
  $pct = [math]::Min(100, 100 * $bytes / $total)
    $gb = [math]::Round($bytes / 1GB, 2)
    $left = [math]::Max(0, [math]::Round(($total - $bytes) / 1GB, 2))
    $rateMbps = 0.0
    if ($prev -ge 0) {
        $dt = ($now - $prevTime).TotalSeconds
        if ($dt -gt 0) {
            $rateMbps = [math]::Round((($bytes - $prev) * 8 / 1MB) / $dt, 2)
        }
    }
    $eta = ""
    if ($rateMbps -gt 0.1 -and $bytes -lt $total) {
        $secLeft = ($total - $bytes) * 8 / 1MB / $rateMbps
        if ($secLeft -lt 3600) { $eta = " ETA ~$([math]::Round($secLeft/60)) min" }
        else { $eta = " ETA ~$([math]::Round($secLeft/3600,1)) h" }
    }
    $hf = Get-Process -Name "hf" -ErrorAction SilentlyContinue
    $state = if ($bytes -ge $total) { "COMPLETE" } elseif ($hf) { "downloading" } else { "no hf process (idle?)" }

    $line = "{0,5:N1}%  {1,6} GB / {2,6} GB  left {3,6} GB  {4,7} Mbit/s{5}  [{6}]" -f `
        $pct, $gb, [math]::Round($total/1GB,2), $left, $rateMbps, $eta, $state
    Write-Host ("`r" + $line.PadRight(90)) -NoNewline

    if ($bytes -ge $total) {
        Write-Host "`n`nBoth shards ready under UD-IQ2_XXS. Restart mAgent and run /server restart" -ForegroundColor Green
        break
    }
    $prev = $bytes
    $prevTime = $now
    Start-Sleep -Seconds 2
}