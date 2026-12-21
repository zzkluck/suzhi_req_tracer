#requires -Version 5.1
<#
===============================================================================
 STATUS: TEMPLATE_UNVERIFIED -- REFERENCE ONLY
===============================================================================
 This is the Windows DOORS export-station agent template for the TraceWeave
 DOORS snapshot exchange.  It has NOT been executed against a real Rational
 DOORS 8.3 / 9.2 client, real Windows Task Scheduler, or a production Windows
 PowerShell 5.1 host.  The DXL templates it renders are themselves unverified.
 Do not enable it for production until the acceptance checklist in
 docs/proposal/08-automated-doors-snapshot-sync.md and the site's IT/security
 review are complete.

 What this script is meant to do, once adapted and validated on site:
   * run under a dedicated low-privilege Windows account (scheduled task);
   * read the platform's queue\pending.json (no platform database access);
   * for each queued request, render approved DXL templates into a fresh local
     run directory with the requested baseline, then launch ONLY the configured
     doors.exe with -batch ...dxl using this script's own Process object;
   * enforce a wall-clock timeout and terminate only that owned Process object
     on timeout (NEVER kill by image name);
   * verify final artifacts exist after the DXL close/rename, are non-empty,
     start with the UTF-8 BOM, and can be parsed as CSV rows;
   * compute SHA-256 over exact artifact bytes, write a manifest matching
     traceweave.doors.snapshot.v2 in hidden inbox\.staging\*.partial, write
     manifest.json LAST inside that staging directory, then rename the whole
     directory into inbox\<snapshotId>;
   * write progress/result JSON to outbox\progress and outbox\results so the
     platform shows exported/failed/timeout rather than "queued" forever;
   * NEVER put a password/token in config, command line, manifest or log.

 What this template deliberately does NOT do:
   * It does not implement a credential provider.  Batch login must be arranged
     by the site's approved mechanism (integrated login, approved credential
     broker, or another security-approved method).  No -password argument is
     added here.  `doors_extra_args` is for non-secret switches only.
   * It does not kill an entire process tree.  Process.Kill() targets only the
     Process object this script started.  If the site requires killing child
     processes too, assign the child to a Windows Job Object at Start and
     terminate that job -- validate on the exact OS/DOORS build.
   * It does not validate full doors-csv-v1 semantics; the platform does that
     independently.  Import-Csv is used only to count rows for the manifest.
   * It does not heal a crash between inbox publication and local result
     write.  Re-running may hit SNAPSHOT_ID_COLLISION; an operator must inspect
     inbox and outbox and never blindly delete a published bundle.

 DXL template rendering relies on exact regex replacement of the SITE
 CONFIGURATION lines in the reference templates:
   doors/export_llr_csv.dxl        (requirements; has useBaseline/baselineMajor...)
   doors/export_trace_links_csv.dxl (links; CURRENT working versions ONLY)
 If the approved templates change their configuration syntax, update
 Render-Dxl and re-run site acceptance.  A mismatch fails closed.

 LINKS / TRACE_LINKS CAVEAT: the delivered export_trace_links_csv.dxl opens
 CURRENT working module versions only and has no baseline-loading switch.
 Therefore the sample config marks LINKS "baseline_aware": false.  The script
 refuses to place LINKS inside an approved-baseline snapshot until a
 baseline-aware link template is validated on the target and the role is
 marked true.  Working-preview requests may include LINKS.
===============================================================================
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Config,
    [switch]$Once,
    [int]$MaxRequests = 50
)

Set-StrictMode -Version 2.0
$ErrorActionPreference = "Stop"
$script:Utf8NoBom = New-Object System.Text.UTF8Encoding($false)
$script:AgentVersion = "tw-doors-export-agent/0.1.0-template"
$script:LogFile = $null
$script:Cfg = $null
$script:ApprovedBaselines = @{}
$script:Processed = @{}
$script:StatePath = $null

