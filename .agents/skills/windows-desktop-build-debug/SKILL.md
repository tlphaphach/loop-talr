---
name: windows-desktop-build-debug
description: >-
  Build, smoke-test, and debug the frozen Windows LoopTalr desktop bundle
  (dist/LoopTalr/LoopTalr.exe). Use when rebuilding LoopTalr.exe via PyInstaller,
  verifying --smoke-test on Windows, diagnosing runtime trace_ids in looptalr.log,
  or troubleshooting Windows-specific FFmpeg/STT packaging issues.
---

# Windows Desktop Build & Debug Runbook

## 1. Diagnose Runtime Errors via `looptalr.log`

Always look up the exact `Diagnostic ID` (`trace_id`) before changing code:

```powershell
Select-String -Path "$env:LOCALAPPDATA\LoopTalr\logs\looptalr.log" -Pattern "<TRACE_ID>" -Context 2,35
```

## 2. Rebuild `dist\LoopTalr\LoopTalr.exe`

1. **Check for locked `LoopTalr.exe`**: A running instance locks `_internal\clr_loader\ffi\dlls\amd64\ClrLoader.dll` and fails PyInstaller's `COLLECT` step with `WinError 5: Access is denied`.
   ```powershell
   Get-Process -Name "LoopTalr" -ErrorAction SilentlyContinue | Select-Object Id, ProcessName, Path
   ```
   Ask the user (or stop it with their confirmation) before rebuilding:
   ```powershell
   Stop-Process -Name "LoopTalr" -Force -ErrorAction SilentlyContinue
   ```
2. **Run the build script**:
   - Full build (frontend + PyInstaller + portable ZIP): `.\packaging\build_windows.ps1`
   - Backend/packaging-only rebuild (when `frontend\dist` is already up to date): `.\packaging\build_windows.ps1 -SkipFrontendBuild`

## 3. Smoke-Test the GUI-Subsystem Executable

Because `LoopTalr.exe` is built with `console=False`, invoking it directly in PowerShell detaches immediately and leaves `$LASTEXITCODE` empty. Always use `Start-Process -Wait -PassThru`:

```powershell
$p = Start-Process -FilePath ".\dist\LoopTalr\LoopTalr.exe" -ArgumentList "--smoke-test" -Wait -PassThru
Write-Host "SMOKE_TEST_EXIT_CODE=$($p.ExitCode)"
exit $p.ExitCode
```

Also verify critical bundled data files exist when relevant:
- `dist\LoopTalr\_internal\assets\icon.ico`
- `dist\LoopTalr\_internal\faster_whisper\assets\silero_vad_v6.onnx`
- `dist\LoopTalr\_internal\piper_tts\espeak-ng-data\`
- `dist\LoopTalr\_internal\vieneu\assets\voices_v3_turbo.json`

## 4. Known Windows Guardrails

- **FFmpeg Subprocess Pipes**: Never leave `stderr=subprocess.PIPE` unread while iterating `stdout` (`-progress pipe:1`); Windows' 4 KB pipe buffer will deadlock. Always drain `stderr` in a daemon thread and pass `creationflags=subprocess.CREATE_NO_WINDOW`.
- **`faster-whisper` Audio Input**: Do not pass raw file paths to `WhisperModel.transcribe()` (PyAV v16+ removed `metadata_errors` in `av.open`). Always normalize to 16 kHz mono PCM16 WAV via FFmpeg and pass a 1D `numpy.float32` array.
