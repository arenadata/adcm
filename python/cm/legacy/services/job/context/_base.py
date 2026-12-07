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

from collections.abc import Callable, Iterable, Sequence
from functools import wraps
from itertools import chain
from operator import itemgetter

from core.action import RelatedObjects, Task, TaskMappingDelta
from core.action import context as core_context
from core.cluster import ClusterService, ClusterTopology
from core.types import (
    ActionTargetDescriptor,
    ADCMCoreType,
    CoreObjectDescriptor,
    ExtraActionTargetType,
    HostID,
    HostName,
    MaintenanceModeOfObjects,
    MaintenanceModeState,
    ObjectID,
)
from django.db.models import F
import core

from cm.converters import core_type_to_model
from cm.legacy.services.cluster import (
    retrieve_cluster_topology,
    retrieve_clusters_objects_maintenance_mode,
)
from cm.legacy.services.config_host_group import ConfigHostGroupName, retrieve_config_host_groups_for_hosts
from cm.legacy.services.job.context._before_upgrade import extract_objects_before_upgrade, get_before_upgrades
from cm.legacy.services.job.context._config import (
    get_config_host_group_alternatives_for_hosts_in_provider_groups,
    get_objects_configurations,
    prepare_groups_for_config_host_group,
)
from cm.legacy.services.job.context._groups import detect_host_groups_for_cluster_bundle_action
from cm.legacy.services.job.context._imports import get_imports_for_inventory
from cm.legacy.services.job.context._types import (
    ClusterNode,
    ClusterVars,
    ComponentNode,
    HostGroupName,
    HostNode,
    ObjectsInInventoryMap,
    ProviderNode,
    ServiceNode,
)
from cm.models import (
    ActionHostGroup,
    Cluster,
    Component,
    Host,
    MaintenanceMode,
    ObjectType,
    Prototype,
    Provider,
    Service,
)


# NOTE: Implementation-bound solution, since it's easier to introduce patch to all branches in that manner
#       rather than excluding in each "return" branch.
#       Typehints are difficult to introduce, since typing.Concatenate allows only positional ones added.
#       Recomended to move wrapped function to scenarios with getting rid of this wrapper.
def _allow_nodes_exclusion_from_inventory(func: Callable) -> Callable:
    @wraps(func)
    def wrapped(*args, to_exclude: Sequence[str] = (), **kwargs):
        result = func(*args, **kwargs)
        if not isinstance(result, dict):
            return result

        return core_context.operations.exclude_nodes_from_inventory_inplace(result, to_exclude=to_exclude)

    return wrapped


