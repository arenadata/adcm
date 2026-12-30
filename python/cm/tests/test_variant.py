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

from core.cluster import ClusterService
from core.config import ConfigService
from tests.base import BaseTestCase
from unittest_parametrize import ParametrizedTestCase, param, parametrize

from cm.errors import AdcmEx
from cm.legacy.api import add_host_provider
from cm.legacy.variant import VARIANT_HOST_FUNC, get_variant, var_host_solver, variant_host
from cm.models import (
    Bundle,
    Cluster,
    Component,
    HostComponent,
    Prototype,
    Service,
)
from cm.transition.status import StatusScenarios


def cook_cluster():
    bundle = Bundle.objects.create(name="ADH", version="1.0")
    proto = Prototype.objects.create(type="cluster", name="ADH", bundle=bundle)

    return Cluster.objects.create(prototype=proto, name="Blue Tiber")


def cook_provider(config_service: ConfigService, cluster_service: ClusterService, status_scenarios: StatusScenarios):
    bundle = Bundle.objects.create(name="SSH", version="1.0")
    provider_prototype = Prototype.objects.create(type="provider", bundle=bundle)
    provider = add_host_provider(
        provider_prototype,
        "SSHone",
        config_service=config_service,
        status_scenarios=status_scenarios,
        cluster_service=cluster_service,
    )
    Prototype.objects.create(bundle=bundle, type="host")

    return provider


def cook_service(cluster, name="UBER"):
    proto = Prototype.objects.create(type="service", name=name, bundle=cluster.prototype.bundle)

    return Service.objects.create(cluster=cluster, prototype=proto)


def cook_component(cluster, service, name):
    proto = Prototype.objects.create(
        type="component",
        name=name,
        bundle=cluster.prototype.bundle,
        parent=service.prototype,
    )

    return Component.objects.create(cluster=cluster, service=service, prototype=proto)


class TestVariantInline(BaseTestCase):
    def test_inline(self):
        limits = {"source": {"type": "inline", "value": [1, 2, 3]}}

        self.assertEqual(get_variant(None, None, limits), [1, 2, 3])


