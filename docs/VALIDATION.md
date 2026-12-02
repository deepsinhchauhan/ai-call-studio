# Validation

```powershell
./scripts/test.ps1
```

The suite runs Python backend/bridge tests, isolated MySQL migration/lifecycle checks, JavaScript state tests and Chrome browser tests. Browser layouts cover 320, 390, 768, 1024, 1440 and 1920px. Test credentials and data are fictional; provider and telephony calls are mocked in automated tests.

Endpoint tests cover online, offline, busy, unknown and unconfigured states. Browser checks verify automatic transitions without losing conversation selection or unsaved settings. A failed status check clears stale online state. Publishing and deploying source do not prove physical phone-call behavior: verify actual caller ID, audio, summary and hangup separately with consent.

Use Python 3.12 for the audio bridge. Provider availability, credentials, rate limits and capacity must be checked in the owner's environment. No private operational reports, server details, call data or production fingerprints are included here.
