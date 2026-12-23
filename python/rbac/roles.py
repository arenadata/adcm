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
from dataclasses import dataclass, field
from functools import partial

from cm.converters import core_type_to_model
from cm.errors import raise_adcm_ex
from cm.models import (
    Action,
    ActionHostGroup,
    ADCMEntity,
    Component,
    ConfigHostGroup,
    ConfigLog,
    Host,
    HostComponent,
    JobLog,
    LogStorage,
    Service,
    TaskLog,
)
from core.types import ADCMCoreType
from django.apps import apps
from django.contrib.contenttypes.models import ContentType
from django.db import connection
from django.db.models import QuerySet
from django.db.transaction import atomic
from guardian.models import GroupObjectPermission

from rbac.models import (
    Permission,
    Policy,
    PolicyPermission,
    Role,
    RolePermissionClosure,
    RoleTypes,
    get_objects_for_policy,
)

_GROUP_PERMISSION_BATCH_SIZE = 500


@dataclass(slots=True)
class RoleApplyContext:
    """Caches role-tree reads and batches permission inserts for one policy application."""

    policy: Policy
    _roles: dict[int, Role] = field(default_factory=dict, init=False)
    _children: dict[int, list[Role]] = field(default_factory=dict, init=False)
    _tree_loaded: bool = field(default=False, init=False)
    _actions: dict[int, Action] = field(default_factory=dict, init=False)
    _actions_loaded: bool = field(default=False, init=False)
    _permission_closure: RolePermissionClosure | None = field(default=None, init=False)
    _permission_by_codename: dict[str, Permission] = field(default_factory=dict, init=False)
    _or_create_permissions: dict[tuple[int, str], Permission] = field(default_factory=dict, init=False)
    _policy_objects: dict[int, list] = field(default_factory=dict, init=False)
    _services: dict[int, list[Service]] = field(default_factory=dict, init=False)
    _components: dict[int, list[Component]] = field(default_factory=dict, init=False)
    _hosts: dict[int, list[Host]] = field(default_factory=dict, init=False)
    _hosts_by_provider: dict[int, list[Host]] = field(default_factory=dict, init=False)
    _service_hostcomponents: dict[tuple[int, int], list[HostComponent]] = field(default_factory=dict, init=False)
    _component_hostcomponents: dict[tuple[int, int, int], list[HostComponent]] = field(default_factory=dict, init=False)
    _object_assignments: dict[tuple[int, int], tuple[int, int, int]] = field(default_factory=dict, init=False)

    def get_permissions(self, role: Role) -> list[Permission]:
        closure = self._ensure_permissions()
        if role.id not in self._roles:
            return role.get_permissions()

        return closure.get_permissions(role.id)

    def get_children(self, role: Role) -> list[Role]:
        self._ensure_role_tree()
        children = self._children.get(role.id)
        if children is None:
            children = list(role.child.all())
            self._children[role.id] = children
        return children

    def get_action(self, action_id: int) -> Action:
        self._ensure_actions()
        action = self._actions.get(action_id)
        if action is None:
            action = Action.obj.get(id=action_id)
            self._actions[action_id] = action
        return action

    def get_action_prototypes(self, children: Sequence[Role]) -> dict[int, int]:
        action_prototypes = {}
        for child in children:
            if child.class_name != ActionRole.__name__:
                continue
            action_id = child.init_params["action_id"]
            action_prototypes[action_id] = self.get_action(action_id).prototype_id
        return action_prototypes

    def get_or_create_permission(self, model: type, codename: str) -> Permission:
        content_type = ContentType.objects.get_for_model(model=model)
        key = (content_type.pk, codename)
        permission = self._or_create_permissions.get(key)
        if permission is None:
            permission = _get_or_create_permission(model, codename)
            self._or_create_permissions[key] = permission
        return permission

    def get_permission_by_codename(self, codename: str) -> Permission:
        permission = self._permission_by_codename.get(codename)
        if permission is None:
            permission = Permission.objects.get(codename=codename)
            self._permission_by_codename[codename] = permission
        return permission

    def get_policy_objects(self, policy: Policy, param_obj=None) -> list:
        if param_obj is not None:
            return policy.get_objects(param_obj=param_obj)

        objects = self._policy_objects.get(policy.pk)
        if objects is None:
            objects = list(policy.get_objects(param_obj=None))
            self._policy_objects[policy.pk] = objects
        return objects

    def get_services(self, cluster) -> list[Service]:
        services = self._services.get(cluster.pk)
        if services is None:
            services = list(Service.obj.filter(cluster=cluster).select_related("prototype"))
            self._services[cluster.pk] = services
        return services

    def get_components(self, service: Service) -> list[Component]:
        components = self._components.get(service.pk)
        if components is None:
            components = list(Component.obj.filter(service=service).select_related("prototype"))
            self._components[service.pk] = components
        return components

    def get_hosts(self, cluster) -> list[Host]:
        hosts = self._hosts.get(cluster.pk)
        if hosts is None:
            hosts = list(Host.obj.filter(cluster=cluster).select_related("prototype"))
            self._hosts[cluster.pk] = hosts
        return hosts

    def get_hosts_by_provider(self, provider) -> list[Host]:
        hosts = self._hosts_by_provider.get(provider.pk)
        if hosts is None:
            hosts = list(Host.obj.filter(provider=provider).select_related("prototype"))
            self._hosts_by_provider[provider.pk] = hosts
        return hosts

    def get_service_hostcomponents(self, service: Service) -> list[HostComponent]:
        key = (service.cluster_id, service.pk)
        hostcomponents = self._service_hostcomponents.get(key)
        if hostcomponents is None:
            hostcomponents = list(
                HostComponent.obj.filter(cluster_id=service.cluster_id, service_id=service.pk).select_related(
                    "host__prototype"
                )
            )
            self._service_hostcomponents[key] = hostcomponents
        return hostcomponents

    def get_component_hostcomponents(self, component: Component) -> list[HostComponent]:
        key = (component.cluster_id, component.service_id, component.pk)
        hostcomponents = self._component_hostcomponents.get(key)
        if hostcomponents is None:
            hostcomponents = list(
                HostComponent.obj.filter(
                    cluster_id=component.cluster_id,
                    service_id=component.service_id,
                    component_id=component.pk,
                ).select_related("host__prototype")
            )
            self._component_hostcomponents[key] = hostcomponents
        return hostcomponents

    def add_assignment(self, permission: Permission, obj) -> None:
        content_type_id = ContentType.objects.get_for_model(obj.__class__).pk
        self._object_assignments[(permission.pk, obj.pk)] = (obj.pk, content_type_id, permission.pk)

    def apply_object_permissions(self) -> None:
        if not self._object_assignments:
            return

        group_pks = list(self.policy.group.values_list("pk", flat=True))
        if not group_pks:
            return

        rows = [(*assignment, group_pk) for assignment in self._object_assignments.values() for group_pk in group_pks]
        with atomic():
            _insert_group_object_permissions(self.policy, rows)

    def _ensure_role_tree(self) -> None:
        if self._tree_loaded:
            return

        self._tree_loaded = True
        if self.policy.role_id is None:
            return

        role_ids = Role.get_subtree_ids(self.policy.role_id)
        if not role_ids:
            return

        self._roles = {role.id: role for role in Role.objects.filter(id__in=role_ids)}
        self._children = {role_id: [] for role_id in role_ids}
        edges = Role.child.through.objects.filter(from_role_id__in=role_ids).values_list("from_role_id", "to_role_id")
        for from_role_id, to_role_id in edges:
            if from_role_id in self._roles and to_role_id in self._roles:
                self._children[from_role_id].append(self._roles[to_role_id])

    def _ensure_actions(self) -> None:
        if self._actions_loaded:
            return

        self._actions_loaded = True
        self._ensure_role_tree()
        action_ids = set()
        for role in self._roles.values():
            if role.class_name != ActionRole.__name__:
                continue
            action_id = role.init_params.get("action_id")
            if action_id is not None:
                action_ids.add(action_id)
        if not action_ids:
            return

        actions = Action.objects.filter(id__in=action_ids).only("id", "prototype_id", "host_action")
        self._actions = {action.id: action for action in actions}

    def _ensure_permissions(self) -> RolePermissionClosure:
        if self._permission_closure is None:
            self._ensure_role_tree()
            self._permission_closure = RolePermissionClosure.from_role_ids(self._roles, children=self._children)
        return self._permission_closure