function Get-UtcNow {
    return (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
}

function Write-Log {
    param([string]$Level, [string]$Message)
    $line = "{0} {1} {2}" -f (Get-UtcNow), $Level, $Message
    Write-Output $line
    if ($null -ne $script:LogFile) {
        try { [System.IO.File]::AppendAllText($script:LogFile, $line + "`r`n", $script:Utf8NoBom) } catch { }
    }
}

function Read-JsonFile {
    param([string]$Path)
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { throw "JSON file not found: $Path" }
    $text = [System.IO.File]::ReadAllText($Path, $script:Utf8NoBom)
    return ($text | ConvertFrom-Json)
}

function Write-JsonAtomic {
    param($Object, [string]$Path)
    $json = $Object | ConvertTo-Json -Depth 12
    $dir = Split-Path -Parent $Path
    if (-not (Test-Path -LiteralPath $dir -PathType Container)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
    $tmp = Join-Path $dir ("." + (Split-Path -Leaf $Path) + "." + $PID + "." + [guid]::NewGuid().ToString("N") + ".partial")
    [System.IO.File]::WriteAllText($tmp, $json, $script:Utf8NoBom)
    if (Test-Path -LiteralPath $Path) {
        [System.IO.File]::Replace($tmp, $Path, $null)
    } else {
        [System.IO.File]::Move($tmp, $Path)
    }
}

function Get-Optional {
    param($Object, [string]$Name, $Default)
    $prop = $Object.PSObject.Properties[$Name]
    if ($null -ne $prop) { return $prop.Value }
    return $Default
}

function Get-Sha256HexFile {
    param([string]$Path)
    return (Get-FileHash -Algorithm SHA256 -LiteralPath $Path).Hash.ToLowerInvariant()
}

function Get-Sha256HexString {
    param([string]$Text)
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        $bytes = $sha.ComputeHash([System.Text.Encoding]::UTF8.GetBytes($Text))
        return (($bytes | ForEach-Object { $_.ToString("x2") }) -join "")
    } finally {
        $sha.Dispose()
    }
}

function Save-AgentState {
    $obj = [ordered]@{
        agent_state_schema = "traceweave.doors.sync.agent_state.v1"
        agent_id = [string]$script:Cfg.agent_id
        processed = $script:Processed
    }
    Write-JsonAtomic -Object $obj -Path $script:StatePath
}

function Get-BaselineFromRequest {
    param($Request)
    $mode = [string]$Request.baseline.mode
    if ($mode -eq "pinned-baseline") {
        $label = [string]$Request.baseline.label
        if (-not $script:ApprovedBaselines.ContainsKey($label)) { throw "BASELINE_NOT_AVAILABLE: baseline $label is not approved on the export agent" }
        return @{ Kind = "approved-baseline"; Requested = $label; Resolved = $label; Approved = $true; WorkingPreview = $false; Generation = [int]$script:ApprovedBaselines[$label].generation }
    }
    if ($mode -eq "latest-approved") {
        $bestLabel = $null
        $bestGen = -1
        foreach ($entry in $script:ApprovedBaselines.GetEnumerator()) {
            $g = [int]$entry.Value.generation
            if ($g -gt $bestGen -or ($g -eq $bestGen -and $null -ne $bestLabel -and [string]$entry.Key -gt [string]$bestLabel)) {
                $bestLabel = [string]$entry.Key
                $bestGen = $g
            }
        }
        if ($null -eq $bestLabel) { throw "BASELINE_NOT_AVAILABLE: no approved baseline configured on export agent" }
        return @{ Kind = "approved-baseline"; Requested = "latest-approved"; Resolved = $bestLabel; Approved = $true; WorkingPreview = $false; Generation = [int]$bestGen }
    }
    if ($mode -eq "working-preview") {
        return @{ Kind = "working-preview"; Requested = "CURRENT"; Resolved = "CURRENT"; Approved = $false; WorkingPreview = $true; Generation = $null }
    }
    throw "INVALID_REQUEST: unsupported baseline mode $mode"
}

function Parse-BaselineLabel {
    param([string]$Label)
    $m = [regex]::Match($Label, '^([0-9]+)\.([0-9]+)(?:\(([A-Za-z0-9._-]+)\))?$')
    if (-not $m.Success) { throw "BASELINE_NOT_AVAILABLE: baseline label $Label cannot be parsed as major.minor(suffix)" }
    $suffix = $null
    if ($m.Groups[3].Success) { $suffix = $m.Groups[3].Value }
    return @{ Major = [int]$m.Groups[1].Value; Minor = [int]$m.Groups[2].Value; Suffix = $suffix }
}

function Replace-DxlExactlyOnce {
    param([string]$Text, [string]$Pattern, [string]$Replacement, [string]$What)
    $rx = New-Object System.Text.RegularExpressions.Regex($Pattern, [System.Text.RegularExpressions.RegexOptions]::Multiline)
    $count = $rx.Matches($Text).Count
    if ($count -ne 1) { throw "EXPORT_FAILED: DXL template render expected exactly one match for $What, found $count (template hash/version mismatch?)" }
    return $rx.Replace($Text, $Replacement.Replace('$', '$$'), 1)
}

function Render-Dxl {
    param([string]$TemplatePath, [string]$DestinationPath, $Role, $Baseline, [string]$OutputPath)
    $text = [System.IO.File]::ReadAllText($TemplatePath, $script:Utf8NoBom)
    $outEsc = $OutputPath.Replace('\', '\\').Replace('"', '\"')
    $text = Replace-DxlExactlyOnce -Text $text -Pattern '^string\s+outputPath\s*=\s*"[^"]*"\s*$' -Replacement ('string outputPath = "' + $outEsc + '"') -What "outputPath"
    $renderMode = [string]$Role.render_mode
    if ($renderMode -eq "requirements") {
        $modulePath = [string]$Role.module_path
        if ($modulePath -match '[\r\n"]') { throw "EXPORT_FAILED: role module_path contains characters unsafe for DXL rendering" }
        $moduleEsc = $modulePath.Replace('\', '\\')
        $text = Replace-DxlExactlyOnce -Text $text -Pattern '^string\s+modulePath\s*=\s*"[^"]*"\s*$' -Replacement ('string modulePath = "' + $moduleEsc + '"') -What "modulePath"
        $use = "false"
        $parsed = @{ Major = 0; Minor = 0; Suffix = $null }
        if (-not $Baseline.WorkingPreview) {
            $use = "true"
            $parsed = Parse-BaselineLabel -Label ([string]$Baseline.Resolved)
        }
        $text = Replace-DxlExactlyOnce -Text $text -Pattern '^bool\s+useBaseline\s*=\s*(?:true|false)\s*$' -Replacement ('bool useBaseline = ' + $use) -What "useBaseline"
        $text = Replace-DxlExactlyOnce -Text $text -Pattern '^int\s+baselineMajor\s*=\s*[0-9]+\s*$' -Replacement ('int baselineMajor = ' + [string]$parsed.Major) -What "baselineMajor"
        $text = Replace-DxlExactlyOnce -Text $text -Pattern '^int\s+baselineMinor\s*=\s*[0-9]+\s*$' -Replacement ('int baselineMinor = ' + [string]$parsed.Minor) -What "baselineMinor"
        $suffixLiteral = "null"
        if ($null -ne $parsed.Suffix) { $suffixLiteral = '"' + [string]$parsed.Suffix + '"' }
        $text = Replace-DxlExactlyOnce -Text $text -Pattern '^string\s+baselineSuffix\s*=\s*(?:null|"[^"]*")\s*$' -Replacement ('string baselineSuffix = ' + $suffixLiteral) -What "baselineSuffix"
    } elseif ($renderMode -eq "links") {
        if (-not $Baseline.WorkingPreview) { throw "ROLE_NOT_BASELINE_AWARE: links template opens CURRENT only and cannot be used in an approved-baseline snapshot" }
    } else {
        throw "EXPORT_FAILED: role render_mode '$renderMode' is not supported"
    }
    [System.IO.File]::WriteAllText($DestinationPath, $text, $script:Utf8NoBom)
}

function Invoke-DoorsBatch {
    param([string]$DxlPath, [string]$RoleDir, [int]$TimeoutSeconds)
    # Arguments are passed as a list to ProcessStartInfo.Arguments. No secret is
    # ever placed in this list by the template. doors_extra_args must be
    # non-secret switches only (validated by IT).
    $argList = @("-batch", $DxlPath, "-project", [string]$script:Cfg.doors_project, "-user", [string]$script:Cfg.doors_user)
    $extra = Get-Optional -Object $script:Cfg -Name "doors_extra_args" -Default @()
    foreach ($a in @($extra)) { if ($null -ne $a) { $argList += [string]$a } }
    $quoted = @()
    foreach ($a in $argList) {
        if ($a -match '[\s"]') { $quoted += ('"' + ($a.Replace('"', '\"')) + '"') } else { $quoted += $a }
    }
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = [string]$script:Cfg.doors_exe
    $psi.Arguments = ($quoted -join " ")
    $psi.WorkingDirectory = $RoleDir
    $psi.UseShellExecute = $false
    $psi.CreateNoWindow = $true
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $proc = New-Object System.Diagnostics.Process
    $proc.StartInfo = $psi
    $started = $proc.Start()
    if (-not $started) { throw "EXPORT_FAILED: doors.exe failed to start" }
    $stdoutTask = $proc.StandardOutput.ReadToEndAsync()
    $stderrTask = $proc.StandardError.ReadToEndAsync()
    $finished = $proc.WaitForExit($TimeoutSeconds * 1000)
    if (-not $finished) {
        # Owned process only. Never use Stop-Process -Name doors or taskkill /IM.
        try { $proc.Kill() } catch { Write-Log "WARN" "Kill of owned doors.exe PID $($proc.Id) failed: $($_.Exception.Message)" }
        [void]$proc.WaitForExit(10000)
        return @{ TimedOut = $true; ExitCode = $null; Stdout = ""; Stderr = ""; Pid = $proc.Id }
    }
    $proc.WaitForExit()
    $outText = ""
    $errText = ""
    try { $outText = $stdoutTask.Result } catch { }
    try { $errText = $stderrTask.Result } catch { }
    return @{ TimedOut = $false; ExitCode = $proc.ExitCode; Stdout = $outText; Stderr = $errText; Pid = $proc.Id }
}

function Write-FailureResult {
    param([string]$RequestId, [string]$Status, [string]$Code, [string]$Message)
    if ($Status -ne "timeout") { $Status = "failed" }
    $safeMessage = $Message
    if ($safeMessage.Length -gt 1000) { $safeMessage = $safeMessage.Substring(0, 1000) }
    $obj = [ordered]@{
        result_schema = "traceweave.doors.sync.result.v1"
        request_id = $RequestId
        status = $Status
        code = $Code
        message = $safeMessage
        agent_id = [string]$script:Cfg.agent_id
        finished_at_utc = Get-UtcNow
    }
    $resultPath = Join-Path (Join-Path ([string]$script:Cfg.exchange_root) "outbox\results") ($RequestId + ".json")
    Write-JsonAtomic -Object $obj -Path $resultPath
}

function Export-OneRequest {
    param($Request)
    $reqId = [string]$Request.request_id
    $exchangeRoot = [string]$script:Cfg.exchange_root
    $stagingDir = $null
    try {
        if ([string]$Request.source_system_id -ne [string]$script:Cfg.source_system_id) { throw "SOURCE_SYSTEM_MISMATCH: request source system differs from export agent config" }
        $baseline = Get-BaselineFromRequest -Request $Request
        $capturedAt = Get-UtcNow
        $snapshotId = "snap-" + ($reqId -replace '^req-', '')
        if ($snapshotId.Length -gt 96 -or $snapshotId -notmatch '^[A-Za-z0-9][A-Za-z0-9._-]{2,95}$') {
            $snapshotId = "snap-" + (Get-Sha256HexString -Text $reqId).Substring(0, 32)
        }
        Write-Log "INFO" "request $reqId starting; snapshot=$snapshotId mode=$($baseline.Kind) resolved=$($baseline.Resolved)"
        $progress = [ordered]@{
            progress_schema = "traceweave.doors.sync.progress.v1"
            request_id = $reqId
            status = "running"
            agent_id = [string]$script:Cfg.agent_id
            started_at_utc = $capturedAt
        }
        Write-JsonAtomic -Object $progress -Path (Join-Path $exchangeRoot ("outbox\progress\" + $reqId + ".json"))

        $runRoot = Join-Path ([string]$script:Cfg.work_dir) ("run-" + $reqId + "-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
        New-Item -ItemType Directory -Path $runRoot -Force | Out-Null
        $modules = @()
        $scripts = @()
        $collected = @()
        $timeoutSeconds = [int]$script:Cfg.timeout_seconds
        if ($timeoutSeconds -lt 1) { throw "EXPORT_FAILED: timeout_seconds must be positive" }
        $levels = @($Request.levels)
        if ($levels.Count -lt 1) { throw "EXPORT_FAILED: request has no levels" }
        foreach ($roleNameValue in $levels) {
            $roleName = [string]$roleNameValue
            $roleProp = $script:Cfg.roles.PSObject.Properties[$roleName]
            if ($null -eq $roleProp) { throw "EXPORT_FAILED: role $roleName is not configured on export agent" }
            $role = $roleProp.Value
            $baselineAware = [bool](Get-Optional -Object $role -Name "baseline_aware" -Default $true)
            if (-not $baseline.WorkingPreview -and -not $baselineAware) { throw "ROLE_NOT_BASELINE_AWARE: role $roleName is not baseline-aware and cannot be part of an approved-baseline snapshot" }
            $templatePath = [string]$role.dxl_template
            $templateSha = Get-Sha256HexFile -Path $templatePath
            if ($templateSha -ne ([string]$role.dxl_sha256).ToLowerInvariant()) { throw "EXPORT_FAILED: DXL template hash for role $roleName does not match approved config" }
            $roleDir = Join-Path $runRoot $roleName
            New-Item -ItemType Directory -Path $roleDir -Force | Out-Null
            $finalPath = Join-Path $roleDir ([string]$role.artifact)
            if (Test-Path -LiteralPath $finalPath) { throw "EXPORT_FAILED: fresh run directory already contains final artifact for role $roleName" }
            $dxlCopy = Join-Path $roleDir ("run-" + $roleName + ".dxl")
            Render-Dxl -TemplatePath $templatePath -DestinationPath $dxlCopy -Role $role -Baseline $baseline -OutputPath $finalPath
            $result = Invoke-DoorsBatch -DxlPath $dxlCopy -RoleDir $roleDir -TimeoutSeconds $timeoutSeconds
            $logBase = Join-Path $roleDir "doors-stdout-stderr"
            try { [System.IO.File]::WriteAllText(($logBase + ".stdout.log"), [string]$result.Stdout, $script:Utf8NoBom); [System.IO.File]::WriteAllText(($logBase + ".stderr.log"), [string]$result.Stderr, $script:Utf8NoBom) } catch { }
            if ($result.TimedOut) { throw "EXPORT_TIMEOUT: role $roleName doors.exe PID $($result.Pid) exceeded $timeoutSeconds s and was terminated by owned Process.Kill(); no final artifact accepted" }
            # Exit code alone is NOT trusted (see proposal 01 section 4.3). The
            # final file is the evidence; it must exist in this fresh directory.
            if (-not (Test-Path -LiteralPath $finalPath -PathType Leaf)) { throw "EXPORT_FAILED: role $roleName produced no final artifact (doors.exe exit code $($result.ExitCode))" }
            $item = Get-Item -LiteralPath $finalPath
            $bytes = [int64]$item.Length
            if ($bytes -le 3) { throw "EXPORT_FAILED: role $roleName final artifact is empty or too short ($bytes bytes)" }
            $stream = [System.IO.File]::OpenRead($finalPath)
            try {
                $bom = New-Object byte[] 3
                $read = $stream.Read($bom, 0, 3)
            } finally { $stream.Dispose() }
            if ($read -ne 3 -or $bom[0] -ne 0xEF -or $bom[1] -ne 0xBB -or $bom[2] -ne 0xBF) { throw "EXPORT_FAILED: role $roleName final artifact lacks UTF-8 BOM; refusing to hash/publish" }
            $parsedRows = @(Import-Csv -LiteralPath $finalPath -Encoding UTF8)
            $dataRows = [int64]$parsedRows.Count
            $artifactSha = Get-Sha256HexFile -Path $finalPath
            $rel = "artifacts/" + [string]$role.artifact
            $artifactObj = [ordered]@{
                filename = [string]$role.artifact
                path = $rel
                schema = [string]$role.schema
                bytes = $bytes
                sha256 = $artifactSha
                data_rows = $dataRows
            }
            # Skip counters from the DXL OK line must be carried into the
            # manifest and reconciled; never dropped silently. If the approved
            # template output lacks them, fail closed.
            if ([string]$role.render_mode -eq "requirements") {
                if ($result.Stdout -notmatch 'skippedWithoutId=([0-9]+)') { throw "EXPORT_FAILED: role $roleName DXL stdout lacks skippedWithoutId counter; refusing to omit reconciliation metadata" }
                $artifactObj["skipped_without_id"] = [int64]$Matches[1]
            } elseif ([string]$role.render_mode -eq "links") {
                if ($result.Stdout -notmatch 'skippedMissingEndpointId=([0-9]+)') { throw "EXPORT_FAILED: role $roleName link DXL stdout lacks skippedMissingEndpointId counter" }
                $skipMissingEndpoint = [int64]$Matches[1]
                if ($result.Stdout -notmatch 'skippedUnresolvedTarget=([0-9]+)') { throw "EXPORT_FAILED: role $roleName link DXL stdout lacks skippedUnresolvedTarget counter" }
                $skipUnresolvedTarget = [int64]$Matches[1]
                $artifactObj["skipped_missing_endpoint_id"] = $skipMissingEndpoint
                $artifactObj["skipped_unresolved_target"] = $skipUnresolvedTarget
            }
            $modules += [ordered]@{
                role = $roleName
                module_path = [string]$role.module_path
                module_version = [string]$baseline.Resolved
                artifacts = @($artifactObj)
            }
            $scripts += [ordered]@{ role = $roleName; name = [string]$role.script_name; version = [string]$role.script_version; sha256 = $templateSha }
            $collected += @{ rel = $rel; source = $finalPath; sha256 = $artifactSha; bytes = $bytes }
            Write-Log "INFO" "request $reqId role $roleName exported bytes=$bytes rows=$dataRows sha256=$artifactSha"
        }

        # ---- stage complete bundle in hidden staging dir; manifest LAST ----
        $inboxRoot = Join-Path $exchangeRoot "inbox"
        $stagingRoot = Join-Path $inboxRoot ".staging"
        if (-not (Test-Path -LiteralPath $stagingRoot -PathType Container)) { New-Item -ItemType Directory -Path $stagingRoot -Force | Out-Null }
        $stagingDir = Join-Path $stagingRoot ($snapshotId + "." + [guid]::NewGuid().ToString("N").Substring(0, 8) + ".partial")
        New-Item -ItemType Directory -Path (Join-Path $stagingDir "artifacts") -Force | Out-Null
        foreach ($c in $collected) {
            $dest = Join-Path $stagingDir ([string]$c.rel)
            Copy-Item -LiteralPath ([string]$c.source) -Destination $dest -Force
            if ((Get-Sha256HexFile -Path $dest) -ne [string]$c.sha256) { throw "EXPORT_FAILED: staged copy hash differs from computed artifact hash" }
        }
        $generationValue = $null
        if (-not $baseline.WorkingPreview) { $generationValue = [int]$baseline.Generation }
        $exportMode = "working-preview"
        if (-not $baseline.WorkingPreview) { $exportMode = "baseline" }
        $manifest = [ordered]@{
            manifest_schema = "traceweave.doors.snapshot.v2"
            snapshot_id = $snapshotId
            request_id = $reqId
            captured_at_utc = $capturedAt
            export_mode = $exportMode
            baseline = [ordered]@{
                kind = [string]$baseline.Kind
                requested = [string]$baseline.Requested
                resolved = [string]$baseline.Resolved
                approved = [bool]$baseline.Approved
                generation = $generationValue
            }
            source_system_id = [string]$script:Cfg.source_system_id
            source = [ordered]@{
                product = "IBM Rational DOORS Classic"
                export_host = [string]$env:COMPUTERNAME
                agent_name = "tw-doors-export-agent"
                agent_id = [string]$script:Cfg.agent_id
            }
            agent_version = [string]$script:Cfg.agent_version
            client_version = [string]$script:Cfg.client_version
            scripts = @($scripts)
            modules = @($modules)
        }
        $manifestPath = Join-Path $stagingDir "manifest.json"
        $manifestJson = $manifest | ConvertTo-Json -Depth 12
        # UTF-8 WITHOUT BOM: the Python coordinator rejects a BOM on manifests.
        [System.IO.File]::WriteAllText($manifestPath, $manifestJson, $script:Utf8NoBom)
        $manifestSha = Get-Sha256HexFile -Path $manifestPath
        $target = Join-Path $inboxRoot $snapshotId
        if (Test-Path -LiteralPath $target) {
            # A previous attempt may have published the same immutable snapshot.
            $existingManifest = Join-Path $target "manifest.json"
            if (-not (Test-Path -LiteralPath $existingManifest -PathType Leaf)) { throw "SNAPSHOT_ID_COLLISION: inbox target exists without manifest" }
            if ((Get-Sha256HexFile -Path $existingManifest) -ne $manifestSha) { throw "SNAPSHOT_ID_COLLISION: inbox already has a different snapshot for $snapshotId; operator review required" }
            Write-Log "WARN" "request $reqId snapshot $snapshotId already published with identical manifest; treating as already delivered"
            Remove-Item -LiteralPath $stagingDir -Recurse -Force -ErrorAction SilentlyContinue
            $stagingDir = $null
        } else {
            # Same-volume directory rename publishes the complete bundle atomically.
            [System.IO.Directory]::Move($stagingDir, $target)
            $stagingDir = $null
        }
        $finishedAt = Get-UtcNow
        $resultObj = [ordered]@{
            result_schema = "traceweave.doors.sync.result.v1"
            request_id = $reqId
            status = "exported"
            snapshot_id = $snapshotId
            agent_id = [string]$script:Cfg.agent_id
            captured_at_utc = $capturedAt
            finished_at_utc = $finishedAt
            manifest_sha256 = $manifestSha
            message = $null
        }
        Write-JsonAtomic -Object $resultObj -Path (Join-Path $exchangeRoot ("outbox\results\" + $reqId + ".json"))
        Write-Log "INFO" "request $reqId published snapshot $snapshotId manifest_sha256=$manifestSha"
        return @{ Status = "exported"; SnapshotId = $snapshotId; ManifestSha256 = $manifestSha }
    } catch {
        $message = $_.Exception.Message
        $code = "EXPORT_FAILED"
        $status = "failed"
        if ($message -match '^([A-Z][A-Z0-9_]+):') { $code = $Matches[1] }
        if ($code -eq "EXPORT_TIMEOUT") { $status = "timeout" }
        Write-Log "ERROR" "request $reqId failed code=$code detail=$message"
        Write-FailureResult -RequestId $reqId -Status $status -Code $code -Message $message
        return @{ Status = $status; Code = $code }
    } finally {
        if ($null -ne $stagingDir -and (Test-Path -LiteralPath $stagingDir)) { Remove-Item -LiteralPath $stagingDir -Recurse -Force -ErrorAction SilentlyContinue }
    }
}

function Invoke-AgentCycle {
    $exchangeRoot = [string]$script:Cfg.exchange_root
    $pendingPath = Join-Path $exchangeRoot "queue\pending.json"
    if (-not (Test-Path -LiteralPath $pendingPath -PathType Leaf)) { Write-Log "INFO" "no pending.json yet; nothing to do"; return }
    try { $pending = Read-JsonFile -Path $pendingPath } catch { Write-Log "ERROR" "pending.json unreadable: $($_.Exception.Message)"; return }
    if ([string]$pending.pending_schema -ne "traceweave.doors.sync.pending.v1") { Write-Log "ERROR" "pending.json has unexpected schema"; return }
    $count = 0
    foreach ($request in @($pending.requests)) {
        if ($count -ge $MaxRequests) { break }
        if ($null -eq $request) { continue }
        if ([string]$request.status -ne "queued") { continue }
        $reqId = [string]$request.request_id
        if ($reqId -notmatch '^[A-Za-z0-9][A-Za-z0-9._-]{2,95}$') { Write-Log "ERROR" "ignoring pending entry with unsafe request_id"; continue }
        if ($script:Processed.ContainsKey($reqId)) { continue }
        $existingResult = Join-Path $exchangeRoot ("outbox\results\" + $reqId + ".json")
        if (Test-Path -LiteralPath $existingResult -PathType Leaf) {
            $script:Processed[$reqId] = @{ status = "result_already_exists"; at_utc = Get-UtcNow }
            Save-AgentState
            continue
        }
        $outcome = Export-OneRequest -Request $request
        $record = @{ status = [string]$outcome.Status; at_utc = (Get-UtcNow) }
        if ($outcome.ContainsKey("SnapshotId")) { $record["snapshot_id"] = [string]$outcome.SnapshotId }
        if ($outcome.ContainsKey("Code")) { $record["code"] = [string]$outcome.Code }
        $script:Processed[$reqId] = $record
        Save-AgentState
        $count++
    }
}

try {
    $script:Cfg = Read-JsonFile -Path $Config
    if ([string]$script:Cfg.config_schema -ne "traceweave.doors.export_agent.config.v1") { throw "config_schema must be traceweave.doors.export_agent.config.v1" }
    $exchangeRoot = [string]$script:Cfg.exchange_root
    if (-not (Test-Path -LiteralPath $exchangeRoot -PathType Container)) { throw "exchange_root directory does not exist: $exchangeRoot" }
    $logDir = [string]$script:Cfg.log_dir
    if (-not (Test-Path -LiteralPath $logDir -PathType Container)) { New-Item -ItemType Directory -Path $logDir -Force | Out-Null }
    $script:LogFile = Join-Path $logDir ("agent-" + (Get-Date).ToUniversalTime().ToString("yyyyMMdd") + ".log")
    $stateDir = [string]$script:Cfg.state_dir
    if (-not (Test-Path -LiteralPath $stateDir -PathType Container)) { New-Item -ItemType Directory -Path $stateDir -Force | Out-Null }
    $script:StatePath = Join-Path $stateDir "processed.json"
    if (Test-Path -LiteralPath $script:StatePath -PathType Leaf) {
        $saved = Read-JsonFile -Path $script:StatePath
        if ([string]$saved.agent_state_schema -ne "traceweave.doors.sync.agent_state.v1") { throw "local agent state has unexpected schema; refusing to reset it" }
        foreach ($p in $saved.processed.PSObject.Properties) {
            $script:Processed[$p.Name] = @{ status = [string]$p.Value.status; at_utc = [string]$p.Value.at_utc }
        }
    }
    foreach ($p in $script:Cfg.approved_baselines.PSObject.Properties) {
        if ($p.Name -eq "CURRENT") { throw "CURRENT must never be listed in approved_baselines" }
        $script:ApprovedBaselines[$p.Name] = @{ generation = [int]$p.Value.generation }
    }
    Write-Log "INFO" "TEMPLATE_UNVERIFIED export agent starting agent_version=$script:AgentVersion once=$Once"
    if ($Once) {
        Invoke-AgentCycle
    } else {
        $sleepSeconds = [int]$script:Cfg.poll_interval_seconds
        if ($sleepSeconds -lt 1) { $sleepSeconds = 5 }
        while ($true) {
            Invoke-AgentCycle
            Start-Sleep -Seconds $sleepSeconds
        }
    }
    exit 0
} catch {
    Write-Log "FATAL" "TEMPLATE_UNVERIFIED agent aborted: $($_.Exception.Message)"
    exit 1
}
