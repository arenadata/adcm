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

from dataclasses import dataclass
from typing import Literal
import logging

from audit.alt.core import NameHalfSplitter
from cm.converters import action_target_type_to_model, core_type_to_model
from cm.legacy.services.concern.locks import (
    delete_task_flag_concern,
    delete_task_lock_concern,
)
from cm.legacy.services.job.run import create_related_configs
from cm.legacy.services.job.run.audit import audit_task_finish
from cm.legacy.services.job.run.runners import (
    NO_PROCESS_PID,
    EventNotifier,
    set_hostcomponent,
    update_object_maintenance_mode,
)
from cm.transition.status import StatusScenarios
from core.action import (
    UNFINISHED_STATUSES,
    CallingProcess,
    ExecutionStatus,
    Task,
    TaskOwner,
    is_operation_step_task,
)
from core.action.job import JobRepoI, JobShortFilter, JobUpdateDTO, TaskShortFilter, TaskUpdateDTO
from core.action.job.errors import MissingActionError
from core.action.job.operations import (
    TaskCompletionStatus,
    calculate_owner_state_changes,
    calculate_task_final_status,
)
from core.action.operations import flatten_execution_plan, to_rich_job, to_rich_jobs
from core.action.scheduler import ProcessStarter
from core.action.types import JobSpecV1, RichJob, StateChanges
from core.cluster import ClusterService
from core.config import ConfigRepoI, ConfigService
from core.legacy.job.runners import ExecutionTargetFactory, ExternalSettings, RunnerEnvironment
from core.object.repo import ObjectRepoI
from core.result import Fail, Success
from core.scenarios.concern import ConcernScenarios
from core.settings import Directories
from core.spec.types import FullSpecKey
from core.types import PID, ActionTargetDescriptor, ADCMCoreType, CoreObjectDescriptor, JobID, TaskID
from django.db.transaction import atomic
from use_cases.wizard import CompleteWizardOperationStep

# NOTE:
#  Type checker errors are ignored for now, because it's problematic to resolve it now reasonably

logger = logging.getLogger("task-runner")


@dataclass(slots=True)
class TaskDescription:
    # plan defines how jobs are run (order, grouping), jobs are looked up in `jobs` by plan keys
    plan: JobSpecV1
    jobs: dict[FullSpecKey, RichJob]


@dataclass(slots=True)
class StartTask:
    job_repo: JobRepoI
    concern_scenarios: ConcernScenarios
    process_starter: ProcessStarter
    directories: Directories

    # `__call__` instead of `.do()`: this needs to be a plain callable to satisfy the `TaskStarter` protocol
    # used by `_ScheduleTask`/wizard, which just invoke it as `starter(id)`
    def __call__(self, task_id: TaskID) -> PID:
        task = self.job_repo.get_task(id=task_id)

        # the concern is named after the job that runs first, which the plan's order decides
        plan = self.job_repo.get_execution_plan(task_id=task_id)
        first_key = flatten_execution_plan(plan)[0]

        task_jobs = self.job_repo.find_jobs_short(JobShortFilter(task_ids=[task_id]))
        jobs_by_key = to_rich_jobs(spec=plan, jobs=task_jobs)
        first_job = jobs_by_key[first_key]

        self.concern_scenarios.create_job_concern(task=task, first_job=first_job, execution_plan=plan)

        return self.process_starter.start(
            task_id=task_id, code_dir=self.directories.code, log_dir=self.directories.logs
        )


@dataclass(slots=True)
class SetTaskToRunning:
    repo: JobRepoI
    notifier: EventNotifier

    def do(
        self, task_id: TaskID, environment: RunnerEnvironment
    ) -> Success[TaskDescription] | Fail[Literal["terminating"]]:
        status = ExecutionStatus.RUNNING

        with atomic():
            task = next(iter(self.repo.find_tasks_short(TaskShortFilter(ids=[task_id]))))
            if task.status == ExecutionStatus.TERMINATING:
                return Fail("terminating")

            plan = self.repo.get_execution_plan(task_id=task_id)
            task_jobs = self.repo.find_jobs_short(JobShortFilter(task_ids=[task_id]))
            jobs_by_key = to_rich_jobs(spec=plan, jobs=task_jobs)

            to_update = TaskUpdateDTO(pid=environment.pid, start_date=environment.now(), status=status)
            self.repo.update_task(id=task_id, data=to_update)

        self.notifier.send_task_status_update_event(task_id=task_id, status=status.value)

        return Success(TaskDescription(plan=plan, jobs=jobs_by_key))


