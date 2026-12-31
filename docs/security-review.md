# Pre-publication review

**Release status — blocked.** This is a local review of the pinned single-host stack. No review of a hosted GitHub repository or independent penetration test has taken place. Keep the repository private during triage.

## Image findings

Trivy 0.77.0 reported the following high and critical package findings using its December 31, 2026 database. Counts include repeated vulnerability IDs in multiple packages or binaries. The 156 findings represent 62 distinct advisory IDs. A fixed package version in the database does not imply that a compatible upstream container image is available. Trivy reported a third-party SBOM warning. Confirm package presence and applicability against vendor advisories.

| Scanned image | High | Critical | With a listed fix |
| --- | ---: | ---: | ---: |
| RootScope runtime | 20 | 2 | 0 |
| PostgreSQL 17 Alpine | 32 | 1 | 33 |
| Redis 7.4 Alpine | 13 | 0 | 13 |
| Caddy 2 Alpine | 22 | 0 | 21 |
| Qdrant 1.21.0 | 54 | 0 | 1 |
| Prometheus 3.17.0 | 12 | 0 | 12 |
| **Total** | **153** | **3** | **80** |

Prioritize vendor review of CVE-2025-68121 in a Go binary in the PostgreSQL image, and CVE-2025-7458 and CVE-2023-45853 in Debian runtime packages. Scanner results alone do not establish whether the deployed service is affected. Review each advisory before accepting risk. Upgrade pinned images as compatible patches become available. Rebuild, rescan and repeat the smoke test. No finding has been suppressed to pass CI.

## Other checks

- Gitleaks found no matches in the staged source. No prior Git history or configured remote existed at initialization.
- The uv audit and npm audit reported no known vulnerabilities in the application dependency sets. The container scans separately cover operating system and bundled software.
- A clean export built with fresh credentials and passed the Compose smoke test. The test covers HTTPS, private endpoints, database readiness, Redis, authenticated Qdrant, local models and Prometheus.
- The GitHub workflow passed actionlint locally. Hosted branch protection, secret scanning, push protection and CI runs must be verified on the actual repository. See the [owner checklist](publication.md).

Re-run these checks after changes. Treat the table as a snapshot. Refer to the current scanner output when making a release decision.
