# sopctl Constitution

sopctl automates model training and fine-tuning on Nebius AI Cloud by wrapping
[Soperator](https://github.com/nebius/nebius-solutions-library/tree/main/soperator), Nebius's
Terraform recipe for Slurm on Kubernetes. It provides a CLI (`sopctl`) and a UI to create,
manage and tear down per-project training environments, using AWS and/or Cloudflare for
supporting services such as object storage.

## Core Principles

### I. Container-First

- The application, its build, and its tooling MUST run inside containers. A developer machine
  needs only a container runtime and git to build, test and run sopctl.
- All external tools (see Platform & Tooling Constraints) MUST be installed in the container
  image at pinned versions, not assumed on the host.
- Images MUST be reproducible from the repository: a single documented command builds them.
- Runtime configuration MUST come from environment variables, mounted files or CLI arguments,
  never from values baked into the image.

Rationale: a single, pinned toolchain removes "works on my machine" drift and makes remote
operations repeatable from any host.

### II. Infrastructure as Code

- Cloud resources that sopctl creates or owns, on Nebius, AWS or Cloudflare, MUST be declared
  in Terraform and changed through Terraform plan/apply.
- Provider CLIs and APIs (`nebius`, `aws`, Cloudflare API, `kubectl`) MAY be used for read-only
  inspection, for operations no Terraform provider supports, or for runtime actions on existing
  resources (e.g. submitting a training job, starting/stopping nodes). Any such mutating use
  MUST be documented in the feature's plan with the reason Terraform is not used.
- Manual changes in a provider console to sopctl-managed resources are prohibited; drift found
  MUST be reconciled back into code or reverted.
- Terraform, provider and module versions MUST be pinned; the lock file MUST be committed.

Rationale: declared infrastructure is reviewable, reproducible and recoverable; ad-hoc changes
are none of these.

### III. Safe Remote Operations

- Every operation that creates, modifies or destroys remote resources MUST offer a preview
  (Terraform plan or equivalent dry run) before execution.
- Destructive operations (delete, replace, scale-to-zero of stateful resources, deleting a
  shared filesystem or bucket) MUST require explicit confirmation, which MAY be supplied
  non-interactively by an explicit flag.
- Operations MUST be idempotent: re-running a completed operation produces no further change.
- Credentials for any provider (Nebius service accounts and IAM tokens, AWS keys, Cloudflare
  API tokens, kubeconfigs) MUST NOT be committed or baked into images. They are injected at
  runtime and MUST NOT appear in logs or UI output.
- Credentials used by sopctl SHOULD be scoped to the least privilege its features need.

Rationale: sopctl acts on real, billable GPU resources; mistakes cost money and data.

### IV. Requirements-Driven Technology Choices

- Beyond the tooling fixed in Platform & Tooling Constraints, no language or framework is fixed
  in advance. Each feature's `plan.md` MUST name its language/framework choices and the
  requirement that drives them.
- Prefer an existing choice already in the project over introducing a new one; adding a second
  language or a major framework MUST be justified in the plan's Complexity Tracking table.
- All dependencies MUST be version-pinned (lock files committed).

Rationale: choosing tools from requirements avoids premature commitment; preferring what is
already present keeps a single-developer project maintainable.

### V. Simplicity and Proportional Testing

- Build the simplest thing that meets the current spec (YAGNI). No speculative abstractions.
- Testing is proportional to risk: logic that decides what happens to remote resources MUST have
  automated tests that run without live cloud access (unit tests, mocked APIs, or Terraform
  `validate`/plan checks). Other tests are at the developer's discretion.
- Tests that touch live cloud resources MUST be opt-in, clearly labelled, and clean up what
  they create.

Rationale: rigor is spent where failures are expensive, not spread evenly as ceremony.

### VI. Wrap Soperator, Don't Fork

- sopctl MUST consume Soperator's Terraform recipe from a pinned upstream release (release
  tarball or `soperator-<version>` git tag), recorded in the repository.
- Upstream modules MUST NOT be edited in place. Customisation happens through Soperator's
  input variables, sopctl-owned wrapper modules, or generated `terraform.tfvars`.
- Where upstream behaviour must change, the change SHOULD be proposed upstream; a local patch is
  allowed only as a documented, versioned patch file applied at build time, listed in the plan.
- Upgrading the pinned Soperator version is its own change, with a recorded plan diff against an
  existing environment before it is adopted.

Rationale: staying on upstream releases keeps sopctl upgradable as Soperator evolves, instead of
inheriting a fork that drifts.

### VII. Portable, Labeled Projects

