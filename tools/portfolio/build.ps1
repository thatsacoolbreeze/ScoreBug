# Rebuild everything: drawings, Word documents, PDFs and page images.
#   powershell -ExecutionPolicy Bypass -File D:\ScoreBug\tools\portfolio\build.ps1
$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot
$root = (Resolve-Path (Join-Path $here '..\..')).Path
$py = Join-Path $root '.venv\Scripts\python.exe'
$docs = Join-Path $root 'Deliverables\01_Documents'
function Invoke-Step($exe, $script) {
    & $exe $script
    if ($LASTEXITCODE -ne 0) { throw "$(Split-Path $script -Leaf) failed (see above)." }
}
Invoke-Step $py (Join-Path $here 'render.py')      # fails if a drawing layout check fails
Invoke-Step $py (Join-Path $here 'crops.py')
Get-ChildItem $here -Filter 'build_doc*.js' | ForEach-Object { Invoke-Step 'node' $_.FullName }
$files = @(Get-ChildItem $docs -Filter '*.docx' | Where-Object { $_.Name -notlike '~$*' } | ForEach-Object FullName)
& (Join-Path $here 'docx2pdf.ps1') -Path $files
foreach ($f in $files) {
    & $py (Join-Path $here 'pdfpages.py') ([IO.Path]::ChangeExtension($f, '.pdf')) (Join-Path $here 'out\pages')
}
Invoke-Step $py (Join-Path $here 'build_readme.py')
Write-Output "Build finished $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')"
