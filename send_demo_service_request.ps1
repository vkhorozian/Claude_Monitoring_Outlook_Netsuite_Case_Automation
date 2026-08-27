# ============================================================
# Demo service request email
# Sends one NetSuite-aligned sample ticket through Outlook
#
# Replace project/customer/contact details with values from YOUR sandbox.
#
# Designed for pipeline demo: AI extraction, Resolve, NetSuite case create.
#
# SAFETY: set $RecipientEmail to your own address while testing.
# PREREQ: Outlook desktop open; email must land in your monitored ingest folder.
# ============================================================

$RecipientEmail = "you@example.com"

Write-Host ""
Write-Host "Demo service request - sample ticket" -ForegroundColor Cyan
Write-Host "Recipient: $RecipientEmail" -ForegroundColor White
Write-Host ""

try {
    $Outlook = New-Object -ComObject Outlook.Application
}
catch {
    Write-Host "ERROR: Could not start Outlook COM. Is Outlook installed and open?" -ForegroundColor Red
    exit 1
}

$Mail = $Outlook.CreateItem(0)
$Mail.To = $RecipientEmail
$Mail.Subject = "Service Request — Demo Site Camera Issue (PROJ-DEMO)"

$Mail.Body = @"
Hello Support,

We need a technician at our demo site for a camera that is offline.

Site / location: 123 Example Ave, Demo City, ST 00000
Project reference: PROJ-DEMO (replace with a real job id from your NetSuite sandbox)
Customer: Example Customer Inc.
Contact: Jane Demo — jane.demo@example.com — +1-555-0100

Issue: One exterior camera is offline since this morning. Access control is OK.
Priority: High
Requested action: Please create a NetSuite case and schedule a site visit.

Thank you,
Demo Sender
"@

try {
    $Mail.Send()
    Write-Host "Sent demo service request to $RecipientEmail" -ForegroundColor Green
}
catch {
    Write-Host "ERROR sending mail: $_" -ForegroundColor Red
    exit 1
}