class TestVariantBuiltIn(BaseTestCase):
    add_hc = HostComponent.objects.create

    def test_host_in_cluster_no_host(self):
        cluster = cook_cluster()
        limits = {"source": {"type": "builtin", "name": "host_in_cluster"}}

        self.assertEqual(get_variant(cluster, None, limits), [])

    def test_host_in_cluster(self):
        cluster = cook_cluster()
        provider = cook_provider(
            config_service=self.uc.container.get(ConfigService),
            status_scenarios=self.uc.container.get(StatusScenarios),
            cluster_service=self.uc.container.get(ClusterService),
        )
        host_1 = self.uc.add_host(provider=provider, fqdn="h10")
        limits = {"source": {"type": "builtin", "name": "host_in_cluster"}}

        self.assertEqual(get_variant(cluster, None, limits), [])

        self.uc.add_host_to_cluster(cluster, host_1)

        self.assertEqual(get_variant(cluster, None, limits), ["h10"])

    def test_host_in_cluster_service(self):
        cluster = cook_cluster()
        service = cook_service(cluster)
        component_1 = cook_component(cluster, service, "Server")
        provider = cook_provider(
            config_service=self.uc.container.get(ConfigService),
            status_scenarios=self.uc.container.get(StatusScenarios),
            cluster_service=self.uc.container.get(ClusterService),
        )
        host_1 = self.uc.add_host(provider=provider, fqdn="h10")
        host_2 = self.uc.add_host(provider=provider, fqdn="h11")
        limits = {"source": {"type": "builtin", "name": "host_in_cluster"}}

        self.assertEqual(get_variant(cluster, None, limits), [])

        self.uc.add_host_to_cluster(cluster, host_1)
        self.uc.add_host_to_cluster(cluster, host_2)

        self.assertEqual(get_variant(cluster, None, limits), ["h10", "h11"])

        limits["source"]["args"] = {"service": "QWE"}

        self.assertEqual(get_variant(cluster, None, limits), [])

        self.add_hc(cluster=cluster, service=service, component=component_1, host=host_2)

        self.assertEqual(get_variant(cluster, None, limits), [])

        limits["source"]["args"]["service"] = "UBER"

        self.assertEqual(get_variant(cluster, None, limits), ["h11"])

    def test_host_in_cluster_component(self):
        cluster = cook_cluster()
        service = cook_service(cluster)
        component_1 = cook_component(cluster, service, "Server")
        component_2 = cook_component(cluster, service, "Node")
        provider = cook_provider(
            config_service=self.uc.container.get(ConfigService),
            status_scenarios=self.uc.container.get(StatusScenarios),
            cluster_service=self.uc.container.get(ClusterService),
        )
        host_1 = self.uc.add_host(provider=provider, fqdn="h10")
        host_2 = self.uc.add_host(provider=provider, fqdn="h11")
        host_3 = self.uc.add_host(provider=provider, fqdn="h12")
        limits = {"source": {"type": "builtin", "name": "host_in_cluster"}}
        self.uc.add_host_to_cluster(cluster, host_1)
        self.uc.add_host_to_cluster(cluster, host_2)
        self.uc.add_host_to_cluster(cluster, host_3)

        self.assertEqual(get_variant(cluster, None, limits), ["h10", "h11", "h12"])

        limits["source"]["args"] = {"service": "UBER", "component": "QWE"}

        self.assertEqual(get_variant(cluster, None, limits), [])

        self.add_hc(cluster=cluster, service=service, component=component_1, host=host_1)
        self.add_hc(cluster=cluster, service=service, component=component_2, host=host_2)

        self.assertEqual(get_variant(cluster, None, limits), [])

        limits["source"]["args"]["component"] = "Node"

        self.assertEqual(get_variant(cluster, None, limits), ["h11"])

    def test_host_in_cluster_natural_sort(self):
        """ADCM-8513: ``host_in_cluster`` builtin sorts hosts naturally."""
        cluster = cook_cluster()
        service = cook_service(cluster)
        component = cook_component(cluster, service, "Server")
        provider = cook_provider(
            config_service=self.uc.container.get(ConfigService),
            status_scenarios=self.uc.container.get(StatusScenarios),
            cluster_service=self.uc.container.get(ClusterService),
        )
        hosts = {}
        for fqdn in ("host-10", "host-2", "host-20", "host-1"):
            hosts[fqdn] = self.uc.add_host(provider=provider, fqdn=fqdn)
            self.uc.add_host_to_cluster(cluster, hosts[fqdn])

        for fqdn in ("host-2", "host-10"):
            self.add_hc(cluster=cluster, service=service, component=component, host=hosts[fqdn])

        limits = {"source": {"type": "builtin", "name": "host_in_cluster"}}

        self.assertEqual(get_variant(cluster, None, limits), ["host-1", "host-2", "host-10", "host-20"])

        limits["source"]["args"] = {"service": "UBER"}
        self.assertEqual(get_variant(cluster, None, limits), ["host-2", "host-10"])

        limits["source"]["args"] = {"service": "UBER", "component": "Server"}
        self.assertEqual(get_variant(cluster, None, limits), ["host-2", "host-10"])

    def test_host_not_in_clusters_natural_sort(self):
        """ADCM-8513: ``host_not_in_clusters`` builtin sorts hosts naturally."""
        cluster = cook_cluster()
        provider = cook_provider(
            config_service=self.uc.container.get(ConfigService),
            status_scenarios=self.uc.container.get(StatusScenarios),
            cluster_service=self.uc.container.get(ClusterService),
        )

        for fqdn in ("host-10", "host-2", "host-20", "host-1"):
            self.uc.add_host(provider=provider, fqdn=fqdn)

        limits = {"source": {"type": "builtin", "name": "host_not_in_clusters"}}

        self.assertEqual(get_variant(cluster, None, limits), ["host-1", "host-2", "host-10", "host-20"])