def _get_or_create_permission(
    model: type,
    codename: str,
) -> Permission:
    content_type = ContentType.objects.get_for_model(model=model)
    permission, _ = Permission.objects.get_or_create(content_type=content_type, codename=codename)
    return permission


def _insert_group_object_permissions(policy: Policy, rows: list[tuple[int, int, int, int]]) -> None:
    if not rows:
        return

    with connection.cursor() as cursor:
        for start in range(0, len(rows), _GROUP_PERMISSION_BATCH_SIZE):
            batch = rows[start : start + _GROUP_PERMISSION_BATCH_SIZE]
            object_pks = []
            content_type_ids = []
            permission_ids = []
            group_ids = []
            for object_pk, content_type_id, permission_id, group_id in batch:
                object_pks.append(object_pk)
                content_type_ids.append(content_type_id)
                permission_ids.append(permission_id)
                group_ids.append(group_id)
            cursor.execute(
                "INSERT INTO guardian_groupobjectpermission "
                "(object_pk, content_type_id, permission_id, group_id) "
                "SELECT source.object_pk::varchar, source.content_type_id, source.permission_id, source.group_id "
                "FROM unnest(%s::bigint[], %s::int[], %s::int[], %s::int[]) "
                "AS source(object_pk, content_type_id, permission_id, group_id) "
                "ON CONFLICT (group_id, permission_id, object_pk) DO UPDATE SET "
                "object_pk=EXCLUDED.object_pk, content_type_id=EXCLUDED.content_type_id, "
                "permission_id=EXCLUDED.permission_id, group_id=EXCLUDED.group_id RETURNING id;",
                [object_pks, content_type_ids, permission_ids, group_ids],
            )
            group_object_permission_ids = [item[0] for item in cursor.fetchall()]
            if group_object_permission_ids:
                cursor.execute(
                    "INSERT INTO rbac_policy_group_object_perm "
                    "(policy_id, groupobjectpermission_id) "
                    "SELECT %s, unnest(%s::int[]) ON CONFLICT DO NOTHING;",
                    [policy.pk, group_object_permission_ids],
                )


