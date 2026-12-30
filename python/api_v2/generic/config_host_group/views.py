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

from adcm.mixins import GetParentObjectMixin, ParentObject
from adcm.permissions import VIEW_CONFIG_HOST_GROUP_PERM, VIEW_HOST_PERM, check_config_perm
from cm.converters import orm_object_to_core_descriptor
from cm.errors import AdcmEx
from cm.models import Cluster, Component, ConfigHostGroup, Host, Provider, Service
from cm.transition.status import StatusScenarios
from core.config import ConfigService
from core.types import ADCMHostGroupType, Descriptor
from dishka import FromDishka
from django.contrib.contenttypes.models import ContentType
from django.shortcuts import get_object_or_404
from django_filters.rest_framework import DjangoFilterBackend
from guardian.mixins import PermissionListMixin
from rbac.scenarios import RBACScenarios
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.mixins import ListModelMixin, RetrieveModelMixin
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.status import (
    HTTP_200_OK,
    HTTP_201_CREATED,
    HTTP_204_NO_CONTENT,
)
import core

from api_v2.filters import HostGroupHostFilter
from api_v2.generic.config.utils import ConfigSchemaMixin
from api_v2.generic.config_host_group.filters import CHGFilter
from api_v2.generic.config_host_group.permissions import CHGHostsPermissions, CHGPermissions
from api_v2.generic.config_host_group.serializers import CHGSerializer, HostCHGSerializer
from api_v2.host.serializers import HostAddSerializer, HostShortSerializer
from api_v2.utils.di import inject
from api_v2.views import ADCMGenericViewSet, with_natural_ordering_by_fqdn


