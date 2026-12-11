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
from dataclasses import dataclass
from itertools import chain
from typing import Protocol

from core.action import TaskMappingDelta
from core.cluster import ClusterService
from core.legacy.bundle.types import BundleRestrictions
from core.legacy.cluster.operations import (
    construct_mapping_from_delta,
    create_topology_with_new_mapping,
    find_hosts_difference,
)
from core.legacy.cluster.types import (
    ClusterTopology,
    HostComponentEntry,
    TopologyHostDiff,
)
from core.types import ADCMCoreType, BundleID, ClusterID, CoreObjectDescriptor, HostID
from django.contrib.contenttypes.models import ContentType
from django.db.transaction import atomic
from rbac.models import Policy

from cm.errors import HTTP_409_CONFLICT, AdcmEx
from cm.legacy.services.action_host_group import ActionHostGroupRepo
from cm.legacy.services.bundle import retrieve_bundle_restrictions
from cm.legacy.services.cluster import retrieve_cluster_topology
from cm.legacy.services.concern import create_issue, delete_issue, retrieve_issue
from cm.legacy.services.concern.checks import (
    check_mapping_restrictions,
    check_service_requirements,
    cluster_mapping_has_issue,
)
from cm.legacy.services.concern.distribution import (
    AffectedObjectConcernMap,
    lock_objects,
    redistribute_issues_and_flags,
    unlock_objects,
)
from cm.legacy.services.concern.locks import retrieve_lock_on_object
from cm.legacy.services.config_host_group import ConfigHostGroupRepo
from cm.legacy.services.mapping._repo import _apply_mapping_delta_in_db, lock_cluster_mapping
from cm.legacy.services.status.notify import reset_hc_map, reset_objects_in_mm
from cm.legacy.status_api import send_host_component_map_update_event
from cm.models import Cluster, ConcernCause, Host, MaintenanceMode, Service
from cm.transition.status import StatusScenarios


class PerformMappingChecks(Protocol):
    def __call__(
        self, bundle_restrictions: BundleRestrictions, new_topology: ClusterTopology, host_difference: TopologyHostDiff
    ) -> None: ...


def check_nothing(
    bundle_restrictions: BundleRestrictions, new_topology: ClusterTopology, host_difference: TopologyHostDiff
) -> None:
    _ = bundle_restrictions, new_topology, host_difference


# USE CASES


def check_for_action_mapping(
    bundle_restrictions: BundleRestrictions,
    new_topology: ClusterTopology,
    host_difference: TopologyHostDiff,
    err_template: str = "{}",
) -> None:
    check_mapping_restrictions(
        mapping_restrictions=bundle_restrictions.mapping,
        topology=new_topology,
        error_message_template=err_template,
    )
    check_no_host_in_mm(host_difference.mapped.all)


def check_for_main_mapping(
    bundle_restrictions: BundleRestrictions, new_topology: ClusterTopology, host_difference: TopologyHostDiff
) -> None:
    check_service_requirements(services_restrictions=bundle_restrictions.service_requires, topology=new_topology)
    check_for_action_mapping(
        bundle_restrictions=bundle_restrictions, new_topology=new_topology, host_difference=host_difference
    )


# END USE CASES


def set_host_component_mapping(
    cluster_id: ClusterID,
    bundle_id: BundleID,
    new_mapping: Iterable[HostComponentEntry],
    cluster_service: ClusterService,
    status_scenarios: StatusScenarios,
    checks_func: PerformMappingChecks = check_for_main_mapping,
) -> None:
    with atomic():
        lock_cluster_mapping(cluster_id=cluster_id)
        set_host_component_mapping_no_lock(
            cluster_id=cluster_id,
            bundle_id=bundle_id,
            new_mapping=new_mapping,
            cluster_service=cluster_service,
            status_scenarios=status_scenarios,
            checks_func=checks_func,
        )


