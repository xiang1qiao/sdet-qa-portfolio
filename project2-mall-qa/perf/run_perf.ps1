$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot\..

$locust = "e:\test_job\.venv\Scripts\locust.exe"
$hostUrl = "http://127.0.0.1:8082"
New-Item -ItemType Directory -Force -Path reports\perf | Out-Null

Write-Host "[1/5] 造数：初始化 4000 条压测商品..."
Invoke-RestMethod -Method Post -Uri "$hostUrl/api/debug/seed-catalog" -ContentType "application/json" -Body '{"count": 4000}' | Out-Null

Write-Host "[2/5] 压测场景 A（优化前：slow_query_mode=true，禁用索引+无缓存，20 VU / 15s）..."
Invoke-RestMethod -Method Post -Uri "$hostUrl/api/debug/config" -ContentType "application/json" -Body '{"slow_query_mode": true, "safe_stock_lock": true}' | Out-Null
& $locust -f perf\locustfile.py --headless --host $hostUrl -u 20 -r 10 -t 15s --csv=reports\perf\before_20u --html=reports\perf\before_20u.html

Write-Host "[3/5] 压测场景 B1（优化后：联合索引+Redis缓存，10 VU / 12s）..."
Invoke-RestMethod -Method Post -Uri "$hostUrl/api/debug/config" -ContentType "application/json" -Body '{"slow_query_mode": false, "safe_stock_lock": true}' | Out-Null
& $locust -f perf\locustfile.py --headless --host $hostUrl -u 10 -r 10 -t 12s --csv=reports\perf\after_10u --html=reports\perf\after_10u.html

Write-Host "[4/5] 压测场景 B2（优化后：联合索引+Redis缓存，20 VU / 15s 同条件对比）..."
& $locust -f perf\locustfile.py --headless --host $hostUrl -u 20 -r 10 -t 15s --csv=reports\perf\after_20u --html=reports\perf\after_20u.html

Write-Host "[5/5] 压测场景 B3（优化后：阶梯加压，40 VU / 15s）..."
& $locust -f perf\locustfile.py --headless --host $hostUrl -u 40 -r 20 -t 15s --csv=reports\perf\after_40u --html=reports\perf\after_40u.html

Write-Host "`n=== REAL LOCUST STATS SUMMARY ==="
foreach ($name in @("before_20u", "after_10u", "after_20u", "after_40u")) {
    Write-Host "`n--- $name ---"
    Get-Content "reports\perf\${name}_stats.csv"
}
