# Prompt first opening: proposed acceptance specification

This proposal retains ordinary file opening, the setup ceiling, fresh continuation, and separate authority for receiver actions. Inspection or a previous rendering alone does not complete an opening.

## Observable behavior

On accepting an open request, assign a local opening identifier and selection revision, validate the file, and display its title, supported forms, and inspection content before waiting for receiver startup. A previous realization may appear immediately, labeled “Earlier output” with its recorded time; never label it fresh. Preserve the original file and existing pending work.

With already-ready, currently authenticated capability, the opening coordinator starts one fresh operation for the active selection through the existing authorized route. Show “Creating fresh result” until the operation succeeds or fails. Publish a fresh-result label only after receiving the matching completed result; inspection, cached output, and readiness success cannot trigger that label.

During slow startup, show the file and a bounded status such as “Connecting to your agent.” Readiness polling and “Check again” only inspect capability. The coordinator may dispatch a retained opening intent when capability becomes ready, but polling itself creates no intents. Use one monotonic startup deadline, proposed at 30 seconds from accepted open request; all launcher and authentication waits consume that same budget. At expiry, stop the indefinite progress display, preserve the pending intent, and offer an explicit recovery action with the actual failure category.

For missing sign-in, retain the selected file and explain that fresh opening needs an account connection. Offer “Sign in” only through an available supported receiver route, then recheck readiness. Never ask for terminal commands, PATH changes, worker registration, or a per-file prompt. Where no supported sign-in route exists, state that limitation and leave the operation pending. This is an honest incomplete recipient path, not acceptance success.

When file B replaces file A during startup, increment the selection revision and immediately display B. A late callback cannot change B's display or dispatch A's still-unstarted operation. Retain A's paused intent. If A already started, retain its eventual result under A without displaying it as B's result or launching another operation. Returning to A reconnects to its retained operation; it does not implicitly duplicate it.

## Dispatch and completion contract

Record each intent's file identity, form, selection revision, operation identifier, and state: waiting, dispatched, completed, or failed. Dispatch requires current capability and an atomic waiting-to-dispatched transition for the active selection. Duplicate open notifications for the same pending file/form reuse its intent. A deliberate reopening after completion creates a new intent for a fresh result.

Persist dispatch identity before submission. Use it as the receiver's idempotency key, where supported. If acknowledgement is lost and receiver reconciliation is unavailable, report an uncertain operation and do not automatically resubmit. Match result delivery to operation and file identity before publication. End-to-end duplicate suppression requires receiver support.

## Measurable checks and first change

Proposed checks, not executed here:

- Across 20 cold and 20 warm opens of declared representative supported files, show the correct file within one second of accepting its path; separately report OS double-click-to-display latency.
- Inject ready, delayed, missing-sign-in, timeout, and A-to-B selection events. Require zero wrong-file displays or dispatches, one dispatch per eligible intent, and no dispatch from inspection alone.
- Deliver duplicate and late readiness/results, then simulate lost acknowledgement and restart. Require preserved intent ownership and no automatic uncertain-operation retry.
- Verify earlier output stays labeled earlier until a matching fresh result arrives.

First bounded change: separate initial file presentation from receiver startup, with selection-revision checks on startup callbacks. Keep existing job storage and generation routes. This addresses G024 without claiming onboarding completion.

Source/API inspection, real receiver reconciliation, graphical timing, clean-machine sign-in, and recipient testing remain evidence gaps. None blocks this proposal; they block implementation validation and broader acceptance claims. No code, tests, credentials, or backlog status was changed here.