def set_host_component_mapping_no_lock(
    cluster_id: ClusterID,
    bundle_id: BundleID,
    new_mapping: Iterable[HostComponentEntry],
    cluster_service: ClusterService,
    status_scenarios: StatusScenarios,
    checks_func: PerformMappingChecks = check_for_main_mapping,
) -> None:
    new_mapping = tuple(new_mapping)
    mapping_delta = _retrieve_delta_from_new_mapping(cluster_id=cluster_id, new_mapping=new_mapping)
    _change_host_component_mapping(
        cluster_id=cluster_id,
        bundle_id=bundle_id,
        mapping_delta=mapping_delta,
        cluster_service=cluster_service,
        status_scenarios=status_scenarios,
        checks_func=checks_func,
    )


def change_host_component_mapping(
    cluster_id: ClusterID,
    bundle_id: BundleID,
    mapping_delta: TaskMappingDelta,
    cluster_service: ClusterService,
    status_scenarios: StatusScenarios,
    checks_func: PerformMappingChecks = check_for_main_mapping,
) -> None:
    with atomic():
        lock_cluster_mapping(cluster_id=cluster_id)
        change_host_component_mapping_no_lock(
            cluster_id=cluster_id,
            bundle_id=bundle_id,
            mapping_delta=mapping_delta,
            cluster_service=cluster_service,
            status_scenarios=status_scenarios,
            checks_func=checks_func,
        )


def change_host_component_mapping_no_lock(
    cluster_id: ClusterID,
    bundle_id: BundleID,
    mapping_delta: TaskMappingDelta,
    cluster_service: ClusterService,
    status_scenarios: StatusScenarios,
    checks_func: PerformMappingChecks = check_for_main_mapping,
) -> None:
    _change_host_component_mapping(
        cluster_id=cluster_id,
        bundle_id=bundle_id,
        mapping_delta=mapping_delta,
        cluster_service=cluster_service,
        status_scenarios=status_scenarios,
        checks_func=checks_func,
    )


def check_host_component_mapping_change(
    cluster_id: ClusterID,
    bundle_id: BundleID,
    mapping_delta: TaskMappingDelta,
    checks_func: PerformMappingChecks = check_for_action_mapping,
) -> None:
    """Run the checks `change_host_component_mapping` would run on this delta, without applying it.

    For a delta that is stored now and committed later with `check_nothing`, the way `hc_apply`
    and the task finalizer commit the delta of a task.
    """

    mapping_change = _prepare_mapping_change(cluster_id=cluster_id, bundle_id=bundle_id, mapping_delta=mapping_delta)
    _check_mapping_change(mapping_change=mapping_change, checks_func=checks_func)


def check_no_host_in_mm(hosts: Iterable[HostID]) -> None:
    if Host.objects.filter(id__in=hosts).exclude(maintenance_mode=MaintenanceMode.OFF).exists():
        raise AdcmEx("INVALID_HC_HOST_IN_MM")


def _change_host_component_mapping(
    cluster_id: ClusterID,
    bundle_id: BundleID,
    mapping_delta: TaskMappingDelta,
    cluster_service: ClusterService,
    status_scenarios: StatusScenarios,
    checks_func: PerformMappingChecks = check_for_main_mapping,
) -> ClusterTopology:
    mapping_change = _prepare_mapping_change(cluster_id=cluster_id, bundle_id=bundle_id, mapping_delta=mapping_delta)
    _check_mapping_change(mapping_change=mapping_change, checks_func=checks_func)

    # save mapping changes to db
    to_add = ((host_id, component_id) for component_id, host_ids in mapping_delta.add.items() for host_id in host_ids)
    to_remove = (
        (host_id, component_id) for component_id, host_ids in mapping_delta.remove.items() for host_id in host_ids
    )
    _apply_mapping_delta_in_db(cluster_id, to_add, to_remove)

    # updates of related entities
    added, removed = _update_concerns(
        old_topology=mapping_change.current_topology,
        new_topology=mapping_change.new_topology,
        bundle_restrictions=mapping_change.bundle_restrictions,
        cluster_service=cluster_service,
    )
    ActionHostGroupRepo().remove_unmapped_hosts_from_groups(mapping_change.host_difference.unmapped)
    ConfigHostGroupRepo().remove_unmapped_hosts_from_groups(mapping_change.host_difference.unmapped)
    _update_policies(topology=mapping_change.new_topology)

    # update info in statistics service
    reset_hc_map()
    reset_objects_in_mm(cluster_service=cluster_service)
    send_host_component_map_update_event(cluster_id=cluster_id)
    status_scenarios.notify_about_redistributed_concerns_from_maps(added=added, removed=removed)

    return mapping_change.new_topology