class AbstractRole:
    class Meta:
        abstract = True

    def __init__(self, **kwargs):
        self.params = kwargs

    def apply(
        self,
        policy: Policy,
        role: Role,
        param_obj=None,
        *,
        context: RoleApplyContext,
    ) -> None:
        """
        This method should apply Role to User and/or Group.
        Generally it means you should assign permissions from Role to User and/or Group
        and save links to these permissions in Policy model.
        If Role is parametrized_by_type than parametrized objects should be obtained from
        `Policy.object` field.
        Optional parameter param_obj can be used to specify the object in complex cases
        """

        raise NotImplementedError("You must provide apply method")


class ModelRole(AbstractRole):
    # ModelRole assigns model-level permissions and does not depend on param_obj.
    def apply(
        self,
        policy: Policy,
        role: Role,
        param_obj=None,  # noqa: ARG002
        *,
        context: RoleApplyContext,
    ) -> None:
        permissions = context.get_permissions(role)
        for perm in permissions:
            for group in policy.group.all():
                group.permissions.add(perm)
                policy_permission, _ = PolicyPermission.objects.get_or_create(group=group, permission=perm)
                policy.model_perm.add(policy_permission)


def assign_group_perm(
    policy: Policy,
    permission: Permission,
    obj,
) -> None:
    row_template = (obj.pk, ContentType.objects.get_for_model(model=obj).pk, permission.pk)
    group_rows = [(*row_template, group_pk) for group_pk in policy.group.values_list("pk", flat=True)]

    if not group_rows:
        return

    with atomic():
        _insert_group_object_permissions(policy, group_rows)