@dataclass(slots=True)
class RunJob:
    repo: JobRepoI
    concern_scenarios: ConcernScenarios
    target_factory: ExecutionTargetFactory
    cluster_service: ClusterService
    config_service: ConfigService
    external_settings: ExternalSettings
    config_repo: ConfigRepoI

    def do(
        self, task_id: TaskID, job_id: JobID, environment: RunnerEnvironment
    ) -> Literal[ExecutionStatus.SUCCESS, ExecutionStatus.FAILED, ExecutionStatus.REVOKED, ExecutionStatus.ABORTED]:
        with atomic():
            task = self.repo.get_task(id=task_id)

            found_jobs = self.repo.find_jobs_short(JobShortFilter(ids=[job_id]))
            runtime = next(iter(found_jobs))

            if runtime.status == ExecutionStatus.REVOKED:
                return runtime.status

            plan = self.repo.get_execution_plan(task_id=task_id)
            job = to_rich_job(spec=plan, job=runtime)

            execute_target = self.target_factory(task=task, job=job, configuration=self.external_settings)
            executor = execute_target.executor

            # prepare job environemnt
            (self.external_settings.adcm.run_dir / str(job_id) / "tmp").mkdir(parents=True, exist_ok=True)

            for prepare_environment in execute_target.environment_builders:
                prepare_environment(
                    task=task,
                    job=job,
                    configuration=self.external_settings,
                    cluster_service=self.cluster_service,
                    config_service=self.config_service,
                )

            create_related_configs(job_id=job_id, owner=task.owner, config_repo=self.config_repo)  # pyright: ignore[reportArgumentType]

            to_update = JobUpdateDTO(status=ExecutionStatus.RUNNING, start_date=environment.now())
            self.repo.update_job(id=job_id, data=to_update)

            self.concern_scenarios.update_job_concern(task=task, job=job, execution_plan=plan)

        try:
            # Executor launch moved outside of transaction,
            # so internal scripts won't have one extra layer of transaction and go through CREATED->RUNNING->FINAL flow.
            # Yet pid association is now moved in time, so it's possible to have RUNNING without pid.

            executor.execute()
            to_update = JobUpdateDTO(pid=getattr(execute_target.executor.process, "pid", NO_PROCESS_PID))
            self.repo.update_job(id=job_id, data=to_update)
        except:
            to_update = JobUpdateDTO(status=ExecutionStatus.BROKEN)
            self.repo.update_job(id=job_id, data=to_update)

            raise

        result = executor.wait_finished().result

        if not result:
            raise RuntimeError("Unexpectedly no result written after executor is finished")

        if result.code == -15:
            job_status = ExecutionStatus.ABORTED
        elif result.code == 0:
            job_status = ExecutionStatus.SUCCESS
        else:
            job_status = ExecutionStatus.FAILED

        # Since the connection was opened outside of the Django request-response cycle and can be open for a long time,
        # you must explicitly close old and unusable connections.
        self.repo.close_old_connections()

        with atomic():
            self.repo.update_job(id=job_id, data=JobUpdateDTO(status=job_status, finish_date=environment.now()))

            # There a some approaches to implement finalizers:
            #  1. "safe" finalizers that doesn't invoke their own errors, fail task on first error
            #  2. catch all finalizers' exceptions, write as error, continue task
            #  3. catch finalizers' exceptions, write as error, let all finalizers finish, fail task on error
            #
            # Currently **3rd** one is implemented,
            # meaning we'll try to execute all specified finalizers,
            # log their exceptions and raise the last exception
            exception_to_raise = None
            for finalizer in execute_target.finalizers:
                try:
                    finalizer(job=job)
                except Exception as err:
                    exception_to_raise = err
                    message = "Unhandled exception occurred during after-job finalization"
                    logger.exception(message)

            if exception_to_raise:
                raise exception_to_raise

        return job_status