@_allow_nodes_exclusion_from_inventory
def get_inventory_data(
    target: ActionTargetDescriptor,
    is_host_action: bool,
    cluster_service: ClusterService,
    config_service: core.config.ConfigService,
    delta: TaskMappingDelta | None = None,
    related_objects: RelatedObjects | None = None,
    process_mapping_delta: dict[str, set[tuple[HostID, HostName]]] | None = None,
) -> dict:
    if target.type == ExtraActionTargetType.ACTION_HOST_GROUP:
        # Some time ago `_get_inventory_for_action_from_cluster_bundle` required full ORM object to proceed,
        # now it's not the case, so you can optimize this call if you want to.
        group = ActionHostGroup.objects.prefetch_related("hosts", "object").get(id=target.id)

        # It is possible that `object` does not exist at that point (deleted via `delete_service` in previous jobs),
        # but it's inadequate situation and in "context of action target group" such mutations aren't expected.
        return _get_inventory_for_action_from_cluster_bundle(
            cluster_id=group.object.id if isinstance(group.object, Cluster) else group.object.cluster_id,
            delta=delta or TaskMappingDelta(),
            target_hosts=tuple((host.pk, host.fqdn) for host in group.hosts.order_by("id").all()),
            config_service=config_service,
            process_mapping_delta=process_mapping_delta or {},
            cluster_service=cluster_service,
        )

    if target.type == ADCMCoreType.PROVIDER or (target.type == ADCMCoreType.HOST and not is_host_action):
        return _get_inventory_for_action_from_provider_bundle(
            object_=core_type_to_model(target.type).objects.get(id=target.id), config_service=config_service
        )

    # Retrieval of full object was changed to `cluster_id` only for cluster-related action inventory building,
    # because target deletion cases exists.
    # For example, action is defined on service and previous job calls `delete_service` ansible plugin,
    # then there will be no service at this point.
    # And we don't actually need the full object, just `cluster_id` to detect the topology.
    # We also has information about `owner` (not `target`) related objects with possible presence of `cluster_id`.
    # It is still possible that `cluster_id` will be undetected, then this approach should be reworked
    # by storing required info at point when object has to exist (e.g. at task start).
    cluster_id: int | None = None
    target_hosts: tuple[tuple[int, str], ...] = ()
    if target.type == ADCMCoreType.HOST:
        if not is_host_action:
            message = "Only actions with `host_action: true` can be launched on host"
            raise RuntimeError(message)

        host_id, host_name, cluster_id = Host.objects.filter(id=target.id).values_list("id", "fqdn", "cluster_id").get()
        target_hosts = ((host_id, host_name),)

    if not cluster_id:
        if target.type == ADCMCoreType.CLUSTER:
            cluster_id = target.id
        elif related_objects and related_objects.cluster:
            cluster_id = related_objects.cluster.id
        elif target.type in (ADCMCoreType.SERVICE, ADCMCoreType.COMPONENT):
            # In real scenarios it's unlikely situation, but since we can get it that way, we should.
            # It also easies testing when we don't want to specify `related_object` due to object existence.
            # We don't catch non-existence errors in here, since it'll be descriptive enough.
            cluster_id = core_type_to_model(target.type).objects.values_list("cluster_id", flat=True).get(id=target.id)

    if not cluster_id:
        message = (
            f"Failed to detect cluster id based on target and related objects.\n"
            f"Target: {target}\n"
            f"Related objects: {related_objects}"
        )
        raise RuntimeError(message)

    return _get_inventory_for_action_from_cluster_bundle(
        cluster_id=cluster_id,
        delta=delta or TaskMappingDelta(),
        target_hosts=target_hosts,
        config_service=config_service,
        process_mapping_delta=process_mapping_delta or {},
        cluster_service=cluster_service,
    )


def get_cluster_vars(topology: ClusterTopology, config_service: core.config.ConfigService) -> ClusterVars:
    objects_required_for_vars = {
        ADCMCoreType.CLUSTER: {topology.cluster_id},
        ADCMCoreType.SERVICE: set(topology.services),
        ADCMCoreType.COMPONENT: set(topology.component_ids),
    }

    return _prepare_cluster_vars(
        topology=topology,
        objects_information=_get_objects_basic_info(
            objects_in_inventory=objects_required_for_vars,
            objects_configuration=get_objects_configurations(objects_required_for_vars, config_service=config_service),
            objects_before_upgrade=get_before_upgrades(
                before_upgrades=extract_objects_before_upgrade(objects=objects_required_for_vars),
                # config host groups aren't important for vars, so they can be just ignored
                config_host_groups=(),
                config_service=config_service,
            ),
            objects_maintenance_mode=retrieve_clusters_objects_maintenance_mode(cluster_ids=[topology.cluster_id]),
            config_service=config_service,
        ),
    )


def cluster_vars_to_dict(vars_: ClusterVars) -> dict:
    return vars_.model_dump(mode="json", by_alias=True, exclude_defaults=True)


