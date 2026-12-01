# PRD 04 — Windows app (.exe)

Status: **built (1 Dec 2026)**.

- PyInstaller one-folder app (`packaging/visionai.spec`): `VisionAI.exe` starts the server on a
  free port (12000+), opens the browser, console window shows the address and data folder.
- ffmpeg/ffprobe bundled in `VisionAI/ffmpeg/` (gyan.dev release essentials, with licence).
- Data in `%LOCALAPPDATA%\VisionAI` (survives updates); optional `config.yaml` there.
- GitHub Actions (`.github/workflows/windows-app.yml`) on Windows: full test suite, build,
  `--self-check`, end-to-end smoke test (`packaging/smoke_test.py`: index, offline speech +
  visual models, search, story score, plan, timeline, MP4, CapCut, XML, thumbnails), zip
  artifact; tags `v*` attach it to a Release. Free for public repositories.
- Size: ~580 MB unpacked (AI/video libraries). Not code-signed (SmartScreen warning).
