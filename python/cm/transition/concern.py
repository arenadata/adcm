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

from core.cluster import ClusterService
from core.concern.types import BuiltInFlag
from core.config import Change
from core.scenarios.concern import ConcernScenarios
from core.types import ADCMCoreType, ConcernID, CoreObjectDescriptor

from cm.converters import orm_object_to_core_type
from cm.legacy.services.concern import create_issue
from cm.legacy.services.concern.checks import cluster_mapping_has_issue_orm_version
from cm.legacy.services.concern.distribution import ConcernRelatedObjects, distribute_concern_on_related_objects
from cm.legacy.services.concern.flags import raise_flag
from cm.models import ADCM, Cluster, ConcernCause, ConcernItem, ConcernType, MainObject


@dataclass(slots=True)
class ConcernScenariosImpl(ConcernScenarios):
    def raise_outdated_config_flag_if_required(
        self,
        # Although ADCM won't have flag raised, we allow in here to avoid redundant type checks in callers
        object_: MainObject | ADCM,
        changes: list[Change],
        cluster_service: ClusterService,
    ) -> tuple[ConcernID | None, ConcernRelatedObjects]:
        # Explicit emptiness check is required to avoid tricking set operations
        if (object_.state == "created" or not changes) and not isinstance(object_, ADCM):
            return None, {}

        outdated_config_setup = object_.prototype.flag_autogeneration.get("enable_outdated_config")
        # It shouldn't be `None` in practice, for dict we assume it's valid
        if outdated_config_setup is None or not outdated_config_setup["enabled"]:
            return None, {}

        changes_to_ignore = outdated_config_setup["ignore"]
        if changes_to_ignore:
            changed_parameters = {change.parameter for change in changes}
            if changed_parameters.issubset(changes_to_ignore):
                return None, {}

        flag = BuiltInFlag.ADCM_OUTDATED_CONFIG.value
        flag_exists = object_.concerns.filter(
            name=flag.name, type=ConcernType.FLAG, owner_id=object_.pk, owner_type=object_.content_type
        ).exists()
        # raise unconditionally here, because message should be from "default" flag
        owner = CoreObjectDescriptor(id=object_.pk, type=orm_object_to_core_type(object_))
        raise_flag(flag=flag, on_objects=[owner])
        if not flag_exists:
            concern_id = ConcernItem.objects.values_list("id", flat=True).get(
                name=flag.name, type=ConcernType.FLAG, owner_id=object_.pk, owner_type=object_.content_type
            )
            return concern_id, distribute_concern_on_related_objects(
                owner=owner, concern_id=concern_id, cluster_service=cluster_service
            )

        return None, {}


def create_and_distribute_hostcomponent_concern_on_add_host_to_cluster(
    cluster: Cluster, cluster_service: ClusterService
) -> tuple[ConcernID | None, ConcernRelatedObjects]:
    cluster_cod = CoreObjectDescriptor(id=cluster.pk, type=ADCMCoreType.CLUSTER)
    concern = cluster.get_own_issue(cause=ConcernCause.HOSTCOMPONENT)

    if concern is None:
        if cluster_mapping_has_issue_orm_version(cluster=cluster):
            concern = create_issue(owner=cluster_cod, cause=ConcernCause.HOSTCOMPONENT)
        else:
            return None, {}

    return concern.pk, distribute_concern_on_related_objects(
        owner=cluster_cod, concern_id=concern.pk, cluster_service=cluster_service
    )
