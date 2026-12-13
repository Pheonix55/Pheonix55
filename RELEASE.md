# v1.0.0 release checklist

- [x] Run the offline suite and check static generation, both themes, placeholder graphics, and the profile README snippet in a local copy.
- [x] Review the GitHub GraphQL schema and token documentation. Verify the pinned checkout commit against its signed upstream release.
- [ ] From a disposable public profile repository, manually run the workflow on its default branch with `include_private: false`. Verify the commit, both theme variants on GitHub, and public counts against the profile. Verify a non-default branch skips the metrics job and a scheduled run succeeds.
- [ ] On the same disposable profile, verify opt-in mode with a maintainer-managed, short-lived classic `read:user` token. Confirm GitHub returns the scope header. Compare the reported contribution totals and dates, then verify a missing or invalid token fails without committing or exposing details. Revoke the test token when finished.
- [ ] Review the release files, retain the existing MIT copyright notice, and confirm any published example activity is intentionally public.
