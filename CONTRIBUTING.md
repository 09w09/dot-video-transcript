# Development

Python 3.10+, standard library. From the repository root:

```sh
python -m unittest discover -s tests -p 'test_*.py'
```

Tests use isolated directories, synthetic subtitle fixtures, and controlled downloader responses. For real audio integration, set VIDEO_TRANSCRIPT_TEST_AUDIO and VIDEO_TRANSCRIPT_MODEL to an authorized WAV and valid GGML model, and provide FFmpeg and whisper-cli. CI runs on macOS and Linux. Windows runtime testing is pending.

Do not commit personal media, transcripts, credentials, cookies or models.
