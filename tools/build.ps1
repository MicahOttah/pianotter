# Rebuild vendor/ and dist/pianotter.pyz.
$ErrorActionPreference = "Stop"
$Dir = Split-Path -Parent $MyInvocation.MyCommand.Path
python "$Dir\build.py" @args
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}
