# Development

Use Python 3.10+ and the standard library. Run the suite from the repository root.

```sh
python -m unittest discover -s tests -p 'test_*.py'
```

Tests use temporary archives, synthetic subtitles and controlled downloader responses. Keep manual experiments separate from personal archives by passing `--project` with a temporary directory. Check that a second run reuses the same Markdown and audio paths, preserves manual edits and creates no additional transcript files. Single and batch runs should agree on video identity, including Bilibili parts.

For real speech integration, set `VIDEO_TRANSCRIPT_TEST_AUDIO` to the authorized 11-second JFK WAV sample used by CI and `VIDEO_TRANSCRIPT_MODEL` to a valid English-capable GGML model. Provide FFmpeg and whisper-cli. With ffprobe installed, the test also checks offline regeneration from an archived M4A after removing its Markdown file in the temporary directory.

The offline CI matrix targets macOS, Linux and Windows. The speech integration jobs target macOS and Linux. Keep personal media, transcripts, credentials, cookies and models out of commits.
