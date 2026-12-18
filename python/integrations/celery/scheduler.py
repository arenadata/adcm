# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from functools import partial
from operator import attrgetter, itemgetter
from typing import NewType, cast
import logging

from celery import Celery
from core.action import (
    UNFINISHED_STATUSES,
    ExecutionStatus,
    JobShortInfo,
    TaskRunnerEnvironment,
    TaskShortInfo,
    WorkerInfo,
)
from core.action.job import JobRepoI, JobShortFilter
from core.action.scheduler import LivenessReport, TaskLivenessStatus, TaskMonitor, TaskQueuer, Terminator
from core.types import JobID, TaskID
from django.db import DatabaseError
from django.db.transaction import atomic

from integrations.celery.pg.kombu import list_messages
from integrations.celery.tasks import run_scheduled_task

monitor_logger = logging.getLogger("scheduler.monitor")

CeleryMonitorTrustGap = NewType("CeleryMonitorTrustGap", timedelta)


@dataclass(frozen=True, slots=True)
class MessageIndex:
    celery_task_ids: frozenset[str]
    adcm_job_ids: frozenset[JobID]

    def has_message_for_job(self, job: JobShortInfo) -> bool:
        return job.id in self.adcm_job_ids or (
            job.worker.worker_id is not None and job.worker.worker_id in self.celery_task_ids
        )


class TaskState(int, Enum):
    """
    Result of analysis of task liveness
    """

    TASK_ON_WORKER = 21
    TASK_IN_QUEUE = 20
    JOBS_ON_WORKER = 11
    JOBS_IN_QUEUE = 10
    NOTHING_ALIVE = 0


@dataclass(slots=True)
class TaskStateReport:
    created_at: datetime = field(compare=False, default_factory=partial(datetime.now, tz=timezone.utc))
    state: TaskState = TaskState.NOTHING_ALIVE
    sus: dict[JobID, ExecutionStatus] = field(default_factory=dict)

    def bump_state(self, candidate: TaskState) -> None:
        """Set status if it's greater than current one"""
        if candidate > self.state:
            self.state = candidate


class CeleryTaskQueuer(TaskQueuer):
    env = TaskRunnerEnvironment.CELERY

    def queue(self, task_id: TaskID) -> WorkerInfo:
        # disabled during jobs.scheduler/integrations.celery move, code wasn't pyright-checked before, must be reviewed
        result = run_scheduled_task.delay(task_id=task_id)  # pyright: ignore[reportCallIssue]

        return WorkerInfo(environment=self.env, worker_id=result.id)


@dataclass(slots=True)
class CeleryTerminator(Terminator):
    app: Celery
    repo: JobRepoI

    def terminate_task(self, task: TaskShortInfo) -> None:
        with atomic():
            self.repo.change_status_of_task_jobs(
                task_id=task.id, previous=(ExecutionStatus.CREATED,), new=ExecutionStatus.REVOKED
            )

        jobs = self.repo.find_jobs_short(JobShortFilter(task_ids=[task.id]))
        # we assume that jobs can't be in scheduled/queued statuses,
        # when REVOKING/TERMINATING is uninteresting for this process,
        # it should be independent (at least I see it like that for now)
        running_jobs = tuple(job for job in jobs if job.status == ExecutionStatus.RUNNING)
        job_id_celery_task_id_pairs = tuple(map(attrgetter("id", "worker.worker_id"), running_jobs))

        celery_task_ids = list(filter(None, map(itemgetter(1), job_id_celery_task_id_pairs)))
        if celery_task_ids:
            self.app.control.revoke(task_id=celery_task_ids)

        # there should be exactly 1 running job, so it isn't big N+1 problem
        for job_id, celery_task_id in job_id_celery_task_id_pairs:
            self.send_stop_executor_signal_for_job(job_id=job_id, celery_task_id=celery_task_id)

    def terminate_job(self, job: JobShortInfo) -> None:
        self.send_stop_executor_signal_for_job(job_id=job.id, celery_task_id=job.worker.worker_id)

    def send_stop_executor_signal_for_job(self, job_id: int, celery_task_id: str | int | None) -> None:
        self.app.control.broadcast(
            "stop_executor", arguments={"task_id": celery_task_id, "adcm_job_id": str(job_id or "")}
        )