@dataclass(slots=True)
class _MappingChange:
    current_topology: ClusterTopology
    new_topology: ClusterTopology
    host_difference: TopologyHostDiff
    bundle_restrictions: BundleRestrictions


def _prepare_mapping_change(
    cluster_id: ClusterID,
    bundle_id: BundleID,
    mapping_delta: TaskMappingDelta,
) -> _MappingChange:
    current_topology = retrieve_cluster_topology(cluster_id=cluster_id)
    new_topology = _construct_new_topology_or_raise_on_invalid_input(
        base_topology=current_topology, mapping_delta=mapping_delta
    )
    host_difference = find_hosts_difference(new_topology=new_topology, old_topology=current_topology)
    bundle_restrictions = retrieve_bundle_restrictions(bundle_id=bundle_id)

    return _MappingChange(
        current_topology=current_topology,
        new_topology=new_topology,
        host_difference=host_difference,
        bundle_restrictions=bundle_restrictions,
    )


def _check_mapping_change(mapping_change: _MappingChange, checks_func: PerformMappingChecks) -> None:
    checks_func(
        bundle_restrictions=mapping_change.bundle_restrictions,
        new_topology=mapping_change.new_topology,
        host_difference=mapping_change.host_difference,
    )


def _construct_new_topology_or_raise_on_invalid_input(
    base_topology: ClusterTopology,
    mapping_delta: TaskMappingDelta,
) -> ClusterTopology:
    cluster_id = base_topology.cluster_id

    components_in_delta = set(mapping_delta.add.keys()) | set(mapping_delta.remove.keys())
    unrelated_components = components_in_delta.difference(base_topology.component_ids)
    if unrelated_components:
        cluster_name = Cluster.objects.values_list("name", flat=True).get(id=cluster_id)
        ids_repr = ", ".join(f'"{component_id}"' for component_id in sorted(unrelated_components))
        raise AdcmEx(
            code="COMPONENT_NOT_FOUND",
            http_code=HTTP_409_CONFLICT,
            msg=f'Component(s) {ids_repr} do not belong to cluster "{cluster_name}"',
        ) from None

    hosts_in_delta = set(chain.from_iterable(mapping_delta.add.values())) | set(
        chain.from_iterable(mapping_delta.remove.values())
    )
    unbound_hosts = hosts_in_delta.difference(base_topology.hosts)
    if unbound_hosts:
        cluster_name = Cluster.objects.values_list("name", flat=True).get(id=cluster_id)
        ids_repr = ", ".join(f'"{host_id}"' for host_id in sorted(unbound_hosts))
        raise AdcmEx(
            code="HOST_NOT_FOUND",
            http_code=HTTP_409_CONFLICT,
            msg=f'Host(s) {ids_repr} do not belong to cluster "{cluster_name}"',
        )

    new_mapping = construct_mapping_from_delta(topology=base_topology, mapping_delta=mapping_delta)

    return create_topology_with_new_mapping(topology=base_topology, new_mapping=new_mapping)


