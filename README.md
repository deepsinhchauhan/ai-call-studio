# Call Studio

An AI calling workspace with a responsive dashboard, FastAPI backend, MySQL call history, Gemini Live bridge and Asterisk integration.

## Features

- Latest calls first, with searchable history, full supplied caller numbers and contact names.
- Live transcripts, conversation summaries and text export.
- Outgoing calls with a purpose and per-call AI instructions.
- Manual hangup and configurable automatic termination.
- Asterisk endpoint connection indicator that updates automatically.
- Accessible password visibility, responsive navigation and settings return flow.
- Separate fictional-data demo at `/demo.html`; it cannot contact the API or place calls.

Contact names require supplied metadata. This project does not synchronize Android contacts or include the third-party Android gateway's source. Endpoint status reflects Asterisk's device state; silent network-loss detection depends on the SIP registration/reachability configuration.

## Local development

Use Windows, Python 3.12, Node.js, Chrome and MySQL Server 8.x binaries:

```powershell
./scripts/dev.ps1 -Setup
```

This creates a separate environment and local database, then serves the dashboard at `http://127.0.0.1:8765`. Local credentials are generated in ignored `.env.local`. Production gateway access is disabled locally by default. Python 3.12 is required because the current audio bridge uses `audioop`.

```powershell
./scripts/test.ps1
./scripts/deploy.ps1 -Mode Plan
```

Tests cover the backend, isolated MySQL migration, call control, state ordering and browser interactions across phone, tablet and desktop widths. No real calls are placed by the automated suite.

## Deployment

See [deployment instructions](docs/DEPLOYMENT.md). Supply your own ignored `deploy.local.json`; the public repository contains only an example. Deployment requires a reviewed baseline, an explicit release, backups, idle-call checks and health verification. The legacy `setup.sh` and `patch_bridge.py` are retained for reference; do not rerun them over a working installation.

## Privacy

Never commit environment files, private keys, credentials, call records, transcripts, recordings, exports, database dumps, backups or operational reports. This public repository starts with a sanitized snapshot; private local development history was not published. Demo conversations and test fixtures are fictional. The browser holds its dashboard credential in memory, and the API and internal bridge use separate credentials.

AI transcripts and summaries can be incomplete. Obtain caller consent and set appropriate retention practices. The current disclosure prompt is not a technical consent gate: audio may reach the provider before spoken consent. Transcript retries are in memory, and no audio recordings are stored by this app.

- [Development](docs/DEVELOPMENT.md)
- [Deployment](docs/DEPLOYMENT.md)
- [Validation](docs/VALIDATION.md)
- [UI design](docs/DESIGN.md)

The self-hosted IBM Plex Sans font includes its OFL license in `web/out/fonts/OFL.txt`.