def _get_inventory_for_action_from_cluster_bundle(
    cluster_id: int,
    delta: TaskMappingDelta,
    target_hosts: Iterable[tuple[HostID, HostName]],
    config_service: core.config.ConfigService,
    process_mapping_delta: dict[str, set[tuple[HostID, HostName]]],
    cluster_service: ClusterService,
) -> dict:
    host_groups: dict[HostGroupName, set[tuple[HostID, HostName]]] = {}

    if target_hosts:
        host_groups["target"] = set(target_hosts)

    cluster_topology = retrieve_cluster_topology(cluster_id)

    hosts_in_maintenance_mode: set[int] = set(
        Host.objects.filter(maintenance_mode=MaintenanceMode.ON).values_list("id", flat=True)
    )

    host_groups |= detect_host_groups_for_cluster_bundle_action(
        cluster_topology=cluster_topology, hosts_in_maintenance_mode=hosts_in_maintenance_mode, hc_delta=delta
    )
    host_groups = add_mapping_groups_from_process_steps(host_groups, process_mapping_delta)

    objects_in_inventory = {
        ADCMCoreType.CLUSTER: {cluster_topology.cluster_id},
        ADCMCoreType.SERVICE: set(cluster_topology.services),
        ADCMCoreType.COMPONENT: set(cluster_topology.component_ids),
        ADCMCoreType.HOST: set(map(itemgetter(0), chain.from_iterable(host_groups.values()))),
    }

    objects_in_maintenance_mode = cluster_service.calculate_maintenance_mode(
        topology=cluster_topology,
        objects_own_mm=cluster_service.retrieve_own_maintenance_mode(cluster_ids=(cluster_topology.cluster_id,)),
    )

    config_host_groups = retrieve_config_host_groups_for_hosts(
        hosts=objects_in_inventory[ADCMCoreType.HOST],
        restrict_by_owner_type=(ADCMCoreType.CLUSTER, ADCMCoreType.SERVICE, ADCMCoreType.COMPONENT),
    )

    objects_before_upgrades = get_before_upgrades(
        before_upgrades=extract_objects_before_upgrade(objects=objects_in_inventory),
        config_host_groups=config_host_groups.values(),
        config_service=config_service,
    )

    basic_nodes = _get_objects_basic_info(
        objects_in_inventory=objects_in_inventory,
        objects_configuration=get_objects_configurations(objects_in_inventory, config_service=config_service),
        objects_before_upgrade=objects_before_upgrades,
        objects_maintenance_mode=objects_in_maintenance_mode,
        config_service=config_service,
    )

    cluster_vars = _prepare_cluster_vars(topology=cluster_topology, objects_information=basic_nodes)
    cluster_vars_dict = cluster_vars_to_dict(cluster_vars)

    host_groups_children = prepare_groups_for_config_host_group(
        config_host_groups=config_host_groups.values(),
        cluster_vars=cluster_vars_dict,
        objects_before_upgrade=objects_before_upgrades,
        topology=cluster_topology,
        config_service=config_service,
    )

    sorted_host_groups = sort_hosts_within_groups(host_groups)

    return {
        "all": {
            "children": {
                group_name: {"hosts": {host_name: {} for _, host_name in host_tuples}}
                for group_name, host_tuples in sorted_host_groups.items()
            }
            | host_groups_children,
            "vars": cluster_vars_dict,
            "hosts": {
                host_name: basic_nodes[ADCMCoreType.HOST, host_id].model_dump(
                    mode="json", by_alias=True, exclude_defaults=True
                )
                for host_tuples in sorted_host_groups.values()
                for host_id, host_name in host_tuples
            },
        }
    }


