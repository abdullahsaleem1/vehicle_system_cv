# Opens the generated report in Word, refreshes every field (table of contents, lists of figures and tables,
# index, captions, page numbers), then saves the final .docx and exports the PDF.
#   powershell -ExecutionPolicy Bypass -File docs\report\tools\update_and_export.ps1
param(
    [string]$Raw = "$PSScriptRoot\..\final\IVVSP_Final_Report_raw.docx",
    [string]$Docx = "$PSScriptRoot\..\final\IVVSP_Final_Report.docx",
    [string]$Pdf = "$PSScriptRoot\..\final\IVVSP_Final_Report.pdf"
)
$ErrorActionPreference = "Stop"
$Raw = (Resolve-Path $Raw).Path
$Docx = [System.IO.Path]::GetFullPath($Docx)
$Pdf = [System.IO.Path]::GetFullPath($Pdf)
$word = New-Object -ComObject Word.Application
$word.Visible = $false
$word.DisplayAlerts = 0
try {
    $doc = $word.Documents.Open($Raw, $false, $false, $false)
    for ($pass = 1; $pass -le 2; $pass++) {
        [void]$doc.Fields.Update()
        foreach ($t in $doc.TablesOfContents) { [void]$t.Update() }
        foreach ($t in $doc.TablesOfFigures) { [void]$t.Update() }
        foreach ($i in $doc.Indexes) { [void]$i.Update() }
        $doc.Repaginate()
    }
    $doc.SaveAs2($Docx, 16)
    $doc.ExportAsFixedFormat($Pdf, 17, $false, 0)
    $pages = $doc.ComputeStatistics(2)
    $doc.Close($false)
    Write-Output "pages=$pages"
} finally {
    $word.Quit()
    [System.Runtime.InteropServices.Marshal]::ReleaseComObject($word) | Out-Null
}