@dataclass(slots=True)
class UpdateCallingProcess:
    job_repo: JobRepoI
    complete_wizard_operation: CompleteWizardOperationStep

    # It seems this is more of a scenario than a use case, for now it will stay here.
    def do(self, process: CallingProcess, task: Task, task_owner: TaskOwner | None, task_status: ExecutionStatus):
        from cm.legacy.services.action_process.types import ProcessContext
        from cm.models import Action

        if not (task_owner and task.target):
            raise RuntimeError("Task has no owner/target")

        owner = CoreObjectDescriptor(id=task_owner.id, type=task_owner.type)
        target = ActionTargetDescriptor(id=task.target.id, type=task.target.type)
        process_context = ProcessContext(
            action=self.job_repo.get_action(id=task.action.id),
            action_orm=Action.objects.get(id=task.action.id),
            owner=owner,
            owner_orm=core_type_to_model(owner.type).objects.get(id=owner.id),  # pyright: ignore[reportArgumentType]
            target=target,
            target_orm=action_target_type_to_model(target.type).objects.get(id=target.id),  # pyright: ignore[reportArgumentType]
        )

        self.complete_wizard_operation.do(
            process_id=process.id,
            process_sync_key=process.sync_key,
            step_id=process.step_id,
            process_context=process_context,
            is_operation_success=task_status == ExecutionStatus.SUCCESS,
        )


@dataclass(slots=True)
class FinalizeTask:
    job_repo: JobRepoI
    object_repo: ObjectRepoI
    notifier: EventNotifier
    status_scenarios: StatusScenarios
    cluster_service: ClusterService

    update_calling_process: UpdateCallingProcess

    audit_name_splitter: NameHalfSplitter

    def do(
        self,
        task_id: TaskID,
        environment: RunnerEnvironment,
    ):
        with atomic():
            task = self.job_repo.get_task(id=task_id)

            # jobs that weren't started by now won't ever be, final status should see them as revoked
            self.job_repo.change_status_of_task_jobs(
                task_id=task_id, previous=(ExecutionStatus.CREATED,), new=ExecutionStatus.REVOKED
            )

            plan = self.job_repo.get_execution_plan(task_id=task_id)
            task_jobs = self.job_repo.find_jobs_short(JobShortFilter(task_ids=[task_id]))
            jobs_by_key = to_rich_jobs(spec=plan, jobs=task_jobs)
            jobs = tuple(jobs_by_key[key] for key in flatten_execution_plan(plan))

            task_is_aborted = task.status == ExecutionStatus.TERMINATING

            final_status = calculate_task_final_status(
                plan=plan,
                job_statuses={key: job.runtime.status for key, job in jobs_by_key.items()},
                task_is_aborted=task_is_aborted,
            )
            if not final_status:
                message = f"Failed to calculate final status of task {task_id}: {final_status.value}"
                raise RuntimeError(message)

            task_result = final_status.value

            if task.is_blocking:
                delete_task_lock_concern(task_id=task_id)
            else:
                delete_task_flag_concern(task_id=task_id)

            audit_task_finish(task=task, task_result=task_result, name_splitter=self.audit_name_splitter)

            if is_operation_step_task(task.action_process):
                self.update_calling_process.do(
                    process=task.action_process,
                    task=task,
                    task_owner=task.owner,
                    task_status=task_result,
                )
            elif task.owner:
                # Note:
                #   Owner should be updated only when action's not a part of operation step of wizard process.
                #   This patch raises questions about what can be updated and what not,
                #   but that requires clarification of task runner process and configurability of it,
                #   which for now is not achievable.

                if task_result != ExecutionStatus.ABORTED:
                    state_changes = calculate_owner_state_changes(
                        task_result=task_result, jobs=jobs, on_success=task.on_success, on_fail=task.on_fail
                    )
                    owner_descriptor = CoreObjectDescriptor(id=task.owner.id, type=task.owner.type)
                    self._update_owner_state(
                        task=task, owner=owner_descriptor, task_result=task_result, state_changes=state_changes
                    )

                # Note:
                #   In sequential runner, task was reread for that call, probably due to hostcomponent caching.
                #   Now since we read task after all jobs are finished, it __should__ work nicely,
                #   but if it fails, investigate why.
                if task_result == ExecutionStatus.SUCCESS and task.action.hc_acl:
                    set_hostcomponent(
                        task=task,
                        cluster_service=self.cluster_service,
                        status_scenarios=self.status_scenarios,
                        logger=logger,
                    )

            if task.target:
                update_object_maintenance_mode(
                    action_name=task.action.name,
                    object_=task.target if isinstance(task.target.type, ADCMCoreType) else task.owner,  # pyright: ignore[reportArgumentType]
                )

            self.job_repo.update_task(id=task.id, data=TaskUpdateDTO(finish_date=environment.now(), status=task_result))

        self.notifier.send_task_status_update_event(task_id=task_id, status=task_result)

        try:
            self.status_scenarios.reset_objects_in_mm()
        except:  # noqa: E722
            logger.exception("Error loading mm objects on task finish")

        try:
            self.status_scenarios.reset_hc_map()
        except:  # noqa: E722
            logger.exception("Error loading host-component map on task finish")

    def _update_owner_state(
        self,
        task: Task,
        owner: CoreObjectDescriptor,
        task_result: TaskCompletionStatus,
        state_changes: StateChanges,
    ) -> None:
        state = state_changes.state
        if not state:
            result_name = "success" if task_result == ExecutionStatus.SUCCESS else "fail"
            logger.warning('task for "%s" %s state is not set', task.display_name, result_name)

        if state:
            self.object_repo.set_state(object_=owner, state=state)

        self.object_repo.update_multi_state(
            object_=owner,
            add=state_changes.multi_state_set,
            remove=state_changes.multi_state_unset,
        )

        if task.action.is_upgrade:
            self.status_scenarios.send_prototype_and_state_update_event(object_=owner)
        else:
            self.notifier.send_update_event(object_=owner, changes={"state": state})