def _retrieve_delta_from_new_mapping(
    cluster_id: ClusterID, new_mapping: Iterable[HostComponentEntry]
) -> TaskMappingDelta:
    new_mapping = set(new_mapping)

    current_topology = retrieve_cluster_topology(cluster_id=cluster_id)
    current_mapping = {
        HostComponentEntry(host_id=host_id, component_id=component.info.id)
        for service in current_topology.services.values()
        for component in service.components.values()
        for host_id in component.hosts
    }

    to_add_flat = new_mapping - current_mapping
    to_remove_flat = current_mapping - new_mapping

    to_add, to_remove = defaultdict(set), defaultdict(set)
    for entry in to_add_flat:
        to_add[entry.component_id].add(entry.host_id)
    for entry in to_remove_flat:
        to_remove[entry.component_id].add(entry.host_id)

    return TaskMappingDelta(add=to_add, remove=to_remove)


def _update_concerns(
    old_topology: ClusterTopology,
    new_topology: ClusterTopology,
    bundle_restrictions: BundleRestrictions,
    cluster_service: ClusterService,
) -> tuple[AffectedObjectConcernMap, AffectedObjectConcernMap]:
    cluster = CoreObjectDescriptor(id=old_topology.cluster_id, type=ADCMCoreType.CLUSTER)
    if not cluster_mapping_has_issue(cluster_id=cluster.id, bundle_restrictions=bundle_restrictions):
        delete_issue(owner=cluster, cause=ConcernCause.HOSTCOMPONENT)
    elif retrieve_issue(owner=cluster, cause=ConcernCause.HOSTCOMPONENT) is None:
        create_issue(owner=cluster, cause=ConcernCause.HOSTCOMPONENT)

    added, removed = redistribute_issues_and_flags(topology=new_topology, cluster_service=cluster_service)

    lock = retrieve_lock_on_object(object_=cluster)
    if lock:
        # Here we want to add locks on hosts that weren't mapped before, but are mapped now.
        # And remove from those that aren't mapped to any component anymore.
        unmapped_in_previous_topology = old_topology.unmapped_hosts
        unmapped_in_new_topology = new_topology.unmapped_hosts

        unmapped = unmapped_in_new_topology - unmapped_in_previous_topology
        if unmapped:
            unlock_objects(
                targets=(CoreObjectDescriptor(id=host_id, type=ADCMCoreType.HOST) for host_id in unmapped),
                lock_id=lock.id,
            )
            if ADCMCoreType.HOST not in removed:
                removed[ADCMCoreType.HOST] = {host_id: {lock.id} for host_id in unmapped}
            else:
                hosts_node = removed[ADCMCoreType.HOST]
                for host_id in unmapped:
                    if host_id in hosts_node:
                        hosts_node[host_id].add(lock.id)
                    else:
                        hosts_node[host_id] = {lock.id}

        mapped = unmapped_in_previous_topology - unmapped_in_new_topology
        if mapped:
            lock_objects(
                targets=(CoreObjectDescriptor(id=host_id, type=ADCMCoreType.HOST) for host_id in mapped),
                lock_id=lock.id,
            )
            if ADCMCoreType.HOST not in added:
                added[ADCMCoreType.HOST] = {host_id: {lock.id} for host_id in mapped}
            else:
                hosts_node = added[ADCMCoreType.HOST]
                for host_id in mapped:
                    if host_id in hosts_node:
                        hosts_node[host_id].add(lock.id)
                    else:
                        hosts_node[host_id] = {lock.id}

    return added, removed


def _update_policies(topology: ClusterTopology) -> None:
    service_content_type = ContentType.objects.get_for_model(model=Service)
    for policy in Policy.objects.filter(
        object__object_id__in=topology.services.keys(), object__content_type=service_content_type
    ):
        policy.apply()

    for policy in Policy.objects.filter(
        object__object_id=topology.cluster_id,
        object__content_type=ContentType.objects.get_for_model(model=Cluster),
    ):
        policy.apply()