def _get_inventory_for_action_from_provider_bundle(
    object_: Provider | Host, config_service: core.config.ConfigService
) -> dict:
    if isinstance(object_, Provider):
        provider_id = object_.pk
        hosts_group = set(Host.objects.values_list("id", "fqdn").filter(provider=object_, original__isnull=True))
        group_name = "PROVIDER"
    else:
        provider_id = int(object_.provider_id)
        hosts_group = {(object_.pk, object_.fqdn)}
        group_name = "HOST"

    objects_in_inventory = {
        ADCMCoreType.PROVIDER: {provider_id},
        ADCMCoreType.HOST: set(map(itemgetter(0), hosts_group)),
    }

    host_groups = retrieve_config_host_groups_for_hosts(
        hosts=objects_in_inventory[ADCMCoreType.HOST], restrict_by_owner_type=[ADCMCoreType.PROVIDER]
    )

    objects_before_upgrades = get_before_upgrades(
        before_upgrades=extract_objects_before_upgrade(objects=objects_in_inventory),
        config_host_groups=host_groups.values(),
        config_service=config_service,
    )

    nodes_info = _get_objects_basic_info(
        objects_in_inventory=objects_in_inventory,
        objects_configuration=get_objects_configurations(objects_in_inventory, config_service=config_service),
        objects_before_upgrade=objects_before_upgrades,
        objects_maintenance_mode=MaintenanceModeOfObjects(services={}, components={}, hosts={}),
        config_service=config_service,
    )

    provider_vars = {
        "provider": nodes_info[ADCMCoreType.PROVIDER, provider_id].model_dump(
            mode="json", by_alias=True, exclude_defaults=True
        )
    }

    alternative_host_nodes = get_config_host_group_alternatives_for_hosts_in_provider_groups(
        config_host_groups=host_groups.values(),
        provider_vars=provider_vars,
        objects_before_upgrade=objects_before_upgrades,
        config_service=config_service,
    )

    return {
        "all": {
            "children": {
                group_name: {
                    "hosts": {host_name: {} for _, host_name in sorted(hosts_group, key=itemgetter(0))},
                }
            },
            "vars": provider_vars,
            "hosts": {
                host_name: nodes_info[ADCMCoreType.HOST, host_id].model_dump(
                    mode="json", by_alias=True, exclude_defaults=True
                )
                | alternative_host_nodes.get(host_name, {})
                for host_id, host_name in sorted(set(hosts_group), key=itemgetter(0))
            },
        }
    }


def _prepare_cluster_vars(
    topology: ClusterTopology,
    objects_information: dict[tuple[ADCMCoreType, ObjectID], ClusterNode | ServiceNode | ComponentNode],
) -> ClusterVars:
    result = ClusterVars(cluster=objects_information[ADCMCoreType.CLUSTER, topology.cluster_id], services={})

    for service in topology.services.values():
        service_node = objects_information[ADCMCoreType.SERVICE, service.info.id]
        for component in service.components.values():
            setattr(service_node, component.info.name, objects_information[ADCMCoreType.COMPONENT, component.info.id])
        result.services[service.info.name] = service_node

    return result


