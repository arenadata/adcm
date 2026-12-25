import { useMemo, useCallback } from 'react';
import { useStore } from '@hooks';
import type { AdcmCompareCandidateObject, AdcmConfigCompareCandidate, AdcmConfigCompareSelection } from '@models/adcm';
import { getCompareCandidateObjectIds } from '@models/adcm';
import type { GetCompareCandidatesArgs } from '@api/adcm/configsCompareCandidates';
import type { LoadEntityConfigurationArgs } from '@store/adcm/entityConfiguration/entityConfiguration.types';
import { useEntityConfigurationsCompare } from '@commonComponents/configuration/useEntityConfigurationsCompare';

export const useServiceComponentConfigGroupConfigurationsCompare = () => {
  const cluster = useStore(({ adcm }) => adcm.cluster.cluster);
  const service = useStore(({ adcm }) => adcm.service.service);
  const component = useStore(({ adcm }) => adcm.serviceComponent.serviceComponent);
  const serviceComponentConfigGroup = useStore(
    (s) => s.adcm.serviceComponentConfigGroupSingle.serviceComponentConfigGroup,
  );

  const clusterId = cluster?.id ?? service?.cluster?.id;
  const serviceId = service?.id;
  const componentId = component?.id;
  const configGroupId = serviceComponentConfigGroup?.id;

  const candidatesArgs = useMemo<GetCompareCandidatesArgs | null>(
    () => (configGroupId ? { objectType: 'config-group', objectId: configGroupId } : null),
    [configGroupId],
  );

  const currentObjectPath = useMemo<AdcmCompareCandidateObject[] | undefined>(() => {
    if (!clusterId || !service || !component || !serviceComponentConfigGroup) return undefined;
    return [
      { id: clusterId, type: 'cluster', name: cluster?.name ?? service.cluster.name },
      { id: service.id, type: 'service', name: service.displayName },
      { id: component.id, type: 'component', name: component.displayName },
      {
        id: serviceComponentConfigGroup.id,
        type: 'config_host_group',
        name: serviceComponentConfigGroup.name,
      },
    ];
  }, [cluster?.name, clusterId, component, service, serviceComponentConfigGroup]);

  const resolveConfigArgs = useCallback(
    (
      selection: AdcmConfigCompareSelection,
      candidate?: AdcmConfigCompareCandidate,
    ): LoadEntityConfigurationArgs | null => {
      const ids = candidate
        ? getCompareCandidateObjectIds(candidate)
        : { clusterId, serviceId, componentId, configGroupId };
      if (!ids.clusterId || !ids.serviceId || !ids.componentId || !ids.configGroupId) return null;
      return {
        entityType: 'service-component-config-group',
        args: {
          clusterId: ids.clusterId,
          serviceId: ids.serviceId,
          componentId: ids.componentId,
          configGroupId: ids.configGroupId,
          configId: selection.configId,
        },
      };
    },
    [clusterId, serviceId, componentId, configGroupId],
  );

  return useEntityConfigurationsCompare({
    currentCandidateId: configGroupId ?? null,
    currentObjectPath,
    candidatesArgs,
    resolveConfigArgs,
  });
};