def detect_task_state(
    task: TaskShortInfo,
    jobs: list[JobShortInfo],
    celery_ids_from_workers: set[str],
    message_index: MessageIndex,
) -> TaskStateReport:
    report = TaskStateReport()

    # No short-circuiting in here mostly for easier analysis if something will go wrong later.
    # Now I expect that no job will be in running/"queued" state, so nothing to suspect.
    task_celery_id = task.worker.worker_id
    if task_celery_id in celery_ids_from_workers:
        report.bump_state(TaskState.TASK_ON_WORKER)

    if task_celery_id in message_index.celery_task_ids:
        report.bump_state(TaskState.TASK_IN_QUEUE)

    for job in jobs:
        if job.status not in UNFINISHED_STATUSES:
            continue

        if job.worker.worker_id in celery_ids_from_workers:
            report.bump_state(TaskState.JOBS_ON_WORKER)
        elif message_index.has_message_for_job(job):
            report.bump_state(TaskState.JOBS_IN_QUEUE)
        elif job.status != ExecutionStatus.CREATED:
            # Ignoring "simply" CREATED for now, but there are two notable cases:
            # 1. Celery has taken job into work, but failed to update status -> "ghost" job ignored in monitoring.
            # 2. Listing all created outside queue/inspect as suspicious may be used for detecting stale jobs,
            #    but I see no difference in it from non listing it at all for now.
            report.sus[job.id] = job.status

    return report


def calculate_liveness_status(
    current: TaskStateReport,
    previous: TaskStateReport | None,
    trust_gap: timedelta,
) -> tuple[TaskLivenessStatus, TaskStateReport]:
    """
    Determine if task can be considered alive based on current and previous reports.
    Returns liveness status and report to give to next iteration's call to this function.
    """
    time_since_previous_report: timedelta = (
        current.created_at - previous.created_at if previous else timedelta(seconds=0)
    )
    trust_gap_exceeded = time_since_previous_report >= trust_gap

    if previous != current:
        # Something's changed, need to wait more
        return TaskLivenessStatus.ALIVE, current

    # `previous` is not `None` at this point, since `None` != any current report.
    previous = cast(TaskStateReport, previous)

    match current.state:
        case TaskState.TASK_ON_WORKER | TaskState.JOBS_ON_WORKER:
            return TaskLivenessStatus.ALIVE, current

        case TaskState.TASK_IN_QUEUE:
            if trust_gap_exceeded:
                # There's nothing exactly wrong with task being in queue for too long,
                # but for cases like termination it makes sense to act on it,
                # so this function returns UNKNOWN as a marker for caller to (maybe) act upon.
                # See similar case for jobs in queue.
                return TaskLivenessStatus.UNKNOWN, previous

            # Returning previous for gap-tracking purpose.
            return TaskLivenessStatus.ALIVE, previous

        case TaskState.JOBS_IN_QUEUE:
            if trust_gap_exceeded:
                # Since nothing has changed, need to see if task is on "waiting" list or all running are dead
                suspicious_non_created = {
                    job_id for job_id, status in previous.sus.items() if status != ExecutionStatus.CREATED
                }
                if suspicious_non_created:
                    # Stuck found, all possibly running stayed in dead above trust gap,
                    # no need to wait for queued ones to start.
                    # `previous` is not `None` at this point, since `None` != any current report.
                    return TaskLivenessStatus.DEAD, previous

                # When all jobs are in queue, it is difficult to determine if task is just waiting or stuck dead,
                # so it's up to user to act on it for now
                # (thou some cases may be covered with worker liveness analysis).
                return TaskLivenessStatus.UNKNOWN, previous

            return TaskLivenessStatus.ALIVE, previous

        case TaskState.NOTHING_ALIVE:
            if trust_gap_exceeded:
                # Nothing's alive/changed during trust gap => consider dead.
                return TaskLivenessStatus.DEAD, previous

            return TaskLivenessStatus.UNKNOWN, previous


