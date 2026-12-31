# Public repository checklist

## Local review

- Confirm ownership of code, documentation, example data and names. Record the copyright holder and selected license before offering open-source reuse. Review upstream terms separately for any model weights or container images you distribute.
- Review the exact staged diff and run the checks in [SECURITY.md](../SECURITY.md). Never upload the working directory as a ZIP. A Git export should contain reviewed, tracked files only.
- Use a private repository for initial review. Confirm the intended owner, name and visibility. Verify a fresh clone can build, migrate, sign in, retrieve sample guidance and pass the smoke test without local secrets from the development machine.

## Settings that require a GitHub repository

- In **Settings → Code security**, enable secret scanning, [push protection](https://docs.github.com/en/code-security/how-tos/secure-your-secrets/prevent-future-leaks/enable-push-protection), private vulnerability reporting, dependency graph, Dependabot alerts and security updates where available. Recheck after changing visibility if a feature is restricted by plan.
- Enable GitHub Actions with read-only default token permissions. Review contributions from forks before running them. Use GitHub-hosted runners. Keep deployment credentials outside pull request workflows.
- Protect main with a ruleset that blocks force pushes and deletion. Require pull requests and successful secrets, tests and image jobs. Protect release tags and require independent review when collaborators are available.
- Review the initial Actions logs and the first [Dependabot](https://docs.github.com/en/code-security/reference/supply-chain-security/dependabot-options-reference) runs. The checked-in schedule covers uv, npm, Docker, Compose and GitHub Actions.
- After review, authorize any change in visibility separately. Do not expose the demonstration server or share its certificates and passwords.

## Release pipeline

Pushes, pull requests, weekly schedules and manual runs verify the source and image. The jobs use pinned actions and checksum-verified scanner archives. They audit dependencies, run the test suite, exercise the complete Compose stack and block packaging for fixable high or critical image findings. For a successful push of a v-prefixed tag, GitHub Actions retains the tested application image as a downloadable artifact for seven days. The image excludes credentials, data, models and host TLS material. No public registry upload, automatic server rollout or repository administration runs from CI.
