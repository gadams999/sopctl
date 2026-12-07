# Feature Specification: Soperator Platform Layer MVP with Demo Job Path

**Feature Branch**: `main` (no feature branch created; spec directory `specs/001-soperator-platform-mvp`)

**Created**: 2026-12-06

**Status**: Draft

**Input**: User description: "Read the design overview (Soperator Demo Automation Tool — Design, https://claude.ai/artifact/54G5roa8GVARYWBf3YVbdJ), then ask clarifying questions." Clarified scope: the platform layer (portable container and launcher, project definition, auth, doctor, up, verify, down) plus enough of the job layer to run the demo fine-tuning job. Storage is addressed as standard S3 URLs, with the endpoint and credentials resolved per provider (Nebius Object Storage and AWS S3 only). The recipe's README deployment is run by hand early in development to ground the preflight checks.

## Context

sopctl wraps the self-deployed Soperator Terraform recipe (Slurm on Kubernetes on Nebius AI Cloud). It does not replace the recipe. The first goal is demo day: "Run a distributed training or fine-tuning job using our Soperator solution". The tool is built so it could later serve customers who self-deploy the recipe. It serves two roles: the platform engineer, who deploys and operates the cluster, and the data scientist, who runs a job on it.

Out of scope for this feature, and deferred to later specs: the web UI, the cost guard with automatic teardown, quota checks through the provider API, the full preflight catalogue, NeMo and MPI job templates, dependency chains, requeue handling, hosting an experiment tracker or run-comparison views, SkyPilot integration, Windows installer polish, Cloudflare R2 as a storage provider, per-user cluster accounts (separate Linux/Slurm users and access control for each data scientist), a narrower service account for data scientists, and multi-arch builds, image registries and image publishing for the sopctl image (a CI/CD feature, if sopctl is offered to others).

## Clarifications

### Session 2026-12-06

