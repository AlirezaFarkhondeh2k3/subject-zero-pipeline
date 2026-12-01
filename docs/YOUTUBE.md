# YouTube integration

The project separates local release review, private delivery, scheduling logic and read-only Analytics. The default CLI quickstart and test suite use offline or injected response data.

To configure the optional integration on Windows, set `VIDEO_PIPELINE_YOUTUBE_CHANNEL` to your authorized channel ID and `VIDEO_PIPELINE_YOUTUBE_DATA` to a dedicated absolute directory outside the checkout. Keep the Google desktop OAuth client JSON outside the checkout. With the relevant APIs enabled for your desktop client, use `phase6.py authorize-upload --client PATH` to consent for private delivery and verify the configured channel. This writes the token to Windows CurrentUser DPAPI storage. Use `collect_youtube_analytics.py authorize` for separate read-only scopes.

`phase6.py private-upload --help` describes the exact release approval and digest required for a private upload. Use the upload journal for exact-ID readback and local reconciliation. The release ledger and backend implement scheduling validation and cancellation logic. The public CLI exposes local batch planning and review. Each external operation requires operator authorization and matching channel ownership.

The Analytics collector reads verified release windows. The Short workflow also accepts user-provided retention CSVs. Use explicit axis, units and column mappings. Keep platform observations outside Git and compare within explicit cohorts. A retention drop supports a follow-up hypothesis. It does not establish the cause of audience behavior.