@dataclass(slots=True)
class CeleryTaskMonitor(TaskMonitor):
    celery: Celery
    job_repo: JobRepoI
    trust_gap: CeleryMonitorTrustGap
    reports_watchlist: dict[TaskID, TaskStateReport] = field(default_factory=dict, init=False, repr=False)

    def analyze_liveness(self, tasks: Iterable[TaskShortInfo]) -> LivenessReport:
        messages = retrieve_message_index()
        known_celery_task_ids = self.retrieve_known_celery_task_ids()
        # requesting jobs after celery inspect, because celery registeres task id before it appears in database
        tasks_with_jobs = self.retrieve_jobs_for_tasks(tasks)

        monitor_logger.debug("Known celery task ids: %s", known_celery_task_ids)

        current_task_ids = {task.id for task, _ in tasks_with_jobs}
        # Drop saved UNKNOWN snapshots for tasks no longer included in this pass,
        # e.g. tasks that finished or became BROKEN and left the QUEUED/RUNNING/TERMINATING selection.
        for task_id in self.reports_watchlist.keys() - current_task_ids:
            self.reports_watchlist.pop(task_id, None)

        result = defaultdict(list)
        for task, jobs in tasks_with_jobs:
            report = detect_task_state(
                task=task, jobs=jobs, celery_ids_from_workers=known_celery_task_ids, message_index=messages
            )

            liveness_status, report_to_store = calculate_liveness_status(
                current=report, previous=self.reports_watchlist.get(task.id), trust_gap=self.trust_gap
            )

            self.reports_watchlist[task.id] = report_to_store

            if task.status == ExecutionStatus.TERMINATING and liveness_status == TaskLivenessStatus.UNKNOWN:
                # Most likely, termination is stuck, so makes sense to consider it dead and move through broken path.
                liveness_status = TaskLivenessStatus.DEAD

            result[liveness_status].append(task)

        monitor_logger.debug("Liveness check resul: %s", result)

        return result

    def retrieve_known_celery_task_ids(self) -> set[str]:
        celery_inspect = self.celery.control.inspect()
        reserved_celery_tasks = celery_inspect.reserved() or {}
        scheduled_celery_tasks = celery_inspect.scheduled() or {}
        active_celery_tasks = celery_inspect.active() or {}
        reserved_ids = {task["id"] for worker_tasks in reserved_celery_tasks.values() for task in worker_tasks}
        scheduled_ids = {
            task["request"]["id"] for worker_tasks in scheduled_celery_tasks.values() for task in worker_tasks
        }
        active_ids = {task["id"] for worker_tasks in active_celery_tasks.values() for task in worker_tasks}

        return reserved_ids | scheduled_ids | active_ids

    def retrieve_jobs_for_tasks(
        self, tasks: Iterable[TaskShortInfo]
    ) -> tuple[tuple[TaskShortInfo, list[JobShortInfo]], ...]:
        tasks_to_analyze = tuple(tasks)

        # requesting jobs after celery inspect, because celery registeres task id before it appears in database
        jobs: tuple[JobShortInfo, ...] = tuple(
            self.job_repo.find_jobs_short(JobShortFilter(task_ids=map(attrgetter("id"), tasks_to_analyze)))
        )

        jobs_per_task: dict[int, list[JobShortInfo]] = defaultdict(list)
        for job in jobs:
            jobs_per_task[job.task_id].append(job)

        return tuple((task, jobs_per_task.get(task.id, [])) for task in tasks_to_analyze)


def retrieve_message_index() -> MessageIndex:
    """Read visible and claimed messages once and index both Celery UUIDs and ADCM job IDs."""
    try:
        messages = list_messages()
    except DatabaseError:
        monitor_logger.exception("Failed to read Kombu messages due to a database or connection error")
        return MessageIndex(celery_task_ids=frozenset(), adcm_job_ids=frozenset())

    celery_task_ids = set()
    adcm_job_ids = set()
    for message in messages:
        if message.error is not None:
            monitor_logger.debug(message.error)
            continue
        if message.celery_task_id is not None:
            celery_task_ids.add(message.celery_task_id)
        if message.adcm_job_id is not None:
            adcm_job_ids.add(message.adcm_job_id)

    return MessageIndex(
        celery_task_ids=frozenset(celery_task_ids),
        adcm_job_ids=frozenset(adcm_job_ids),
    )
