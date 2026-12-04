# Deployment

Review changes and test locally before each production update. Deployment is separate from pushing this public source repository to GitHub.

## Private configuration

Copy `deploy.example.json` to ignored `deploy.local.json` and set your own SSH target, saved PuTTY session, installed PuTTY directory, project directory and public HTTPS URL. Keep authentication in your SSH agent or saved PuTTY session. Never embed credentials in this JSON, source files or command arguments. Keep environment files, database data, backups and operational reports outside Git.

The remote helpers read `CALL_STUDIO_ROOT`, which the PowerShell workflow sets from private configuration. They operate only within that project and its sibling backup directory. Existing application services, loopback API/AudioSocket listeners and Asterisk integration are prerequisites; review the service names and ports for your environment.

Before the first update to an existing installation, record its reviewed per-file source hashes in ignored `.artifacts/deployed-baseline.json`. The public `deploy/baseline.json` intentionally contains no production fingerprint. A missing or mismatched source baseline must prevent overwriting an existing installation.

## Prepare and publish an approved release

```powershell
./scripts/deploy.ps1 -Mode Plan
./scripts/deploy.ps1 -Mode Deploy -ReleaseId <tested-and-approved-release-id>
```

Plan runs the complete local suite and creates an allowlisted source ZIP. Deploy with an ID verifies that exact archive and manifest without rebuilding it. Credentials, databases, backups, private keys and virtual environments are excluded.

The remote deployment refuses active calls or source drift, backs up source and database data, applies additive migrations, starts the API and bridge, checks authentication/assets and verifies public HTTPS. Failed health checks trigger source restoration. Schema additions and new call history are retained during source rollback.

Migrations use existing local OS-root MySQL socket authentication and verify that the socket belongs to the configured database instance. Runtime database permissions are not expanded. Keep backups protected and do not publish them.

## One-time telephony setup

The bridge requires a fresh per-call UUID registered by the authenticated metadata AGI or outgoing-call API. A registration is consumed by one bridge start; unknown UUIDs, replays and the old fixed UUID dialplan fail closed. Verify the metadata AGI and correlated dialplan are installed before restoring call traffic after this security update. For an older installation, coordinate the source rollout and the separately approved setup below within the maintenance window. Existing configured installations should not rerun one-time provisioning. The New Call button remains hidden until AMI is configured.

After reviewing the Asterisk templates and obtaining approval:

```powershell
./scripts/deploy.ps1 -Mode ConfigureTelephony
```

This preserves unrelated dialplan contexts, backs up configuration, installs the metadata AGI and creates a restricted loopback AMI account with private credential files. Existing gateway transports and secrets are not synchronized from Git. Verify permissions, loaded contexts, incoming caller identification, outgoing instructions and physical hangup with a consenting test recipient.

The endpoint indicator uses the fixed gateway's Asterisk device state through the existing AMI call permissions. It does not test cellular coverage. The UI polls automatically; silent connection failures follow Asterisk's SIP contact/reachability detection settings.

## Rollback

```powershell
./scripts/deploy.ps1 -Mode Rollback -ReleaseId <deployed-release-id>
```

Source rollback does not undo an independently applied Asterisk configuration change or schema additions. Restore the reviewed telephony backup first if reverting to code that predates correlated call IDs. Preserve call history and retain protected backups.
