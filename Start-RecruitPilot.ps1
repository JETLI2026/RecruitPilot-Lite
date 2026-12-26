param([switch]$InstallMissing,[ValidateSet('check','new','existing')][string]$Mode='check',[ValidateSet('start','continue','login','profile-status')][string]$Stage='start',[string]$ProtectedRoot='', [string]$Workspace='', [switch]$ConfirmNewAccount,[string]$PythonPath='')
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
function Refresh-Path {
  $env:Path=(((@($env:Path,[Environment]::GetEnvironmentVariable('Path','Machine'),[Environment]::GetEnvironmentVariable('Path','User')) -join ';') -split ';' | Where-Object {$_} | Select-Object -Unique) -join ';')
}
function Find-Exe([string]$name,[string[]]$paths) {
  $c=Get-Command $name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
  if($c -and $c.Source -notmatch '\\WindowsApps\\python(\d*)\.exe$'){return $c.Source}
  foreach($p in $paths){if($p -and (Test-Path -LiteralPath $p -PathType Leaf)){return $p}}
  return $null
}
function Get-Bash {
  foreach($p in @("$env:ProgramFiles\Git\bin\bash.exe","$env:LOCALAPPDATA\Programs\Git\bin\bash.exe")){
    if(Test-Path -LiteralPath $p -PathType Leaf){return $p}
  }
  $b=Find-Exe 'bash.exe' @()
  if($b){$u=Version-Of $b @('-c','uname -s');if($u -match 'MINGW|MSYS|CYGWIN'){return $b}}
  return $null
}
function Version-Of($exe,$arguments) {
  if(!$exe){return ''}
  try{$v=& $exe @arguments 2>&1;if($LASTEXITCODE -eq 0){return ($v -join ' ')}}
  catch{}
  return ''
}
function Detect {
  Refresh-Path
  $script:n=Find-Exe 'node.exe' @("$env:ProgramFiles\nodejs\node.exe","$env:LOCALAPPDATA\Programs\nodejs\node.exe")
  if($script:n){$env:Path=(Split-Path -Parent $script:n)+';'+$env:Path}
  $script:b=Get-Bash
  $script:p=if($PythonPath){$PythonPath}else{Find-Exe 'python.exe' @("$env:LOCALAPPDATA\Programs\Python\Python312\python.exe","$env:ProgramFiles\Python312\python.exe")}
  $script:pyArgs=@()
  if(!(Version-Of $script:p @('--version'))){$script:p=Find-Exe 'py.exe' @();$script:pyArgs=@('-3')}
  $script:pv=Version-Of $script:p ($script:pyArgs+@('--version'))
  $script:nv=Version-Of $script:n @('--version')
  $script:npm=Find-Exe 'npm.cmd' @()
  if($script:npm){
    $prefix=Version-Of $script:npm @('prefix','-g')
    if($prefix -and (Test-Path -LiteralPath $prefix -PathType Container)){$env:Path=$prefix+';'+$env:Path}
  }
  $script:boss=Find-Exe 'boss.cmd' @()
  $script:bossInBash=Version-Of $script:b @('-c','command -v boss')
}
function Install-Package([string]$id,[string]$version='') {
  $w=Find-Exe 'winget.exe' @("$env:LOCALAPPDATA\Microsoft\WindowsApps\winget.exe")
  if(!$w){throw 'winget unavailable; ask HR/IT to install missing dependency.'}
  $args=@('install','--id',$id,'--exact','--source','winget','--accept-source-agreements','--accept-package-agreements','--disable-interactivity')
  if($version){$args+=@('--version',$version)}
  & $w @args
  if($LASTEXITCODE -ne 0){throw "Installation failed: $id (exit $LASTEXITCODE)"}
  Detect
}
try {
  Detect
  $missing=@()
  if(!$pv){$missing+='Python 3.12'}
  elseif($pv -notmatch 'Python 3\.(1[0-9]|[2-9][0-9])\.'){throw "Existing Python incompatible: $pv. No automatic replacement."}
  if(!$b){$missing+='Git Bash'}
  if(!$nv){$missing+='Node.js 24'}
  elseif($nv -notmatch '^v24\.'){throw "Existing Node incompatible: $nv. No automatic replacement."}
  if(!$boss -and !$bossInBash){$missing+='@viyzhu/boss-cli-fork@0.8.13'}
  if($missing.Count){
    Write-Output ('MISSING_DEPENDENCIES: '+($missing -join ', '))
    if(!$InstallMissing){Write-Output 'STATUS=NEED_INSTALL_APPROVAL';exit 10}
    if(!$pv){Install-Package 'Python.Python.3.12'}
    if(!$b){Install-Package 'Git.Git'}
    if(!$nv){
      $w=Find-Exe 'winget.exe' @("$env:LOCALAPPDATA\Microsoft\WindowsApps\winget.exe")
      if(!$w){throw 'winget unavailable'}
      $vs=& $w show --id OpenJS.NodeJS.LTS --exact --source winget --versions --accept-source-agreements
      if($LASTEXITCODE -ne 0){throw 'Cannot query Node 24 package versions'}
      $v=$vs | ForEach-Object { "$_".Trim() } | Where-Object {$_ -match '^24\.\d+\.\d+$'} | Sort-Object {[version]$_} -Descending | Select-Object -First 1
      if(!$v){throw 'No Node 24 in winget; do not install another major'}
      Install-Package 'OpenJS.NodeJS.LTS' $v
    }
    if(!$pv -or !$b -or $nv -notmatch '^v24\.' -or !$npm){throw 'Installed dependency not visible. Open a new shell; no repeated install.'}
    if(!$boss -and !$bossInBash){
      & $npm install -g '@viyzhu/boss-cli-fork@0.8.13'
      if($LASTEXITCODE -ne 0){throw 'VIY CLI installation failed'}
      Detect
    }
  }
  if(!$pv -or !$b -or $nv -notmatch '^v24\.' -or !$npm){throw 'Dependency check failed.'}
  $bv=Version-Of $b @('-c','boss version')
  if($bv -notmatch '@viyzhu/boss-cli-fork 0\.8\.13(?:\s|$)'){throw "Existing CLI incompatible or unavailable: $bv. No automatic replacement."}
  & $p @pyArgs -B (Join-Path $PSScriptRoot 'setup.py') --check --bash $b
  if($LASTEXITCODE -ne 0){throw 'Packaged dependency check failed'}
  Write-Output 'STATUS=READY' "PYTHON=$p" ('PYTHON_ARGS='+($pyArgs -join ' ')) "BASH=$b" "NODE=$n" 'CLI=@viyzhu/boss-cli-fork 0.8.13'
  if($Mode -ne 'check'){
    $a=@('-B',(Join-Path $PSScriptRoot 'onboard.py'),'--mode',$Mode,'--stage',$Stage,'--bash',$b)
    if($ProtectedRoot){$a+=@('--protected-root',$ProtectedRoot)}
    if($Workspace){$a+=@('--workspace',$Workspace)}
    if($ConfirmNewAccount){$a+='--confirm-new-account'}
    & $p @pyArgs @a
    exit $LASTEXITCODE
  }
  exit 0
} catch {Write-Output 'STATUS=BLOCKED' $_.Exception.Message;exit 20}