def assign_view_logstorage_permissions_by_job(log_storage_id: int) -> None:
    log_storage = LogStorage.objects.get(id=log_storage_id)
    task_role = Role.objects.filter(name=f"View role for task {log_storage.job.task_id}", built_in=True).first()
    view_logstorage_permission = _get_or_create_permission(LogStorage, f"view_{LogStorage.__name__.lower()}")

    for policy in (policy for policy in Policy.objects.all() if task_role in policy.role.child.all()):
        assign_group_perm(policy=policy, permission=view_logstorage_permission, obj=log_storage)


class ObjectRole(AbstractRole):
    def filter(self) -> QuerySet | None:
        if "model" not in self.params:
            return None

        try:
            return apps.get_model(self.params["app_name"], self.params["model"]).objects.filter(**self.params["filter"])
        except LookupError as e:
            raise_adcm_ex("ROLE_FILTER_ERROR", str(e))

        return None

    def apply(
        self,
        policy: Policy,
        role: Role,
        param_obj=None,
        *,
        context: RoleApplyContext,
    ) -> None:
        objects = context.get_policy_objects(policy, param_obj)
        permissions = context.get_permissions(role)
        for obj in objects:
            for perm in permissions:
                context.add_assignment(permission=perm, obj=obj)


class ActionRole(AbstractRole):
    def filter(self) -> QuerySet | None:
        if "model" not in self.params:
            return None
        try:
            return apps.get_model(self.params["app_name"], self.params["model"]).objects.filter(**self.params["filter"])
        except LookupError as e:
            raise_adcm_ex("ROLE_FILTER_ERROR", str(e))

        return None

    def apply(
        self,
        policy: Policy,
        role: Role,
        param_obj=None,
        *,
        context: RoleApplyContext,
    ) -> None:
        action = context.get_action(self.params["action_id"])
        permission = context.get_or_create_permission(Action, f"view_{Action.__name__.lower()}")
        context.add_assignment(permission=permission, obj=action)
        objects = context.get_policy_objects(policy, param_obj)
        permissions = context.get_permissions(role)
        host_content_type = ContentType.objects.get_for_model(model=Host)
        for obj in objects:
            for perm in permissions:
                if action.host_action and perm.content_type == host_content_type:
                    obj_type = obj.prototype.type
                    match obj_type:
                        case "cluster":
                            hosts = context.get_hosts(obj)
                        case "service":
                            hosts = [hostcomponent.host for hostcomponent in context.get_service_hostcomponents(obj)]
                        case "component":
                            hosts = [hostcomponent.host for hostcomponent in context.get_component_hostcomponents(obj)]
                        case "provider":
                            hosts = context.get_hosts_by_provider(obj)
                        case _:
                            hosts = []

                    for host in hosts:
                        context.add_assignment(permission=perm, obj=host)

                    continue

                context.add_assignment(permission=perm, obj=obj)


class TaskRole(AbstractRole):
    def apply(
        self,
        policy: Policy,
        role: Role,
        param_obj: ADCMEntity = None,
        *,
        context: RoleApplyContext,
    ) -> None:
        task = TaskLog.objects.filter(id=self.params["task_id"]).first()
        if not task:
            role.delete()

            return

        objects = context.get_policy_objects(policy, param_obj)
        for obj in objects:
            if obj == task.task_object:
                apply_jobs(task=task, context=context)

        return


