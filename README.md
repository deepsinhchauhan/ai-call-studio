# AI Call Studio

A calling workspace for reviewing conversations, configuring an AI assistant and managing calls through an existing SIP gateway. Built with FastAPI, MySQL, Gemini Live and Asterisk, with a lightweight dashboard that requires no frontend build for deployment.

AI Call Studio brings caller metadata, live transcripts, summaries and call controls into one interface. The phone gateway remains a separate dependency; this repository contains the application and its integration code.

Configurable routing and fallback adapters are included. See [hybrid architecture and remaining validation limits](#hybrid-architecture-work-in-progress). The default for calls and summaries is Gemini 3.8 Live; other supported models can be selected explicitly.

## Contents

- [Capabilities](#capabilities)
- [Architecture](#architecture)
- [Hybrid architecture: work in progress](#hybrid-architecture-work-in-progress)
- [Call flows](#call-flows)
- [Quick start](#quick-start)
- [Using the dashboard](#using-the-dashboard)
- [Configuration](#configuration)
- [Reusable call templates](#reusable-call-templates)
- [API boundaries](#api-boundaries)
- [Testing](#testing)
- [Deployment and rollback](#deployment-and-rollback)
- [Repository layout](#repository-layout)
- [Security and data handling](#security-and-data-handling)
- [Limitations](#limitations)
- [Troubleshooting](#troubleshooting)

## Capabilities

| Area | Behavior |
| --- | --- |
| Call history | Newest-first ordering, automatic initial selection, search and direction filters. Manual selection survives background updates. |
| Caller identity | Displays complete supplied phone numbers and contact names. Withheld or missing identity remains unknown. |
| Live conversations | Caller and assistant transcripts, elapsed time and call-specific controls. |
| Conversation review | Summary, transcript and details tabs, summary retry and text export. |
| Outgoing calls | Recipient number, optional contact name and a required saved call template. |
| Call templates | Reusable HR, sales and custom instructions; changing fields, editing, duplication and confirmed deletion. |
| Call termination | Dashboard hangup, assistant-requested completion, consent refusal and an Asterisk duration limit. Silence detection is optional. |
| Gateway status | **Phone connected** / **Phone offline**, based on the fixed Asterisk endpoint. Failed checks show an unavailable state. |
| Agent settings | Language, system instructions and greeting preview. A successful save returns to the originating view. |
| Responsive UI | Desktop list/detail view, mobile navigation drawer and a single-pane conversation flow. |
| Safe demo | Fictional calls and simulated controls on a separate page; no API connection or real dialing. |

## Architecture

### Current implementation

![Current AI Call Studio call path: Voice SIP Agent to Asterisk and AudioSocket, through Gemini 3.8 Live, with a unified FastAPI and MySQL dashboard.](docs/diagrams/current-architecture.svg)

The current release uses the Gemini live bridge directly. Summary requests run separately after a call ends.

<details>
<summary>Technical component diagram</summary>

```mermaid
flowchart LR
    Browser[Dashboard] -->|Authenticated HTTP| API[FastAPI]
    API --> DB[(MySQL)]
    API -->|Restricted AMI| PBX[Asterisk]
    Phone[External SIP gateway] <-->|SIP / SRTP| PBX
    PBX <-->|AudioSocket| Bridge[Python audio bridge]
    PBX -->|Metadata AGI| API
    Bridge -->|Internal authenticated events| API
    Bridge <-->|Realtime audio| Live[Gemini Live]
    API -->|Completed transcript| Summary[Gemini summary model]
```

</details>

The backend owns application records and per-call instructions. Asterisk owns SIP routing and channel lifecycle. The bridge converts telephone audio for the live model and delivers transcript events to the backend. A correlated session UUID connects metadata, audio and dashboard controls to the same call.

The frontend is plain HTML, CSS and JavaScript. Node.js is used for tests; production serves the static files directly from FastAPI.

### Hybrid architecture: work in progress

![Hybrid architecture work in progress: a shared call input feeds an intelligent router, with Gemini 3.8 Live as the primary engine and a self-hosted STT, LLM and TTS fallback, both connected to AI Call Studio. Routing adapters are included in source; complete local fallback acceptance is still work in progress.](docs/diagrams/hybrid-architecture.svg)

**Work in progress.** Routing adapters, provider configuration and the local speech pipeline are included in this source. Gemini Live remains the preferred call path. Complete real-call fallback acceptance and fully offline reasoning remain unverified; configure and test an available reasoning provider before relying on fallback.

| Block | Intended responsibility |
| --- | --- |
| Shared call input | Keep the Voice SIP Agent → Asterisk → AudioSocket entry path. |
| Intelligent AI engine router | Monitor engine health, preserve conversation context and select an available engine. |
| Primary engine | Use Gemini 3.8 Live for native speech-to-speech interaction. |
| Local fallback | Explore Indic Lekhan INT8 STT → a local conversational LLM → Indic Tiny TTS for local inference without an external AI API. |
| Unified AI Call Studio | Keep transcripts, history, summaries and controls behind a common application interface. |

The local model names identify the integration targets for this work. Model/runtime compatibility, conversation recovery and summary handling during failover require validation for each deployment. The preserved legacy bridge in `fallback/` is not this self-hosted fallback.

The diagrams are editable SVGs with no external assets. Regenerate them with `python scripts/render_architecture.py`.

### Call lifecycle

1. An incoming SIP call or dashboard origination creates a correlated call session.
2. The metadata AGI supplies available caller identity and channel information.
3. The audio bridge loads the assistant configuration and any per-call instructions.
4. Transcript events arrive while the conversation is active.
5. Hangup finalizes the call, after which the backend attempts summary generation.

Provider failures are represented as failed or unavailable states. A successful HTTP health check does not prove that a real cellular call, audio path or summary request will succeed.

## Call flows

### Incoming call

The gateway supplies the call; Asterisk registers its identity before connecting the audio bridge. The same session UUID is used for metadata, transcript events and finalization.

<details>
<summary>Detailed incoming-call sequence</summary>

```mermaid
sequenceDiagram
    autonumber
    participant Phone as Phone SIP gateway
    participant PBX as Asterisk and metadata AGI
    participant API as FastAPI
    participant Bridge as Audio bridge
    participant AI as Gemini APIs

    Phone->>PBX: Incoming SIP call with available caller identity
    PBX->>API: Register metadata and correlated session UUID
    API-->>PBX: Accept metadata registration
    PBX->>Bridge: Open AudioSocket with session UUID
    Bridge->>API: Start session and load saved instructions
    API-->>Bridge: Greeting, language and assistant instructions
    loop While the call is active
        Phone->>PBX: Caller audio
        PBX->>Bridge: Telephone audio frames
        Bridge->>AI: Resampled realtime audio
        AI-->>Bridge: Assistant audio and transcription
        Bridge-->>PBX: Telephone audio frames
        PBX-->>Phone: Assistant audio
        Bridge->>API: Ordered transcript events
    end
    Note over Phone,Bridge: Caller hangup or the termination flow ends the session
    Bridge->>API: Finalize call and flush pending transcript events
    API->>AI: Request a summary of the completed transcript
    AI-->>API: Summary result or provider error
    Note over API: Persist summary or mark summary generation failed
```

</details>

Audio frames and metadata take different paths. The bridge performs format conversion; the backend stores records and requests the summary. AI disclosure is prompt-driven, not a pre-provider consent gate.

### Outgoing call

The dashboard submits the recipient, selected template and per-call values to the backend. The backend resolves the saved instructions before starting the call. Only the backend talks to AMI; the browser never receives AMI credentials.

<details>
<summary>Detailed outgoing-call sequence</summary>

```mermaid
sequenceDiagram
    autonumber
    participant UI as Dashboard
    participant API as FastAPI
    participant DB as MySQL
    participant PBX as Asterisk
    participant Phone as Phone SIP gateway
    participant Bridge as Audio bridge

    UI->>API: Submit recipient, template and per-call values
    API->>API: Authenticate and validate destination
    API->>DB: Load saved template
    API->>API: Check revision and resolve instructions
    API->>DB: Reserve call and store per-call instructions
    Note over API,DB: Reject overlapping call attempts
    API->>PBX: AMI Originate with correlated session UUID
    API-->>UI: Return requested call ID
    PBX->>Phone: SIP call using X-VSA-Dial
    alt Gateway answers
        PBX->>API: Register channel metadata through AGI
        PBX->>Bridge: Open AudioSocket with the same UUID
        Bridge->>API: Load this session's instructions
        API-->>Bridge: Per-call objective and assistant configuration
        Note over Phone,Bridge: Realtime conversation<br/>uses the shared media flow
        loop Dashboard polling
            UI->>API: Read call state and transcript
            API-->>UI: Updated conversation
        end
    else Busy, unanswered or unavailable
        PBX->>API: Report attempt completion through AGI
        API->>DB: Finalize attempt with a reason
    end
```

</details>

A queued request is not a confirmed answered call. Busy, unanswered and gateway failures remain visible as call outcomes.

## Quick start

### Prerequisites

The supplied local development scripts target **Windows PowerShell**:

- Python **3.12**; the current audio bridge depends on `audioop`.
- Git and Node.js for source management and frontend tests.
- Installed MySQL Server 8.x binaries.
- Chrome, or another Chromium browser configured for Playwright.

Linux is the runtime target for Asterisk and the production services. A real call additionally requires a working SIP gateway, reviewed Asterisk configuration and valid Gemini credentials with access to the configured models.

### Start locally

```powershell
git clone https://github.com/deepsinhchauhan/ai-call-studio.git
cd ai-call-studio
./scripts/dev.ps1 -Setup
```

The setup creates a Windows virtual environment, installs dependencies and starts an isolated MySQL instance on `127.0.0.1:13307`. It uses an ignored local data directory and does not modify the installed MySQL Windows service.

Open **http://127.0.0.1:8765**. Sign in using `ADMIN_PASSWORD` from the generated, ignored `.env.local` file. The local configuration uses separate random credentials and does not enable real gateway calls by default.

For later runs:

```powershell
./scripts/dev.ps1
```

Stop the API with Ctrl+C in its terminal. Stop only the isolated local database with:

```powershell
./scripts/dev.ps1 -StopDatabase
```

### Explore the demo

Open **http://127.0.0.1:8765/demo.html** or choose **Explore with sample calls** on the sign-in page. No password is needed.

The demo reuses the application views with fictional conversations held in tab memory. You can explore summaries, transcripts, settings, sample live calls and outgoing-call simulations. Reset or reload restores the samples. Its page policy blocks API connections, and exported sample conversations are labeled fictional.

## Using the dashboard

### Overview and history

The overview provides recent-call statistics and conversations. Open **Call history**, select a call, then switch between **Summary**, **Transcript** and **Details**. Search by supplied name, number or summary. On mobile, open the menu to navigate and use the conversation back control to return to the list.

Historical calls cannot acquire phone numbers or contact names that were never captured. Name display uses supplied metadata or an explicitly entered outgoing recipient name; it is not Android contact synchronization.

### Phone connection status

The header reads the `android-gw` endpoint state through the existing restricted AMI connection. It refreshes approximately every **1.5 seconds** while signed in, independently of conversation polling and unsaved settings.

- **Phone connected:** Asterisk reports a connected endpoint, including one currently in use.
- **Phone offline:** Asterisk reports the endpoint unavailable.
- **Status unavailable:** The check failed or the device state cannot be verified.
- **Not configured:** The application has no configured AMI credentials.

<details>
<summary>Technical endpoint-status decision flow</summary>

```mermaid
flowchart TD
    Poll["Dashboard checks every 1.5 seconds"] --> Auth["Authenticated GET /api/gateway"]
    Auth --> Configured{"AMI configured?"}
    Configured -->|No| NotConfigured["Not configured"]
    Configured -->|Yes| ReadState["Read fixed gateway DEVICE_STATE"]
    ReadState --> Outcome{"Asterisk result"}
    Outcome -->|Connected or in use| Connected["Phone connected"]
    Outcome -->|UNAVAILABLE| Offline["Phone offline"]
    Outcome -->|Unknown state or failed check| Unknown["Status unavailable"]
    Auth -.->|Request fails or times out| Unknown
```

</details>

The indicator reflects Asterisk's view of the endpoint. Silent network-loss detection depends on SIP contact expiry and reachability settings; it is not a zero-latency cellular coverage test. The demo uses a separate **Demo endpoint** label.

### Start and end a call

When origination is configured, choose **New Call**, enter the recipient phone number and optional name, then select a saved template. Start call is enabled only after a template is selected. If the library is empty, use **+ New template** to create the instructions first. See [Reusable call templates](#reusable-call-templates) for the complete workflow.

The supplied outgoing route expects a ten-digit domestic destination. The default normalization country code is `91`; review both normalization and dialplan behavior before adapting this to another numbering plan.

Use **End call** for an eligible active or dialing session. Hangup targets the correlated call, not unrelated Asterisk channels. The assistant's completion flow attempts one farewell and drains queued audio before termination. The supplied dialplan retains a five-minute fallback limit.

## Configuration

Use `.env.example` as a reference. Local development uses generated `.env.local`; production uses its own environment and protected integration files. Never replace an existing production environment with the example or local development credentials.

| Setting | Purpose |
| --- | --- |
| `ADMIN_PASSWORD` | Dashboard/API Bearer credential, held in browser memory after sign-in. |
| `ENGINE_TOKEN` | Separate credential for bridge and metadata events. |
| `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD`, `DB_NAME` | MySQL connection settings. |
| `GEMINI_API_KEY` | Provider credential used on the server. |
| `SUMMARY_MODEL` | Summary Live model; defaults to `gemini-3.8-live` and is configurable in Agent settings. |
| `DEFAULT_COUNTRY_CODE` | Conservative phone-number normalization; defaults to `91`. |
| `AMI_USERNAME`, `AMI_PASSWORD`, `AMI_PORT` | Restricted local Asterisk management connection. |
| `SILENCE_WARNING_SECONDS`, `SILENCE_HANGUP_SECONDS` | Optional silence warning/termination thresholds; disabled by default. |
| `SILENCE_RMS_THRESHOLD` | Audio threshold used by optional silence detection. |
| `CALL_STUDIO_ENV_FILE` | Selects an alternate environment file, including local development. |

The live bridge currently selects `gemini-3.8-live` in `live_gemini_studio.py`. Provider availability and quota must be verified in your own environment. A model change should be reviewed alongside its audio, transcription and tool-calling behavior.

## Reusable call templates

Save an HR interview, sales qualification or custom call setup once and reuse it for different recipients. Each template stores its name, category, purpose, AI instructions, information to collect, expected outcome, language and optional greeting. Templates are shared within the dashboard workspace and persisted in MySQL.

The **New Call** workflow is:

1. Enter the recipient phone number and optional contact name first.
2. If no templates exist, the picker shows **No call templates yet** and **Use the + button to add your first set of instructions.** The **+ New template** action opens the separate instruction editor.
3. Save the new template to return to the call form with it selected and the recipient intact. Cancel or Escape returns without losing the recipient.
4. When templates exist, choose one by its name and brief. The empty-state message is replaced by the list. Changing details stay collapsed when defaults are complete and open when a required value is missing.
5. **Start call** stays disabled until a template is selected. With saved defaults filled, only the recipient number needs changing for the next call. Deleting the last template restores the empty state and disables Start call again.

Use placeholders such as `{{interview_date}}`, `{{interview_time}}` or `{{product}}` for changing details. The editor discovers these fields and lets you assign labels and defaults. Per-call values survive switching between templates; editing a placeholder does not erase its saved label or default. Recipient names and numbers are excluded from templates.

Each template has an **Edit** action. **Delete template** appears only in the editor for an existing template and opens a custom in-app confirmation with **Keep template** and **Yes, delete**. Keeping, closing or pressing Escape sends no deletion request and returns focus to the editor. Only **Yes, delete** removes the template. Templates can also be duplicated from the library.

Each outgoing call stores its resolved instructions and template name independently, so editing or deleting a template does not rewrite past calls. The backend rejects missing values, invalid placeholders and stale revisions before reserving or originating a template-based call. The library, editor, picker and confirmation work on phones, tablets and desktops. The isolated demo supports the workflow in memory and resets its samples on reload.

Existing installations need the additive database migration before starting the updated API. It backs up existing templates along with calls, transcripts and settings. See [the template implementation and verification notes](docs/CALL_TEMPLATES.md).

## API boundaries

The dashboard calls `/api/*` with its dashboard Bearer credential. Bridge and AGI operations use `/internal/*` with the separate engine credential. Internal operations are intended for loopback-only access.

| Endpoint | Purpose |
| --- | --- |
| `GET /api/settings`, `PUT /api/settings` | Read and update assistant configuration. |
| `GET /api/calls` | Recent call history. |
| `GET /api/calls/{id}` | A call and its ordered transcript. |
| `POST /api/calls` | Request an outgoing call. |
| `GET /api/templates`, `POST /api/templates` | List or create reusable call setups. |
| `PUT /api/templates/{id}`, `DELETE /api/templates/{id}` | Edit or delete a saved setup. |
| `POST /api/calls/{id}/hangup` | Request call-specific termination. |
| `POST /api/calls/{id}/summarize` | Retry summary generation. |
| `DELETE /api/calls/{id}` | Delete the application's call record and associated transcript. |
| `GET /api/capabilities` | Available dashboard controls. |
| `GET /api/gateway` | Sanitized endpoint connection state. |

No database credentials, gateway contact addresses or AMI secrets are returned by the gateway-status endpoint. Review the request models in `backend/app.py` for payload constraints.

## Testing

```powershell
./scripts/test.ps1
```

The complete script runs:

- Python API, identity normalization, bridge, AGI/AMI and deployment tests.
- Real MySQL lifecycle/migration checks against disposable databases on the isolated local instance.
- JavaScript ordering, selection and transcript-scroll tests.
- Chrome browser checks for navigation, forms, authentication, status transitions and responsive layouts from 320 to 1920 pixels.

Individual frontend checks:

```powershell
npm test
npm run test:browser
```

Set `CALL_STUDIO_BROWSER` to another installed Chromium executable when necessary. Test data and credentials are fictional. Automated tests mock telephony and provider operations; they do not originate real calls. See [validation notes](docs/VALIDATION.md).

## Deployment and rollback

The deployment workflow updates an **existing configured Linux installation**. It is not a complete fresh-VPS provisioner. Review service names, directories, listener ports, database access and the SIP gateway before using it.

1. Copy `deploy.example.json` to ignored `deploy.local.json` and fill in your own deployment target and saved PuTTY session.
2. Record the reviewed production source baseline in ignored `.artifacts/deployed-baseline.json`. The public baseline contains no private deployment fingerprint.
3. Prepare a release locally:

   ```powershell
   ./scripts/deploy.ps1 -Mode Plan
   ```

4. Review the exact archive and manifest. After obtaining deployment approval, publish that release:

   ```powershell
   ./scripts/deploy.ps1 -Mode Deploy -ReleaseId <approved-release-id>
   ```

The workflow checks for active calls and source drift, verifies checksums, creates protected source/database backups, applies additive migrations, starts the services and verifies authentication, assets and public HTTPS. It excludes credentials, virtual environments and database files. Migration uses existing local administrator socket authentication; runtime database privileges are not expanded.

### Release decision flow

<details>
<summary>Detailed deployment and recovery flow</summary>

```mermaid
flowchart TD
    Tests["Test local changes"] -->|Checks fail| Fix["Fix and rerun"]
    Fix --> Tests
    Tests -->|Checks pass| Release["Build checksum-verified ZIP<br/>and obtain release approval"]
    Release --> Guard{"Source baseline matches<br/>and no active calls?"}
    Guard -->|No| Stop["Refuse deployment<br/>before service changes"]
    Guard -->|Yes| Install["Back up source<br/>then stop services and install"]
    Install --> Migrate["Back up database<br/>and apply additive migration"]
    Migrate --> Check["Start API and bridge<br/>and run health checks"]
    Check -->|Checks pass| Record["Record deployed source baseline"]
    Check -->|Checks fail| Restore["Restore source<br/>and restart services"]
    Install -.->|Operation fails| Restore
    Migrate -.->|Operation fails| Restore
```

</details>

This flow covers source deployment. Asterisk provisioning has its own approval and configuration backup. Source restoration does not undo additive database changes or delete new call history.

The one-time Asterisk integration is a **separate approved operation**:

```powershell
./scripts/deploy.ps1 -Mode ConfigureTelephony
```

Source rollback:

```powershell
./scripts/deploy.ps1 -Mode Rollback -ReleaseId <deployed-release-id>
```

Source rollback preserves database history and does not undo additive schema changes or independently applied Asterisk configuration. Review the telephony backup before reverting to code that predates correlated call IDs.

Do not rerun the legacy `setup.sh` or `patch_bridge.py` over a working installation. See the [deployment guide](docs/DEPLOYMENT.md) for prerequisites, backup scope and acceptance checks.

## Repository layout

```text
backend/                  FastAPI, database migration, identity and AMI operations
web/out/                  Static dashboard, demo, shared state and self-hosted fonts
asterisk/                 Metadata AGI and reviewed configuration templates
live_gemini_studio.py      AudioSocket-to-Gemini Live bridge
bridge_hooks.py           Transcript/event delivery and call finalization
bridge_control.py         Silence tracking and bounded audio-drain termination
scripts/                  Local development, validation, packaging and deployment
tests/                   Python, JavaScript and browser checks
docs/                     Development, design, validation and deployment guides
fallback/                 Preserved legacy voice bridge; not run alongside the main bridge
.env.example              Placeholder configuration; no real credentials
deploy.example.json       Placeholder deployment target
```

## Security and data handling

- Keep environment files, private keys, database dumps, call exports, recordings, backups and operational reports outside version control.
- Keep API, AudioSocket, database and AMI listeners restricted appropriately. Expose the dashboard only through a reviewed authenticated HTTPS deployment.
- Keep dashboard and engine credentials separate; never use the Gemini key as the dashboard password.
- AudioSocket requires a registered, single-use per-call UUID. Install the correlated metadata AGI/dialplan before restoring call traffic; legacy fixed UUIDs are rejected. See the [deployment guide](docs/DEPLOYMENT.md).
- The frontend holds its credential in memory, not persistent browser storage. This is shared-password authentication, not a multi-user identity or role system.
- Call records, transcripts, summaries and instructions are stored in MySQL. The application does not store audio recordings.
- Deleting a record does not remove previous exports, protected backups or data retained by an external provider.
- The public repository was published from a sanitized snapshot. Private local history, real deployment targets, credentials and operational reports were excluded.

Obtain appropriate caller consent. The assistant is instructed to disclose AI transcription and ask permission, but this is **not an enforced pre-provider consent gate**: audio may reach the provider before spoken consent. Review retention and access policies for your intended use.

## Limitations

- The current bridge supports one active call at a time.
- Caller identity depends on metadata supplied by the gateway and Asterisk; missing historical identity cannot be reconstructed.
- Android contact lookup, human takeover and mid-call private coaching are not implemented.
- Transcript retries use in-memory queues rather than a durable event spool. Interruptions can lose pending events.
- Startup recovery can mark interrupted sessions or summaries as failed. Avoid service restarts during calls.
- Provider capacity, billing, model access and network failures can prevent a conversation or summary from completing.
- End-to-end cellular behavior requires a consenting real-call acceptance test; passing mocks and HTTP checks is insufficient.

## Troubleshooting

| Symptom | Checks |
| --- | --- |
| Empty local history | Local development uses a separate database. Existing server conversations are not copied locally. |
| Phone offline | Check the configured Asterisk endpoint, SIP contact/transport and gateway connectivity. The indicator does not establish a connection itself. |
| Status unavailable | Check AMI credentials, loopback connectivity and backend availability. Failed checks intentionally clear stale online status. |
| New Call is absent | Origination is not configured. Review capabilities and the approved AMI/dialplan setup. |
| Summary fails | Check model access, quota and provider errors. Retry after temporary capacity failures; do not fabricate a summary. |
| Deployment refuses source drift | Compare the remote source with the reviewed baseline before preparing a replacement. Do not disable the guard. |
| Local startup fails | Confirm Python 3.12, installed MySQL binaries and availability of the isolated local ports. |

## Further documentation

- [Local development](docs/DEVELOPMENT.md)
- [Deployment and rollback](docs/DEPLOYMENT.md)
- [Validation](docs/VALIDATION.md)
- [Interface design](docs/DESIGN.md)
- [Self-hosted font license](web/out/fonts/OFL.txt)


### Optional local speech configuration

Installation-specific `models/manifest.json`, model weights and credentials are not published or included in public release archives. Existing installations retain their private audited manifest. New installations can configure `LOCAL_PYTHON`, `LOCAL_STT_PATH`, `LOCAL_TTS_PATH` and `LOCAL_FLOW_DECODER_PATH` as described in `.env.example`; local speech and a compatible reasoning provider must be available before enabling that pipeline. The deployment helper validates an existing private manifest when present and preserves it during source updates.
