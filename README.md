# AI Call Studio

A calling workspace for reviewing conversations, configuring an AI assistant and managing calls through an existing SIP gateway. Built with FastAPI, MySQL, Gemini Live and Asterisk, with a lightweight dashboard that requires no frontend build for deployment.

AI Call Studio brings caller metadata, live transcripts, summaries and call controls into one interface. The phone gateway remains a separate dependency; this repository contains the application and its integration code.

Hybrid routing is implemented: Gemini Live is the primary call engine in Auto mode, with local speech recognition and synthesis around a configured LLM provider such as Groq as the fallback. Self-hosted LLM reasoning is supported as a separate local-only option. See [engine modes](#engine-modes) and [provider setup](#configure-engines-and-llm-providers).

## Contents

- [Capabilities](#capabilities)
- [Architecture](#architecture)
- [Speech pipeline and failover](#speech-pipeline-and-failover)
- [Engine modes](#engine-modes)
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
| Agent settings | Instructions, language, greeting, engine modes, call/summary models, LLM profiles, protected keys, connection tests and timeout controls. |
| Engine routing | Gemini Live primary, local speech with a configured LLM provider, optional second fallback and self-hosted local-only mode. |
| Engine history | First/final provider, switches, failure reasons and measured response timings within each call. |
| Responsive UI | Desktop list/detail view, mobile navigation drawer and a single-pane conversation flow. |
| Safe demo | Fictional calls and simulated controls on a separate page; no API connection or real dialing. |

## Architecture

### Current implementation

![Implemented AI Call Studio architecture: a shared AudioSocket session routes to Gemini Live or a local STT, configured LLM provider and local TTS pipeline; both feed one dashboard and separate post-call summary routing.](docs/diagrams/current-architecture.svg)

The bridge implements **hybrid call routing**. In the default **Auto** mode it tries Gemini Live first, then the configured speech pipeline when the primary engine is unavailable. The default fallback profile is **Groq**, with a model and API key selected by the operator. Additional OpenAI-compatible providers and an optional second fallback profile are supported.

The speech pipeline is **Indic Lekhan INT8 STT → selected LLM provider → Indic Tiny TTS**. STT and TTS run on the server; Groq or another configured HTTPS API handles reasoning. A separate self-hosted LLM profile supports fully local reasoning when that server and its model are installed.

<details>
<summary>Technical component diagram</summary>

```mermaid
flowchart LR
    Browser["Dashboard and Agent settings"] <-->|"Authenticated HTTP"| API["FastAPI"]
    API <--> DB[("MySQL")]
    API -->|"Restricted AMI"| PBX["Asterisk"]
    Phone["External SIP gateway"] <-->|"SIP / SRTP"| PBX
    PBX -->|"Metadata AGI registration"| API
    PBX <-->|"AudioSocket and per-call UUID"| Session["CallSession and shared conversation"]
    Session -->|"Claim registered UUID; events and controls"| API
    Session <--> Router["EngineRouter: health, retries and failover"]
    Router <-->|"Primary in Auto mode"| Live["Gemini Live: native speech"]
    Router <-->|"Configured fallback or pipeline mode"| Pipeline["Local STT / LLM provider / local TTS"]
    Pipeline <-->|"Text reasoning"| Provider["Groq or compatible HTTPS LLM API"]
    Pipeline <-->|"Optional local profile"| Local["Self-hosted loopback LLM"]
    API -->|"After call; saved summary policy"| Summary["Summary router"]
    Summary --> GeminiSummary["Selected Gemini summary model"]
    Summary --> TextSummary["Configured LLM profiles"]
```

</details>

FastAPI owns records, templates, instructions, settings and protected provider credentials. Asterisk owns SIP routing and channels. `CallSession` owns the AudioSocket connection, playback, consent and termination; `EngineRouter` selects one active engine and retains the same conversation when providers change. MySQL and the dashboard receive ordered transcripts, delivery state, provider history and timing metrics from either path.

### Speech pipeline and failover

![Implemented hybrid engine flow: Gemini Live is primary in Auto mode; the alternate pipeline uses Indic Lekhan INT8 speech recognition, Groq or another configured LLM provider, and Indic Tiny speech synthesis, with an optional self-hosted LLM profile.](docs/diagrams/hybrid-architecture.svg)

| Component | Implemented behavior |
| --- | --- |
| Shared call session | One registered call UUID, AudioSocket connection, objective, instructions, greeting, consent state and duration budget. |
| Engine router | Bounded retries, health/circuit tracking, provider selection, fallback and an optional second profile. |
| Gemini adapter | Native bidirectional audio, transcription, consent and end-call tools through the selected Gemini Live model. |
| Local speech pipeline | Indic Lekhan INT8 transcription, streamed structured LLM actions, and Indic Tiny TTS playback. The current local speech adapters are Hindi-focused. |
| Reasoning provider | Groq or another configured OpenAI-compatible HTTPS API; a separate loopback profile connects to a self-hosted LLM. |
| Conversation recovery | Bounded history and recent audio carry over; interrupted/generated assistant text is distinguished from transmitted playback, and partial caller text can be corrected. |
| Failure handling | Stop the failed provider, clear stale playback, retain the call context and try the next allowed profile. Exhausted providers lead to an unavailable state and controlled hangup. |
| Unified dashboard | Current engine, first/final provider, switch reasons, measured timings, transcripts, summaries and call controls. |

During failover the telephone session stays with the bridge. A transition announcement may play while the replacement engine starts; the greeting, consent refusal and original call deadline are retained. Model quality, voice and recovery latency depend on the configured providers and installed speech assets.

Groq/API reasoning uses an external service. To keep reasoning local, configure a self-hosted LLM and choose `local_only`. Model weights, speech runtimes and working credentials are deployment prerequisites; the repository supplies adapters and configuration, without installing models automatically. The preserved `fallback/live_gemini.py` is a legacy bridge and is separate from this pipeline.

### Engine modes

| Mode | Call routing |
| --- | --- |
| `auto` — default | Gemini Live → configured fallback pipeline → optional second profile → controlled hangup if unavailable. |
| `gemini_only` | Use the selected Gemini Live model for calls. |
| `pipeline_only` | Start with local STT/TTS and the selected LLM profile; optionally try the second profile. |
| `local_only` | Local STT → self-hosted loopback LLM → local TTS. Call and summary reasoning remain local. |

The SVGs are generated from `scripts/render_architecture.py`. Regenerate both with `python scripts/render_architecture.py`; they use no external images or fonts.

### Call lifecycle

1. Authenticated metadata AGI registration or dashboard origination creates a fresh per-call UUID.
2. The bridge claims that pending registration once and loads the saved per-call configuration.
3. The selected engine handles audio; the router can replace an unavailable engine within the same session.
4. Ordered transcripts, delivery updates, provider switches and timing metrics reach FastAPI and MySQL.
5. Hangup drains or discards pending playback as appropriate, ends provider work and finalizes the call.
6. A separate summary policy processes the completed transcript. Pending summaries defer while another call is active.

### Post-call summaries

Calls and summaries have separate model selectors. The dashboard defaults both Gemini selectors to `gemini-3.8-live`; supported alternatives can be selected explicitly. Live summaries use native output transcription, while an explicitly selected text model uses text generation.

Summary policy supports `auto`, `call_pipeline`, `local_only` and `disabled`. With default Auto settings, Gemini summary generation can fall back to the configured LLM profiles. Pipeline summaries use the selected text provider; local-only call mode keeps summaries local. Missing or incomplete output is recorded as failed or pending.

These paths are implemented in source and covered by local regression tests. Each installation still needs its configured provider/model access, speech assets and consenting real-call acceptance check.

## Call flows

### Incoming call

Asterisk registers caller/channel metadata before opening AudioSocket. The bridge claims the registered UUID and uses that same identity for transcripts, provider changes, controls and finalization.

<details>
<summary>Detailed incoming-call sequence</summary>

```mermaid
sequenceDiagram
    autonumber
    participant Phone as Phone SIP gateway
    participant PBX as Asterisk and metadata AGI
    participant API as FastAPI and MySQL
    participant Bridge as CallSession and EngineRouter
    participant Gemini as Gemini Live
    participant Pipeline as Local STT + LLM provider + local TTS

    Phone->>PBX: Incoming SIP call and available identity
    PBX->>API: Register fresh call UUID and channel metadata
    PBX->>Bridge: Open AudioSocket with registered UUID
    Bridge->>API: Claim pending call once and load configuration
    API-->>Bridge: Instructions, engine profiles and saved settings
    opt Verified pre-AI keypad gate is enabled
        Bridge-->>Phone: Local announcement and keypad choice
    end
    alt Auto or Gemini-only call path
        Bridge->>Gemini: Connect selected Live model
        Gemini-->>Bridge: Native audio, transcripts and call tools
    else Pipeline-only or local-only call path
        Bridge->>Pipeline: Open configured speech and reasoning path
        Pipeline-->>Bridge: Synthesized audio and transcript events
    end
    loop While the call is active
        Phone->>PBX: Caller audio
        PBX->>Bridge: Telephone audio frames
        Note over Bridge,Pipeline: One active engine processes audio and responds
        Bridge-->>PBX: Telephone audio frames
        PBX-->>Phone: Assistant audio
        Bridge->>API: Ordered transcript, delivery and engine updates
    end
    opt Current engine fails and another profile is allowed
        Bridge->>Bridge: Stop provider and retain context, consent and deadline
        Bridge->>Pipeline: Start next profile and recover bounded context/audio
        Pipeline-->>Bridge: Continue the same call
    end
    Bridge->>API: Flush events and finalize the call
    API->>API: Run saved post-call summary policy
    Note over API,Pipeline: Summary routing uses Gemini or allowed LLM profiles
```

</details>

Gemini handles speech natively. The alternative path transcribes locally, sends text/context to the selected reasoning provider and synthesizes the response locally. Audio format conversion and playback stay in the bridge; records and summary scheduling stay in FastAPI.

### Outgoing call

The dashboard submits the recipient, selected template and per-call values. The backend resolves and saves the instructions before requesting an AMI origination. Only the backend uses AMI credentials.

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
    participant Bridge as CallSession and EngineRouter

    UI->>API: Submit recipient, template and per-call values
    API->>API: Authenticate and validate destination
    API->>DB: Load template, check revision and reserve call
    Note over API,DB: Store resolved instructions and reject overlapping attempts
    API->>PBX: AMI Originate with correlated call UUID
    API-->>UI: Return requested call ID
    PBX->>Phone: SIP call using X-VSA-Dial
    alt Gateway answers
        PBX->>API: Register channel metadata through AGI
        PBX->>Bridge: Open AudioSocket with the same UUID
        Bridge->>API: Claim registration and load this call's settings
        API-->>Bridge: Objective, instructions and engine profiles
        Note over Phone,Bridge: Use selected Gemini or LLM-provider speech pipeline
        Note over Bridge: Allowed failover retains this call's context and deadline
        loop Dashboard polling
            UI->>API: Read call, transcript and engine history
            API-->>UI: Updated conversation and provider state
        end
    else Busy, unanswered or unavailable
        PBX->>API: Report attempt completion through AGI
        API->>DB: Finalize attempt with a reason
    end
```

</details>

A queued origination is not a confirmed answered call. Busy, unanswered and gateway failures remain visible as call outcomes.

## Quick start

### Prerequisites

The supplied local development scripts target **Windows PowerShell**:

- Python **3.12**; the current audio bridge depends on `audioop`.
- Git and Node.js for source management and frontend tests.
- Installed MySQL Server 8.x binaries.
- Chrome, or another Chromium browser configured for Playwright.

Linux is the runtime target for Asterisk and the call services. A real call requires a working SIP gateway, reviewed Asterisk configuration, and the assets and credentials for its selected engine. Gemini mode needs model access; the speech pipeline needs installed STT/TTS assets plus its configured external or self-hosted LLM.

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

Use `.env.example` as a reference. Development uses generated `.env.local`; each production installation keeps its own environment, speech paths and protected integration files.

### Configure engines and LLM providers

Open **Agent settings** to choose the call mode, Gemini Live model, first fallback profile and optional second profile. Each LLM profile has its own provider name, compatible base URL, model and write-only API key. Groq is supplied as a profile; select a model available to your account and save its key before relying on it. Two models at one service can use separate profiles.

1. Configure the local STT/TTS runtime and existing model assets on the call server.
2. Choose Groq or add another OpenAI-compatible HTTPS profile, then select its model and API key.
3. Test the configured provider/model. Model discovery and connection tests contact that provider and may use API quota.
4. Select `auto` for Gemini-first routing, or `pipeline_only` to start directly with local speech and the selected LLM provider.
5. For `local_only`, configure a self-hosted loopback LLM with an installed conversational model.

Settings also expose local voice, warm-worker preference, retry/connection limits, LLM timeout, maximum call duration and separate summary model/policy. Keys are held in a protected server-side store bound to the provider URL; public settings and call history contain configuration, not credential values.

### Server environment

| Setting | Purpose |
| --- | --- |
| `ADMIN_PASSWORD` | Dashboard/API Bearer credential, held in browser memory after sign-in. |
| `ENGINE_TOKEN` | Separate credential for bridge and metadata events. |
| `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD`, `DB_NAME` | MySQL connection settings. |
| `GEMINI_API_KEY` | Server-side Gemini credential. |
| `GROQ_API_KEY` | Optional Groq credential; a protected per-profile override can be saved from Agent settings. |
| `SUMMARY_MODEL` | Server-side summary preference/allowlist input. Agent settings stores an explicit summary model; the dashboard default is `gemini-3.8-live`. |
| `GEMINI_LIVE_MODELS`, `GEMINI_SUMMARY_MODELS` | Optional server model allowlists, alongside supported-model discovery. |
| `LOCAL_PYTHON` | Interpreter with the installed local speech runtime and model adapters. |
| `LOCAL_STT_PATH`, `LOCAL_TTS_PATH`, `LOCAL_FLOW_DECODER_PATH` | Existing Indic speech assets and optional optimized TTS flow decoder. |
| `LOCAL_LLM_URL`, `LOCAL_LLM_MODEL` | Self-hosted reasoning endpoint/model; the endpoint must be literal loopback HTTP. These are optional when using Groq/API reasoning. |
| `DEFAULT_COUNTRY_CODE` | Conservative phone-number normalization; defaults to `91`. |
| `AMI_USERNAME`, `AMI_PASSWORD`, `AMI_PORT` | Restricted local Asterisk management connection. |
| `SILENCE_WARNING_SECONDS`, `SILENCE_HANGUP_SECONDS` | Optional silence warning/termination thresholds; disabled by default. |
| `SILENCE_RMS_THRESHOLD` | Audio threshold used by optional silence detection. |
| `AUDIOSOCKET_DTMF_VERIFIED` | Enables the optional pre-AI keypad consent setting only after keypad transport has been verified. |
| `CALL_STUDIO_ENV_FILE` | Selects an alternate environment file, including local development. |

An existing installation may resolve speech paths from its private `models/manifest.json`; explicit environment values take precedence. Installation-specific manifests, model weights and credentials are excluded from the public repository. New installations can configure the environment paths above. The deployment helper preserves an existing private manifest and validates it when present.

External LLM profiles require public HTTPS endpoints, verified TLS, validated/pinned address resolution and URL-bound credentials. Local inference uses the separate loopback adapter. Provider access, quota, installed speech assets and the behavior of each selected model must be checked in the deployment environment.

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
| `GET /api/engine` | Configured engine capabilities, model choices and credential-presence flags. |
| `GET /api/engine/gemini-models`, `GET /api/engine/models/{profile_id}` | Discover supported models for the configured provider. |
| `POST /api/engine/models`, `POST /api/engine/test` | Discover/test a draft provider or selected model. |
| `POST /api/engine/credentials` | Save a write-only, URL-bound provider credential. |

No database credentials, gateway contact addresses or AMI secrets are returned by the gateway-status endpoint. Review the request models in `backend/app.py` for payload constraints.

## Testing

```powershell
./scripts/test.ps1
```

The complete script runs:

- Python API, identity normalization, engine modes, provider restrictions, failover/context recovery, summaries, bridge, AGI/AMI and deployment tests.
- Regression checks for single-use call registration, metric rendering, stream bounds, cancellation and private file creation.
- Real MySQL lifecycle/migration checks against disposable databases on the isolated local instance.
- JavaScript ordering, selection and transcript-scroll tests.
- Chromium browser checks for navigation, forms, engine settings, templates, authentication, status transitions and responsive layouts from 320 to 1920 pixels.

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
ai_engine/                Router, shared conversation state, Gemini and LLM-provider adapters
ai_engine/local/          STT/TTS worker, VAD and self-hosted LLM client
assets/announcements/     Local transition, consent and unavailable audio prompts
live_gemini_studio.py      AudioSocket listener and hybrid call-session entry point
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

Obtain appropriate caller consent. By default, AI disclosure and spoken consent are prompt-driven, so audio may reach the selected provider before agreement. The optional local-announcement/keypad gate withholds provider audio until acceptance, and requires an independently verified AudioSocket DTMF path (`AUDIOSOCKET_DTMF_VERIFIED=1`). Keep it disabled until that transport is verified. Review retention and access policies for your intended use.

## Limitations

- The current bridge supports one active call at a time.
- Pipeline mode requires installed speech assets and a configured reasoning provider. The current local STT/TTS adapters are Hindi-focused; assistant language preferences do not install additional speech models.
- Groq/compatible API reasoning uses an external service. Local-only reasoning requires an installed self-hosted LLM server; model weights are not bundled.
- A provider change can affect voice, latency and answer quality; validate handover behavior for the selected profiles.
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
| Summary fails | Check the saved summary policy, selected model, key, quota and configured LLM fallbacks. Pending summaries defer while a call is active. |
| Speech fallback is unavailable | Verify speech interpreter/assets, provider URL/key/model, connection-test results and the call's engine failure category. |
| Local-only mode is unavailable | Start the configured loopback LLM service with an installed model and verify local speech assets. |
| Deployment refuses source drift | Compare the remote source with the reviewed baseline before preparing a replacement. Do not disable the guard. |
| Local startup fails | Confirm Python 3.12, installed MySQL binaries and availability of the isolated local ports. |

## Further documentation

- [Local development](docs/DEVELOPMENT.md)
- [Deployment and rollback](docs/DEPLOYMENT.md)
- [Validation](docs/VALIDATION.md)
- [Security fixes and regression checks](docs/SECURITY_FIXES.md)
- [Interface design](docs/DESIGN.md)
- [Self-hosted font license](web/out/fonts/OFL.txt)