def apply_jobs(task: TaskLog, context: RoleApplyContext) -> None:
    view_tasklog_permission = context.get_or_create_permission(TaskLog, f"view_{TaskLog.__name__.lower()}")
    context.add_assignment(permission=view_tasklog_permission, obj=task)

    change_tasklog_permission = context.get_or_create_permission(TaskLog, f"change_{TaskLog.__name__.lower()}")
    change_joblog_permission = context.get_or_create_permission(JobLog, f"change_{JobLog.__name__.lower()}")
    context.add_assignment(permission=change_tasklog_permission, obj=task)

    view_joblog_permission = context.get_or_create_permission(JobLog, f"view_{JobLog.__name__.lower()}")
    view_logstorage_permission = context.get_or_create_permission(LogStorage, f"view_{LogStorage.__name__.lower()}")

    for job in JobLog.objects.filter(task=task):
        context.add_assignment(permission=view_joblog_permission, obj=job)
        context.add_assignment(permission=change_joblog_permission, obj=job)

        for log in LogStorage.objects.filter(job=job):
            context.add_assignment(permission=view_logstorage_permission, obj=log)


def re_apply_policy_for_jobs(task: TaskLog) -> None:
    owner = core_type_to_model(ADCMCoreType(task.owner_type)).objects.get(id=task.owner_id)
    obj_type_map = get_objects_for_policy(obj=owner)

    target = task.task_object
    if isinstance(target, ActionHostGroup):
        target = target.object

    task_role, _ = Role.objects.get_or_create(
        name=f"View role for task {task.id}",
        display_name=f"View role for task {task.id}",
        description="View tasklog object with following joblog and logstorage",
        type=RoleTypes.HIDDEN,
        module_name="rbac.roles",
        class_name=TaskRole.__name__,
        init_params={
            "task_id": task.id,
        },
        parametrized_by_type=[target.prototype.type],
    )

    for obj, content_type in obj_type_map.items():
        for policy in Policy.objects.filter(object__object_id=obj.id, object__content_type=content_type):
            for group in policy.group.all():
                try:
                    group_obj_perm = GroupObjectPermission.objects.get(
                        group=group,
                        permission__codename="view_action",
                        object_pk=task.action.pk,
                    )
                    model_view_gop = GroupObjectPermission.objects.get(
                        group=group,
                        permission__codename=f"view_{task.owner_type}",
                        object_pk=task.owner_id,
                    )
                except GroupObjectPermission.DoesNotExist:
                    continue

                if group_obj_perm in policy.group_object_perm.all() and model_view_gop:
                    policy.role.child.add(task_role)
                    context = RoleApplyContext(policy=policy)
                    apply_jobs(task=task, context=context)
                    context.apply_object_permissions()


def apply_policy_for_new_config(config_object: ADCMEntity, config_log: ConfigLog) -> None:
    obj_type_map = get_objects_for_policy(obj=config_object)
    object_model = config_object.__class__.__name__.lower()
    permission = _get_or_create_permission(ConfigLog, f"view_{ConfigLog.__name__.lower()}")

    for obj, content_type in obj_type_map.items():
        for policy in Policy.objects.filter(object__object_id=obj.id, object__content_type=content_type):
            for group in policy.group.all():
                try:
                    group_obj_perm = GroupObjectPermission.objects.get(
                        group=group,
                        permission__codename="view_objectconfig",
                        object_pk=config_log.obj_ref_id,
                    )
                    model_view_gop = GroupObjectPermission.objects.get(
                        group=group,
                        permission__codename=f"view_{object_model}",
                        object_pk=config_object.pk,
                    )
                except GroupObjectPermission.DoesNotExist:
                    continue

                if group_obj_perm in policy.group_object_perm.all() and model_view_gop:
                    assign_group_perm(policy=policy, permission=permission, obj=config_log)


