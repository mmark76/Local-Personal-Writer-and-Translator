param(
    [Parameter(Mandatory = $true)][string]$SourceRef,
    [Parameter(Mandatory = $true)][string]$OutputDirectory
)
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$head = & git -C $repo rev-parse HEAD
if ($LASTEXITCODE -ne 0 -or $SourceRef -cne $head) { throw 'The verified source must be the checked-out commit.' }
$tag = (& git -C $repo show "${SourceRef}:app/VERSION").Trim()
if ($LASTEXITCODE -ne 0 -or $tag -cnotmatch '^v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)-alpha\.[1-9][0-9]*$') { throw 'Expected an exact alpha release version.' }
& python -m unittest discover -s "$repo/tests" -v
if ($LASTEXITCODE -ne 0) { throw 'Python tests failed.' }
foreach ($script in @('app.js', 'i18n.js')) {
    & node --check (Join-Path $repo "app/static/$script")
    if ($LASTEXITCODE -ne 0) { throw "JavaScript syntax check failed: $script" }
}
& "$PSScriptRoot/Build-Installer.ps1" -SourceRef $SourceRef -OutputDirectory $OutputDirectory
$exe = Join-Path $OutputDirectory 'Writer-Translator-Setup.exe'

function Invoke-VerifiedSetup([string]$arguments) {
    $process = Start-Process -FilePath $exe -ArgumentList $arguments -PassThru
    try {
        if (-not $process.WaitForExit(60000)) {
            $process.Kill()
            throw 'Compiled installer verification timed out.'
        }
        return $process.ExitCode
    } finally { $process.Dispose() }
}
if ((Invoke-VerifiedSetup '--verify-ui') -ne 0) { throw 'Compiled setup UI failed.' }
$parent = Join-Path $OutputDirectory 'verification'
New-Item -ItemType Directory -Path $parent | Out-Null
if ((Invoke-VerifiedSetup "--verify-dir `"$parent`"") -ne 0) { throw 'Compiled setup extraction failed.' }
$target = Join-Path $parent 'Writer-Translator'
# Compare the actual installed bytes against the exact embedded input archive.
# Git for Windows can convert LF to CRLF during git archive; also compare the
# canonical Git blob using the same path filters, not a raw working-tree hash.
$stages = @(Get-ChildItem -LiteralPath $OutputDirectory -Directory -Filter 'writer-setup-build-*')
if ($stages.Count -ne 1) { throw 'Expected exactly one build staging directory.' }
$archive = Join-Path $stages[0].FullName 'payload.zip'
$archiveCheck = Join-Path $OutputDirectory 'archive-check'
Expand-Archive -LiteralPath $archive -DestinationPath $archiveCheck
$archiveTarget = Join-Path $archiveCheck 'Writer-Translator'
$files = & git -C $repo ls-tree -r --name-only $SourceRef -- 'Start Local Writer.bat' app requirements-argos.txt README.md
if ($LASTEXITCODE -ne 0) { throw 'Unable to list committed payload.' }
foreach ($file in $files) {
    $expected = & git -C $repo rev-parse "${SourceRef}:$file"
    if ($LASTEXITCODE -ne 0) { throw "Missing committed payload: $file" }
    $actual = & git -C $repo hash-object "--path=$file" (Join-Path $target $file)
    if ($LASTEXITCODE -ne 0 -or $expected -cne $actual) { throw "Installed source differs: $file" }
    $installedHash = (Get-FileHash -LiteralPath (Join-Path $target $file) -Algorithm SHA256).Hash
    $archiveHash = (Get-FileHash -LiteralPath (Join-Path $archiveTarget $file) -Algorithm SHA256).Hash
    if ($installedHash -cne $archiveHash) { throw "Installed payload bytes differ from package: $file" }
}
if ((Get-ChildItem -LiteralPath $target -Recurse -File -Force).Count -ne $files.Count) { throw 'Unexpected payload file count.' }
if ((Get-Content -LiteralPath (Join-Path $target 'app/VERSION') -Raw).Trim() -cne $tag) { throw 'Installed version does not match the reviewed tag.' }
$marker = Join-Path $target 'personal.txt'
Set-Content -LiteralPath $marker -Value 'keep' -Encoding Ascii
if ((Invoke-VerifiedSetup "--verify-dir `"$parent`"") -eq 0) { throw 'Installer unexpectedly overwrote an existing installation.' }
if ((Get-Content -LiteralPath $marker -Raw).Trim() -cne 'keep') { throw 'Installer damaged existing files.' }
$sha = (Get-FileHash -LiteralPath $exe -Algorithm SHA256).Hash.ToLowerInvariant()
[IO.File]::WriteAllText((Join-Path $OutputDirectory 'SHA256SUMS.txt'), "$sha  Writer-Translator-Setup.exe`n", [Text.Encoding]::ASCII)
Write-Host "Verified Windows installer $tag at $SourceRef (SHA-256 $sha)."