class TestVariantHost(ParametrizedTestCase, BaseTestCase):
    add_hc = HostComponent.objects.create

    def test_solver(self):
        cluster = cook_cluster()
        with self.assertRaises(AdcmEx) as e:
            self.assertEqual(variant_host(obj=cluster, args={"any": "dict"}), {"any": "dict"})

        self.assertEqual(e.exception.msg, 'no "predicate" key in variant host function arguments')

        with self.assertRaises(AdcmEx) as e:
            self.assertEqual(variant_host(obj=cluster, args={}), {})

        self.assertEqual(e.exception.msg, 'no "predicate" key in variant host function arguments')

        with self.assertRaises(AdcmEx) as e:
            self.assertEqual(variant_host(obj=cluster, args=[]), [])

        self.assertEqual(e.exception.msg, "arguments of variant host function should be a map")

        with self.assertRaises(AdcmEx) as e:
            variant_host(obj=cluster, args=42)

        self.assertEqual(e.exception.msg, "arguments of variant host function should be a map")

        with self.assertRaises(AdcmEx) as e:
            variant_host(obj=cluster, args="qwe")

        self.assertEqual(e.exception.msg, "arguments of variant host function should be a map")

        with self.assertRaises(AdcmEx) as e:
            variant_host(obj=cluster, args={"predicate": "qwe"})

        self.assertEqual(e.exception.msg, 'no "qwe" in list of host functions')

        with self.assertRaises(AdcmEx) as e:
            variant_host(obj=cluster, args={"predicate": "inline_list"})

        self.assertEqual(e.exception.msg, 'no "args" key in solver args')

        with self.assertRaises(AdcmEx) as e:
            var_host_solver(cluster, VARIANT_HOST_FUNC, [{"qwe": 1}])

        self.assertEqual(e.exception.msg, 'no "predicate" key in solver args')

        with self.assertRaises(AdcmEx) as e:
            var_host_solver(cluster, VARIANT_HOST_FUNC, [{"predicate": "qwe"}])

        self.assertEqual(e.exception.msg, 'no "args" key in solver args')

        with self.assertRaises(AdcmEx) as e:
            var_host_solver(cluster, VARIANT_HOST_FUNC, [{"predicate": "qwe", "args": {}}])

        self.assertEqual(e.exception.msg, 'no "qwe" in list of host functions')

        args = {"predicate": "inline_list", "args": {"list": [1, 2, 3]}}

        self.assertEqual(variant_host(obj=cluster, args=args), [1, 2, 3])

        args = {
            "predicate": "and",
            "args": [
                {"predicate": "inline_list", "args": {"list": [1, 2, 3]}},
                {"predicate": "inline_list", "args": {"list": [2, 3, 4]}},
            ],
        }

        self.assertEqual(variant_host(obj=cluster, args=args), [2, 3])

        args = {
            "predicate": "or",
            "args": [
                {"predicate": "inline_list", "args": {"list": [1, 2, 3]}},
                {"predicate": "inline_list", "args": {"list": [2, 3, 4]}},
            ],
        }

        self.assertEqual(variant_host(obj=cluster, args=args), [1, 2, 3, 4])

        args = {
            "predicate": "or",
            "args": [
                {"predicate": "inline_list", "args": {"list": [1, 2, 3]}},
            ],
        }

        self.assertEqual(variant_host(obj=cluster, args=args), [1, 2, 3])

    def test_no_host_in_cluster(self):
        cluster = cook_cluster()
        hosts = variant_host(obj=cluster, args={"predicate": "in_cluster", "args": None})

        self.assertEqual(hosts, [])

        hosts = variant_host(obj=cluster, args={"predicate": "in_cluster", "args": []})

        self.assertEqual(hosts, [])

        hosts = variant_host(obj=cluster, args={"predicate": "in_cluster", "args": {}})

        self.assertEqual(hosts, [])

    def test_host_in_cluster(self):
        cluster = cook_cluster()
        provider = cook_provider(
            config_service=self.uc.container.get(ConfigService),
            status_scenarios=self.uc.container.get(StatusScenarios),
            cluster_service=self.uc.container.get(ClusterService),
        )
        host_1 = self.uc.add_host(provider=provider, fqdn="h10")
        self.uc.add_host_to_cluster(cluster, host_1)
        hosts = variant_host(obj=cluster, args={"predicate": "in_cluster", "args": []})

        self.assertEqual(hosts, ["h10"])

    def test_host_in_service(self):
        cluster = cook_cluster()
        service = cook_service(cluster)
        component = cook_component(cluster, service, "Server")
        provider = cook_provider(
            config_service=self.uc.container.get(ConfigService),
            status_scenarios=self.uc.container.get(StatusScenarios),
            cluster_service=self.uc.container.get(ClusterService),
        )
        host_1 = self.uc.add_host(provider=provider, fqdn="h10")
        self.uc.add_host_to_cluster(cluster, host_1)

        self.add_hc(cluster=cluster, service=service, component=component, host=host_1)

        with self.assertRaises(AdcmEx) as e:
            variant_host(obj=cluster, args={"predicate": "in_service", "args": {}})

        self.assertEqual(e.exception.msg, 'no "service" argument for predicate "in_service"')

        self.assertEqual(variant_host(obj=cluster, args={"predicate": "in_service", "args": {"service": "qwe"}}), [])

        args = {"predicate": "in_service", "args": {"service": "UBER"}}
        hosts = variant_host(obj=cluster, args=args)

        self.assertEqual(hosts, ["h10"])

    def test_host_not_in_service(self):
        cluster = cook_cluster()
        service = cook_service(cluster)
        component = cook_component(cluster, service, "Server")
        service_2 = cook_service(cluster, "Gett")
        component_2 = cook_component(cluster, service_2, "Server")
        provider = cook_provider(
            config_service=self.uc.container.get(ConfigService),
            status_scenarios=self.uc.container.get(StatusScenarios),
            cluster_service=self.uc.container.get(ClusterService),
        )
        host_1 = self.uc.add_host(provider=provider, fqdn="h10")
        host_2 = self.uc.add_host(provider=provider, fqdn="h11")
        host_3 = self.uc.add_host(provider=provider, fqdn="h12")
        self.uc.add_host(provider=provider, fqdn="h13")
        self.uc.add_host_to_cluster(cluster, host_1)
        self.uc.add_host_to_cluster(cluster, host_2)
        self.uc.add_host_to_cluster(cluster, host_3)
        self.add_hc(cluster=cluster, service=service, component=component, host=host_1)
        self.add_hc(cluster=cluster, service=service_2, component=component_2, host=host_3)

        with self.assertRaises(AdcmEx) as e:
            variant_host(obj=cluster, args={"predicate": "not_in_service", "args": {}})

        self.assertEqual(e.exception.msg, 'no "service" argument for predicate "not_in_service"')

        self.assertEqual(
            variant_host(obj=cluster, args={"predicate": "not_in_service", "args": {"service": "qwe"}}), []
        )

        args = {"predicate": "not_in_service", "args": {"service": "UBER"}}
        hosts = variant_host(obj=cluster, args=args)

        self.assertEqual(hosts, ["h11", "h12"])

        args = {"predicate": "not_in_service", "args": {"service": "Gett"}}
        hosts = variant_host(obj=cluster, args=args)

        self.assertEqual(hosts, ["h10", "h11"])

    def test_host_in_component(self):
        cluster = cook_cluster()
        service = cook_service(cluster)
        component_1 = cook_component(cluster, service, "Server")
        component_2 = cook_component(cluster, service, "Node")
        provider = cook_provider(
            config_service=self.uc.container.get(ConfigService),
            status_scenarios=self.uc.container.get(StatusScenarios),
            cluster_service=self.uc.container.get(ClusterService),
        )
        host_1 = self.uc.add_host(provider=provider, fqdn="h10")
        host_2 = self.uc.add_host(provider=provider, fqdn="h11")
        self.uc.add_host_to_cluster(cluster, host_1)
        self.uc.add_host_to_cluster(cluster, host_2)
        self.add_hc(cluster=cluster, service=service, component=component_1, host=host_1)
        self.add_hc(cluster=cluster, service=service, component=component_2, host=host_2)

        with self.assertRaises(AdcmEx) as e:
            variant_host(obj=cluster, args={"predicate": "in_component"})

        self.assertEqual(e.exception.msg, 'no "args" key in solver args')

        with self.assertRaises(AdcmEx) as e:
            variant_host(obj=cluster, args={"predicate": "in_component", "args": 123})

        self.assertEqual(e.exception.msg, "arguments of solver should be a list or a map")

        with self.assertRaises(AdcmEx) as e:
            variant_host(obj=cluster, args={"predicate": "in_component", "args": []})

        self.assertEqual(e.exception.msg, 'no "service" argument for predicate "in_component"')

        self.assertEqual(variant_host(obj=cluster, args={"predicate": "in_component", "args": {"service": "qwe"}}), [])

        args = {"predicate": "in_component", "args": {"service": "UBER", "component": "asd"}}
        self.assertEqual(variant_host(obj=cluster, args=args), [])

        args = {"predicate": "in_component", "args": {"service": "UBER", "component": "Node"}}
        hosts = variant_host(obj=cluster, args=args)

        self.assertEqual(hosts, ["h11"])

    def test_host_not_in_component(self):
        cluster = cook_cluster()
        service = cook_service(cluster)
        component_1 = cook_component(cluster, service, "Server")
        component_2 = cook_component(cluster, service, "Node")
        service_2 = cook_service(cluster, "Gett")
        component_3 = cook_component(cluster, service_2, "Server")
        provider = cook_provider(
            config_service=self.uc.container.get(ConfigService),
            status_scenarios=self.uc.container.get(StatusScenarios),
            cluster_service=self.uc.container.get(ClusterService),
        )
        host_1 = self.uc.add_host(provider=provider, fqdn="h10")
        host_2 = self.uc.add_host(provider=provider, fqdn="h11")
        host_3 = self.uc.add_host(provider=provider, fqdn="h12")
        host_4 = self.uc.add_host(provider=provider, fqdn="h13")
        self.uc.add_host(provider=provider, fqdn="h14")
        self.uc.add_host_to_cluster(cluster, host_1)
        self.uc.add_host_to_cluster(cluster, host_2)
        self.uc.add_host_to_cluster(cluster, host_3)
        self.uc.add_host_to_cluster(cluster, host_4)
        self.add_hc(cluster=cluster, service=service, component=component_1, host=host_1)
        self.add_hc(cluster=cluster, service=service, component=component_2, host=host_2)
        self.add_hc(cluster=cluster, service=service_2, component=component_3, host=host_3)

        with self.assertRaises(AdcmEx) as e:
            variant_host(obj=cluster, args={"predicate": "not_in_component", "args": []})

        self.assertEqual(e.exception.msg, 'no "service" argument for predicate "not_in_component"')

        self.assertEqual(
            variant_host(obj=cluster, args={"predicate": "not_in_component", "args": {"service": "qwe"}}), []
        )

        args = {
            "predicate": "not_in_component",
            "args": {"service": "UBER", "component": "asd"},
        }
        self.assertEqual(variant_host(obj=cluster, args=args), [])

        args = {"predicate": "not_in_component", "args": {"service": "UBER", "component": "Node"}}

        self.assertEqual(variant_host(obj=cluster, args=args), ["h10", "h12", "h13"])

        args = {"predicate": "not_in_component", "args": {"service": "UBER", "component": "Server"}}

        self.assertEqual(variant_host(obj=cluster, args=args), ["h11", "h12", "h13"])

        args = {"predicate": "not_in_component", "args": {"service": "Gett", "component": "Server"}}

        self.assertEqual(variant_host(obj=cluster, args=args), ["h10", "h11", "h13"])

    def test_host_and(self):
        cluster = cook_cluster()
        service = cook_service(cluster)
        component_1 = cook_component(cluster, service, "Server")
        component_2 = cook_component(cluster, service, "Node")
        provider = cook_provider(
            config_service=self.uc.container.get(ConfigService),
            status_scenarios=self.uc.container.get(StatusScenarios),
            cluster_service=self.uc.container.get(ClusterService),
        )
        host_1 = self.uc.add_host(provider=provider, fqdn="h10")
        host_2 = self.uc.add_host(provider=provider, fqdn="h11")
        host_3 = self.uc.add_host(provider=provider, fqdn="h12")
        self.uc.add_host_to_cluster(cluster, host_1)
        self.uc.add_host_to_cluster(cluster, host_2)
        self.uc.add_host_to_cluster(cluster, host_3)
        self.add_hc(cluster=cluster, service=service, component=component_1, host=host_1)
        self.add_hc(cluster=cluster, service=service, component=component_2, host=host_2)
        self.add_hc(cluster=cluster, service=service, component=component_2, host=host_3)

        with self.assertRaises(AdcmEx) as e:
            variant_host(obj=cluster, args={"predicate": "and", "args": 123})

        self.assertEqual(e.exception.msg, "arguments of solver should be a list or a map")

        with self.assertRaises(AdcmEx) as e:
            variant_host(obj=cluster, args={"predicate": "and", "args": [123]})

        self.assertEqual(e.exception.msg, "predicate item should be a map")

        with self.assertRaises(AdcmEx) as e:
            args = {"predicate": "and", "args": [{"predicate": "qwe", "args": 123}]}
            variant_host(obj=cluster, args=args)

        self.assertEqual(e.exception.msg, 'no "qwe" in list of host functions')

        self.assertEqual(variant_host(obj=cluster, args={"predicate": "and", "args": []}), [])

        args = {
            "predicate": "and",
            "args": [
                {"predicate": "in_service", "args": {"service": "UBER"}},
                {"predicate": "in_component", "args": {"service": "UBER", "component": "Node"}},
            ],
        }
        hosts = variant_host(obj=cluster, args=args)

        self.assertEqual(hosts, ["h11", "h12"])

    def test_host_or(self):
        cluster = cook_cluster()
        service = cook_service(cluster)
        component_1 = cook_component(cluster, service, "Server")
        component_2 = cook_component(cluster, service, "Node")
        component_3 = cook_component(cluster, service, "Secondary")
        provider = cook_provider(
            config_service=self.uc.container.get(ConfigService),
            status_scenarios=self.uc.container.get(StatusScenarios),
            cluster_service=self.uc.container.get(ClusterService),
        )
        host_1 = self.uc.add_host(provider=provider, fqdn="h10")
        host_2 = self.uc.add_host(provider=provider, fqdn="h11")
        host_3 = self.uc.add_host(provider=provider, fqdn="h12")
        self.uc.add_host_to_cluster(cluster, host_1)
        self.uc.add_host_to_cluster(cluster, host_2)
        self.uc.add_host_to_cluster(cluster, host_3)
        self.add_hc(cluster=cluster, service=service, component=component_1, host=host_1)
        self.add_hc(cluster=cluster, service=service, component=component_2, host=host_2)
        self.add_hc(cluster=cluster, service=service, component=component_3, host=host_3)

        with self.assertRaises(AdcmEx) as e:
            variant_host(obj=cluster, args={"predicate": "or", "args": 123})

        self.assertEqual(e.exception.msg, "arguments of solver should be a list or a map")

        with self.assertRaises(AdcmEx) as e:
            variant_host(obj=cluster, args={"predicate": "or", "args": [123]})

        self.assertEqual(e.exception.msg, "predicate item should be a map")

        with self.assertRaises(AdcmEx) as e:
            variant_host(obj=cluster, args={"predicate": "or", "args": [{"qwe": 123}]})

        self.assertEqual(e.exception.msg, 'no "predicate" key in solver args')

        with self.assertRaises(AdcmEx) as e:
            variant_host(obj=cluster, args={"predicate": "or", "args": [{"predicate": "qwe"}]})

        self.assertEqual(e.exception.msg, 'no "args" key in solver args')

        with self.assertRaises(AdcmEx) as e:
            args = {"predicate": "or", "args": [{"predicate": "qwe", "args": 123}]}
            variant_host(obj=cluster, args=args)

        self.assertEqual(e.exception.msg, 'no "qwe" in list of host functions')

        self.assertEqual(variant_host(obj=cluster, args={"predicate": "or", "args": []}), [])

        args = {
            "predicate": "or",
            "args": [
                {
                    "predicate": "in_component",
                    "args": {
                        "service": "UBER",
                        "component": "Server",
                    },
                },
                {
                    "predicate": "in_component",
                    "args": {
                        "service": "UBER",
                        "component": "Secondary",
                    },
                },
            ],
        }
        hosts = variant_host(obj=cluster, args=args)

        self.assertEqual(hosts, ["h10", "h12"])

    def test_host_in_hc(self):
        cluster = cook_cluster()

        self.assertEqual(variant_host(obj=cluster, args={"predicate": "in_hc", "args": None}), [])

        service = cook_service(cluster)
        component_1 = cook_component(cluster, service, "Server")
        provider = cook_provider(
            config_service=self.uc.container.get(ConfigService),
            status_scenarios=self.uc.container.get(StatusScenarios),
            cluster_service=self.uc.container.get(ClusterService),
        )
        host_1 = self.uc.add_host(provider=provider, fqdn="h10")
        host_2 = self.uc.add_host(provider=provider, fqdn="h11")
        self.uc.add_host_to_cluster(cluster, host_1)
        self.uc.add_host_to_cluster(cluster, host_2)

        self.assertEqual(variant_host(obj=cluster, args={"predicate": "in_hc", "args": None}), [])

        self.add_hc(cluster=cluster, service=service, component=component_1, host=host_2)

        self.assertEqual(variant_host(obj=cluster, args={"predicate": "in_hc", "args": None}), ["h11"])

    def test_host_not_in_hc(self):
        cluster = cook_cluster()

        self.assertEqual(variant_host(obj=cluster, args={"predicate": "not_in_hc", "args": None}), [])

        service = cook_service(cluster)
        component_1 = cook_component(cluster, service, "Server")
        provider = cook_provider(
            config_service=self.uc.container.get(ConfigService),
            status_scenarios=self.uc.container.get(StatusScenarios),
            cluster_service=self.uc.container.get(ClusterService),
        )
        host_1 = self.uc.add_host(provider=provider, fqdn="h10")
        host_2 = self.uc.add_host(provider=provider, fqdn="h11")
        self.uc.add_host_to_cluster(cluster, host_1)
        self.uc.add_host_to_cluster(cluster, host_2)
        hosts = variant_host(obj=cluster, args={"predicate": "not_in_hc", "args": None})

        self.assertEqual(hosts, ["h10", "h11"])

        self.add_hc(cluster=cluster, service=service, component=component_1, host=host_2)

        self.assertEqual(variant_host(obj=cluster, args={"predicate": "not_in_hc", "args": None}), ["h10"])

    def test_host_and_or_natural_sort(self):
        """ADCM-8513: ``and``/``or`` host predicates sort the result naturally."""
        cluster = cook_cluster()
        provider = cook_provider(
            config_service=self.uc.container.get(ConfigService),
            status_scenarios=self.uc.container.get(StatusScenarios),
            cluster_service=self.uc.container.get(ClusterService),
        )

        for fqdn in ("host-10", "host-2", "host-20", "host-1"):
            self.uc.add_host_to_cluster(cluster, self.uc.add_host(provider=provider, fqdn=fqdn))

        expected = ["host-1", "host-2", "host-10", "host-20"]

        self.assertEqual(
            variant_host(obj=cluster, args={"predicate": "and", "args": [{"predicate": "in_cluster", "args": None}]}),
            expected,
        )
        self.assertEqual(
            variant_host(obj=cluster, args={"predicate": "or", "args": [{"predicate": "in_cluster", "args": None}]}),
            expected,
        )

    @parametrize(
        ("args", "expected"),
        [
            param(
                {"predicate": "in_cluster", "args": None},
                ["host-1", "host-2", "host-10", "host-20"],
                id="in_cluster",
            ),
            param({"predicate": "in_service", "args": {"service": "UBER"}}, ["host-2", "host-10"], id="in_service"),
            param(
                {"predicate": "not_in_service", "args": {"service": "UBER"}},
                ["host-1", "host-20"],
                id="not_in_service",
            ),
            param(
                {"predicate": "in_component", "args": {"service": "UBER", "component": "Server"}},
                ["host-2", "host-10"],
                id="in_component",
            ),
            param(
                {"predicate": "not_in_component", "args": {"service": "UBER", "component": "Server"}},
                ["host-1", "host-20"],
                id="not_in_component",
            ),
            param({"predicate": "in_hc", "args": None}, ["host-2", "host-10"], id="in_hc"),
            param({"predicate": "not_in_hc", "args": None}, ["host-1", "host-20"], id="not_in_hc"),
        ],
    )
    def test_host_predicates_natural_sort(self, args, expected):
        """ADCM-8513: host predicates sort returned fqdn naturally."""
        cluster = cook_cluster()
        service = cook_service(cluster)
        component = cook_component(cluster, service, "Server")
        provider = cook_provider(
            config_service=self.uc.container.get(ConfigService),
            status_scenarios=self.uc.container.get(StatusScenarios),
            cluster_service=self.uc.container.get(ClusterService),
        )
        hosts = {}
        for fqdn in ("host-10", "host-2", "host-20", "host-1"):
            host = self.uc.add_host(provider=provider, fqdn=fqdn)
            self.uc.add_host_to_cluster(cluster, host)
            hosts[fqdn] = host

        for fqdn in ("host-2", "host-10"):
            self.add_hc(cluster=cluster, service=service, component=component, host=hosts[fqdn])

        self.assertEqual(variant_host(obj=cluster, args=args), expected)