class CHGViewSet(
    PermissionListMixin,
    GetParentObjectMixin,
    ConfigSchemaMixin,
    RetrieveModelMixin,
    ListModelMixin,
    ADCMGenericViewSet,
):
    queryset = ConfigHostGroup.objects.order_by("name")
    serializer_class = CHGSerializer
    permission_classes = [IsAuthenticated, CHGPermissions]
    permission_required = [VIEW_CONFIG_HOST_GROUP_PERM]
    filterset_class = CHGFilter

    def get_queryset(self, *args, **kwargs):
        parent_object = self.get_parent_object()

        if self.action == "host_candidates":
            return Host.objects.none()

        if parent_object is None:
            return ConfigHostGroup.objects.none()

        return (
            super()
            .get_queryset(*args, **kwargs)
            .filter(object_id=parent_object.pk, object_type=ContentType.objects.get_for_model(model=parent_object))
        )

    @inject
    def create(
        self,
        request: Request,
        *_,
        config_service: FromDishka[ConfigService],
        rbac_scenarios: FromDishka[RBACScenarios],
        **__,
    ):
        parent_object = self.get_parent_object(raise_=NotFound())

        self._check_parent_permissions(parent_object=parent_object)

        if parent_object.config is None:
            raise AdcmEx(code="GROUP_CONFIG_NO_CONFIG_ERROR")

        check_config_perm(
            user=request.user,
            action_type="change",
            model=ContentType.objects.get_for_model(model=parent_object).model,
            obj=parent_object,
        )
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            host_group = ConfigHostGroup.objects.create(
                object_type=ContentType.objects.get_for_model(model=parent_object),
                object_id=parent_object.pk,
                **serializer.validated_data,
            )
            config_service.create_initial_configuration_of_host_group(
                group=Descriptor(id=host_group.pk, type=ADCMHostGroupType.CONFIG),
                owner=orm_object_to_core_descriptor(parent_object),
            )
        except core.config.ObjectWithoutConfigError as e:
            raise AdcmEx(code="GROUP_CONFIG_NO_CONFIG_ERROR") from e

        rbac_scenarios.re_apply_object_policy(apply_object=parent_object)

        return Response(data=self.get_serializer(host_group).data, status=HTTP_201_CREATED)

    @action(
        methods=["get"],
        detail=False,
        url_path="host-candidates",
        url_name="host-candidates",
        pagination_class=None,
        filterset_class=HostGroupHostFilter,
    )
    def owner_host_candidates(self, request: Request, *_, **__):  # noqa: ARG002
        parent_object = self.get_parent_object()

        self._check_parent_permissions(parent_object=parent_object)

        # taken from ConfigHostGroup.host_candidate
        if isinstance(parent_object, Cluster | Provider):
            hosts_qs = parent_object.host_set
        elif isinstance(parent_object, Service):
            hosts_qs = Host.objects.filter(
                cluster_id=parent_object.cluster_id, hostcomponent__service=parent_object
            ).distinct()
        elif isinstance(parent_object, Component):
            hosts_qs = Host.objects.filter(
                cluster_id=parent_object.cluster_id, hostcomponent__component=parent_object
            ).distinct()
        else:
            raise AdcmEx("GROUP_CONFIG_TYPE_ERROR")

        taken_host_id_qs = (
            ConfigHostGroup.hosts.through.objects.values_list("host_id", flat=True)
            .filter(
                confighostgroup_id__in=(
                    ConfigHostGroup.objects.values_list("id", flat=True).filter(
                        object_id=parent_object.id,
                        object_type=ContentType.objects.get_for_model(model=parent_object.__class__),
                    )
                )
            )
            .distinct()
        )

        queryset = self.filter_queryset(
            with_natural_ordering_by_fqdn(hosts_qs.values("id", "fqdn").exclude(id__in=taken_host_id_qs))
        )

        return Response(
            data=HostShortSerializer(instance=queryset, many=True).data,
            status=HTTP_200_OK,
        )

    @action(
        methods=["get"],
        detail=True,
        url_path="host-candidates",
        url_name="host-candidates",
        pagination_class=None,
        filterset_class=HostGroupHostFilter,
    )
    def host_candidates(self, request: Request, *args, **kwargs):  # noqa: ARG001, ARG002
        host_group: ConfigHostGroup = ConfigHostGroup.objects.get(pk=kwargs["pk"])

        hosts = self.filter_queryset(with_natural_ordering_by_fqdn(host_group.host_candidate()))

        serializer = HostCHGSerializer(instance=hosts, many=True)

        return Response(data=serializer.data, status=HTTP_200_OK)

    def destroy(self, request: Request, *args, **kwargs):  # noqa: ARG002
        parent_object = self.get_parent_object()
        instance = get_object_or_404(
            self.filter_queryset(self.get_queryset()), **{self.lookup_field: self.kwargs[self.lookup_field]}
        )

        check_config_perm(
            user=request.user,
            action_type="change",
            model=ContentType.objects.get_for_model(model=parent_object).model,
            obj=parent_object,
        )
        instance.delete()
        return Response(status=HTTP_204_NO_CONTENT)

    @inject
    def partial_update(self, request: Request, *_, status_scenarios: FromDishka[StatusScenarios], **__):
        parent_object = self.get_parent_object()
        instance = get_object_or_404(
            self.filter_queryset(self.get_queryset()), **{self.lookup_field: self.kwargs[self.lookup_field]}
        )

        check_config_perm(
            user=request.user,
            action_type="change",
            model=ContentType.objects.get_for_model(model=parent_object).model,
            obj=parent_object,
        )
        serializer = self.get_serializer(instance, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()

        status_scenarios.send_object_update_event(
            obj_id=instance.id,
            obj_type=ADCMHostGroupType.CONFIG.value,
            changes={"name": instance.name, "description": instance.description},
        )

        return Response(serializer.data)

    def retrieve(self, request, *args, **kwargs) -> Response:
        self._check_parent_permissions()
        return super().retrieve(request, *args, **kwargs)

    def list(self, request, *args, **kwargs) -> Response:
        self._check_parent_permissions()
        return super().list(request, *args, **kwargs)

    def _check_parent_permissions(self, parent_object: ParentObject = None):
        parent_obj = parent_object or self.get_parent_object()
        parent_view_perm = f"cm.view_{parent_obj.__class__.__name__.lower()}"

        if parent_obj is None:
            raise NotFound()

        if not (
            self.request.user.has_perm(parent_view_perm, parent_obj) or self.request.user.has_perm(parent_view_perm)
        ):
            raise NotFound()

        parent_config_view_perm = "cm.view_objectconfig"
        if not (
            self.request.user.has_perm(parent_config_view_perm, parent_obj.config)
            or self.request.user.has_perm(parent_config_view_perm)
        ):
            raise PermissionDenied()


class HostCHGViewSet(PermissionListMixin, GetParentObjectMixin, ListModelMixin, RetrieveModelMixin, ADCMGenericViewSet):
    queryset = with_natural_ordering_by_fqdn(
        Host.objects.select_related("provider", "cluster").prefetch_related("concerns", "hostcomponent_set")
    )
    permission_classes = [IsAuthenticated, CHGHostsPermissions]
    permission_required = [VIEW_HOST_PERM]
    filterset_class = HostGroupHostFilter
    filter_backends = (DjangoFilterBackend,)
    pagination_class = None

    def get_serializer_class(self) -> type[HostCHGSerializer | HostAddSerializer]:
        if self.action == "create":
            return HostAddSerializer

        return HostCHGSerializer

    def get_queryset(self, *args, **kwargs):  # noqa: ARG002
        return self.queryset.filter(config_host_group__id=self.kwargs["config_host_group_pk"])

    def get_group_for_change(self) -> ConfigHostGroup:
        config_group = super().get_parent_object()
        if config_group is None or not isinstance(config_group, ConfigHostGroup):
            raise NotFound

        parent_view_perm = f"cm.view_{config_group.object.__class__.__name__.lower()}"
        if not (
            self.request.user.has_perm(perm=parent_view_perm, obj=config_group.object)
            or self.request.user.has_perm(perm=parent_view_perm)
        ):
            raise NotFound

        check_config_perm(
            user=self.request.user,
            action_type="change",
            model=config_group.object.content_type.model,
            obj=config_group.object,
        )

        return config_group

    def create(self, request, *_, **__):
        host_group = self.get_group_for_change()

        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        host_id = serializer.validated_data["host_id"]
        host_group.check_host_candidate(host_ids=[host_id])
        host = Host.objects.get(pk=host_id)
        host_group.hosts.add(host)

        return Response(status=HTTP_201_CREATED, data=HostCHGSerializer(instance=host).data)

    def destroy(self, request, *_, **kwargs):  # noqa: ARG002
        host_group = self.get_group_for_change()

        host = host_group.hosts.filter(pk=kwargs["pk"]).first()
        if not host:
            raise NotFound

        host_group.hosts.remove(host)
        return Response(status=HTTP_204_NO_CONTENT)