def _get_objects_basic_info(
    objects_in_inventory: ObjectsInInventoryMap,
    objects_configuration: dict[tuple[ADCMCoreType, ObjectID], dict],
    objects_before_upgrade: dict[CoreObjectDescriptor | tuple[CoreObjectDescriptor, ConfigHostGroupName], dict],
    objects_maintenance_mode: MaintenanceModeOfObjects,
    config_service: core.config.ConfigService,
) -> dict[
    tuple[ADCMCoreType, ObjectID],
    ClusterNode | ServiceNode | ComponentNode | HostNode | ProviderNode,
]:
    result = {}
    basic_fields = ("id", "state")
    basic_spec_fields = {"multi_state": F("_multi_state")}

    if hosts := objects_in_inventory.get(ADCMCoreType.HOST):
        result |= {
            (ADCMCoreType.HOST, host_info["id"]): HostNode(
                **host_info,
                # it should be placed in basic_nodes already, see comment for function that retrieves those
                **objects_configuration[ADCMCoreType.HOST, host_info["id"]],
            )
            for host_info in Host.objects.filter(id__in=hosts)
            .order_by("id")
            .values(*basic_fields, "uuid", **basic_spec_fields)
        }

    if providers := objects_in_inventory.get(ADCMCoreType.PROVIDER):
        # for actions that really rely on provider there will be always 1 provider, right?
        provider_id = next(iter(providers))
        info = Provider.objects.values(*basic_fields, "name", "prototype__bundle_id", **basic_spec_fields).get(
            id=provider_id
        )
        host_prototype_id = Prototype.objects.values_list("id", flat=True).get(
            type=ObjectType.HOST, bundle_id=info.pop("prototype__bundle_id")
        )
        result[(ADCMCoreType.PROVIDER, provider_id)] = ProviderNode(
            **info,
            host_prototype_id=host_prototype_id,
            config=objects_configuration[ADCMCoreType.PROVIDER, provider_id],
            before_upgrade=objects_before_upgrade[CoreObjectDescriptor(type=ADCMCoreType.PROVIDER, id=provider_id)],
        )

    if clusters := objects_in_inventory.get(ADCMCoreType.CLUSTER):
        # if there's an action, there will be exactly one cluster
        cluster_id = next(iter(clusters))
        imports = get_imports_for_inventory(cluster_id=cluster_id, config_service=config_service)
        result[(ADCMCoreType.CLUSTER, cluster_id)] = ClusterNode(
            **Cluster.objects.values(
                *basic_fields,
                "name",
                "uuid",
                **basic_spec_fields,
                version=F("prototype__version"),
                edition=F("prototype__bundle__edition"),
            ).get(id=cluster_id),
            config=objects_configuration[ADCMCoreType.CLUSTER, cluster_id],
            before_upgrade=objects_before_upgrade[CoreObjectDescriptor(type=ADCMCoreType.CLUSTER, id=cluster_id)],
            imports=imports or None,  # none for it to be thrown out of result dict
        )

        if services := objects_in_inventory.get(ADCMCoreType.SERVICE):
            result |= {
                (ADCMCoreType.SERVICE, service_info["id"]): ServiceNode(
                    **service_info,
                    maintenance_mode=objects_maintenance_mode.services[service_info["id"]] == MaintenanceModeState.ON,
                    config=objects_configuration[ADCMCoreType.SERVICE, service_info["id"]],
                    before_upgrade=objects_before_upgrade[
                        CoreObjectDescriptor(type=ADCMCoreType.SERVICE, id=service_info["id"])
                    ],
                )
                for service_info in Service.objects.values(
                    *basic_fields,
                    "uuid",
                    **basic_spec_fields,
                    version=F("prototype__version"),
                    display_name=F("prototype__display_name"),
                ).filter(id__in=services)
            }

        if components := objects_in_inventory.get(ADCMCoreType.COMPONENT):
            result |= {
                (ADCMCoreType.COMPONENT, component_info["id"]): ComponentNode(
                    **component_info,
                    maintenance_mode=objects_maintenance_mode.components[component_info["id"]]
                    == MaintenanceModeState.ON,
                    config=objects_configuration[ADCMCoreType.COMPONENT, component_info["id"]],
                    before_upgrade=objects_before_upgrade[
                        CoreObjectDescriptor(type=ADCMCoreType.COMPONENT, id=component_info["id"])
                    ],
                )
                for component_info in Component.objects.values(
                    *basic_fields, "uuid", **basic_spec_fields, display_name=F("prototype__display_name")
                ).filter(id__in=components)
            }

    return result


def get_basic_info_for_hosts(hosts: set[HostID], config_service: core.config.ConfigService) -> dict[HostID, HostNode]:
    objects_in_inventory = {ADCMCoreType.HOST: hosts}
    hosts_info = _get_objects_basic_info(
        objects_in_inventory=objects_in_inventory,
        objects_configuration=get_objects_configurations(objects_in_inventory, config_service=config_service),
        objects_before_upgrade={},
        objects_maintenance_mode=MaintenanceModeOfObjects(services={}, components={}, hosts={}),
        config_service=config_service,
    )

    return {host_id: host_node for (_, host_id), host_node in hosts_info.items()}


def sort_hosts_within_groups(
    host_groups: dict[HostGroupName, set[tuple[HostID, HostName]]],
) -> dict[HostGroupName, list[tuple[HostID, HostName]]]:
    return {group_name: sorted(host_tuples, key=itemgetter(0)) for group_name, host_tuples in host_groups.items()}


def add_mapping_groups_from_process_steps(
    host_groups: dict[HostGroupName, set[tuple[HostID, HostName]]],
    process_mapping_delta: dict[HostGroupName, set[tuple[HostID, HostName]]],
) -> dict[str, set[tuple[HostID, HostName]]]:
    return host_groups | process_mapping_delta


def get_run_context(task: Task) -> dict[str, str | int]:
    context = {f"{k}_id": v["id"] for k, v in task.selector.items() if k != "action_host_group"}
    context["type"] = task.owner.type.value

    return context