class ConfigRole(AbstractRole):
    def apply(
        self,
        policy: Policy,
        role: Role,
        param_obj=None,
        *,
        context: RoleApplyContext,
    ) -> None:
        objects = context.get_policy_objects(policy, param_obj)
        permissions = context.get_permissions(role)
        for obj in objects:
            if obj.config is None:
                continue

            object_type = ContentType.objects.get_for_model(model=obj.__class__)
            config_groups = ConfigHostGroup.objects.filter(object_type=object_type, object_id=obj.id)

            for perm in permissions:
                if perm.content_type.model == "objectconfig":
                    context.add_assignment(permission=perm, obj=obj.config)
                    for config_group in config_groups:
                        context.add_assignment(permission=perm, obj=config_group.config)

                if perm.content_type.model == "configlog":
                    for config in obj.config.configlog_set.all():
                        context.add_assignment(permission=perm, obj=config)
                    for config_group in config_groups:
                        for config in config_group.config.configlog_set.all():
                            context.add_assignment(permission=perm, obj=config)

                if perm.content_type.model == "confighostgroup":
                    for config_group in config_groups:
                        context.add_assignment(permission=perm, obj=config_group)


class ParentRole(AbstractRole):
    @staticmethod
    def find_and_apply(
        obj: ADCMEntity,
        policy: Policy,
        children: Sequence[Role],
        action_prototypes: dict[int, int],
        context: RoleApplyContext,
    ) -> None:
        obj_type = obj.prototype.type
        for child_role in children:
            # TaskRole can delete itself during an earlier object's apply call.
            if child_role.pk is None:
                continue
            if (
                child_role.class_name in (ObjectRole.__name__, TaskRole.__name__, ConfigRole.__name__)
                and obj_type in child_role.parametrized_by_type
            ):
                child_role.apply(policy=policy, obj=obj, context=context)
        for child_role in children:
            if child_role.class_name != ActionRole.__name__:
                continue
            if action_prototypes.get(child_role.init_params["action_id"]) == obj.prototype_id:
                child_role.apply(policy=policy, obj=obj, context=context)

    def apply(
        self,
        policy: Policy,
        role: Role,
        param_obj=None,
        *,
        context: RoleApplyContext,
    ):
        children = tuple(context.get_children(role))

        for child_role in children:
            if child_role.class_name not in (ModelRole.__name__, ParentRole.__name__):
                continue
            child_role.apply(policy=policy, obj=param_obj, context=context)

        parametrized_by = set()
        for child_role in children:
            parametrized_by.update(set(child_role.parametrized_by_type))

        objects = context.get_policy_objects(policy, param_obj)
        action_prototypes = context.get_action_prototypes(children) if objects else {}

        apply_to_obj = partial(
            self.find_and_apply,
            policy=policy,
            children=children,
            action_prototypes=action_prototypes,
            context=context,
        )

        for obj in objects:
            apply_to_obj(obj)

            match obj.prototype.type:
                case "cluster":
                    if "service" in parametrized_by or "component" in parametrized_by:
                        for service in context.get_services(obj):
                            apply_to_obj(service)
                            if "component" in parametrized_by:
                                for comp in context.get_components(service):
                                    apply_to_obj(comp)

                    if "host" in parametrized_by:
                        for host in context.get_hosts(obj):
                            apply_to_obj(host)
                case "service":
                    if "component" in parametrized_by:
                        for comp in context.get_components(obj):
                            apply_to_obj(comp)

                    if "host" in parametrized_by:
                        for hostcomponent in context.get_service_hostcomponents(obj):
                            apply_to_obj(hostcomponent.host)

                    context.add_assignment(
                        permission=context.get_permission_by_codename("view_cluster"),
                        obj=obj.cluster,
                    )
                case "component":
                    if "host" in parametrized_by:
                        for hostcomponent in context.get_component_hostcomponents(obj):
                            apply_to_obj(hostcomponent.host)

                    context.add_assignment(
                        permission=context.get_permission_by_codename("view_cluster"),
                        obj=obj.cluster,
                    )
                    context.add_assignment(
                        permission=context.get_permission_by_codename("view_service"),
                        obj=obj.service,
                    )
                case "provider":
                    if "host" in parametrized_by:
                        for host in context.get_hosts_by_provider(obj):
                            apply_to_obj(host)
