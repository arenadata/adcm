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

from collections.abc import Iterable
from dataclasses import asdict, dataclass
from typing import Literal

from audit.models import AuditLogOperationType
from cm.converters import orm_object_to_action_target_type, orm_object_to_core_descriptor
from cm.errors import AdcmEx
from cm.impl.bundle.context import ActionArgs, TaskArgs
from cm.impl.job.repo import JobRepo
from cm.legacy.services.action_process import repo
from cm.legacy.services.action_process.schema_validation import ProcessOperationType
from cm.legacy.services.action_process.types import ProcessContext, ProcessStepState, StepUpdateDTO
from cm.logger import logger
from cm.models import Action, Cluster, Component, ConcernItem, Process, ProcessStep, ProcessStepInput, Service, TaskLog
from core import templates
from core.action.types import RunOptions
from core.bundle import parsing
from core.dynamic_bundle.render import BundleRenderer
from core.templates import RenderError
from core.types import ActionProcessID, ActionProcessStepID, ActionTargetDescriptor
from rest_framework.status import (
    HTTP_200_OK,
    HTTP_201_CREATED,
    HTTP_400_BAD_REQUEST,
    HTTP_404_NOT_FOUND,
    HTTP_409_CONFLICT,
)
from tests.suites import ADCMDjangoAPISuite
import core


# LEGACY NOTE: Moved from cm.legacy.services.action_process.render_step, should be replaced with use-case calls.
@dataclass(frozen=True, slots=True)
class RenderStepContext:
    process_id: ActionProcessID
    process_context: ProcessContext


def fill_step_spec(
    step_id: ActionProcessStepID,
    context: RenderStepContext,
    bundle_renderer: BundleRenderer[ActionArgs, TaskArgs],
    wizard_repo: core.action.wizard.WizardRepoI,
) -> None:
    try:
        process = wizard_repo.retrieve_process(process_id=context.process_id)
        step = wizard_repo.retrieve_step(process_id=context.process_id, step_id=step_id)
        template = core.action.wizard.operations.find_step_spec_declaration(
            step=step, process_flow_spec=process.flow_spec
        ).template
        bundle_context = repo.get_bundle_context_from_prototype(
            prototype_id=context.process_context.action.owner_prototype.id
        )

        spec = _render_step(
            template=template,
            step_type=step.type,
            process_id=process.id,
            render_context=context,
            bundle_context=bundle_context,
            bundle_renderer=bundle_renderer,
        )

        wizard_repo.update_step(step_id=step_id, data=StepUpdateDTO(step_spec=spec))

    except (RenderError, AdcmEx, core.bundle.BundleValidationError, core.bundle.BundleParsingError):
        logger.exception(f"Failed to render step {step_id}")
        wizard_repo.update_step(step_id=step_id, data=StepUpdateDTO(state=ProcessStepState.BROKEN))


def _render_step(
    template: templates.Template,
    step_type: core.action.wizard.StepType,
    process_id: core.action.wizard.ProcessID,
    render_context: RenderStepContext,
    bundle_context: core.bundle.BundleContext,
    bundle_renderer: BundleRenderer[ActionArgs, TaskArgs],
) -> core.action.wizard.ConfigStepSpec | core.action.wizard.OperationStepSpec | core.action.wizard.MappingStepSpec:
    action_args = ActionArgs(
        action=render_context.process_context.action_orm,
        owner_object=render_context.process_context.owner_orm,
        target_object=render_context.process_context.target_orm,
        wizard_process_id=process_id,
    )
    match step_type:
        case core.action.wizard.StepType.CONFIGURATION:
            step_spec = bundle_renderer.render_config(
                template=template,
                args=action_args,
                bundle_context=bundle_context,
                owner=render_context.process_context.owner,
            )

        case core.action.wizard.StepType.OPERATION:
            args = TaskArgs.from_action_args(action_args)
            args.config = {}
            allow_to_terminate = render_context.process_context.action_orm.allow_to_terminate
            step_spec = bundle_renderer.render_scripts_for_wizard(
                template=template,
                args=args,
                bundle_context=bundle_context,
                propagate=parsing.ActionPropagate(is_terminatable=allow_to_terminate, run_options=RunOptions()),
            )

        case core.action.wizard.StepType.MAPPING:
            args = TaskArgs.from_action_args(action_args)
            args.config = {}
            step_spec = bundle_renderer.render_mapping_rules(
                template=template, args=args, bundle_context=bundle_context
            )

    return step_spec