@dataclass(slots=True)
class MarkTaskBroken:
    repo: JobRepoI
    update_calling_process: UpdateCallingProcess

    @atomic
    def do(
        self, task_id: TaskID, environment: RunnerEnvironment, from_status: ExecutionStatus | None = None
    ) -> Success[None] | Fail[str]:
        new_status = ExecutionStatus.BROKEN

        task_short, *_ = self.repo.find_tasks_short(TaskShortFilter(ids=(task_id,)))

        if not from_status:
            update_data = TaskUpdateDTO(status=new_status, finish_date=environment.now())
            self.repo.update_task(id=task_id, data=update_data)
        elif task_short.status != from_status:
            return Fail("status of job has changed")
        else:
            updated = self.repo.change_task_status(id=task_id, previous=from_status, new=new_status)
            if not updated:
                return Fail("status change failed, most likely due to parallel job update")

        # not started jobs are revoked, others that are unfinished are considered broken
        self.repo.change_status_of_task_jobs(
            task_id=task_id, previous=(ExecutionStatus.CREATED,), new=ExecutionStatus.REVOKED
        )
        self.repo.change_status_of_task_jobs(task_id=task_id, previous=UNFINISHED_STATUSES, new=new_status)

        if task_short.is_blocking:
            delete_task_lock_concern(task_id=task_id)
        else:
            delete_task_flag_concern(task_id=task_id)

        try:
            # Re-requesting task in order to process wizard callback.
            # Heavier than required, since there's an option to determine if this callback (=> request) is required,
            # yet it'll make short task retrieval heavier too, which is bad.
            # Consider either introducing new type specific for broken UC and simplify/diversify wizard callback,
            # if once more this code becomes a problem of sorts.
            task = self.repo.get_task(id=task_id)

            if is_operation_step_task(task.action_process):
                self.update_calling_process.do(
                    process=task.action_process, task=task, task_owner=task.owner, task_status=new_status
                )
        except MissingActionError:
            logger.warning(
                "Attempted to retrieve full task (id=%s) info for operation finalization, "
                "but failed due to action absense. "
                "If bundle with action was deleted, it is an expected behavior.",
                task_id,
            )

        return Success(None)
