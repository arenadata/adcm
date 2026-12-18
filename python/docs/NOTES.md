# Notes

Commentary on non-obvious feature implementations: the kind of context that's useful while working with a feature,
but doesn't fit into [`ARCHITECTURE.md`](ARCHITECTURE.md) or [`CODESTYLE.md`](CODESTYLE.md) and isn't reliably found
if left only as comments scattered across the code.

To add a note, add a new section below with:
- Feature name as the heading
- Related tasks
- Authors/editors
- A short explanation of what's non-obvious about it and why it's implemented the way it is

Keep entries updated as the described behavior changes; stale notes are worse than no notes.

## Ansible environments per bundle contract

- Related tasks: ADCM-8521
- Authors/editors: Aleksandr Alferov

The image temporarily ships both musl and glibc builds of ansible `2.21`. The environments are not relocatable
(the build prefix is baked into the ELF interpreter, RPATHs and shebangs), so each one lives in `/venv` exactly where
its ansible image builds it:

- `/venv/2.16`: musl (there is no glibc build of `2.16`: contract `2.2` doesn't support it);
- `/venv/2.21`: glibc;
- `/venv/2.21-musl`: musl.

The `venv` value bundles declare is **not** changed: the directory is resolved at job run time by
`cm.legacy.utils.get_venv_dir_name` from the declared `venv` and the bundle's `contract_version`:

| `venv` | `contract_version`     | directory         |
|--------|------------------------|-------------------|
| `2.21` | `2.2` and newer        | `/venv/2.21`      |
| `2.21` | `1.0`, `2.0`, `2.1`    | `/venv/2.21-musl` |
| `2.16` | any (up to `2.1`)      | `/venv/2.16`      |
| `adcm` | any                    | `/venv/adcm`      |

Only `venv` values listed in `VENVS_WITH_MUSL_BUILD` (`2.21`) have a separate musl directory.

The same directory is used for `PATH` and `ANSIBLE_COLLECTIONS_PATH`, so the `arenadata.adcm` collection is copied
into each environment (see `Dockerfile`, `Dockerfile.redos`).

Once musl builds are dropped, remove `get_venv_dir_name` and the `2.21-musl` environment from the Dockerfiles.

## Сelery Task Monitoring

- Related tasks: ADCM-8495, ADCM-8618
- Authors/editors: Ikonnikova Polina, Araslanov Egor

The scheduler passes adcm tasks in `QUEUED`, `RUNNING`, and `TERMINATING` that run through celery
to `CeleryTaskMonitor`. The monitor evaluates each task's liveness by examining its jobs.

### Settings

The scheduler process's environment variables configure intervals in seconds:

| Variable | Purpose |
|----------|---------|
| `SCHEDULER_JOB_MONITOR_POLL_INTERVAL` | Interval between monitoring checks |
| `SCHEDULER_JOB_INACTIVITY_THRESHOLD` | Trust gap: how long a job may continuously remain untracked with the same adcm status |

### One monitoring pass

`CeleryTaskMonitor.analyze_liveness` performs the following steps:

1. Retrieves information about Kombu messages and known celery tasks.
2. Loads the jobs of the adcm tasks being checked.
3. Updates monitoring data saved from the previous check.
4. Determines each task's liveness considering trust gap.
5. Returns tasks grouped by `ALIVE`, `UNKNOWN`, and `DEAD`.

### Algorithm

> Changed during ADCM-8618, see previous description/implementation in VCS

A report containing intermediate task status and collection of suspicious jobs is created on each iteraration per monitored task.

Intermediate status is the "summary" of current task/job presense analysis.
It is set to the most positive rank that can be set given task/job presence in celery inspect responses or message queue.
Suspicious jobs are unfinished ones (except CREATED) that aren't present in inspect/messages.

Final verdict on task's status takes current, previous report and trust gap into account.
For task to be set to broken it has to stay in faulty position for a time equal or greater than trust gap allows.
Faulty position means that there are no task/jobs on workers and either no queued jobs or non-created jobs in suspicious.

There is a place for race when some non-created failed and some in queued getting to running during monitoring iteration,
but it shouldn't be a problems since everything that was working during trust gap finished (if can), 
so stopping will be at early stage at worst.

Note that task own status is not taken into account, which means that "stuck" queued/terminations go via same process for now.
Intermediate state shouldn't be concerned by that, but function determining liveness status should.

## Explicit locks

- Related tasks: ADCM-8345
- Authors/editors: Egor Araslanov

It was decided to have explicit database-based locks for operations performed within jobs: internal scripts and ansible plugins.

Aim is to prevent random write conflicts changing them to strictly sequential operations.
Note that API operations can still be performed in parallel to job ones and one another.

Current lock is on transaction level, unleashed with commit/rollback.
It's not a context manager for that reason exactly, which should a bit leakage between core and implementation, but it's considered ok.

Interface is defined in `core.locks`, implementation in `cm.impl` with postgres-dependant `pg_advisory_xact_lock` usage.
Since this lock requires 2 integers to specify namespace and some "lock id", we use following format `4TTCCC` to define namespace:
- `4` - constant meaning Arenadata/ADCM (4-A)
- `TT` - object type code as 2 decimal numbers:
   - `0X` - reserved for "management"-level entities
   - `10` - `ADCM`
   - `11` - `Provider`
   - `12` - `Host`
   - `13` - `Cluster`
   - `14` - `Service`
   - `15` - `Component`
- `CCC` - lock "aspect" code to allow multiple granual locks on given object (`000` - reserved for "whole object"), 
  other codes can be checked in implementation

Note that advisory locks doesn't mean any semantics in namespaces, format above is self-made,
just "some sense" is added to it, so may be reworked later if required.
## Task's mapping delta: who writes it, who reads it, what is assumed

**Related tasks:** ADCM-8482 (cross-cluster bundle integration: `host_manage` / `host_group_manage` internal scripts)

`TaskLog.hostcomponentmap` stores a task's mapping delta (`core.action.types.TaskMappingDelta`). Three different
parties write or read it, and the code relies on assumptions that:

**Regular (non-wizard) actions.** An action declaring `hc_acl` launches through the mapping path: the submitted
mapping is checked at launch and stored as the task's delta (`use_cases/transition/job/schedule.py`). The inventory of
every job of the task takes the delta when one exists (`prepare_ansible_inventory`) - after ADCM-8482 the gate is
"the delta exists", which is equivalent to "the action declared `hc_acl`" only because declaring it always stores a
delta, possibly an empty one. `hc_apply` and the task finalizer commit the delta with `check_nothing`, so the
launch-time check is meant to be the single gate. A delta written after launch - the `host_manage` script's
`mapping_rules` - would reach the cluster unchecked, so the script checks the merged delta itself before storing it
(`check_host_component_mapping_change`, the same checks as the launch path).

**Wizard actions.** Wizard steps run as separate tasks with `task.action_process` set, and their mapping does not go
through the task's delta at all: the inventory uses the process's cumulative delta (`process_mapping_delta`), and
`hc_apply` reads the delta accumulated by the wizard steps. The task-level delta of a wizard step task stays `None`
(`set_post_init_task_attributes` is called without it in `use_cases/wizard.py`).

**Assumptions to recheck when `hc_acl` processing changes:**
- a task carries at most one mapping delta: the launch delta plus, possibly, additions a script of the same task made
  before `hc_apply` runs;
- nothing validates a delta at commit time - every writer must validate before storing;
- the wizard script schema (`DynamicWizardScript`) does not include `host_manage`, so a script-written task delta can
  only exist on a regular action; if wizard steps ever gain that ability, both delta readers (inventory preparation
  and `hc_apply`) have to learn to merge it with the process cumulative delta instead of ignoring it.
