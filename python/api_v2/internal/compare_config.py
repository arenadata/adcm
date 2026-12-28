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

from typing import TypeAlias

from adcm.mixins import ParentObject
from adcm.permissions import (
    VIEW_CLUSTER_PERM,
    VIEW_COMPONENT_PERM,
    VIEW_CONFIG_HOST_GROUP_PERM,
    VIEW_HOST_PERM,
    VIEW_PROVIDER_PERM,
    VIEW_SERVICE_PERM,
)
from cm.converters import core_type_to_model, orm_object_to_core_descriptor
from cm.models import Cluster, Component, ConfigHostGroup, Host, ObjectConfig, Provider, Service
from core.config import CompareCandidate
from core.types import ADCMCoreType, ADCMHostGroupType, ConfigHostGroupDesc, CoreObjectDescriptor, Descriptor
from django.contrib.auth.models import User
from guardian.shortcuts import get_objects_for_user

CompareTarget: TypeAlias = CoreObjectDescriptor | ConfigHostGroupDesc

VIEW_OBJECT_CONFIG_PERM = "cm.view_objectconfig"


def to_compare_target(object_: ParentObject) -> CompareTarget:
    if isinstance(object_, ConfigHostGroup):
        return Descriptor(id=object_.id, type=ADCMHostGroupType.CONFIG)

    return orm_object_to_core_descriptor(object_=object_)


def resolve_compare_target(object_type: str, object_id: int) -> ParentObject | None:
    if object_type in {ADCMHostGroupType.CONFIG.value, "config_host_group"}:  # TODO: ADCM-8638
        return ConfigHostGroup.objects.filter(id=object_id).first()

    try:
        core_type = ADCMCoreType(object_type)
    except ValueError:
        return None

    if core_type is ADCMCoreType.ADCM:
        return None

    return core_type_to_model(core_type).objects.filter(id=object_id).first()


def has_compare_view_permission(user: User, object_: ParentObject) -> bool:
    view_perm = f"cm.view_{object_.__class__.__name__.lower()}"
    if not (user.has_perm(view_perm, object_) or user.has_perm(view_perm)):
        return False

    if object_.config is None:
        return False

    return user.has_perm(VIEW_OBJECT_CONFIG_PERM, object_.config) or user.has_perm(VIEW_OBJECT_CONFIG_PERM)


def filter_compare_candidates_by_visible(
    candidates: list[CompareCandidate], object_: ParentObject, user: User
) -> list[CompareCandidate]:
    visible_ids = _visible_candidate_ids(object_=object_, user=user)
    return [candidate for candidate in candidates if candidate.objects[-1]["id"] in visible_ids]


def _visible_candidate_ids(object_: ParentObject, user: User) -> set[int]:
    allowed_config_ids = get_objects_for_user(user, VIEW_OBJECT_CONFIG_PERM, ObjectConfig).values_list("id", flat=True)

    match object_:
        case Cluster():
            candidates = get_objects_for_user(user, VIEW_CLUSTER_PERM, Cluster)
        case Service():
            candidates = get_objects_for_user(user, VIEW_SERVICE_PERM, Service)
        case Component():
            candidates = get_objects_for_user(user, VIEW_COMPONENT_PERM, Component)
        case Host():
            candidates = get_objects_for_user(user, VIEW_HOST_PERM, Host)
        case Provider():
            candidates = get_objects_for_user(user, VIEW_PROVIDER_PERM, Provider)
        case ConfigHostGroup():
            candidates = get_objects_for_user(user, VIEW_CONFIG_HOST_GROUP_PERM, ConfigHostGroup)
        case _:
            return set()

    return set(candidates.filter(config_id__in=allowed_config_ids).values_list("id", flat=True))