- Q: How does the training code get onto the cluster when `sopctl run` submits a job? → A: sopctl snapshots the data scientist's own training-code git repo (not sopctl's repo) at its current commit, uploads it to the code location, and the job copies it onto the shared filesystem before it starts. The run record stores that repo's commit SHA. A documented contract and an example training repo define what such a repo must contain.
- Q: How do a job's secrets (Hugging Face token, registry credentials, MLflow token) reach the cluster? → A: The job file names secrets by reference only. At submit time sopctl resolves them from host-side sources (environment variables and mounted secrets files) and writes them to a per-run file on the cluster that only the job's user can read. The job loads it as environment variables, and sopctl deletes it when the run ends. Secret sources are structured as pluggable kinds so a future provider (e.g. a PAM or secrets-manager provider) can be added; no such provider is built now.
- Q: How does training data move from the bucket to the GPU nodes? → A: Datasets are copied once into a shared cache on the cluster's shared filesystem, keyed by bucket path and checksum, and reused by later runs; a changed source is copied again. An explicit `sopctl data stage` command loads data ahead of time (e.g. before a demo), and `sopctl run` stages automatically on a cache miss. Checkpoints are written to the shared filesystem and synced to the artifacts location in the background.
- Q: How are projects laid out on disk, and how does a command know which project it acts on? → A: One project per workspace: `sopctl.yaml` at the workspace root, with everything sopctl generates under a git-ignored `.sopctl/` directory. A new environment is made by copying the workspace and editing the identifiers in `sopctl.yaml`. An unchanged copy is the same environment (a second checkout) and is allowed. A half-edited copy is refused by an ownership marker in the state location. A copied `.sopctl/` is refused by an identity check until it is cleared. No `project copy` command is built now.
- Q: Where are the demo job's training metrics tracked and shown? → A: In an optional, external experiment tracker that sopctl does not host. A tracker is configured by kind (MLflow and Weights & Biases in this feature, with further kinds pluggable), address, and a credential given as a secret reference. sopctl passes the tracker's standard settings to the job and stores the run's tracker link in the run record. With no tracker configured, jobs run on logs only.
- Q: How does a data scientist get access to run jobs: through the platform engineer's workspace and credentials, or through their own identity on the cluster? → A: A shared identity for the MVP. The data scientist uses a copy of the project workspace and the project's SSH key, and jobs run as the cluster's root user. The per-run secrets file is protected only from other users on the login host, not from other sopctl users. Per-user cluster accounts are deferred.
- Q: Should `sopctl up` run the doctor checks itself and refuse to continue when any check fails, or is running `sopctl doctor` first left to the user? → A: `up` runs the doctor checks before it creates anything and stops on any `fail` (a `warn` doesn't stop it). An explicit `--skip-doctor` flag bypasses the check, and the bypass is recorded in `up`'s saved log.
- Q: What should happen to a running job when the user presses Ctrl-C while `sopctl run` (or `sopctl logs -f`) is showing its logs, and how is a job cancelled on purpose? → A: Ctrl-C only stops watching. The job keeps running, and sopctl prints the run ID and how to resume watching. `sopctl cancel RUN_ID` ends a job after confirmation (or an explicit `--yes`), and the run record shows it as cancelled.

### Session 2026-12-07

- Q: `sopctl auth` creates a service account, a tenant-wide `editors` group membership and an auth key. How are these previewed, and what does it mean for data scientists? → A: `auth` first looks up what exists, shows what it will create or reuse (naming the tenant-wide `editors` grant and the number of existing keys), and asks for confirmation (or `--yes`); `--dry-run` stops after the summary. `sopctl auth --list-keys` lists the service account's keys. Every user's key acts as the same service account, so a data scientist's key has the same tenant-wide rights; this is documented, and a narrower service account is deferred.
- Q: The recipe exposes almost no labels input. How are labels handled? → A: User labels are optional; `environment`, `sopctl-project` and `managed-by` are always applied wherever sopctl can set labels. Recipe resources sopctl cannot label are reported and recorded as a plan exception. The hand run checks whether worker `extra_labels` reach Nebius resource labels and whether the Nebius provider supports provider-wide default labels; if it does, sopctl sets them through a generated override file.
- Q: What base image and Python does the container use? → A: Ubuntu 26.04 LTS, pinned by digest, with every other tool and package pinned by version. Python is the distribution's Python 3.14, used through a virtual environment so the system Python is never modified.
- Q: How is the image built and installed? → A: Locally only. Each host builds the image natively for its own architecture (amd64 or arm64), and the installer, run from a clone, builds it and installs the shim. No registry is used for the sopctl image. If sopctl is later offered to others, a separate CI/CD feature will build and publish images.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Run sopctl from a pinned, portable container (Priority: P1)

A platform engineer on Linux or macOS installs sopctl with one command. From then on, `sopctl` runs inside a container image that holds every tool the recipe needs at pinned versions, plus the pinned Soperator recipe release. The host needs only a container runtime (Docker or rootless Podman) and git. The workspace (project file, generated overrides, job files) is mounted read-write. The SSH key is mounted read-only. Credentials live in a persistent named volume, not in the image.

**Why this priority**: every other story runs inside this container. Running the README steps by hand inside the same container is the first piece of development work, and it supplies the real snags that the preflight checks are built from.

**Independent Test**: on a clean Linux host and a clean Apple Silicon Mac with only a container runtime and git, clone the repository and run the installer, then `sopctl version`. The command lists the pinned tool versions and the Soperator recipe version, with no other tools installed on the host.

**Acceptance Scenarios**:

1. **Given** a host with only Podman (rootless) or Docker and git, **When** the user runs the installer from a clone, **Then** the image is built locally and a `sopctl` command is on the PATH and `sopctl version` reports the image version, each pinned tool version and the pinned Soperator recipe version.
2. **Given** the installed launcher, **When** the user runs any `sopctl` command, **Then** it runs in the container with the workspace mounted read-write, the SSH key mounted read-only, and credentials kept in a named volume that persists between runs.
3. **Given** the repository, **When** a developer runs the single documented build command, **Then** the image builds reproducibly for the host's own architecture, on both amd64 and arm64 hosts.
4. **Given** the container, **When** a developer follows the recipe README by hand inside it (source `.envrc`, init, apply, quickcheck tests), **Then** every tool the README needs is present and the steps can be completed without installing anything else.

---

### User Story 2 - Define a project and authenticate (Priority: P1)

A platform engineer creates a small project file, `sopctl.yaml` at the root of a workspace directory (one project per workspace), that names the environment: project name, environment tag (dev, staging, prod), target Nebius tenant, project and region, GPU platform, node count, storage sizes, SSH public key, storage locations and any extra labels. `sopctl auth` signs them in without a browser inside the container, creates or reuses a dedicated service account with its own key, and switches all later operations to that account, using one CLI profile per project. sopctl generates the recipe overrides from the project file and never edits the recipe's own files.

**Why this priority**: nothing can be checked or deployed without an identity and a project definition. Copying a workspace is also how a new environment is made.

**Independent Test**: create a project file, run `sopctl auth`, then run `sopctl auth --status`. The service account is in use, and the generated override file reflects the project file. Copy the workspace, change only the identifiers and credentials in `sopctl.yaml`, and confirm the copy resolves to separate state and separate labels.

**Acceptance Scenarios**:

1. **Given** no prior credentials, **When** the user runs `sopctl auth`, **Then** sopctl prints a sign-in link to open on the host, completes the sign-in after the user approves it, shows what it will create or reuse (service account, `editors` membership, auth key) and waits for confirmation, then creates or reuses the service account, stores its key in the credentials volume, and later commands authenticate as the service account without a browser.
2. **Given** a project file, **When** any command that needs recipe inputs runs, **Then** sopctl writes a generated override file with the demo-safe values (non-production mode, the requested node count and platform, enough nodes awake for the job, o11y off unless its profile exists, an InfiniBand topology for GPU partitions, jail data protected from deletion, the SSH key) and leaves the recipe files unchanged.
3. **Given** a project file, **When** resources are created, **Then** every resource that supports labels or tags carries `environment`, the project name, `managed-by=sopctl` and the user's extra labels.
4. **Given** two workspaces whose project files differ only in identifiers and credentials, **When** both are deployed, **Then** each has its own Terraform state and neither can read or change the other's resources.
5. **Given** a copied workspace where `environment` was changed but the state location was not, **When** any command touches remote state, **Then** sopctl refuses and names the project recorded in the state location's ownership marker.
6. **Given** a copied workspace where `environment` (or `name`) was changed, the state location was left at its default (so it moved with the identifier), and the Nebius tenant and project were not changed, **When** any command touches remote state, **Then** sopctl refuses and names the project recorded in that Nebius project's claim.

---

### User Story 3 - Preflight with doctor (Priority: P1)

Before anything is created, the platform engineer runs `sopctl doctor`. Each check reports pass, warn, fail or skip (a check whose prerequisite failed), with a plain reason and a suggested fix. The checks cover the known ways the recipe breaks: identity and token validity, the service account's group membership and whether the caller can grant it, object-storage access and versioning, state locking, network reachability of the control plane and the provider registry, the subnet, Terraform init/validate/format, and the input rules the recipe does not check.

**Why this priority**: doctor carries the most weight in the demo. It turns the recipe's README warnings into checks that run automatically, and it stops expensive failures before any GPU time is billed.

**Independent Test**: against a correctly set-up project, doctor passes all checks. Then seed each known misconfiguration one at a time; doctor fails the matching check with its reason and fix, and creates nothing.

**Acceptance Scenarios**:

1. **Given** a correctly configured project, **When** the user runs `sopctl doctor`, **Then** every check passes and the exit code is zero.
2. **Given** production mode is on without the IAM merge-request URL, **When** doctor runs, **Then** it fails with a reason naming the missing value and suggests turning production mode off.
3. **Given** a job or demo configuration needing more nodes than are configured to be awake, with automatic resume off, **When** doctor runs, **Then** it fails and explains that the job would stay pending.
4. **Given** the o11y feature on and no telemetry CLI profile, **When** doctor runs, **Then** it fails with the fix (turn o11y off or create the profile).
5. **Given** an existing filesystem configured as the jail, **When** doctor runs, **Then** it fails and warns that attaching it as the jail overwrites its data, and suggests attaching it as a submount instead.
6. **Given** the caller lacks rights to add the service account to the editors group, **When** doctor runs, **Then** it fails before any resource is created and names the missing permission.
7. **Given** the object-storage check, **When** doctor runs, **Then** it creates a short-lived key, puts, gets, lists and deletes a test object, confirms versioning on the state location, confirms state locking is on, and removes the key.
8. **Given** `--json`, **When** doctor runs, **Then** the result is machine-readable, with each check's id, status, reason and fix.

---

### User Story 4 - Deploy and tear down safely (Priority: P2)

The platform engineer runs `sopctl up`. sopctl first runs the doctor checks and stops if any fails, then shows a saved plan, asks for confirmation (or accepts an explicit `--yes`), applies exactly that plan, and streams and saves the output. If up is interrupted, re-running it resumes from the last completed stage. Running it on an up-to-date cluster changes nothing. `sopctl down` shows what will be destroyed, needs explicit confirmation, keeps filesystems marked as protected, and deletes expired access keys.

**Why this priority**: the cluster is needed for the demo, but it can also be deployed by hand from the README. The wrapped version adds safety and repeatability on top.

**Independent Test**: run `sopctl up` on a fresh project and stop it mid-apply; run it again and it completes. Run it a third time; the plan shows no changes. Run `sopctl down` and confirm; protected filesystems remain.

**Acceptance Scenarios**:

1. **Given** a project that passes doctor, **When** the user runs `sopctl up`, **Then** sopctl saves a plan, shows a summary (resources to add, change and destroy, and GPU nodes and platform), and applies only that saved plan after confirmation.
2. **Given** a project with a failing doctor check, **When** the user runs `sopctl up`, **Then** up stops before creating anything and shows the failing check's reason and fix; **Given** `--skip-doctor`, **Then** up proceeds and its saved log records that the checks were skipped.
3. **Given** a plan that destroys or replaces stateful resources, **When** up runs, **Then** those resources are listed separately and need explicit confirmation even when `--yes` is given for non-destructive changes.
4. **Given** an interrupted up, **When** the user re-runs it, **Then** it resumes from the last completed stage without manual cleanup.
5. **Given** a deployed cluster with no changes to the project file, **When** up runs, **Then** the plan reports no changes and nothing is applied.
6. **Given** a deployed cluster, **When** the user runs `sopctl down` and confirms by typing the project name (or passes an explicit destroy-confirmation flag), **Then** the cluster is destroyed, protected filesystems remain, and expired access keys are deleted.
7. **Given** another sopctl process holds the state lock, **When** up or down runs, **Then** it stops with a message naming the lock, without changing anything.

---

### User Story 5 - Verify the cluster is ready to train (Priority: P2)

After up, the platform engineer runs `sopctl verify` to prove the cluster can train before training time is spent. It checks that the cluster context exists, no pods are in an error state, the Helm releases are ready, SSH to the login node works, Slurm shows the nodes as idle, and the recipe's quickcheck tests pass, including multi-node NCCL over InfiniBand.

**Why this priority**: verify is the bridge between infrastructure and workload, and a live demo step. It depends on a deployed cluster.

**Independent Test**: on a healthy 2-node cluster, verify passes every check. With one worker node drained or unreachable, verify fails the node and multi-node NCCL checks and names the node.

**Acceptance Scenarios**:

1. **Given** a healthy deployed cluster, **When** the user runs `sopctl verify`, **Then** each check passes and the multi-node NCCL bandwidth result is shown.
2. **Given** a node that is not idle or not reachable, **When** verify runs, **Then** it fails with the node name and its Slurm state.
3. **Given** `--json`, **When** verify runs, **Then** results are machine-readable, with a non-zero exit code on any failure.

---

### User Story 6 - Run the demo fine-tuning job (Priority: P3)

A data scientist works in their own training-code git repo, using a copy of the project workspace and the project's SSH key from the platform engineer (one shared cluster identity in this feature). They write a job file that points at that repo and names a template (distributed PyTorch launch, or an unchanged existing batch script), the resources it needs (nodes, GPUs per node, time limit), the container image, any secret references and experiment tracker, and where its data, checkpoints and artifacts live in object storage. `sopctl run job.yaml` validates the job file, checks that the job fits the cluster, asks the scheduler for a dry-run start estimate, renders the batch script, makes the code and data reachable on the cluster, submits, and follows the logs. Data can be staged ahead of time with `sopctl data stage job.yaml`, so a live demo does not wait for a copy. Checkpoints and artifacts go to the configured storage location. `sopctl status`, `sopctl logs` and `sopctl runs` report on current and past jobs, and `sopctl cancel` ends a job on purpose. Pressing Ctrl-C while watching logs never ends the job. Each run leaves a run record locally and in object storage.

**Why this priority**: this is what the demo shows, but a plain hand-written batch script is the fallback, so it builds on the stories above.

**Independent Test**: on a verified 2×8-GPU cluster, submit the demo job file. The job starts across both nodes, loss values appear in the logs, a checkpoint lands in the artifacts location, and the run record holds every required field.

**Acceptance Scenarios**:

1. **Given** a job file that fails schema validation, **When** the user runs `sopctl run`, **Then** nothing is submitted and each error names the field and the problem.
2. **Given** a job requesting more nodes, GPUs or submount space than the cluster has, **When** run validates it, **Then** it is rejected with the gap and a suggested project-file change (applied through up, never around it).
3. **Given** a valid job, **When** run proceeds, **Then** it shows the scheduler's dry-run start estimate and the rendered batch script before submitting.
4. **Given** a submitted job, **When** it runs, **Then** `sopctl status` shows its queue and run state, `sopctl logs` follows its output, and checkpoints are copied to the artifacts location.
5. **Given** a job file pointing at a training-code repo, **When** run proceeds, **Then** the repo is snapshotted at its current commit, uploaded to the code location, and copied onto the shared filesystem before the job starts, and the run record holds that commit SHA.
6. **Given** a training-code repo with uncommitted changes, **When** the user runs `sopctl run`, **Then** it is refused unless the user explicitly allows a dirty tree, in which case the run record marks the code as dirty.
7. **Given** a dataset already staged by `sopctl data stage` and unchanged in the bucket, **When** the user runs `sopctl run`, **Then** the cached copy is reused and no data is copied; **Given** the source has changed, **Then** it is copied again before training starts.
8. **Given** the `raw-sbatch` template, **When** an existing batch script is run, **Then** it is submitted unchanged and a run record is still written.
9. **Given** a finished job, **When** the user runs `sopctl runs`, **Then** the run appears with its job ID, exit state, elapsed time, GPU-hours and nodes used, and its record can be read back from object storage.
10. **Given** `sopctl run` or `sopctl logs -f` is following a running job, **When** the user presses Ctrl-C, **Then** sopctl stops following, exits, and prints the run ID and the command to resume watching, and the job keeps running.
11. **Given** a running or queued job, **When** the user runs `sopctl cancel RUN_ID` and confirms (or passes `--yes`), **Then** the job is cancelled, its per-run secrets file is removed, and its run record shows it as cancelled.

---

### Edge Cases

- **Browser sign-in inside the container**: there is no browser, so sign-in prints a link for the host; if the user never approves it, auth times out with a clear message.
- **Short-lived storage keys**: the recipe creates a 1-day key. A long apply or job must not fail because the key expired; sopctl renews or re-issues it, and down removes expired keys.
- **Half-edited workspace copy** (e.g. `environment: prod` but the state location or Nebius project still points at dev): sopctl refuses every command that reads or changes remote state, and names the project recorded in the ownership marker or in the Nebius project's claim.
- **Copied generated files**: the identity recorded in `.sopctl/` does not match `sopctl.yaml`. sopctl refuses and points to a command that clears only the generated local files; remote state and the bucket's run records are untouched.
- **Unchanged workspace copy** (a second checkout of the same project, e.g. on another machine): treated as the same environment, not as a duplicate; concurrent remote changes are prevented by the state lock.
- **Region-specific values**: a GPU platform or preset not offered in the target region, or an InfiniBand fabric that does not match the region, fails doctor before any plan.
- **Mixed CPU architectures across workers**: rejected by doctor.
- **Nodes asleep**: a job needs more nodes than are awake, and nothing will wake them; caught by doctor and by job validation.
- **Destroy with a jail Terraform created**: down warns that the jail will be deleted unless it is marked protected, and needs explicit confirmation.
- **Down with protected filesystems**: the protected filesystems stay, and stay in Terraform state; the project claim is kept, so another sopctl project cannot take over the Nebius project while this project's data is still there. A later `up` of the same project reuses them.
- **Network outage mid-apply**: up stops with the stage recorded; re-running resumes it.
- **Secrets**: tokens, keys and kubeconfig contents never appear in output, logs, run records or JSON, including in tool output sopctl streams through.
- **Recipe upgrade**: a new pinned recipe version is its own change, with a recorded plan diff against an existing environment.
- **Training-code directory is not a git repo, or is missing the files the training-repo contract requires**: run is refused before upload, with a reason naming what is missing.
- **Experiment tracker unreachable**: the job still runs and logs metrics locally; the run record notes that no tracker link was captured.
- **Unresolvable secret reference** (missing environment variable, unreadable file, or unknown source kind): run is refused before anything is uploaded or submitted, naming the reference but never a value.
- **Dataset cache does not fit**: staging stops before copying when the dataset is larger than the free space on the shared filesystem, naming both sizes. This feature never evicts cached datasets; freeing space is a manual step, documented with the cache layout. Automatic eviction is deferred.
- **Two runs stage the same dataset at once**: one copy happens; the other waits for it and then reuses it.
- **Run ends abnormally** (cancelled, node failure, time limit): the per-run secrets file is still removed; if sopctl cannot confirm removal, it reports this and the next `sopctl status` or `run` retries it.
- **Login node unreachable at job time**: run, status and logs fail with a connection reason and a non-zero exit code; no partial run record claims success.

## Requirements *(mandatory)*

### Functional Requirements

**Container and launcher**

- **FR-001**: sopctl MUST run entirely inside a container image that holds pinned versions of every tool the recipe and sopctl need, and the pinned Soperator recipe release.
- **FR-002**: The image MUST build from the repository with one documented command, natively on an amd64 or arm64 host. Building for another architecture and publishing images are out of scope.
- **FR-003**: A one-command installer for Linux and macOS, run from a clone of the repository, MUST check for Docker or Podman and git, build the image natively, and put a `sopctl` command on the PATH that runs that local image.
- **FR-004**: The launcher MUST mount the workspace read-write and the SSH key read-only, keep credentials in a persistent named volume, and MUST NOT rely on a Docker daemon socket or other Docker-only behaviour.
- **FR-005**: The image MUST NOT contain credentials; all configuration MUST come from the project file, mounted files, environment variables or command arguments.

**Project definition**

- **FR-006**: Each workspace MUST hold exactly one project, defined by `sopctl.yaml` at the workspace root. Everything sopctl generates for it (overrides, saved plans, stage records, plan logs, local run records) MUST live under `.sopctl/` in the workspace, which MUST be git-ignored. The project file MUST define one environment: name, environment tag, Nebius tenant, project and region, GPU platform, node count, storage sizes, SSH public key, state and job storage locations, an optional default experiment tracker, and optional extra labels.
- **FR-007**: sopctl MUST generate the recipe override inputs from the project file and MUST NOT edit the recipe's own files.
- **FR-008**: Each project MUST have isolated Terraform state. On first `up`, sopctl MUST write an ownership marker (project name, environment, Nebius tenant and project) into the state location. It MUST refuse any command that reads or changes remote state when the marker names a different project identity, and the error MUST name the recorded owner.
- **FR-008b**: A Nebius project MUST host at most one sopctl project. In its bootstrap stage, before any Terraform init against remote state or any apply, `up` MUST write a project claim (the same identity) at a location derived only from the Nebius tenant and project, independent of where state is stored. sopctl MUST refuse any command that reads or changes remote state when the claim names a different project identity, and the error MUST name the recorded owner. `down` MUST release the claim only when a successful destroy leaves no managed resources in the project's state (data sources do not count). While protected filesystems remain (FR-025), the project still owns resources in that Nebius project and the claim stays.
- **FR-008a**: `.sopctl/` MUST record the project identity it was generated for. When that identity differs from `sopctl.yaml`, sopctl MUST refuse to proceed and offer a command that clears only the generated local files.
- **FR-009**: A copied workspace, with identifiers in `sopctl.yaml` and credentials changed and `.sopctl/` cleared, MUST produce an independent environment; secrets and state are never copied. An unchanged copy MUST act on the same environment as the original.
- **FR-010**: sopctl MUST apply `environment`, the project name, `managed-by=sopctl` and user labels to every created resource that supports labels, and MUST report resources it could not label.

**Storage**

- **FR-011**: Every storage location MUST be expressed as a standard S3 URL (bucket and optional prefix) together with a provider, either Nebius Object Storage or AWS S3. The provider determines the endpoint and the credential source.
- **FR-012**: The Terraform state location MUST have versioning and state locking enabled (doctor checks both; FR-018).
- **FR-013**: Job storage MUST use one provider per project, with separate buckets or prefixes for training data, code (the training-code snapshots, called the code location), checkpoints and artifacts, and run records, so everything a job needs is in at most two buckets.

**Authentication**

- **FR-014**: `sopctl auth` MUST complete a user sign-in without a browser in the container, by printing a link for the host.
- **FR-015**: `sopctl auth` MUST create or reuse a dedicated service account, add it to the required group, generate its key into the credentials volume, and use it for all later operations. Before creating anything, it MUST show what it will create or reuse (the service account, the group membership and its scope, and a new key with the count of existing keys) and ask for confirmation, or accept `--yes`; `--dry-run` MUST stop after that summary. `sopctl auth --list-keys` MUST list the service account's auth keys.
- **FR-016**: sopctl MUST use one provider CLI profile per project so each project targets its own region.

**Doctor**

- **FR-017**: `sopctl doctor` MUST report each check as pass, warn, fail or skip (skipped because a check it depends on failed), with a reason and a suggested fix. `sopctl up` MUST run the doctor checks before it creates any resource and MUST stop on any `fail`; a `warn` does not stop it. An explicit `--skip-doctor` flag MAY bypass the check, and the bypass MUST be recorded in up's saved log.
- **FR-018**: doctor MUST check at least: identity and token validity; tenant, project and region resolution; the service account's group membership and the caller's right to grant it; object-storage put, get, list and delete with a short-lived key, which is removed afterwards; state versioning and locking; reachability of the control plane and the provider registry; the subnet; Terraform init, validate and format.
- **FR-019**: doctor MUST check the input rules the recipe does not: SSH key present; platform and preset valid in the region; InfiniBand fabric matches the region; an existing filesystem is attached as a submount, not as the jail; o11y off or its profile present; all workers share a CPU architecture; production mode off unless the IAM merge-request URL is set; enough nodes awake (or automatic resume on) for the configured job size.
- **FR-020**: doctor's check list MUST be extended with every snag found during the hand-run of the recipe README.

**Up and down**

- **FR-021**: `sopctl up` MUST save a plan, show its summary, ask for confirmation (or accept an explicit `--yes`), and apply only the saved plan.
- **FR-021a**: Setup that `up` must do before it can plan (issuing a short-lived storage key, creating a missing Nebius state bucket and writing the project claim, FR-008b) MUST be shown before it runs. Creating the bucket or the claim MUST be confirmed (or accepted with `--yes`). `up` MUST NOT create the service account or its group membership: only `auth` does (FR-015), and doctor fails with a pointer to `sopctl auth` when they are missing.
- **FR-022**: Destroying or replacing stateful resources MUST need separate explicit confirmation.
- **FR-023**: up MUST record its stages and resume from the last completed stage after an interruption; re-running up on an unchanged project MUST make no changes. A state lock left by a killed process MUST be clearable with `sopctl state unlock`, after the project name is typed (or given with `--confirm-destroy`).
- **FR-024**: up and down MUST stream their output to the terminal and save it to a log file under `.sopctl/` in the workspace.
- **FR-025**: `sopctl down` MUST show what will be destroyed, need the project name typed (or an explicit destroy flag), keep protected filesystems, delete expired access keys, and release the project claim (FR-008b) when no managed resources are left in state. Protected filesystems (those created with deletion protection) MUST be excluded from the destroy and stay in the project's Terraform state, so a later `up` reuses them and they remain managed by Terraform; the summary MUST list them as kept. A destroy is successful when every resource other than the protected filesystems is destroyed. Deleting a protected filesystem MUST go through Terraform: turn its protection off through the project file, apply that with `up`, then run `down`.

**Verify**

- **FR-026**: `sopctl verify` MUST check the cluster context, pod health, Helm release readiness, SSH to the login node, Slurm node states, and the recipe's quickcheck tests, including multi-node NCCL.
- **FR-027**: verify MUST name each failing node and its state.

**Jobs (demo scope)**

- **FR-028**: A job file MUST name a template (`torchrun` or `raw-sbatch`), the training-code directory (the data scientist's git repo, which can be separate from the sopctl project directory), the resources required (nodes, GPUs per node, time limit, partition), the container image, the storage locations for data and artifacts (checkpoints are synced under the artifacts location, with a configurable sync interval), and the environment variables and secret references the job needs. A secret reference names a source kind and a key (e.g. `env:HF_TOKEN`, `file:/secrets/hf`); secret values MUST NOT appear in the job file.
- **FR-029**: `sopctl run` MUST validate in three layers before submitting: the job file against its schema; the requested resources against the live cluster (nodes, partition, submount size, InfiniBand); and a scheduler dry run that reports whether and when the job would start.
- **FR-030**: `sopctl run` MUST show the rendered batch script, snapshot the training-code repo at its current commit, upload the snapshot to the code location under the run's ID, have the job copy the code onto the cluster's shared filesystem and make sure the dataset is staged (FR-033d) before training starts, submit the job, and follow its logs unless asked to detach. A repo with uncommitted changes MUST be refused unless the user explicitly allows it, and the run record then marks the code as dirty.
- **FR-031**: Checkpoints MUST be written to the shared filesystem and synced to the job's artifacts location in the background during the run, without pausing training, with a final sync at the end of the run.
- **FR-032**: Each run MUST write a run record locally and to the run-records location, holding: the resolved job file and rendered script; the training-code repo's commit SHA (and dirty flag), the container image digest and the sopctl version; the scheduler job ID with elapsed time, exit state, GPU-hours and nodes used; log locations and the experiment-tracker run link (when a tracker is configured); the cluster's Terraform workspace and Soperator version.
- **FR-033**: `sopctl status`, `sopctl logs` and `sopctl runs` MUST report the queue state, follow the output of a job, and list past runs from run records. Interrupting `sopctl run` or `sopctl logs -f` (e.g. with Ctrl-C) MUST stop only the following, never the job, and MUST print the run ID and how to resume watching. `sopctl cancel RUN_ID` MUST cancel a queued or running job only after confirmation (or an explicit `--yes`), and the run record MUST then show it as cancelled.
- **FR-033a**: At submit time, sopctl MUST resolve each secret reference from its source (host environment variable or mounted secrets file), write the values to a per-run file on the cluster that only the job's user can read (in this feature, the shared cluster user; see FR-033f), have the job load it as environment variables, and delete it when the run ends, whether it succeeded or failed. Secret values MUST NOT be uploaded to object storage or written to run records; run records hold only the references.
- **FR-033b**: Secret resolution MUST treat each source kind as a separate, pluggable resolver, so a new provider (e.g. PAM or a secrets manager) can be added without changing job files or other resolvers. Only `env` and `file` sources are built in this feature.
- **FR-033c**: The project or job file MAY name one experiment tracker by kind, address, project or experiment name, and a credential secret reference. sopctl MUST pass the tracker's standard settings to the job as environment variables (resolving the credential as in FR-033a) and record the tracker run link in the run record. Tracker kinds MUST be pluggable; MLflow and Weights & Biases MUST be supported. With no tracker configured, jobs MUST run unchanged, with metrics in the logs only.
- **FR-033d**: Datasets MUST be staged into a shared cache on the cluster's shared filesystem, keyed by bucket path and source checksum. A staged, unchanged dataset MUST be reused; a changed source MUST be copied again. `sopctl data stage <job file>` MUST stage a job's data ahead of time, and `sopctl run` MUST stage automatically on a cache miss. Concurrent staging of the same dataset MUST copy it only once.
- **FR-033e**: The project MUST provide a documented training-repo contract (the files, entry point and job file a repo needs for sopctl to accept it as a training job) and an example training repo that meets it and runs the demo fine-tune.
- **FR-033f**: In this feature, all sopctl users of a project share one cluster identity: they connect with the project's SSH key, and jobs run as the cluster's root user. A data scientist needs a copy of the project workspace and that key, and no separate cluster account. Documentation MUST state that anyone with the project's SSH key has full control of the cluster and can read every run's secrets file, and that every user's auth key acts as the project's service account, which has tenant-wide `editors` rights.

**Cross-cutting**

- **FR-034**: Every command MUST support human-readable output and a `--json` machine-readable output, and MUST return a non-zero exit code on failure.
- **FR-035**: Credentials, tokens, keys and kubeconfig contents MUST NOT appear in output, logs, run records or JSON, including in streamed tool output.
- **FR-036**: All operations MUST live in a shared core that a later web UI can call, so the UI adds no logic of its own.
- **FR-037**: Mutating operations that sopctl performs through provider CLIs or APIs instead of Terraform (service account and key creation, short-lived storage keys, job submission) MUST be listed with their reason in the plan.

### Key Entities

- **Project**: one environment, one per workspace (`sopctl.yaml`). Name, environment tag, Nebius tenant, project and region, cluster sizing, SSH key, storage locations, labels. It maps to one Terraform state and one provider CLI profile.
- **Storage Location**: an S3 URL (bucket and prefix) plus a provider (Nebius or AWS) that resolves the endpoint and credentials. Used for state, data, job files and code, checkpoints and artifacts, and run records.
- **Generated Override**: the recipe inputs derived from a project, written beside the unchanged recipe.
- **Check Result**: a doctor or verify check's id, status (pass, warn, fail or skip), reason and fix.
- **Stage Record**: the progress of up or down by stage, used to resume.
- **Ownership Marker**: the project identity (name, environment, Nebius tenant and project) recorded in a state location on first `up`; used to refuse commands from a mismatched project.
- **Project Claim**: the same identity, recorded at a location derived from the Nebius tenant and project on first `up` and released by `down`; makes a Nebius project host at most one sopctl project.
- **Training-Code Repo**: the data scientist's own git repo holding the training code and job file. It is snapshotted per run at a commit, and is separate from sopctl's own repo.
- **Staged Dataset**: a cached copy of a bucket dataset on the shared filesystem, identified by bucket path and source checksum, with its size and last use; reused across runs.
- **Experiment Tracker**: an optional external service (MLflow, Weights & Biases, others later) named by kind, address and credential reference; sopctl configures jobs to use it but never hosts it.
- **Secret Reference**: a source kind plus a key that names where a secret's value comes from at submit time; the value itself is never stored by sopctl.
- **Job File**: what to run, on what resources, with which image, training-code repo and data, and where its outputs go.
- **Run Record**: what ran, with what, on which cluster, and how it went; stored locally and in object storage.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: On a host with only a container runtime and git, a user goes from running the installer to a doctor result in under 15 minutes, excluding sign-in approval time.
- **SC-002**: sopctl runs the same way under Docker and rootless Podman, on Linux amd64 and macOS arm64 (four combinations).
- **SC-003**: For each known misconfiguration in FR-019, and each snag recorded from the hand run, doctor reports a failing check with a reason and a fix, and creates no billable resources, in 100% of seeded cases.
- **SC-004**: A second `sopctl up` on an unchanged project reports zero changes; an up interrupted at any stage completes on re-run without manual cleanup.
- **SC-005**: On a healthy 2-node cluster, `sopctl verify` completes in under 15 minutes and passes; with one node drained it fails and names that node.
- **SC-006**: The demo job runs across 2 nodes × 8 GPUs and finishes in 15 to 20 minutes, with loss values visible in the logs and at least one checkpoint in the artifacts location.
- **SC-007**: Every finished run has a run record with all fields in FR-032, readable both locally and from object storage.
- **SC-008**: A workspace copied with only identifiers and credentials changed deploys a second environment that shares no state with the first. In 100% of seeded half-edited copies (identifier changed, state location or Nebius project not), sopctl refuses before changing any remote resource.
- **SC-009**: A scan of all output, logs, run records and JSON from a full demo pass (auth, doctor, up, verify, run, down) finds zero credentials.
- **SC-010**: The live demo (doctor, a no-change plan, verify, and the training job) runs end to end without manual commands outside sopctl.

## Assumptions

- **Order of work**: as soon as the base container with all required tools is ready, the first development task is to run the recipe README by hand inside it (source `.envrc`, init, apply, quickcheck including multi-node NCCL, then a plain batch fine-tune). Every snag is logged and feeds FR-020 and the generated override defaults. The hand-run plain batch job is the demo-day fallback.
- The target is the self-deployed Soperator Terraform recipe at a pinned release (currently 5.1.0-1, upstream commit `02854da7`), not Managed Soperator or Soperator Pro.
- The demo cluster is 2 worker nodes with 8 GPUs each, on whichever GPU platform the tenant's quota provides (H100, H200, B200 or GB300). The platform is a project-file value, not hard-coded.
- **Training-repo contract**: an early job-layer task writes down what a training-code repo must contain to be accepted as a job, and builds an example repo for the demo fine-tune that meets it.
- The cluster is provisioned before demo day; the roughly 40-minute apply is shown from a recording, not live.
- Terraform state defaults to the recipe's own Nebius Object Storage location. AWS S3 is supported through the same S3 URL model. Cloudflare R2 is out of scope here.
- Labels are applied through the recipe's inputs and sopctl-owned resources only. User labels are optional; `environment`, `sopctl-project` and `managed-by` are always applied. The pinned recipe's only labels input is worker `extra_labels`, so most recipe resources stay unlabelled: they are reported by `up`, not patched (the recipe is wrapped, not forked), and the gap is recorded as an exception in the plan. The hand run checks whether `extra_labels` reach Nebius resource labels and whether the Nebius provider supports provider-wide default labels, which sopctl would then set through a generated override file.
- A cost estimate, budget guard and automatic teardown are deferred; up still shows the GPU node count and platform in its summary.
- **Image**: Ubuntu 26.04 LTS pinned by digest; Python 3.14 from the distribution in a virtual environment. Every host builds its own image locally; the sopctl image is not pushed to any registry. The demo's training image is separate: the cluster pulls it, so it is pushed to Nebius Container Registry (FR-033e).
- Windows is supported only through Docker Desktop with WSL2, on a best-effort basis; installer polish is deferred.
- **Access model**: everyone who uses a project (platform engineer and data scientists) is trusted with the project's SSH key and cluster root, and with an auth key for the project's service account, which has tenant-wide `editors` rights. Per-user cluster accounts, per-user secret isolation and a narrower service account for running jobs are deferred to a later spec.
- Secret providers beyond host environment variables and mounted files (PAM, Nebius MysteryBox, AWS Secrets Manager) are deferred; only the pluggable structure is in scope.
- Hosting an experiment tracker, and comparison views across runs, are deferred; the demo uses an existing tracker (e.g. Nebius Managed MLflow or Weights & Biases) if one is available, otherwise logs.
- How the training code reports its tracker run link back to sopctl is part of the training-repo contract (FR-033e).
- The orchestrator language and the job-file format details are decided in the plan, not here.
