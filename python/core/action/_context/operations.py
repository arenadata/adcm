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

from collections.abc import Sequence
from contextlib import suppress
from functools import partial

from core.action._context import groups
from core.action._context.types import ConfigHostGroupInfo
from core.cluster import ClusterTopology
from core.config import Configuration
from core.spec.keys import ensure_full_key, full_key_to_level_keys
from core.tools import delete_node_inplace, get_nested
from core.types import ConfigHostGroupID, CoreObjectDescriptor


def prepare_groups_for_host_groups(
    groups_with_hosts: tuple[ConfigHostGroupInfo, ...],
    updated_configurations_by_group_id: dict[ConfigHostGroupID, Configuration],
    cluster_vars: dict,
    objects_before_upgrade: dict[CoreObjectDescriptor | tuple[CoreObjectDescriptor, str], dict],
    topology: ClusterTopology,
) -> dict[str, dict]:
    grouped_hosts_by_common_groups = groups.group_hosts_by_common_host_groups(
        hosts_in_groups={group.id: [host_info.id for host_info in group.hosts] for group in groups_with_hosts}
    )
    owner_to_node_path = groups.build_node_paths(topology=topology)

    groups_data_by_id: dict[ConfigHostGroupID, groups.GroupOverrides] = {}
    for group in groups_with_hosts:
        groups_data_by_id[group.id] = groups.GroupOverrides(
            node_path=owner_to_node_path[group.owner],
            before_upgrade=objects_before_upgrade.get((group.owner, group.name)),
            prepared_config_values=updated_configurations_by_group_id[group.id].values,
        )

    vars_by_key = groups.prepare_vars_by_key(
        grouped_hosts_by_common_groups=grouped_hosts_by_common_groups,
        cluster_vars=cluster_vars,
        groups_data_by_id=groups_data_by_id,
    )
    hosts_by_key = groups.prepare_hosts_by_key(
        grouped_hosts_by_common_groups=grouped_hosts_by_common_groups,
        host_name_by_id={host_id: host_info.name for host_id, host_info in topology.hosts.items()},
    )

    return {key: {"vars": vars_by_key[key], "hosts": hosts_by_key[key]} for key in vars_by_key}


def exclude_nodes_from_inventory_inplace(inventory: dict, to_exclude: Sequence[str]) -> dict:
    """
    Exclude nodes from "vars"-like subnodes of inventory-like dict.

    Assumed structure:
    all
    - vars
    - children
      - {group_name}
        - * (hosts|vars)
    - hosts
      - * ({host_name})
    """
    if not to_exclude:
        return inventory

    suppress_missing_or_incorrect_type = partial(suppress, KeyError, TypeError)
    vars_like_nodes = []

    # all.vars
    with suppress_missing_or_incorrect_type():
        vars_like_nodes.append(get_nested(inventory, ("all", "vars")))

    # all.children
    all_children = {}

    with suppress_missing_or_incorrect_type():
        all_children = get_nested(inventory, ("all", "children"))

    if isinstance(all_children, dict):
        for child_dict in all_children.values():
            if isinstance(child_dict, dict):
                vars_like_nodes.append(child_dict.get("vars"))
                hosts = child_dict.get("hosts")
                if isinstance(hosts, dict):
                    vars_like_nodes.extend(hosts.values())

    # all.hosts
    all_hosts = {}
    with suppress_missing_or_incorrect_type():
        all_hosts = get_nested(inventory, ("all", "hosts"))

    if isinstance(all_hosts, dict):
        vars_like_nodes.extend(all_hosts.values())

    # cleanup
    paths_to_exclude = tuple(full_key_to_level_keys(ensure_full_key(path)) for path in to_exclude)
    vars_like_dicts = tuple(node for node in vars_like_nodes if isinstance(node, dict))

    for path in paths_to_exclude:
        for node in vars_like_dicts:
            # AttributeError can be valid here if it's selection/activatable group without nested field,
            # so `.pop` in `delete_node_inplace` will result it in.
            with suppress_missing_or_incorrect_type(), suppress(AttributeError):
                delete_node_inplace(node, path)

    return inventory
