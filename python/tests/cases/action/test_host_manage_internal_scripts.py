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

from pathlib import Path

from cm.errors import AdcmEx
from cm.impl.job.repo import JobRepo
from cm.legacy.services.job.run.executors import InternalScriptResult
from cm.models import (
    Action,
    ActionHostGroup,
    ConfigHostGroup,
    Host,
    HostComponent,
    MaintenanceMode,
    ObjectConfig,
    TaskLog,
)
from core.action import HostComponentChanges, ScriptType, Task
from core.action.internal_scripts import (
    ActionHostGroupEntry,
    ClusterHostSource,
    ClusterObjectTarget,
    ComponentHostSource,
    ConfigHostGroupEntry,
    ConfigHostGroupSource,
    HcAclRule,
    HostGroupManageScriptParams,
    HostGroupParameter,
    HostGroupReference,
    HostGroupRemoval,
    HostManageScriptParams,
    HostSource,
    ServiceObjectTarget,
    TargetCluster,
)
from core.action.job import TaskPayloadDTO
from core.action.types import HostGroupManageScript, HostManageScript
from core.config import ConfigService
from core.types import ADCMCoreType, ADCMHostGroupType, CoreObjectDescriptor, Descriptor
from django.db import connection
from django.test.utils import CaptureQueriesContext
from pydantic import TypeAdapter
from use_cases.errors import UseCaseError
from use_cases.internal_scripts.host_group_manage import HostGroupManageInternalScript
from use_cases.internal_scripts.host_manage import HostManageInternalScript

from tests.deprecated import prepare_task_for_action
from tests.suites import ADCMDjangoAPISuite

BUNDLES_DIR = Path(__file__).parent / "bundles" / "host_manage"

HOST_MANAGE_PARAMS = TypeAdapter(HostManageScriptParams)
HOST_GROUP_MANAGE_PARAMS = TypeAdapter(HostGroupManageScriptParams)


