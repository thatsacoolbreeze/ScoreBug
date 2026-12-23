# Word -> PDF with a private, invisible Word instance. Never touches a Word window you already have open.
# Usage: powershell -ExecutionPolicy Bypass -File docx2pdf.ps1 -Path a.docx[,b.docx]   (PDF lands next to each file)
param([Parameter(Mandatory = $true)][string[]]$Path)
$ErrorActionPreference = 'Stop'
$word = New-Object -ComObject Word.Application
try {
    $word.Visible = $false
    $word.DisplayAlerts = 0
    foreach ($p in $Path) {
        $src = (Resolve-Path -LiteralPath $p).Path
        $pdf = [IO.Path]::ChangeExtension($src, '.pdf')
        $doc = $word.Documents.Open($src, $false, $true, $false)   # no conversion prompt, read-only, not in recent files
        try { $doc.ExportAsFixedFormat($pdf, 17) } finally { $doc.Close([ref]0) }
        Write-Output "PDF written: $pdf"
    }
} finally {
    # Quit only if nothing else has been opened in this instance meanwhile.
    if ($word.Documents.Count -eq 0) { $word.Quit([ref]0) }
    [void][Runtime.InteropServices.Marshal]::ReleaseComObject($word)
}
