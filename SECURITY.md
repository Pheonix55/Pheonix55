# Security

- Use the built-in repository token for normal operation. Private contribution mode is opt-in and requires a classic PAT whose GitHub response confirms exactly the `read:user` scope.
- Use GitHub-hosted runners, not a personal workstation. Never run the secret-bearing workflow on unreviewed pull request code.
- The GraphQL client uses the fixed GitHub API endpoint and rejects redirects. Queries request profile identity and aggregate contribution values. The CLI reports fixed error messages and HTTP status codes.
- The metrics job runs on the default branch of a public personal profile repository. Checkout is pinned to a full commit SHA with credential persistence disabled. Pull request tests run with read-only repository permissions and receive no PAT. The SVG commit uses the short-lived repository token.
- Review all changes to the generator, templates and workflows before merging. Restrict write access and revoke expired or unused tokens. Public assets and their commit history expose activity patterns.
- Anyone able to change trusted code on the default branch can change how a subsequent workflow run handles its credentials. Review changes to those files before granting write access or merging.
- Report suspected vulnerabilities to the maintainer via GitHub's private vulnerability reporting when available. Keep credentials out of issue reports.
