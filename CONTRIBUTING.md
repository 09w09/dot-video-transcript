# Development

Python 3.10+ standard library. Use the same scripts on all three systems. Run from repository root:

```
python -m unittest discover -s tests -p 'test_*.py'
```

The suite uses isolated temporary directories, synthetic subtitle files, and controlled downloader responses. Real audio integration is optional: set VIDEO_TRANSCRIPT_TEST_AUDIO to an authorized WAV sample and VIDEO_TRANSCRIPT_MODEL to a valid GGML model; ensure FFmpeg and whisper-cli are available via PATH or documented executable overrides. No online media download occurs in automatic tests. GitHub Actions uses native macOS and Linux runners; Windows remains supported by design but testing is deferred. Platform claims must distinguish configured CI from observed green results. Never commit personal media, browser cookies, credentials, models, or transcripts. Local model execution does not require any transcription API.
