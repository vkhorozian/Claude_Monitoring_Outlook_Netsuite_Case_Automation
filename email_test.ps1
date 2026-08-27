# ============================================================
# Send sample test emails through Outlook Desktop
# Replace bodies/subjects with your own sandbox scenarios.
# ============================================================

$RecipientEmail = "you@example.com"
$DelayBetweenEmails = 2

Write-Host "Connecting to Outlook..." -ForegroundColor Cyan
try {
    $Outlook = New-Object -ComObject Outlook.Application
}
catch {
    Write-Host "ERROR: Could not connect to Outlook." -ForegroundColor Red
    exit 1
}

$Samples = @(
    @{
        Subject = "Service Request — Demo Camera Offline (Site A)"
        Body = @"
Hello Support,

Camera CAM-12 at 100 Demo Road is offline since 08:00.
Customer: Example Customer Inc.
Contact: Jane Demo — jane.demo@example.com — +1-555-0100
Please open a case and dispatch.

Thanks
"@
    },
    @{
        Subject = "Badge reader intermittent — Front Lobby"
        Body = @"
Hi,

Front lobby reader intermittently fails to unlock.
Site: Example HQ, Building 1
Priority: Normal
Requested window: tomorrow afternoon.

Regards
"@
    }
)

$i = 0
foreach ($sample in $Samples) {
    $i++
    $Mail = $Outlook.CreateItem(0)
    $Mail.To = $RecipientEmail
    $Mail.Subject = $sample.Subject
    $Mail.Body = $sample.Body
    $Mail.Send()
    Write-Host "[$i/$($Samples.Count)] Sent: $($sample.Subject)" -ForegroundColor Green
    if ($i -lt $Samples.Count) { Start-Sleep -Seconds $DelayBetweenEmails }
}

Write-Host "Done." -ForegroundColor Cyan