class TestHostManageInternalScripts(ADCMDjangoAPISuite):
    """The `host_manage` and `host_group_manage` internal scripts"""

    @classmethod
    def setUpTestData(cls) -> None:
        super().setUpTestData()

        cluster_bundle = cls.uc.upload_bundle(BUNDLES_DIR / "cluster")

        cls.source = cls.uc.add_cluster(bundle=cluster_bundle, name="Source cluster")
        cls.source_service, *_ = cls.uc.add_services_to_cluster(cluster=cls.source, names=["service_two_components"])
        cls.source_component = cls.source_service.components.get(prototype__name="component_1")
        cls.source_host_1 = cls.uc.add_host(provider=cls.provider, fqdn="shared-1", cluster=cls.source)
        cls.source_host_2 = cls.uc.add_host(provider=cls.provider, fqdn="shared-2", cluster=cls.source)
        cls.uc.set_hostcomponent(
            cluster=cls.source,
            entries=[(cls.source_host_1, cls.source_component), (cls.source_host_2, cls.source_component)],
        )

        cls.target = cls.uc.add_cluster(bundle=cluster_bundle, name="Target cluster")
        cls.service, *_ = cls.uc.add_services_to_cluster(cluster=cls.target, names=["service_two_components"])
        cls.component_1 = cls.service.components.get(prototype__name="component_1")
        cls.service_name = cls.service.prototype.name

        # a real task of a real action: the scripts read everything a task carries, and the
        # mapping delta they may write is stored on the task's row
        cls.task = prepare_task_for_action(
            target=CoreObjectDescriptor(id=cls.service.id, type=ADCMCoreType.SERVICE),
            orm_owner=cls.service,
            action=Action.objects.get(prototype_id=cls.service.prototype_id, name="action_on_service").id,
            payload=TaskPayloadDTO(),
        )

    def setUp(self) -> None:
        super().setUp()

        self.config_service = self.container.get(ConfigService)
        self.owner = ServiceObjectTarget(type="service", service_name=self.service_name)

        # a delta a test stored on the shared task must not leak into the next one,
        # in the database nor in the in-memory object the scripts are handed
        TaskLog.objects.filter(id=self.task.id).update(hostcomponentmap=None)
        self.task.hostcomponent = HostComponentChanges(post_upgrade=None, mapping_delta=None)

    # harness

    def run_host_manage(self, task: Task | None = None, **params) -> InternalScriptResult:
        return self.container.get(HostManageInternalScript).do(
            task=task or self.task,
            script=HostManageScript(
                type=ScriptType.INTERNAL,
                path="host_manage",
                params=HOST_MANAGE_PARAMS.validate_python(params),
            ),
            job_id=999,
        )

    def run_group_manage(self, task: Task | None = None, **params) -> InternalScriptResult:
        return self.container.get(HostGroupManageInternalScript).do(
            task=task or self.task,
            script=HostGroupManageScript(
                type=ScriptType.INTERNAL,
                path="host_group_manage",
                params=HOST_GROUP_MANAGE_PARAMS.validate_python(params),
            ),
            job_id=999,
        )

    def whole_source_cluster(self) -> list[HostSource]:
        return [ClusterHostSource(type="cluster", cluster_name=self.source.name)]

    def add_duplicates(self, task: Task | None = None, **extra) -> InternalScriptResult:
        return self.run_host_manage(task=task, operation="add_duplicates", source=self.whole_source_cluster(), **extra)

    def share_through_middle_cluster(self) -> list[HostSource]:
        """Duplicate the source's hosts into this cluster through a cluster that holds copies of them.

        A middle cluster gets duplicates of the source, and this cluster then duplicates the
        middle cluster's hosts. Returns the selector that names the middle cluster.
        """

        middle = self.uc.add_cluster(bundle=self.source.prototype.bundle, name="Middle cluster")
        self.add_duplicates(target=[TargetCluster(cluster_name=middle.name)])

        through_middle = [ClusterHostSource(type="cluster", cluster_name=middle.name)]
        self.run_host_manage(operation="add_duplicates", source=through_middle)

        return through_middle

    def target_duplicates(self) -> dict[str, Host]:
        return {host.fqdn: host for host in Host.objects.filter(cluster=self.target, original__isnull=False)}

    def map_duplicates(self) -> None:
        self.uc.set_hostcomponent(
            cluster=self.target,
            entries=[(host, self.component_1) for host in self.target_duplicates().values()],
        )

    def group_config(self, group: ConfigHostGroup) -> dict:
        """The group's own current configuration values."""

        return self.config_service.retrieve_current_configuration(
            owner=Descriptor(id=group.pk, type=ADCMHostGroupType.CONFIG)
        ).values

    def group_of(self, name: str, description: str | None = None, **extra) -> ConfigHostGroupEntry:
        return ConfigHostGroupEntry(
            type="config_host_group", name=name, object=self.owner, description=description, **extra
        )

    def removal_of(self, name: str) -> HostGroupRemoval:
        return HostGroupRemoval(type="config_host_group", name=name, object=self.owner)

    # add_duplicates

    def test_add_duplicates(self):
        result = self.add_duplicates()

        self.assertEqual(result.code, 0)
        self.assertIn("2 created, 0 already here", result.message)

        duplicates = self.target_duplicates()
        self.assertEqual(set(duplicates), {"shared-1", "shared-2"})
        self.assertEqual(duplicates["shared-1"].original_id, self.source_host_1.pk)

        # originals stayed with the source cluster
        self.source_host_1.refresh_from_db()
        self.assertEqual(self.source_host_1.cluster_id, self.source.pk)

        # re-run changes nothing and says so
        result = self.add_duplicates()
        self.assertIn("but the hosts were duplicated earlier", result.message)
        self.assertEqual(len(self.target_duplicates()), 2)

    def test_add_duplicates_by_component(self):
        result = self.run_host_manage(
            operation="add_duplicates",
            source=[
                ComponentHostSource(
                    type="component",
                    cluster_name=self.source.name,
                    service_name=self.source_service.prototype.name,
                    component_name=self.source_component.prototype.name,
                )
            ],
        )

        self.assertEqual(result.code, 0)
        self.assertEqual(set(self.target_duplicates()), {"shared-1", "shared-2"})

    def test_add_duplicates_identity_is_the_original_not_the_name(self):
        """A duplicate can be renamed; that must not make a re-run create a second copy."""

        self.add_duplicates()
        duplicate = self.target_duplicates()["shared-1"]
        duplicate.fqdn = "renamed"
        duplicate.save(update_fields=["fqdn"])

        result = self.add_duplicates()

        self.assertIn("but the hosts were duplicated earlier", result.message)
        self.assertEqual(Host.objects.filter(cluster=self.target, original__isnull=False).count(), 2)

    def test_add_duplicates_skips_a_host_the_target_already_owns(self):
        """A cluster does not hold a copy of a host it already has in its own right."""

        native = self.uc.add_host(provider=self.provider, fqdn="native-1", cluster=self.target)

        # both clusters at once, so the count proves the native host was recognised as already
        # here rather than the selector simply resolving to nothing
        result = self.run_host_manage(
            operation="add_duplicates",
            source=[
                ClusterHostSource(type="cluster", cluster_name=self.target.name),
                ClusterHostSource(type="cluster", cluster_name=self.source.name),
            ],
        )

        self.assertEqual(result.code, 0)
        self.assertIn("2 created, 1 already here", result.message)
        self.assertEqual(set(self.target_duplicates()), {"shared-1", "shared-2"})
        native.refresh_from_db()
        self.assertEqual(native.cluster_id, self.target.pk)
        self.assertIsNone(native.original_id)

    def test_add_duplicates_into_a_named_target(self):
        third = self.uc.add_cluster(bundle=self.source.prototype.bundle, name="Third cluster")

        result = self.add_duplicates(target=[TargetCluster(cluster_name=third.name)])

        self.assertEqual(result.code, 0)
        self.assertEqual(self.target_duplicates(), {})
        self.assertEqual(Host.objects.filter(cluster=third, original__isnull=False).count(), 2)

    def test_add_duplicates_unknown_source_cluster_fail(self):
        with self.assertRaises(UseCaseError) as err:
            self.run_host_manage(
                operation="add_duplicates",
                source=[ClusterHostSource(type="cluster", cluster_name="no-such-cluster")],
            )

        self.assertIn("no-such-cluster", err.exception.message)
        self.assertEqual(self.target_duplicates(), {})

    def test_add_duplicates_query_count_does_not_grow_with_hosts(self):
        """Duplicating ten hosts costs what duplicating two costs.

        The absolute number is not asserted: joining a cluster re-applies that cluster's
        policies, whose cost belongs to the cluster. What must hold is that the number of hosts
        being duplicated does not enter into it.
        """

        few = self.count_add_queries(label="few", hosts=2)
        many = self.count_add_queries(label="many", hosts=10)

        self.assertEqual(few, many)

    def count_add_queries(self, label: str, hosts: int) -> int:
        bundle = self.source.prototype.bundle
        scratch_target = self.uc.add_cluster(bundle=bundle, name=f"Scratch target {label}")
        scratch_source = self.uc.add_cluster(bundle=bundle, name=f"Scratch source {label}")
        for index in range(hosts):
            self.uc.add_host(provider=self.provider, fqdn=f"scratch-{label}-{index}", cluster=scratch_source)

        task = prepare_task_for_action(
            target=CoreObjectDescriptor(id=scratch_target.pk, type=ADCMCoreType.CLUSTER),
            orm_owner=scratch_target,
            action=Action.objects.get(prototype_id=scratch_target.prototype_id, name="action_on_cluster").id,
            payload=TaskPayloadDTO(),
        )

        with CaptureQueriesContext(connection) as captured:
            self.run_host_manage(
                task=task,
                operation="add_duplicates",
                source=[ClusterHostSource(type="cluster", cluster_name=scratch_source.name)],
            )

        return len(captured)

    # mapping_rules

    def test_mapping_rules_write_the_delta_without_committing_it(self):
        result = self.add_duplicates(
            mapping_rules=[HcAclRule(service=self.service_name, component="component_1", action="add")]
        )

        self.assertIn("2 mapping change(s) prepared", result.message)

        # nothing is mapped yet - `hc_apply` is what commits
        self.assertFalse(HostComponent.objects.filter(cluster=self.target).exists())

        # the delta reached both the task in memory (the sequential runner) and the database
        # (the celery runner and every later job's inventory)
        delta = self.task.hostcomponent.mapping_delta
        self.assertEqual(delta.add[self.component_1.pk], {host.pk for host in self.target_duplicates().values()})
        stored = JobRepo().get_task_mutable_fields(id=self.task.id).hostcomponent.mapping_delta
        self.assertEqual(stored.add[self.component_1.pk], delta.add[self.component_1.pk])

    def test_mapping_rules_only_record_the_difference(self):
        self.add_duplicates()
        self.map_duplicates()

        result = self.add_duplicates(
            mapping_rules=[HcAclRule(service=self.service_name, component="component_1", action="add")]
        )

        self.assertIn("but the hosts were duplicated earlier", result.message)
        self.assertIsNone(self.task.hostcomponent.mapping_delta)

    def test_mapping_rules_unknown_component_fail(self):
        with self.assertRaises(UseCaseError) as err:
            self.add_duplicates(
                mapping_rules=[HcAclRule(service=self.service_name, component="no_such_component", action="add")]
            )

        self.assertIn("no_such_component", err.exception.message)

    def test_mapping_rules_violating_a_constraint_fail(self):
        """`hc_apply` commits the task's delta unchecked, so the script must not store a delta the bundle forbids."""

        constrained_cluster = self.uc.add_cluster(bundle=self.source.prototype.bundle, name="Constrained cluster")
        constrained_service, *_ = self.uc.add_services_to_cluster(
            cluster=constrained_cluster, names=["service_with_zero_one_component_constraint"]
        )
        task = prepare_task_for_action(
            target=CoreObjectDescriptor(id=constrained_service.id, type=ADCMCoreType.SERVICE),
            orm_owner=constrained_service,
            action=Action.objects.get(prototype_id=constrained_service.prototype_id, name="action_on_service").id,
            payload=TaskPayloadDTO(),
        )

        # two hosts onto a component that allows at most one
        with self.assertRaises(AdcmEx) as err:
            self.add_duplicates(
                task=task,
                mapping_rules=[
                    HcAclRule(service="service_with_zero_one_component_constraint", component="zero_one", action="add")
                ],
            )

        self.assertEqual(err.exception.code, "COMPONENT_CONSTRAINT_ERROR")

        # the duplicates made before the check are rolled back, and the task carries no delta
        self.assertEqual(Host.objects.filter(cluster=constrained_cluster, original__isnull=False).count(), 0)
        self.assertIsNone(task.hostcomponent.mapping_delta)
        self.assertIsNone(JobRepo().get_task_mutable_fields(id=task.id).hostcomponent.mapping_delta)

    def test_mapping_rules_onto_a_host_in_mm_fail(self):
        self.add_duplicates()
        Host.objects.filter(cluster=self.target, fqdn="shared-1").update(maintenance_mode=MaintenanceMode.ON)

        with self.assertRaises(AdcmEx) as err:
            self.add_duplicates(
                mapping_rules=[HcAclRule(service=self.service_name, component="component_1", action="add")]
            )

        self.assertEqual(err.exception.code, "INVALID_HC_HOST_IN_MM")
        self.assertIsNone(self.task.hostcomponent.mapping_delta)

    # groups

    def test_host_group_manage_creates_updates_and_removes(self):
        result = self.run_group_manage(
            operation="add", groups=[self.group_of(name="adb-one", description="per-cluster settings")]
        )

        self.assertEqual(result.code, 0)
        self.assertIn("1 created", result.message)

        group = ConfigHostGroup.objects.get(object_id=self.service.pk, name="adb-one")
        self.assertEqual(group.description, "per-cluster settings")

        # re-run changes nothing and says so
        result = self.run_group_manage(
            operation="add", groups=[self.group_of(name="adb-one", description="per-cluster settings")]
        )
        self.assertIn("but the groups were set up earlier", result.message)

        # the description is declarative
        self.run_group_manage(operation="add", groups=[self.group_of(name="adb-one", description="changed")])
        group.refresh_from_db()
        self.assertEqual(group.description, "changed")

        config_id = group.config_id
        result = self.run_group_manage(operation="remove", groups=[self.removal_of(name="adb-one")])
        self.assertIn("1 removed", result.message)
        self.assertFalse(ConfigHostGroup.objects.filter(object_id=self.service.pk, name="adb-one").exists())
        # the group's configuration goes with it instead of being orphaned
        self.assertFalse(ObjectConfig.objects.filter(id=config_id).exists())

        result = self.run_group_manage(operation="remove", groups=[self.removal_of(name="adb-one")])
        self.assertIn("but the groups were removed earlier", result.message)

    def test_host_group_manage_creates_an_action_host_group(self):
        entry = ActionHostGroupEntry(type="action_host_group", name="adb-one", object=self.owner)

        result = self.run_group_manage(operation="add", groups=[entry])

        self.assertEqual(result.code, 0)
        self.assertTrue(ActionHostGroup.objects.filter(object_id=self.service.pk, name="adb-one").exists())

        result = self.run_group_manage(operation="add", groups=[entry])
        self.assertIn("but the groups were set up earlier", result.message)

    def test_host_group_manage_tells_the_two_group_kinds_apart(self):
        """The two kinds are separate tables with separate id sequences, so ids collide."""

        self.add_duplicates()
        self.map_duplicates()

        action_group = ActionHostGroupEntry(type="action_host_group", name="adb-one", object=self.owner)
        self.run_group_manage(operation="add", groups=[action_group, self.group_of(name="adb-one")])

        config_group = ConfigHostGroup.objects.get(object_id=self.service.pk, name="adb-one")
        action_group_row = ActionHostGroup.objects.get(object_id=self.service.pk, name="adb-one")
        # give them the same id, which is the state the two sequences produce on their own
        ActionHostGroup.objects.filter(pk=action_group_row.pk).update(id=config_group.pk)

        result = self.run_group_manage(
            operation="add",
            groups=[
                ActionHostGroupEntry(
                    type="action_host_group", name="adb-one", object=self.owner, hosts=["shared-1", "shared-2"]
                )
            ],
        )

        self.assertIn("2 host(s) added", result.message)
        self.assertEqual(
            sorted(ActionHostGroup.objects.get(pk=config_group.pk).hosts.values_list("fqdn", flat=True)),
            ["shared-1", "shared-2"],
        )
        # the configuration group of the same id is untouched
        self.assertEqual(list(config_group.hosts.values_list("fqdn", flat=True)), [])

    def test_host_group_manage_desynchronises_a_parameter_already_equal_to_the_owner(self):
        """Writing the value the group already shows still has to detach it from the owner."""

        cluster_owner = ClusterObjectTarget(type="cluster")
        result = self.run_group_manage(
            operation="add",
            groups=[
                ConfigHostGroupEntry(
                    type="config_host_group",
                    name="adb-one",
                    object=cluster_owner,
                    # 10 is the owner's own value, so nothing about the group's config changes
                    parameters=[HostGroupParameter(key="integer", value=10)],
                )
            ],
        )

        self.assertEqual(result.code, 0)

        group = ConfigHostGroup.objects.get(object_id=self.target.pk, name="adb-one")
        self.uc.change_config(owner=self.target, values_diff={"integer": 7})

        config = self.group_config(group)
        self.assertEqual(config["integer"], 10)

    def test_host_group_manage_membership_is_three_state(self):
        self.add_duplicates()
        self.map_duplicates()

        self.run_group_manage(operation="add", groups=[self.group_of(name="adb-one")])
        group = ConfigHostGroup.objects.get(object_id=self.service.pk, name="adb-one")

        # a list replaces membership with exactly that set
        result = self.run_group_manage(operation="add", groups=[self.group_of(name="adb-one", hosts=["shared-1"])])
        self.assertIn("1 host(s) added", result.message)
        self.assertEqual(list(group.hosts.values_list("fqdn", flat=True)), ["shared-1"])

        result = self.run_group_manage(operation="add", groups=[self.group_of(name="adb-one", hosts=["shared-2"])])
        self.assertIn("1 host(s) added, 1 host(s) removed", result.message)
        self.assertEqual(list(group.hosts.values_list("fqdn", flat=True)), ["shared-2"])

        # omitted leaves membership alone
        self.run_group_manage(operation="add", groups=[self.group_of(name="adb-one")])
        self.assertEqual(list(group.hosts.values_list("fqdn", flat=True)), ["shared-2"])

        # an empty list empties it
        result = self.run_group_manage(operation="add", groups=[self.group_of(name="adb-one", hosts=[])])
        self.assertIn("1 host(s) removed", result.message)
        self.assertEqual(list(group.hosts.values_list("fqdn", flat=True)), [])

    def test_host_group_manage_moves_a_host_between_groups_of_one_owner(self):
        """A host belongs to one configuration group of an owner, so it has to leave first."""

        self.add_duplicates()
        self.map_duplicates()
        self.run_group_manage(
            operation="add",
            groups=[self.group_of(name="first", hosts=["shared-1"]), self.group_of(name="second")],
        )

        result = self.run_group_manage(
            operation="add",
            groups=[self.group_of(name="first", hosts=[]), self.group_of(name="second", hosts=["shared-1"])],
        )

        self.assertEqual(result.code, 0)
        second = ConfigHostGroup.objects.get(object_id=self.service.pk, name="second")
        self.assertEqual(list(second.hosts.values_list("fqdn", flat=True)), ["shared-1"])

    def test_host_group_manage_writes_parameters(self):
        cluster_owner = ClusterObjectTarget(type="cluster")

        def write(value: int):
            return self.run_group_manage(
                operation="add",
                groups=[
                    ConfigHostGroupEntry(
                        type="config_host_group",
                        name="adb-one",
                        object=cluster_owner,
                        parameters=[HostGroupParameter(key="integer", value=value)],
                    )
                ],
            )

        result = write(42)

        self.assertEqual(result.code, 0)
        self.assertIn("1 created", result.message)

        group = ConfigHostGroup.objects.get(object_id=self.target.pk, name="adb-one")
        config = self.group_config(group)
        self.assertEqual(config["integer"], 42)

        # a value already in place is not written again
        self.assertIn("but the groups were set up earlier", write(42).message)

        # and it is the group's own value: a change to the owner's configuration must not
        # overwrite it, which only holds if the parameter was desynchronised when it was set
        self.uc.change_config(owner=self.target, values_diff={"integer": 7})
        config = self.group_config(group)
        self.assertEqual(config["integer"], 42)

    def test_host_group_manage_unmapped_host_fail(self):
        self.add_duplicates()
        self.run_group_manage(operation="add", groups=[self.group_of(name="adb-one")])

        with self.assertRaises(UseCaseError) as err:
            self.run_group_manage(operation="add", groups=[self.group_of(name="adb-one", hosts=["shared-1"])])

        self.assertIn("shared-1", err.exception.message)

    def test_add_to_groups_fills_membership_from_the_source(self):
        self.add_duplicates()
        self.map_duplicates()
        self.run_group_manage(operation="add", groups=[self.group_of(name="adb-one")])

        result = self.run_host_manage(
            operation="add_to_groups",
            source=self.whole_source_cluster(),
            groups=[HostGroupReference(name="adb-one", type="config_host_group", object=self.owner)],
        )

        self.assertEqual(result.code, 0)
        self.assertIn("2 membership(s) added", result.message)
        group = ConfigHostGroup.objects.get(object_id=self.service.pk, name="adb-one")
        self.assertEqual(sorted(group.hosts.values_list("fqdn", flat=True)), ["shared-1", "shared-2"])

        result = self.run_host_manage(
            operation="add_to_groups",
            source=self.whole_source_cluster(),
            groups=[HostGroupReference(name="adb-one", type="config_host_group", object=self.owner)],
        )
        self.assertIn("but the hosts were added to their groups earlier", result.message)

    def test_add_to_groups_takes_only_duplicates(self):
        """The source is intersected with this cluster's duplicates; its own hosts stay out."""

        self.add_duplicates()
        native = self.uc.add_host(provider=self.provider, fqdn="native-1", cluster=self.target)
        self.uc.set_hostcomponent(
            cluster=self.target,
            entries=[(host, self.component_1) for host in [*self.target_duplicates().values(), native]],
        )
        self.run_group_manage(operation="add", groups=[self.group_of(name="adb-one")])

        # the whole target cluster: two duplicates and one host that belongs to it natively
        result = self.run_host_manage(
            operation="add_to_groups",
            source=[ClusterHostSource(type="cluster", cluster_name=self.target.name)],
            groups=[HostGroupReference(name="adb-one", type="config_host_group", object=self.owner)],
        )

        self.assertIn("2 membership(s) added", result.message)
        group = ConfigHostGroup.objects.get(object_id=self.service.pk, name="adb-one")
        self.assertEqual(sorted(group.hosts.values_list("fqdn", flat=True)), ["shared-1", "shared-2"])

    def test_add_to_groups_with_hosts_shared_through_another_cluster(self):
        through_middle = self.share_through_middle_cluster()
        self.map_duplicates()
        self.run_group_manage(operation="add", groups=[self.group_of(name="adb-one")])

        result = self.run_host_manage(
            operation="add_to_groups",
            source=through_middle,
            groups=[HostGroupReference(name="adb-one", type="config_host_group", object=self.owner)],
        )

        self.assertIn("2 membership(s) added", result.message)
        group = ConfigHostGroup.objects.get(object_id=self.service.pk, name="adb-one")
        self.assertEqual(
            set(group.hosts.values_list("id", flat=True)), {h.pk for h in self.target_duplicates().values()}
        )

    def test_add_to_groups_missing_group_fail(self):
        self.add_duplicates()
        self.map_duplicates()

        with self.assertRaises(UseCaseError) as err:
            self.run_host_manage(
                operation="add_to_groups",
                source=self.whole_source_cluster(),
                groups=[HostGroupReference(name="never-created", type="config_host_group", object=self.owner)],
            )

        self.assertIn("never-created", err.exception.message)

    # remove_duplicates

    def test_remove_duplicates_unmaps_and_deletes(self):
        self.add_duplicates()
        self.map_duplicates()

        result = self.run_host_manage(operation="remove_duplicates", source=self.whole_source_cluster())

        self.assertEqual(result.code, 0)
        self.assertIn("2 deleted", result.message)
        self.assertEqual(self.target_duplicates(), {})
        self.assertFalse(HostComponent.objects.filter(cluster=self.target).exists())

        # originals are untouched
        self.source_host_1.refresh_from_db()
        self.assertEqual(self.source_host_1.cluster_id, self.source.pk)

        result = self.run_host_manage(operation="remove_duplicates", source=self.whole_source_cluster())
        self.assertIn("but the duplicates were removed earlier", result.message)

    def test_remove_duplicates_of_hosts_shared_through_another_cluster(self):
        """What a `source` gave this cluster, the same `source` takes away, even when it names copies."""

        through_middle = self.share_through_middle_cluster()
        self.map_duplicates()

        # the copies here are made from the originals, not from the middle cluster's copies
        self.assertEqual(
            {fqdn: host.original_id for fqdn, host in self.target_duplicates().items()},
            {"shared-1": self.source_host_1.pk, "shared-2": self.source_host_2.pk},
        )

        result = self.run_host_manage(operation="remove_duplicates", source=through_middle)

        self.assertEqual(result.code, 0)
        self.assertIn("2 deleted", result.message)
        self.assertEqual(self.target_duplicates(), {})
        self.assertFalse(HostComponent.objects.filter(cluster=self.target).exists())

        # the middle cluster's copies and the originals are not this cluster's to delete
        self.assertEqual(Host.objects.filter(cluster__name="Middle cluster").count(), 2)
        self.assertEqual(Host.objects.filter(cluster=self.source).count(), 2)

    def test_remove_duplicates_through_a_group_after_the_source_is_gone(self):
        self.add_duplicates()
        self.map_duplicates()
        self.run_group_manage(operation="add", groups=[self.group_of(name="adb-one", hosts=["shared-1", "shared-2"])])

        # the source cluster is renamed: the duplicates can't be found through it any more,
        # but the group that tracks them still names them
        self.source.name = "renamed to break the trail"
        self.source.save(update_fields=["name"])

        result = self.run_host_manage(
            operation="remove_duplicates",
            source=[ConfigHostGroupSource(type="config_host_group", name="adb-one", object=self.owner)],
        )

        self.assertEqual(result.code, 0)
        self.assertIn("2 deleted", result.message)
        self.assertEqual(self.target_duplicates(), {})

    def test_remove_duplicates_through_a_group_that_was_never_created(self):
        """An interrupted attachment leaves either half missing; cleanup must survive both."""

        result = self.run_host_manage(
            operation="remove_duplicates",
            source=[ConfigHostGroupSource(type="config_host_group", name="never-created", object=self.owner)],
        )

        self.assertEqual(result.code, 0)
        self.assertIn("but the duplicates were removed earlier", result.message)

    def test_remove_duplicates_takes_its_hosts_out_of_the_task_delta(self):
        """The delta is applied once more at task end; a deleted host must not still be in it."""

        self.add_duplicates(mapping_rules=[HcAclRule(service=self.service_name, component="component_1", action="add")])
        self.map_duplicates()

        self.run_host_manage(operation="remove_duplicates", source=self.whole_source_cluster())

        self.assertTrue(self.task.hostcomponent.mapping_delta.is_empty)
        stored = JobRepo().get_task_mutable_fields(id=self.task.id).hostcomponent.mapping_delta
        self.assertTrue(stored.is_empty)