- A sopctl project is the unit of deployment: one declarative project definition maps to one
  Nebius project and its associated AWS/Cloudflare resources.
- Each project MUST have isolated Terraform state; no two projects share a state file.
- A project definition MUST be copyable to create a new, independent environment by changing
  only identifiers (name, target Nebius project/region, environment tag) and credentials.
  Secrets and state are never copied.
- Every project MUST carry metadata: at minimum `environment` (e.g. dev, staging, prod), the
  project name, and `managed-by=sopctl`, plus any user-defined metadata. This metadata MUST be
  applied as labels/tags on every cloud resource that supports them.

Rationale: copyable, labelled projects make it cheap to stand up a new environment and make it
obvious which resources belong to which environment, and what they cost.

### VIII. One Core, Two Interfaces

- The CLI and the UI MUST be thin clients over a shared core; business logic and remote
  operations live in the core, not in either interface.
- The CLI is the reference interface: every operation available in the UI MUST be available
  from the CLI, so everything can be scripted and automated.
- The CLI MUST support machine-readable output (JSON) alongside human-readable output and MUST
  return non-zero exit codes on failure.
- Previews, confirmations and secret redaction (Principle III) MUST behave the same in both
  interfaces.

Rationale: one code path means one set of tests and no behaviour that only one interface has.

## Platform & Tooling Constraints

- Clouds: Nebius AI Cloud (primary: compute, Managed Kubernetes, shared filesystems). AWS and/or
  Cloudflare for supporting services such as object storage; which provider serves which need
  is decided per feature in its plan.
- Terraform providers: the Nebius providers (Soperator uses `nebius/nebius`), plus the AWS and
  Cloudflare providers where used, and those Soperator itself requires (Kubernetes, Helm, Flux).
- Image toolset, all pinned: Terraform (at or above Soperator's minimum), `nebius` CLI,
  `kubectl`, `jq`, GNU coreutils, and the AWS CLI where AWS is used.
- Terraform state MUST be stored in a remote S3-compatible backend, not on a developer's disk.
  Nebius Object Storage is the default (Soperator's own state location); AWS S3 is supported.
  Cloudflare R2 is not a supported state backend until a feature's plan adds it. The state
  bucket MUST have versioning enabled, and the backend MUST lock state.
- Container runtimes: Docker is the reference runtime for cross-platform use; rootless, headless
  Podman is the primary development runtime. Images and run instructions MUST work under both.
  Features MUST NOT depend on a Docker daemon socket or other Docker-only behaviour.
- Image registries: Nebius Container Registry is the primary registry. Images MUST also be
  publishable to two free registries, GitHub Container Registry (ghcr.io) and Quay.io.
- Secrets are provided at runtime via environment variables or mounted files; `.env`, key files
  and kubeconfigs MUST be listed in `.gitignore`.

## Development Workflow

- This is a single-developer project. The project owner is the sole reviewer and approver.
- Work MAY be committed directly to `main` or via feature branches; pull requests are optional
  and MAY be self-approved and merged locally.
- Spec Kit artifacts (`spec.md`, `plan.md`, `tasks.md`) are used for non-trivial features;
  small fixes MAY skip them.
- Before merging a feature to `main`, the container image MUST build and the automated tests
  required by Principle V MUST pass.
- Commit messages MUST follow [Conventional Commits](https://www.conventionalcommits.org):
  `type(scope)!: description`.
  - Types: `feat`, `fix`, `docs`, `refactor`, `perf`, `test`, `build`, `ci`, `chore`, `style`,
    `revert`.
  - Scope is optional; preferred scopes are `cli`, `ui`, `core`, `tf`, `soperator`, `image`.
  - Breaking changes MUST be marked with `!` or a `BREAKING CHANGE:` footer.
  - No commit-lint hook or CI check is required; the convention is followed by hand.

## Governance

- This constitution takes precedence over other project practices. Where a plan conflicts with
  a principle, the plan MUST either change or record the justified exception in its Complexity
  Tracking table.
- Amendments are made by the project owner, who approves them locally; no external review is
  required. Each amendment updates the version and Last Amended date below.
- Versioning follows semantic versioning:
  - MAJOR: a principle removed or redefined in a backward-incompatible way.
  - MINOR: a principle or section added, or guidance materially expanded.
  - PATCH: clarifications, wording or typo fixes.
- Compliance is checked at the `/speckit-plan` Constitution Check gate for each feature.

**Version**: 1.2.0 | **Ratified**: 2026-12-06 | **Last Amended**: 2026-12-06
