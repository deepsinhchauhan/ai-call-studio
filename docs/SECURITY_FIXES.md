# Security audit remediation

Verified on 4 December 2026 against the current working tree.

The six source-audit leads have corresponding source fixes and local regression coverage. The original audit remains a historical source snapshot; these results describe the repaired working tree.

## Fixes and verification

| Audit lead | Source fix | Regression evidence |
|---|---|---|
| Engine metric markup in the administrator dashboard | Metric records now require bounded integer sample counts and finite numeric timing values. The dashboard escapes sample values, including older stored records. | API rejection/serialization tests, a real MySQL round trip, and a browser Details-view test with harmless stored markup. |
| Cancelled speech work surviving warm calls | Queued requests are cancelled before dispatch; request deadlines include lock waiting. Warm teardown clears outstanding work and keeps an idle model warm. Running work is terminated at the call boundary when necessary. | Deterministic mocked-worker ordering, deadline, cleanup, next-call recovery and actual CallSession teardown tests. |
| Provider stream framing outside the output cap | Reads are bounded before line allocation: 16 KiB per line and 64 KiB total response bytes, including comments and blank lines. Cancellation interrupts the active response socket and closes the reader off the event loop. | Standard-library HTTPResponse fixtures with oversized data/comment responses and a deterministic blocked-reader cancellation check. |
| Credential creation before permission restriction | Provisioning creates AMI, AGI and manager-include credential files exclusively with mode 0600, then assigns the intended group and grants mode 0640 after writing and flushing. | Initial open-mode and exclusive-creation checks, write/grant ordering and existing-file preservation. |
| Standalone backup descriptor exposure | Migration backup files are created exclusively with mode 0600 at the first open; new backup directories request mode 0700. | Initial creation-mode check plus real MySQL migration/backup persistence and repeatability tests. |
| Unauthenticated AudioSocket UUID acting through engine authority | AudioSocket uses a previously registered per-call UUID as a single-use capability. The backend locks and claims an eligible pending record, rejects unknown/replayed starts, and the bridge rejects legacy fixed IDs. Failed or uncertain starts cannot finalize another call. | API controls, real MySQL unregistered/replay/ended-state checks, bridge failed-start finalization checks and stale-start recovery assertions. |

## Python and database tests

**253 passed, zero failed or skipped.**

The complete Python suite ran against disposable databases in the verified local MySQL instance at 127.0.0.1:13307. Provider, model inference and telephony actions used test doubles. Coverage was 83.2% across statements and branches (87.3% statements, 70.3% branches). The existing audioop deprecation warning remains; the project requires Python 3.12.

The socket regression verifies that an unknown UUID creates no database row, a registered UUID starts once, replay is rejected, malformed metric samples are rejected and valid numeric metrics persist. Lost-acknowledgement sessions with no engine revision recover after 300 seconds; a session still initializing at 100 seconds is preserved. Ordinary pending attempts retain their 90-second timeout.

## Frontend unit tests

**11 passed, zero failed.**

The existing chronology, selection and scroll behavior tests pass.

## Browser tests

**82 passed, zero failed.**

The full Playwright suite ran with installed Edge Chromium, temporary browser profiles and mocked APIs. The stored-metric regression verifies that markup appears as text, creates no marker element and executes no marker handler; ordinary numeric metrics still display correctly.

The installed Chrome rejected remote debugging in this environment. Edge Chromium completed the same suite. Windows restricted-token temporary-directory and process-launch failures were resolved by running the local test launchers with approved execution permissions and dummy credentials.

## Source verification

Reviewed the fixes against their pre-change source copies and checked Git whitespace errors. Source-only changes, local logs, coverage, the test launcher and a patch of the eight application-source files are retained under the ignored .artifacts/security-remediation directory.

The main regression additions are tests/test_security_fixes.py, tests/test_api.py, tests/test_engine_api.py, tests/test_bridge.py, tests/test_mysql.py and tests/browser/engine.spec.cjs.

## Deployment compatibility

The correlated metadata AGI/dialplan must register a fresh per-call UUID before AudioSocket starts. Legacy fixed-UUID dialplans now fail closed. Verify this prerequisite before restoring call traffic after deployment; coordinate an older installation's source and one-time telephony setup within its maintenance window. Existing configured installations should not rerun one-time provisioning.

No new database columns are needed by these fixes. Existing deployment approval and maintenance procedures still apply.

## Remaining runtime acceptance

These are user-requested local remediation tests. Linux UID/GID, ACL and real two-user permission behavior still require a Linux fixture or owner-observed deployment check. Real SIP/AMI/provider behavior and physical call acceptance remain deployment checks.

The security-audit skill's separate full runtime mode requires an “OS-enforced sandbox” with network, filesystem, environment and resource controls. Those controls and its native validator CLI input protections are unavailable on this Windows host; these passing local tests do not claim completion of that separate audit mode. Production deployment and real-call acceptance were not performed.