class TestActionProcessAudit(ADCMDjangoAPISuite):
    @classmethod
    def setUpTestData(cls) -> None:
        cls._initialize_roles_and_adcm()

        cluster_bundle = cls.test_bundles_dir / "wizard_action"
        cls.bundle_1 = cls.uc.upload_bundle(src=cluster_bundle)
        cls.cluster_1 = cls.uc.add_cluster(bundle=cls.bundle_1, name="cluster_1", description="cluster_1")

        cls.service_1, *_ = cls.uc.add_services_to_cluster(["service_1"], cluster=cls.cluster_1)
        cls.component_1 = Component.objects.filter(service=cls.service_1).first()

        cls.test_user_credentials = {"username": "test_user_username", "password": "test_user_password"}
        cls.test_user = cls.uc.create_user(**cls.test_user_credentials)

    def get_object_action_with_process(self, obj: Cluster | Service | Component) -> Action:
        return Action.objects.get(name="wizard_jinja", prototype=obj.prototype)

    def start_process(self, obj: Cluster | Service | Component):
        endpoint = self.get_endpoint_to_processes(obj)
        response = endpoint.post(data={})
        return response.json()["id"]

    def get_endpoint_to_processes(self, obj: Cluster | Service | Component):
        return self.client.v2[obj, "actions", self.get_object_action_with_process(obj).pk, "processes"]

    def get_process(self, process_id: int) -> Process:
        return Process.objects.get(pk=process_id)

    def fill_steps_for_process(
        self,
        process_id: int,
        test_spec: list[dict],
        test_input: dict[Literal["config", "attr"], dict],
        previous_step_names: Iterable[str],
    ) -> None:
        # Fill previous steps' `step_spec`, create inputs for them
        for step in ProcessStep.objects.filter(process_id=process_id, name__in=previous_step_names):
            step.step_spec = test_spec
            step.state = ProcessStepState.COMPLETED
            step.save(update_fields=["step_spec", "state"])
            ProcessStepInput.objects.create(step_id=step.id, job=None, configuration=test_input)

    def test_audit_record_process_operation(self):
        test_spec = (
            core.config.spec.FullSpec.from_parameters(
                core.config.spec.p.StringParameter(identifier=core.config.spec.p.Identifier(name="spec", full="/spec"))
            ).model_dump(),
            asdict(core.config.Defaults()),
        )
        test_input, previous_step_names = (
            {"values": {}, "attributes": {}},
            {"stage1_step1", "stage2_step1"},
        )

        process = self.get_process(self.start_process(self.cluster_1))
        action = self.get_object_action_with_process(self.cluster_1)
        target_operation_step = ProcessStep.objects.get(
            process_id=process.id, name="stage1_step1", display_name="Stage1.Step1"
        )

        with self.subTest(f"submit process step for {self.cluster_1} fail (bad request)"):
            response = self.client.v2[self.cluster_1, "actions", action.pk, "processes", process.id, "operation"].post()

            self.assertEqual(response.status_code, HTTP_400_BAD_REQUEST)
            self.check_last_audit_record(
                operation_name=f"Operation for process {process.id} of action {action.display_name}",
                operation_result="fail",
                operation_type=AuditLogOperationType.UPDATE,
                **self.prepare_audit_object_arguments(expected_object=self.cluster_1, is_deleted=False),
                user__username="admin",
            )

        with self.subTest(f"submit process step for {self.cluster_1} fail (no permissions"):
            self.client.login(**self.test_user_credentials)

            response = self.client.v2[self.cluster_1, "actions", action.pk, "processes", process.id, "operation"].post(
                data={
                    "method": ProcessOperationType.SUBMIT,
                    "params": {"step_id": target_operation_step.id, "process_sync_key": process.sync_key},
                }
            )

            self.assertEqual(response.status_code, HTTP_404_NOT_FOUND)
            self.check_last_audit_record(
                operation_name=f"Operation {ProcessOperationType.SUBMIT.value} {target_operation_step.id} "
                f"for process {process.id} of action {action.display_name}",
                operation_result="denied",
                operation_type=AuditLogOperationType.UPDATE,
                **self.prepare_audit_object_arguments(expected_object=self.cluster_1, is_deleted=False),
                user__username=self.test_user_credentials["username"],
            )

        self.client.login(username="admin", password="admin")

        for obj in (self.cluster_1, self.service_1, self.component_1):
            with self.subTest(f"submit process step for {obj} success"):
                process = self.get_process(self.start_process(obj))
                target_operation_step = ProcessStep.objects.get(
                    process_id=process.id, name="stage2_step2", display_name="Stage2.Step2"
                )
                self.fill_steps_for_process(process.id, test_spec, test_input, previous_step_names)
                action = self.get_object_action_with_process(obj)

                # render step
                fill_step_spec(
                    step_id=target_operation_step.id,
                    context=RenderStepContext(
                        process_id=process.id,
                        process_context=ProcessContext(
                            action=JobRepo().get_action(id=action.id),
                            action_orm=action,
                            owner=orm_object_to_core_descriptor(obj),
                            owner_orm=obj,
                            target=ActionTargetDescriptor(id=obj.id, type=orm_object_to_action_target_type(obj)),
                            target_orm=obj,
                        ),
                    ),
                    bundle_renderer=self.container.get(BundleRenderer[ActionArgs, TaskArgs]),
                    wizard_repo=self.container.get(core.action.wizard.WizardRepoI),
                )

                response = self.client.v2[obj, "actions", action.pk, "processes", process.id, "operation"].post(
                    data={
                        "method": ProcessOperationType.SUBMIT,
                        "params": {"step_id": target_operation_step.id, "process_sync_key": process.sync_key},
                    }
                )

                self.assertEqual(response.status_code, HTTP_200_OK)
                self.check_last_audit_record(
                    operation_name=f"Operation {ProcessOperationType.SUBMIT.value} {target_operation_step.id} "
                    f"for process {process.id} of action {action.display_name}",
                    operation_result="success",
                    operation_type=AuditLogOperationType.UPDATE,
                    **self.prepare_audit_object_arguments(expected_object=obj, is_deleted=False),
                    user__username="admin",
                )

                task = TaskLog.objects.order_by("pk").filter(action=action).first()
                self.task_runner().launch_task(task.pk)

                self.check_last_audit_record(
                    operation_name=f"{task.display_name} action completed",
                    operation_result="success",
                    operation_type=AuditLogOperationType.UPDATE,
                    **self.prepare_audit_object_arguments(expected_object=obj, is_deleted=False),
                    user__username=None,
                )

                ConcernItem.objects.all().delete()

    def test_audit_record_process_create(self):
        with self.subTest(f"create process for {self.cluster_1} (access denied)"):
            self.client.login(**self.test_user_credentials)
            action = self.get_object_action_with_process(self.cluster_1)
            response = self.client.v2[self.cluster_1, "actions", action.pk, "processes"].post(data={})

            self.assertEqual(response.status_code, HTTP_404_NOT_FOUND)
            self.check_last_audit_record(
                operation_name=f"Process of action {action.display_name} created",
                operation_result="denied",
                operation_type=AuditLogOperationType.CREATE,
                **self.prepare_audit_object_arguments(expected_object=self.cluster_1, is_deleted=False),
                user__username=self.test_user_credentials["username"],
            )

        with self.subTest(f"create process for {self.cluster_1} (not found)"):
            self.client.login(username="admin", password="admin")
            response = self.client.v2[self.cluster_1, "actions", 999, "processes"].post(data={})

            self.assertEqual(response.status_code, HTTP_404_NOT_FOUND)
            self.check_last_audit_record(
                operation_name="Process of action created",
                operation_result="fail",
                operation_type=AuditLogOperationType.CREATE,
                **self.prepare_audit_object_arguments(expected_object=self.cluster_1, is_deleted=False),
                user__username="admin",
            )

        with self.subTest(f"create process for {self.cluster_1} (failed)"):
            self.client.login(username="admin", password="admin")
            action = Action.objects.get(name="regular_action", prototype=self.cluster_1.prototype)
            response = self.client.v2[self.cluster_1, "actions", action.pk, "processes"].post(data={})

            self.assertEqual(response.status_code, HTTP_409_CONFLICT)
            self.check_last_audit_record(
                operation_name=f"Process of action {action.display_name} created",
                operation_result="fail",
                operation_type=AuditLogOperationType.CREATE,
                **self.prepare_audit_object_arguments(expected_object=self.cluster_1, is_deleted=False),
                user__username="admin",
            )

        for obj in (self.cluster_1, self.service_1, self.component_1):
            with self.subTest(f"create process for {obj} (success)"):
                self.client.login(username="admin", password="admin")
                action = self.get_object_action_with_process(obj)
                response = self.client.v2[obj, "actions", action.pk, "processes"].post(data={})

                self.assertEqual(response.status_code, HTTP_201_CREATED)
                self.check_last_audit_record(
                    operation_name=f"Process of action {action.display_name} created",
                    operation_result="success",
                    operation_type=AuditLogOperationType.CREATE,
                    **self.prepare_audit_object_arguments(expected_object=obj, is_deleted=False),
                    user__username="admin",
                )
