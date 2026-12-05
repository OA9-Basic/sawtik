$ErrorActionPreference = "Continue"
$m = "D:\fasttts\models"
New-Item -ItemType Directory -Force -Path $m | Out-Null

$files = @(
  @{repo="handy-computer/cohere-transcribe-arabic-07-2026-gguf"; name="cohere-transcribe-arabic-07-2026-Q5_K_M.gguf"},
  @{repo="handy-computer/nemotron-3.5-asr-streaming-0.6b-gguf"; name="nemotron-3.5-asr-streaming-0.6b-Q8_0.gguf"},
  @{repo="handy-computer/whisper-large-v3-turbo-gguf"; name="whisper-large-v3-turbo-Q5_K_M.gguf"},
  @{repo="handy-computer/qwen3-asr-1.7b-gguf"; name="Qwen3-ASR-1.7B-Q5_K_M.gguf"},
  @{repo="handy-computer/silero-vad-v6.2-gguf"; name="silero-vad-v6.2-F32.gguf"}
)

$jobs = foreach ($f in $files) {
  $out = Join-Path $m $f.name
  if ((Test-Path $out) -and ((Get-Item $out).Length -gt 100000)) { Write-Host "skip $($f.name)"; continue }
  $url = "https://huggingface.co/$($f.repo)/resolve/main/$($f.name)"
  Start-Job -ScriptBlock {
    param($url, $out)
    $tmp = "$out.part"
    & curl.exe -sL --retry 5 --retry-delay 2 -o $tmp $url
    if ((Test-Path $tmp) -and ((Get-Item $tmp).Length -gt 100000)) { Move-Item -Force $tmp $out }
    Write-Output "done $out"
  } -ArgumentList $url, $out
}
$jobs | Wait-Job | Receive-Job
$jobs | Remove-Job
Write-Host "ALL DOWNLOADS DONE"
